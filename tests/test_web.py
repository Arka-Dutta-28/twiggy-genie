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

from app.main import app  # noqa: E402

DOSA = "D0001"  # veg, no allergens, ₹343, at R001 in Bengaluru, which is open
LEMON_RICE = "D0010"  # same place, contains peanut


def setUpModule():
    global BASE, server
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    BASE = f"http://127.0.0.1:{port}"
    patch = mock.patch("genie.web.PUBLIC_URL", BASE)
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
    """The LLM calls place_order with the last confirmation id it saw."""
    last = next(m for m in reversed(messages) if m["role"] == "tool" and "cnf_" in m["content"])
    return use("place_order", confirmation_id=json.loads(last["content"])["confirmation_id"])(messages)


class Chat(unittest.TestCase):
    def setUp(self):
        self.token = self.sign_up()
        self.seen = []

    def sign_up(self, allergens=("peanut",)):
        return json.load(http("POST", "/api/auth/signup", body={
            "email": f"secret{time.time_ns()}@example.com", "password": "password1", "name": "Hidden Name",
            "city": "Bengaluru", "diet": "veg", "allergens": allergens, "budget": 500}))["token"]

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
        return mock.patch("genie.web.llm", reply)

    def say(self, text, *steps, **body):
        with self.llm(*steps), http("POST", "/api/genie/chat", self.token, {"text": text, **body}) as r:
            return [json.loads(line[6:]) for line in r if line.startswith(b"data: ")]

    def orders(self):
        return json.load(http("GET", "/api/orders", self.token))

    def preview(self):
        return self.say("a dosa", use("add_to_cart", dish_id=DOSA), use("preview_order"), "₹343. Reply yes.")

    def test_order_across_two_requests(self):
        ev = self.preview()
        self.assertEqual([e["type"] for e in ev], ["tool_call", "tool_result", "tool_call", "tool_result", "delta", "delta", "final"])
        self.assertEqual(ev[1]["result"]["total"], 343)  # the page draws the cart from this
        self.assertTrue(ev[-1]["awaiting_yes"])
        self.assertEqual(self.orders(), [])
        ev = self.say("yes", place)  # one LLM call: the code writes the receipt
        self.assertFalse(ev[-1]["awaiting_yes"])
        order, = self.orders()
        self.assertEqual(order["total"], 343)
        self.assertIn(f"Order {order['order_id']} is placed with {order['restaurant_name']}", ev[-1]["text"])

    def test_allergen_is_refused_and_the_llm_reads_why(self):
        ev = self.say("lemon rice", use("add_to_cart", dish_id=LEMON_RICE), "That has peanut.")
        self.assertIn("contains peanut", ev[1]["result"]["error"])
        self.assertIn("contains peanut", self.seen[-1][-1]["content"])
        self.assertEqual(json.load(http("GET", "/api/cart", self.token))["lines"], [])

    def test_an_allergy_from_the_chat_is_saved_and_then_the_server_refuses_it(self):
        self.token = self.sign_up(allergens=())
        ev = self.say("lemon rice, no peanuts", use("save_to_profile", allergens=["peanut"]),
                      use("add_to_cart", dish_id=LEMON_RICE), "That has peanut.")
        self.assertEqual(ev[1]["result"], {"diet": "veg", "allergens": ["peanut"]})
        self.assertIn("contains peanut", ev[3]["result"]["error"])
        ev = self.say("peanuts are fine, and I eat meat", use("save_to_profile", allergens=[], diet="nonveg"), "Hm.")
        self.assertEqual(ev[1]["result"], {"diet": "veg", "allergens": ["peanut"]})  # a chat can only forbid more
        ev = self.say("no sesame", use("save_to_profile", allergens=["sesame"]), "I cannot check that.")
        self.assertIn("no data about sesame", ev[1]["result"]["error"])
        self.assertEqual(json.load(http("GET", "/api/me", self.token))["allergens"], ["peanut"])
        self.assertNotIn("secret", json.dumps(self.seen))

    def test_the_last_orders_reach_the_llm_for_my_usual(self):
        self.preview()
        self.say("yes", place)
        self.say("my usual", "The dosa again?")
        self.assertIn(DOSA, self.seen[-1][0]["content"].split("recent_orders")[1])

    def test_when_the_llm_fails_a_yes_can_be_sent_again_but_a_no_is_never_forgotten(self):
        self.preview()
        with self.assertLogs("genie", "ERROR"):
            self.assertTrue(self.say("yes", OSError("no network"))[-1]["awaiting_yes"])
            self.assertFalse(self.say("no", OSError("no network"))[-1]["awaiting_yes"])
        self.say("yes", place, "Sorry?")
        self.assertEqual(self.orders(), [])

    def test_a_page_load_starts_a_new_chat_and_keeps_the_cart(self):
        self.preview()
        ev = self.say("yes", "Yes to what?", new=True)
        self.assertEqual([m["content"] for m in self.seen[-1][1:]], ["yes"])
        self.assertFalse(ev[-1]["awaiting_yes"])
        self.assertEqual(json.load(http("GET", "/api/cart", self.token))["total"], 343)

    def test_llm_never_gets_the_name_or_email(self):
        self.say("hi", "Hello.")
        sent = json.dumps(self.seen)
        self.assertIn("peanut", sent)
        self.assertNotIn("Hidden Name", sent)
        self.assertNotIn("secret", sent)

    def test_chats_are_private_and_need_a_token(self):
        self.say("a dosa", "Sure.")
        self.token = self.sign_up()
        self.say("hello", "Hi.")
        self.assertEqual([m["content"] for m in self.seen[-1][1:]], ["hello"])
        for token in (None, "wrong"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                http("POST", "/api/genie/chat", token, {"text": "x"})
            self.assertEqual(e.exception.code, 401)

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

    def test_errors_are_told_and_the_next_message_works(self):
        busy = urllib.error.HTTPError("u", 429, "quota", {}, None)
        for error, words in ((busy, "busy"), (OSError("no network"), "went wrong")):
            with self.assertLogs("genie", "ERROR"):
                ev = self.say("a dosa", use("add_to_cart", dish_id=DOSA), error)
            self.assertEqual(ev[-1]["type"], "error")
            self.assertIn(words, ev[-1]["text"])
        self.assertEqual(self.say("hello?", "Hi.")[-1]["text"], "Hi.")

    def test_page_and_text_limits(self):
        self.assertIn("<title>Twiggy Genie</title>", http("GET", "/").read().decode())
        for text in ("", "   ", "x" * 1001):
            with self.assertRaises(urllib.error.HTTPError) as e:
                http("POST", "/api/genie/chat", self.token, {"text": text})
            self.assertEqual(e.exception.code, 422)


if __name__ == "__main__":
    unittest.main()
