"""LLM adapter: one POST to an OpenAI-compatible chat endpoint (Gemini by default, D2).
Returns the assistant message untouched: Gemini 3 puts a thought signature in each tool call
(extra_content), and it must go back in the next request, which agent.py does by storing it as is.
Env: GEMINI_API_KEY (Arka's, in .env), optional GEMINI_MODEL and LLM_BASE_URL."""
import json
import os
import time
import urllib.error
import urllib.request

BASE_URL = os.environ.get("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")  # stable, free tier (Arka, 23 Dec)


def make_llm(meter=None, retries=3):
    """-> llm(messages, tools) for agent.run_turn. meter, if given, gets calls and token counts (for M6)."""
    key = os.environ["GEMINI_API_KEY"]

    def llm(messages, tools):
        body = json.dumps({"model": MODEL, "messages": messages, "tools": tools}).encode()
        req = urllib.request.Request(f"{BASE_URL}/chat/completions", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.load(r)
                break
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 503) or attempt == retries - 1:
                    raise
                time.sleep(2 ** attempt * 2)  # free tier rate limits: back off and retry
        if meter is not None:
            u = data.get("usage") or {}
            meter["calls"] = meter.get("calls", 0) + 1
            meter["in"] = meter.get("in", 0) + u.get("prompt_tokens", 0)
            meter["out"] = meter.get("out", 0) + u.get("completion_tokens", 0)
        return data["choices"][0]["message"]

    return llm
