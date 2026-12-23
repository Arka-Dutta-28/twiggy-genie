"""LLM adapter: one POST to an OpenAI-compatible chat endpoint (Gemini by default, D2).
Returns each tool call untouched: Gemini 3 puts a thought signature in it (extra_content), and it
must go back in the next request, which agent.py does by storing the message as is.
Env: GEMINI_API_KEY (Arka's, in .env), optional GEMINI_MODEL and LLM_BASE_URL."""
import json
import os
import secrets
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")  # stable, free tier (Arka, 23 Dec)


def make_llm(meter=None, retries=3, stream=False):
    """-> llm(messages, tools) for agent.run_turn.
    stream=False returns the message, and meter, if given, gets calls and token counts (for M6).
    stream=True returns an iterator: text pieces, then the message (for the chat page; not metered)."""
    key = os.environ["GEMINI_API_KEY"]

    def post(messages, tools):
        body = {"model": MODEL, "messages": messages, "tools": tools, **({"stream": True} if stream else {})}
        req = urllib.request.Request(f"{BASE_URL}/chat/completions", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        for attempt in range(retries):
            try:
                return urllib.request.urlopen(req, timeout=60)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 503) or attempt == retries - 1:
                    raise
                time.sleep(2 ** attempt * 2)  # free tier rate limits: back off and retry

    def whole(messages, tools):
        with post(messages, tools) as r:
            data = json.load(r)
        if meter is not None:
            u = data.get("usage") or {}
            meter["calls"] = meter.get("calls", 0) + 1
            meter["in"] = meter.get("in", 0) + u.get("prompt_tokens", 0)
            meter["out"] = meter.get("out", 0) + u.get("completion_tokens", 0)
        return data["choices"][0]["message"]

    def pieces(messages, tools):
        with post(messages, tools) as r:
            yield from read_stream(r)

    return pieces if stream else whole


def read_stream(lines):
    """Server-sent events -> text pieces as they arrive, then the whole assistant message."""
    text, calls = "", []
    for line in lines:
        line = line.decode().strip()
        if not line.startswith("data:") or line == "data: [DONE]":
            continue
        for choice in json.loads(line[5:]).get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                text += delta["content"]
                yield delta["content"]
            for tc in delta.get("tool_calls") or []:
                _merge_call(calls, tc)
    yield {"role": "assistant", "content": text or None, **({"tool_calls": calls} if calls else {})}


def _merge_call(calls, tc):
    """A tool call can arrive whole or with its arguments split over chunks. Match on the id, not on
    "index": some servers send index 0 for every parallel call. A piece with no id continues the last call."""
    fn = tc.get("function") or {}
    same = next((c for c in calls if tc.get("id") and c["id"] == tc["id"]), None)
    if same is None and not tc.get("id") and not fn.get("name") and calls:
        same = calls[-1]
    if same is None:
        call = {k: v for k, v in tc.items() if k != "index"}  # keeps extra_content (the signature)
        call.update(id=tc.get("id") or f"call_{secrets.token_hex(4)}", type="function",
                    function={"name": fn.get("name", ""), "arguments": fn.get("arguments") or ""})
        calls.append(call)
        return
    same["function"]["arguments"] += fn.get("arguments") or ""
    if tc.get("extra_content"):
        same["extra_content"] = tc["extra_content"]
