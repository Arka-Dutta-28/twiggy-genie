"""One call to Gemini, streamed, through its OpenAI-compatible endpoint (model: D12).
Each tool call goes back in the next request exactly as it came: Gemini puts a thought signature in it
(extra_content) and rejects the request without it. agent.py stores the whole message for that reason.
Env: GEMINI_API_KEY, optional GEMINI_MODEL."""
import json
import os
import time
import urllib.error
import urllib.request

URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


def llm(messages, tools, meter=None):
    """Yields the reply's text in pieces as it arrives, then the whole message (a dict).
    meter, if given, counts calls and tokens for the eval (M6)."""
    body = {"model": MODEL, "messages": messages, **({"tools": tools} if tools else {}),
            "stream": True, "stream_options": {"include_usage": True}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Authorization": f"Bearer {os.environ['GEMINI_API_KEY']}"})
    text, calls, usage = "", [], {}
    with _send(req) as lines:
        for line in lines:
            if not line.startswith(b"data: {"):  # a blank line, or "data: [DONE]" at the end
                continue
            chunk = json.loads(line[6:])
            usage = chunk.get("usage") or usage  # can be a running total in every chunk, so keep the last
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    text += delta["content"]
                    yield delta["content"]
                for call in delta.get("tool_calls") or []:
                    if call["function"].get("name"):  # a new call; "index" is not reliable on Gemini
                        call.pop("index", None)
                        calls.append(call)
                    else:  # more arguments for the last call
                        calls[-1]["function"]["arguments"] += call["function"]["arguments"]
    if meter is not None:
        meter["calls"] += 1
        meter["in"] += usage["prompt_tokens"]
        meter["out"] += usage["total_tokens"] - usage["prompt_tokens"]  # completion_tokens can leave out thinking
    yield {"role": "assistant", "content": text or None, **({"tool_calls": calls} if calls else {})}


def _send(req):
    for wait in (2, 4, 8, 16, 0):  # 30 s in all: the limit counts the calls of the last minute
        try:
            return urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 503) or not wait:
                raise
            time.sleep(wait)  # Gemini is busy, or we are over the free limit of 15 calls a minute
