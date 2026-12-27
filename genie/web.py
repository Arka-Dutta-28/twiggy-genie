"""Genie's page and chat API. app/main.py includes this router.

    GET  /                  the page (chat.html)
    POST /api/genie/chat    {"text", "new"} -> run_turn's events as server-sent events, plus "error"

The chat is stored in Postgres, not in memory: on Vercel the next message can reach another copy of the
app, which would not know what "it" is in "make it two", or that a preview is waiting for a yes.
"""
import logging
import urllib.error
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.sse import EventSourceResponse
from psycopg.types.json import Json
from pydantic import BaseModel, StringConstraints

from app import auth, commerce
from app.db import pool
from app.mcp_server import PUBLIC_URL
from genie.agent import Session, run_turn
from genie.llm import llm
from genie.mcp_client import connect

log = logging.getLogger("genie")
PAGE = (Path(__file__).parent / "chat.html").read_text(encoding="utf-8")
router = APIRouter()


class Message(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    new: bool = False  # the first message after the page loads: forget the old chat


def signed_in(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]):
    """-> (user, token). Genie needs the token itself, to call /mcp as this user."""
    user = auth.user_for_token(creds.credentials if creds else None)
    if not user:
        raise HTTPException(401, "Please log in again.", headers={"WWW-Authenticate": "Bearer"})
    return user, creds.credentials


def load_session(user, new):
    # The LLM is a third party, so it gets what it needs to choose food, and no name or email. (The
    # delivery address does reach it, inside preview_order's result, so Genie can read it back.)
    profile = {k: user[k] for k in ("diet", "allergens", "city", "budget")}
    profile["recent_orders"] = [  # newest first, for "my usual"
        {"restaurant": o["restaurant_name"], "dishes": [{k: x[k] for k in ("dish_id", "name", "quantity")} for x in o["lines"]]}
        for o in commerce.list_orders(user)[:3]]
    with pool.connection() as conn:
        row = conn.execute("SELECT state FROM genie_sessions WHERE user_id = %s", (user["id"],)).fetchone()
    return Session(profile, **(row["state"] if row and not new else {}))


def save_session(user, session):
    # ponytail: last write wins if one user chats in two tabs at once. A double order is still impossible
    # (the server uses each confirmation id once); lock the row for the turn if this matters.
    state = {k: v for k, v in vars(session).items() if k != "profile"}
    with pool.connection() as conn:
        conn.execute("""INSERT INTO genie_sessions (user_id, state) VALUES (%s, %s)
                        ON CONFLICT (user_id) DO UPDATE SET state = EXCLUDED.state, updated_at = now()""",
                     (user["id"], Json(state)))


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def page():
    return PAGE


@router.post("/api/genie/chat", response_class=EventSourceResponse)
def chat(message: Message, who: Annotated[tuple, Depends(signed_in)]):
    user, token = who
    session = load_session(user, message.new)
    try:
        tools, call_tool = connect(PUBLIC_URL, token)
        for event in run_turn(session, message.text, llm, call_tool, tools):
            if event["type"] == "final":
                event["awaiting_yes"] = session.preview is not None  # the code's word, not the LLM's
            yield event
    except Exception as exc:
        log.exception("chat turn failed")
        busy = isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 503)
        yield {"type": "error", "awaiting_yes": session.preview is not None,
               "text": "Genie is busy right now. Wait a minute, then send that again." if busy
               else "Something went wrong on our side. Check your cart, then send that again."}
    finally:  # also after an error or a closed tab, so a "no" always cancels the preview
        save_session(user, session)
