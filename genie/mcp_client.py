"""Genie's handle on the real Twiggy tools: the official MCP SDK client over Streamable HTTP at /mcp,
with the user's bearer token, so Genie uses exactly the tools every other MCP client sees.

    tools = MCPTools.connect("http://127.0.0.1:8077", token)
    run_turn(session, text, llm, tools, tools.openai_tools)     # tools(name, args) -> dict
    tools.close()

The agent loop is plain synchronous Python and the SDK is async. So one background thread runs an
event loop whose main task holds the MCP connection open (the SDK must open and close it in the
same task). Each tool call is handed to that loop and waited for.
"""
import asyncio
import concurrent.futures
import contextlib
import threading

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

TIMEOUT_S = 30


def to_openai(tool):
    """MCP tool listing -> the OpenAI tool format the LLM adapter sends."""
    return {"type": "function", "function": {"name": tool.name, "description": tool.description or "",
                                             "parameters": tool.input_schema}}


class MCPTools:
    def __init__(self, target, http=None):
        """target: anything mcp.Client accepts (a transport, or an in-process server in tests)."""
        self._ready = concurrent.futures.Future()
        threading.Thread(target=asyncio.run, args=(self._serve(target, http),), daemon=True, name="mcp-client").start()
        self.openai_tools = self._ready.result(TIMEOUT_S * 2)

    @classmethod
    def connect(cls, base_url, token):
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT_S)
        return cls(streamable_http_client(f"{base_url.rstrip('/')}/mcp", http_client=http), http)

    async def _serve(self, target, http):
        self._loop, self._closing = asyncio.get_running_loop(), asyncio.Event()
        try:
            async with Client(target) as client:
                self._client = client
                self._ready.set_result([to_openai(t) for t in (await client.list_tools()).tools])
                await self._closing.wait()
        except Exception as e:
            if self._ready.done():
                raise
            self._ready.set_exception(e)  # raised in __init__, in the caller's thread
        finally:
            if http is not None:
                await http.aclose()

    def __call__(self, name, args):
        """One tool call -> its structured result, or {"error": <the server's sentence>} on a refusal.
        Transport failures raise; agent._run_one turns them into an error the LLM reads."""
        r = asyncio.run_coroutine_threadsafe(self._client.call_tool(name, args), self._loop).result(TIMEOUT_S)
        if r.is_error:
            return {"error": " ".join(c.text for c in r.content if getattr(c, "text", None)) or "refused"}
        return r.structured_content if r.structured_content is not None else {"error": "tool returned no data"}

    def close(self):
        """Ask the connection to close and do not wait: when a user closes the tab, this can run on the web
        server's own event loop, and waiting there would stop every other request."""
        with contextlib.suppress(RuntimeError):  # the loop has already ended
            self._loop.call_soon_threadsafe(self._closing.set)
