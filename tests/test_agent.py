"""Agent loop tests against the stub tools and a scripted LLM. Run: python3 -m unittest -v"""
import json
import unittest

from genie.agent import Session, run_turn
from genie.stub_tools import TOOLS, StubTools


def call(name, raw=None, **args):
    return {"id": f"c_{name}", "type": "function", "function": {"name": name, "arguments": raw if raw is not None else json.dumps(args)}}


def say(text):
    return {"role": "assistant", "content": text}


def use(*calls):
    return {"role": "assistant", "content": None, "tool_calls": list(calls)}


class ScriptedLLM:
    """Replies from a script. A step may be a function of the messages (to read a confirmation id)."""
    def __init__(self, *steps):
        self.steps, self.seen, self.offered = list(steps), [], []

    def __call__(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        self.offered.append([t["function"]["name"] for t in tools])
        step = self.steps.pop(0) if self.steps else use(call("view_cart"))
        return step(messages) if callable(step) else step


def last_preview_id(messages):
    for m in reversed(messages):
        if m["role"] == "tool" and "confirmation_id" in m["content"]:
            return json.loads(m["content"])["confirmation_id"]


def place_with_preview_id(messages):
    return use(call("place_order", confirmation_id=last_preview_id(messages)))


class Base(unittest.TestCase):
    def setUp(self):
        self.tools = StubTools()
        self.s = Session(profile={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500})

    def turn(self, text, llm, **kw):
        return list(run_turn(self.s, text, llm, self.tools, TOOLS, **kw))


class Loop(Base):
    def test_every_result_goes_back_and_loop_continues(self):
        llm = ScriptedLLM(use(call("search_restaurants", cuisine="South Indian")),
                          use(call("get_menu", restaurant_id="R001")), say("Try the dosa."))
        ev = self.turn("south indian please", llm)
        self.assertEqual(len(llm.seen), 3)
        self.assertEqual(llm.seen[1][-1]["role"], "tool")
        self.assertIn("Chaat Hub 1", llm.seen[1][-1]["content"])
        self.assertIn("Mysore Masala Dosa", llm.seen[2][-1]["content"])
        self.assertEqual(ev[-1], {"type": "final", "text": "Try the dosa.", "reason": "answer"})

    def test_step_cap_ends_after_the_loop(self):
        llm = ScriptedLLM()  # always calls a tool, never answers
        ev = self.turn("hi", llm, max_steps=3)
        self.assertEqual(len(llm.seen), 3)
        self.assertEqual(ev[-1]["reason"], "step_cap")

    def test_bad_json_and_tool_errors_are_fed_back(self):
        llm = ScriptedLLM(use(call("get_menu", raw="{oops")), use(call("track_order", order_id="nope")), say("done"))
        self.turn("x", llm)
        self.assertIn("not valid JSON", llm.seen[1][-1]["content"])
        self.assertIn("no such order", llm.seen[2][-1]["content"])
        self.assertEqual(len(llm.seen), 3)

    def test_history_carries_across_turns(self):
        self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), say("Added.")))
        llm = ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=2)), say("Now two."))
        self.turn("make it two", llm)
        self.assertTrue(any("Mysore Masala Dosa" in (m.get("content") or "") for m in llm.seen[0]))
        self.assertEqual(self.tools.cart, {"D0001": 2})

    def test_cart_event_after_cart_tools(self):
        ev = self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), say("Added.")))
        carts = [e for e in ev if e["type"] == "cart"]
        self.assertEqual(carts[0]["cart"]["total"], 343)


class YesGate(Base):
    def preview(self):
        self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), use(call("preview_order")), say("Total 343. Reply yes.")))

    def test_blocked_in_the_same_turn_as_preview(self):
        llm = ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), use(call("preview_order")), place_with_preview_id, say("?"))
        self.turn("order a dosa", llm)
        self.assertIn("blocked", llm.seen[3][-1]["content"])
        self.assertEqual(self.tools.orders, {})

    def test_blocked_without_a_plain_yes(self):
        self.preview()
        for reply in ["yes but make it two", "maybe", "ok"]:
            llm = ScriptedLLM(place_with_preview_id, say("ok"))
            self.turn(reply, llm)
            self.assertIn("blocked", llm.seen[1][-1]["content"], reply)
        self.assertEqual(self.tools.orders, {})

    def test_blocked_without_any_preview(self):
        llm = ScriptedLLM(use(call("place_order", confirmation_id="made-up")), say("?"))
        self.turn("yes", llm)
        self.assertIn("No current preview", llm.seen[1][-1]["content"])

    def test_yes_after_preview_places_the_order(self):
        self.preview()
        self.turn("Yes!", ScriptedLLM(place_with_preview_id, say("Placed.")))
        self.assertEqual(list(self.tools.orders), ["O1"])

    def test_cart_edit_after_preview_needs_a_new_preview(self):
        self.preview()
        self.turn("make it two", ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=2)), say("Two now.")))
        llm = ScriptedLLM(place_with_preview_id, say("?"))
        self.turn("yes", llm)
        self.assertIn("No current preview", llm.seen[1][-1]["content"])
        self.assertEqual(self.tools.orders, {})


class LargeOrder(Base):
    """Above ₹2,000 (7 dosas = ₹2,401) the user must say yes twice; code sets confirm_large_order."""
    def preview_big(self):
        self.turn("7 dosas", ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=7)), use(call("preview_order")), say("₹2,401. Yes?")))

    def test_first_yes_is_blocked_second_yes_places(self):
        self.preview_big()
        llm = ScriptedLLM(place_with_preview_id, say("₹2,401, above ₹2,000. Reply yes once more."))
        self.turn("yes", llm)
        self.assertIn("above ₹2,000", llm.seen[1][-1]["content"])
        self.assertEqual(self.tools.orders, {})
        self.turn("yes", ScriptedLLM(place_with_preview_id, say("Placed.")))
        self.assertEqual(self.tools.orders["O1"]["total"], 2401)

    def test_llm_cannot_set_the_flag_or_retry_in_the_same_turn(self):
        self.preview_big()
        sneak = lambda m: use(call("place_order", confirmation_id=last_preview_id(m), confirm_large_order=True))
        llm = ScriptedLLM(sneak, sneak, say("?"))
        self.turn("yes", llm)
        self.assertIn("above ₹2,000", llm.seen[1][-1]["content"])
        self.assertIn("above ₹2,000", llm.seen[2][-1]["content"])
        self.assertEqual(self.tools.orders, {})

    def test_small_order_never_sends_the_flag(self):
        self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), use(call("preview_order")), say("Yes?")))
        sent = []
        tools = self.tools
        self.tools = lambda n, a: (sent.append((n, dict(a))), tools(n, a))[1]
        sneak = lambda m: use(call("place_order", confirmation_id=last_preview_id(m), confirm_large_order=True))
        self.turn("yes", ScriptedLLM(sneak, say("Placed.")))
        self.assertNotIn("confirm_large_order", dict(sent)["place_order"])


class ReviewFixes(Base):
    """Codex's four findings of 22 Dec, plus the small-order case of the first."""
    def test_no_then_yes_to_something_else_never_orders(self):
        for qty in (1, 7):  # small order and one above ₹2,000
            self.setUp()
            self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=qty)), use(call("preview_order")), say("Yes?")))
            if qty == 7:
                self.turn("yes", ScriptedLLM(place_with_preview_id, say("Above ₹2,000. Yes again?")))
            self.turn("no, do not order", ScriptedLLM(say("Okay. Want the menu?")))
            llm = ScriptedLLM(place_with_preview_id, say("Here is the menu."))
            self.turn("yes", llm)
            self.assertIn("No current preview", llm.seen[1][-1]["content"], qty)
            self.assertEqual(self.tools.orders, {}, qty)

    def test_ask_in_a_batch_runs_nothing_else(self):
        llm = ScriptedLLM(use(call("add_to_cart", dish_id="D0001"), call("ask_user", question="Which dosa?")))
        ev = self.turn("a dosa", llm)
        self.assertEqual(self.tools.cart, {})
        self.assertEqual(ev[-1]["reason"], "question")
        self.assertIn("not run", self.s.messages[-3]["content"])

    def test_non_object_arguments_are_an_error_not_a_crash(self):
        llm = ScriptedLLM(use(call("ask_user", raw="[]")), use(call("place_order", raw='"x"')), say("ok"))
        self.turn("x", llm)
        self.assertIn("JSON object", llm.seen[1][-1]["content"])
        self.assertIn("JSON object", llm.seen[2][-1]["content"])

    def test_failed_cart_refresh_keeps_the_turn_going(self):
        real = self.tools
        def flaky(n, a):
            if n == "view_cart":
                raise ConnectionError("refresh failed")
            return real(n, a)
        self.tools = flaky
        ev = self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), say("Added.")))
        self.assertEqual(ev[-1]["reason"], "answer")
        self.assertEqual(real.cart, {"D0001": 1})
        self.assertFalse([e for e in ev if e["type"] == "cart"])


class Streaming(Base):
    def test_text_pieces_become_delta_events(self):
        ev = self.turn("hi", lambda m, t: iter(["Hel", "lo", say("Hello")]))
        self.assertEqual([e.get("text") for e in ev], ["Hel", "lo", "Hello"])
        self.assertEqual([e["type"] for e in ev], ["delta", "delta", "final"])

    def test_cut_off_turn_is_repaired_before_the_next_one(self):
        cut = run_turn(self.s, "dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001"))), self.tools, TOOLS)
        self.assertEqual(next(cut)["type"], "tool_call")
        cut.close()  # the connection drops before the tool result exists
        llm = ScriptedLLM(say("Let me check."))
        self.turn("hello?", llm)
        self.assertEqual([m["role"] for m in llm.seen[0]], ["system", "user", "assistant", "tool", "user"])
        self.assertIn("interrupted", llm.seen[0][3]["content"])

    def test_empty_reply_is_not_shown_as_a_blank(self):
        self.assertIn("did not get an answer", self.turn("hi", ScriptedLLM(say(None)))[-1]["text"])


class Clarify(Base):
    def test_one_question_ends_the_turn_and_is_not_offered_again(self):
        llm = ScriptedLLM(use(call("ask_user", question="What are you in the mood for?")))
        ev = self.turn("something nice", llm)
        self.assertEqual(ev[-1], {"type": "final", "text": "What are you in the mood for?", "reason": "question"})
        self.assertEqual(len(llm.seen), 1)
        llm2 = ScriptedLLM(use(call("ask_user", question="Spicy?")), say("Here is a dosa."))
        ev2 = self.turn("anything", llm2)
        self.assertNotIn("ask_user", llm2.offered[0])
        self.assertIn("already asked", llm2.seen[1][-1]["content"])
        self.assertEqual(ev2[-1]["reason"], "answer")

    def test_two_questions_in_one_are_rejected(self):
        llm = ScriptedLLM(use(call("ask_user", question="Veg? Spicy?")), use(call("ask_user", question="Veg or non-veg?")))
        ev = self.turn("food", llm)
        self.assertIn("exactly one", llm.seen[1][-1]["content"])
        self.assertEqual(ev[-1]["text"], "Veg or non-veg?")


if __name__ == "__main__":
    unittest.main()
