"""Genie's web page and chat API. Lead includes `router` in app/main.py, before the "/" mount.

    GET    /                    the page (chat.html)
    GET    /api/genie/session   earlier messages, to redraw the page after a reload
    POST   /api/genie/chat      {"text"} -> server-sent events from agent.run_turn, plus "error"
    DELETE /api/genie/session   start a new chat (the cart stays)

The chat is stored in Postgres, not in memory: on Vercel the next message can reach another copy of
the app, and a forgotten preview or a forgotten "it" in "make it two" would break the conversation.
"""
import json
import logging
import os
import urllib.error
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.types.json import Json
from pydantic import BaseModel, Field

from app import auth
from app.db import pool
from app.mcp_server import PUBLIC_URL
from genie.agent import Session, run_turn
from genie.llm import make_llm
from genie.mcp_client import MCPTools

log = logging.getLogger("genie")
PAGE = (Path(__file__).parent / "chat.html").read_text(encoding="utf-8")
STATE = ("messages", "turn", "preview", "asked_last_turn")  # the Session fields we store

router = APIRouter()
bearer = HTTPBearer(auto_error=False)


def signed_in(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    """-> (user, token). Genie needs the token itself, to call /mcp as this user."""
    token = creds.credentials if creds else None
    user = auth.user_for_token(token)
    if not user:
        raise HTTPException(401, "Please log in again.", headers={"WWW-Authenticate": "Bearer"})
    return user, token


SignedIn = Annotated[tuple, Depends(signed_in)]


class Chat(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


# ---------- stored chat ----------

def load_session(user):
    # The LLM is a third party, so it gets only what it needs to choose food: no name, no email. (The
    # delivery address does reach it, inside preview_order's result, so Genie can read it back.)
    fresh = Session(profile={k: user[k] for k in ("diet", "allergens", "city", "budget")})
    with pool.connection() as conn:
        row = conn.execute("SELECT state FROM genie_sessions WHERE user_id = %s", (user["id"],)).fetchone()
    if row:
        system = fresh.messages[0]  # rebuilt each time, so a changed profile applies at once
        for k in STATE:
            setattr(fresh, k, row["state"][k])
        fresh.messages[0] = system
    return fresh


def save_session(user, session):
    # ponytail: last write wins if one user chats in two tabs at once. A double order is still impossible
    # (the server uses each confirmation id once); lock the row for the turn if this matters.
    with pool.connection() as conn:
        conn.execute("""INSERT INTO genie_sessions (user_id, state) VALUES (%s, %s)
                        ON CONFLICT (user_id) DO UPDATE SET state = EXCLUDED.state, updated_at = now()""",
                     (user["id"], Json({k: getattr(session, k) for k in STATE})))


# ---------- routes ----------

@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def page():
    return PAGE


@router.get("/api/genie/session")
def history(who: SignedIn):
    session = load_session(who[0])
    return {"messages": [{"role": m["role"], "text": m["content"]} for m in session.messages
                         if m["role"] in ("user", "assistant") and m["content"]],
            "awaiting_yes": session.preview is not None}


@router.delete("/api/genie/session", status_code=204)
def new_chat(who: SignedIn):
    with pool.connection() as conn:
        conn.execute("DELETE FROM genie_sessions WHERE user_id = %s", (who[0]["id"],))


@router.post("/api/genie/chat")
def chat(body: Chat, who: SignedIn):
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "Type a message first.")
    return StreamingResponse(events(*who, text), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def events(user, token, text):
    """One turn as server-sent events. The chat is saved before each step is sent, so a closed tab or a
    crash loses at most the step in progress."""
    session = tools = None
    try:
        if not os.environ.get("GEMINI_API_KEY"):
            yield sse({"type": "error", "text": "Genie has no LLM key on this server (GEMINI_API_KEY is not set)."})
            return
        session = load_session(user)
        tools = MCPTools.connect(PUBLIC_URL, token)
        for event in run_turn(session, text, make_llm(stream=True), tools, tools.openai_tools):
            if event["type"] == "final":
                event["awaiting_yes"] = session.preview is not None  # the ticket shows "waiting for your yes"
            if event["type"] != "delta":
                save_session(user, session)
            yield sse(event)
    except Exception as exc:
        log.exception("chat turn failed")
        if session:
            save_session(user, session)
        busy = isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 503)
        yield sse({"type": "error", "text": "Genie is busy right now. Wait a minute, then send that again." if busy
                   else "Something went wrong on our side. Check your cart, then send that again."})
    finally:
        if tools:
            tools.close()


def sse(event):
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
