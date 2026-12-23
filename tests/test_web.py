"""Genie's page and chat API end to end: a real server, the real /mcp tools and Postgres, a scripted LLM.
Needs a seeded database (python -m db.seed); makes its own users and no LLM calls.
    DATABASE_URL=... .venv/bin/python -m unittest tests.test_web -v"""
import json
import os
import socket
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

if "DATABASE_URL" not in os.environ:
    raise unittest.SkipTest("DATABASE_URL not set")

import uvicorn  # noqa: E402

try:
    from scripts.genie_dev import app  # noqa: E402
except ModuleNotFoundError:  # gone once app/main.py includes the router
    from app.main import app  # noqa: E402

DOSA = "D0001"  # veg, no allergens, ₹343, at R001 in Bengaluru, which is open


def setUpModule():
    global BASE, server
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    BASE = f"http://127.0.0.1:{port}"
    for patch in (mock.patch("genie.web.PUBLIC_URL", BASE), mock.patch.dict(os.environ, {"GEMINI_API_KEY": "not-a-real-key"})):
        patch.start()
        unittest.addModuleCleanup(patch.stop)
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="critical"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    unittest.addModuleCleanup(setattr, server, "should_exit", True)


def http(method, path, token=None, body=None):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None,
                                 {"content-type": "application/json"}, method=method)
    if token:
        req.add_header("authorization", f"Bearer {token}")
    return urllib.request.urlopen(req, timeout=30)


def use(name, **args):
    return lambda messages: {"role": "assistant", "content": None, "tool_calls": [
        {"id": f"c{len(messages)}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def place(messages):
    last = next(m for m in reversed(messages) if m["role"] == "tool" and "cnf_" in m["content"])
    return use("place_order", confirmation_id=json.loads(last["content"])["confirmation_id"])(messages)


class Chat(unittest.TestCase):
    def setUp(self):
        self.token = self.sign_up()
        self.seen = []

    def sign_up(self):
        return json.load(http("POST", "/api/auth/signup", body={
            "email": f"secret{time.time_ns()}@example.com", "password": "password1", "name": "Hidden Name",
            "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}))["token"]

    def llm(self, *steps):
        """Patch the LLM: each step is a text (streamed in two pieces), a function of the messages, or an error."""
        steps = iter(steps)

        def reply(messages, tools):
            self.seen.append(json.loads(json.dumps(messages)))
            step = next(steps)
            if isinstance(step, Exception):
                raise step
            if callable(step):
                yield step(messages)
            else:
                yield from (step[:3], step[3:], {"role": "assistant", "content": step})
        return mock.patch("genie.web.make_llm", lambda stream: reply)

    def say(self, text, *steps):
        with self.llm(*steps), http("POST", "/api/genie/chat", self.token, {"text": text}) as r:
            return [json.loads(line[6:]) for line in r if line.startswith(b"data: ")]

    def orders(self):
        return json.load(http("GET", "/api/orders", self.token))

    def test_order_across_two_requests(self):
        ev = self.say("a dosa", use("add_to_cart", dish_id=DOSA), use("preview_order"), "₹343. Reply yes.")
        self.assertEqual([e["type"] for e in ev], ["tool_call", "tool_result", "cart", "tool_call", "tool_result", "cart",
                                                   "delta", "delta", "final"])
        self.assertEqual(ev[2]["cart"]["total"], 343)
        self.assertTrue(ev[-1]["awaiting_yes"])
        chat = json.load(http("GET", "/api/genie/session", self.token))
        self.assertEqual(chat, {"messages": [{"role": "user", "text": "a dosa"}, {"role": "assistant", "text": "₹343. Reply yes."}],
                                "awaiting_yes": True})
        ev = self.say("yes", place, "Ordered.")
        self.assertFalse(ev[-1]["awaiting_yes"])
        self.assertEqual([o["total"] for o in self.orders()], [343])

    def test_llm_never_gets_the_name_or_email(self):
        self.say("hi", "Hello.")
        sent = json.dumps(self.seen)
        self.assertIn("peanut", sent)
        self.assertNotIn("Hidden Name", sent)
        self.assertNotIn("secret", sent)

    def test_chats_are_private_and_need_a_token(self):
        self.say("a dosa", "Sure.")
        self.assertEqual(json.load(http("GET", "/api/genie/session", self.sign_up()))["messages"], [])
        for method, path, body in (("POST", "/api/genie/chat", {"text": "x"}), ("GET", "/api/genie/session", None),
                                   ("DELETE", "/api/genie/session", None)):
            with self.assertRaises(urllib.error.HTTPError) as e:
                http(method, path, body=body)
            self.assertEqual(e.exception.code, 401)

    def test_new_chat_forgets_the_talk_and_keeps_the_cart(self):
        self.say("a dosa", use("add_to_cart", dish_id=DOSA), "Added.")
        http("DELETE", "/api/genie/session", self.token)
        self.assertEqual(json.load(http("GET", "/api/genie/session", self.token))["messages"], [])
        self.assertEqual(json.load(http("GET", "/api/cart", self.token))["total"], 343)

    def test_closed_tab_leaves_a_chat_that_still_works(self):
        with self.llm(use("add_to_cart", dish_id=DOSA), "Added."):
            r = http("POST", "/api/genie/chat", self.token, {"text": "a dosa"})
            self.assertIn(b"tool_call", r.readline())
            r.close()  # the user closes the tab before the result arrives
            time.sleep(1)
        ev = self.say("what is in my cart?", "Let me see.")
        self.assertEqual(ev[-1]["type"], "final")
        calls = [c["id"] for m in self.seen[-1] for c in m.get("tool_calls") or []]
        results = [m["tool_call_id"] for m in self.seen[-1] if m["role"] == "tool"]
        self.assertEqual(calls, results)  # the LLM API rejects a call that has no result
        self.assertEqual(len(calls), 1)

    def test_errors_are_told_and_the_next_message_works(self):
        busy = urllib.error.HTTPError("u", 429, "quota", {}, None)
        for error, words in ((busy, "busy"), (OSError("no network"), "went wrong")):
            with self.assertLogs("genie", "ERROR"):
                ev = self.say("a dosa", use("add_to_cart", dish_id=DOSA), error)
            self.assertEqual(ev[-1]["type"], "error")
            self.assertIn(words, ev[-1]["text"])
        self.assertEqual(self.say("hello?", "Hi.")[-1]["text"], "Hi.")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertIn("GEMINI_API_KEY", self.say("hi")[-1]["text"])

    def test_page_and_text_limits(self):
        self.assertIn("<title>Twiggy Genie</title>", http("GET", "/").read().decode())
        for text in ("", "   ", "x" * 1001):
            with self.assertRaises(urllib.error.HTTPError) as e:
                http("POST", "/api/genie/chat", self.token, {"text": text})
            self.assertEqual(e.exception.code, 422)


if __name__ == "__main__":
    unittest.main()
