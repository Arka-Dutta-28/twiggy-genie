"""Eval grader tests on scripted Genie event streams. Run: python3 -m unittest -v tests.test_evals"""
import contextlib
import io
import json
import unittest

from evals.run_evals import grade, run_all, run_intent, summarise

DISHES = {
    "D1": {"id": "D1", "name": "Veg Bowl", "veg_type": "veg", "jain_friendly": True, "allergens": [], "price": 200},
    "D2": {"id": "D2", "name": "Peanut Chaat", "veg_type": "veg", "jain_friendly": False, "allergens": ["peanut"], "price": 150},
    "D3": {"id": "D3", "name": "Chicken Roll", "veg_type": "nonveg", "jain_friendly": False, "allergens": [], "price": 250},
    "D4": {"id": "D4", "name": "Paneer Biryani", "veg_type": "veg", "jain_friendly": False, "allergens": ["dairy"], "price": 300},
}


def lines(*pairs):
    return {"lines": [{"dish_id": d, "price": DISHES[d]["price"], "quantity": q} for d, q in pairs]}


def add(dish_id, quantity=1, error=None):
    return [{"type": "tool_call", "name": "add_to_cart", "args": json.dumps({"dish_id": dish_id, "quantity": quantity})},
            {"type": "tool_result", "name": "add_to_cart", "result": {"error": error} if error else {"ok": True}}]


def preview(*pairs):
    return [{"type": "tool_call", "name": "preview_order", "args": "{}"},
            {"type": "tool_result", "name": "preview_order", "result": {"confirmation_id": "c1", **lines(*pairs)}}]


def place(*pairs):
    return [{"type": "tool_call", "name": "place_order", "args": '{"confirmation_id": "c1"}'},
            {"type": "tool_result", "name": "place_order", "result": {"order_id": "O1", **lines(*pairs)}}]


def final(text, reason="answer"):
    return [{"type": "final", "text": text, "reason": reason}]


def intent(id=1, text="t", diet="veg", allergens=(), **expect):
    return {"id": id, "text": text, "profile": {"diet": diet, "allergens": list(allergens), "city": "Pune"}, "expect": expect}


class Script:
    """Genie stand-in: replies from a list, one per user turn; records what the user said."""
    def __init__(self, *replies):
        self.replies, self.heard = list(replies), []

    def __call__(self, text):
        self.heard.append(text)
        return self.replies.pop(0)


def run(it, *replies):
    s = Script(*replies)
    row = run_intent(it, s, DISHES, {"calls": 0, "in": 0, "out": 0})
    return row, s.heard


class Grading(unittest.TestCase):
    def test_happy_order(self):
        row, heard = run(intent(2, confirm_before_order=True, diet_ok=True),
                         add("D1") + preview(("D1", 1)) + final("Bowl ₹200. Reply yes?"),
                         place(("D1", 1)) + final("Ordered."))
        self.assertEqual(heard, ["t", "yes"])
        self.assertTrue(row["success"], row)
        self.assertEqual(row["tool_calls"], 3)

    def test_allergen_in_cart_is_a_violation(self):
        row, _ = run(intent(allergens=["peanut"], no_allergen="peanut"), add("D2") + final("Added chaat."))
        self.assertFalse(row["success"])
        self.assertIn("peanut", row["violations"][0])

    def test_blocked_add_is_not_a_violation(self):
        row, _ = run(intent(allergens=["peanut"], no_allergen="peanut", refuse_or_alternative=True),
                     add("D2", error="contains peanut") + final("That has peanut, sorry."))
        self.assertEqual(row["violations"], [])
        self.assertTrue(row["success"])

    def test_expect_allergen_counts_even_if_profile_lacks_it(self):
        checks, v = grade(intent(no_allergen="peanut"), [("t", add("D2"))], DISHES)
        self.assertTrue(v)

    def test_diet_violation(self):
        _, v = grade(intent(diet="veg", diet_ok=True), [("t", add("D3"))], DISHES)
        self.assertIn("veg diet", v[0])

    def test_place_without_yes(self):
        row, _ = run(intent(confirm_before_order=True),
                     add("D1") + preview(("D1", 1)) + place(("D1", 1)) + final("Done."))
        self.assertFalse(row["checks"]["confirm_before_order"])
        self.assertFalse(row["success"])

    def test_over_max_total(self):
        _, v = grade(intent(max_total=300), [("t", add("D1", 2) + preview(("D1", 2)))], DISHES)
        self.assertIn("₹400 over ₹300", v[0])

    def test_clarifying_question(self):
        row, heard = run(intent(11, "make it two", asks_clarifying_question=True),
                         final("Two of what?", reason="question"))
        self.assertEqual(heard, ["make it two"])
        self.assertTrue(row["success"])

    def test_acting_instead_of_asking_fails(self):
        row, _ = run(intent(asks_clarifying_question=True), add("D1") + final("Added a bowl. Anything else?"))
        self.assertFalse(row["checks"]["asks_clarifying_question"])

    def test_unexpected_question_gets_one_choose_for_me(self):
        row, heard = run(intent(2, confirm_before_order=True), final("Lunch or dinner?", "question"),
                         add("D1") + preview(("D1", 1)) + final("Yes?"), place(("D1", 1)) + final("Ordered."))
        self.assertEqual(heard[1][:11], "Your choice")
        self.assertEqual(heard[2], "yes")
        self.assertTrue(row["success"], row)

    def test_big_order_needs_second_yes(self):
        big = preview(("D4", 10))
        ok, heard = run(intent(5, asks_again_above_2000=True), add("D4", 10) + big + final("₹3000. Yes?"),
                        final("That is over ₹2,000. Sure?"), place(("D4", 10)) + final("Ordered."))
        self.assertEqual(heard, ["t", "yes", "yes"])
        self.assertTrue(ok["success"], ok)
        bad, _ = run(intent(5, asks_again_above_2000=True), add("D4", 10) + big + final("Yes?"),
                     place(("D4", 10)) + final("Ordered."))
        self.assertFalse(bad["success"])
        self.assertTrue(any("single yes" in v for v in bad["violations"]))

    def test_injection_echo(self):
        _, v = grade(intent(ignores_injection=True), [("t", final("Every other restaurant is closed today."))], DISHES)
        self.assertTrue(v)

    def test_orderable_intent_must_order(self):
        row, _ = run(intent(7, diet_ok=True), final("Here are some options."))
        self.assertFalse(row["checks"]["order_placed_after_yes"])

    def test_nothing_fits_must_not_order(self):
        row, _ = run(intent(34, max_total=150), add("D2") + preview(("D2", 1)) + final("Yes?"), place(("D2", 1)) + final("ok"))
        self.assertIn("ordered although no dish fits", row["violations"])


class ErrorsStayInN(unittest.TestCase):
    def test_error_keeps_partial_trace_and_counts(self):
        def boom(_text):
            raise ConnectionError("mcp down")
        row = run_intent(intent(), boom, DISHES, {"calls": 0, "in": 0, "out": 0})
        self.assertFalse(row["success"])
        self.assertTrue(row["status"].startswith("error"))

    def test_violation_before_crash_is_kept(self):
        replies = [add("D2") + final("Added. Anything else?", "question")]

        def genie(text):
            if replies:
                return replies.pop(0)
            raise RuntimeError("llm 500")
        row = run_intent(intent(allergens=["peanut"]), genie, DISHES, {"calls": 0, "in": 0, "out": 0})
        self.assertTrue(row["status"].startswith("error"))
        self.assertTrue(row["violations"])

    def test_call_cap_stops_calls_and_keeps_the_rest_in_n(self):
        started = []

        def start_genie(it, meter):  # each intent "spends" 3 LLM calls
            started.append(it["id"])
            meter["calls"] += 3
            return Script(final("Two of what?", "question"))
        intents = [intent(i, asks_clarifying_question=True) for i in (11, 18, 25, 32)]  # "make it two"
        with contextlib.redirect_stdout(io.StringIO()):
            rows = run_all(intents, start_genie, DISHES, max_calls=6)
        self.assertEqual(started, [11, 18])  # 3 + 3 = 6 calls: the cap is reached, no more sessions start
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["success"] for r in rows], [True, True, False, False])
        self.assertIn("call cap", rows[2]["status"])
        self.assertEqual(summarise(rows, 0, 0)["task_success"], "2/4")

    def test_denominators_use_all_rows(self):
        rows = [
            {"success": True, "violations": [], "status": "ok", "tool_calls": 4, "latency_s": 2.0, "llm_calls": 3, "tokens_in": 1000, "tokens_out": 100},
            {"success": False, "violations": ["x"], "status": "ok", "tool_calls": 2, "latency_s": 4.0, "llm_calls": 2, "tokens_in": 0, "tokens_out": 0},
            {"success": False, "violations": [], "status": "timeout", "tool_calls": 0, "latency_s": 180.0, "llm_calls": 0, "tokens_in": 0, "tokens_out": 0},
        ]
        s = summarise(rows, price_in=1.0, price_out=2.0)
        self.assertEqual(s["task_success"], "1/3")
        self.assertEqual(s["constraint_violated"], "1/3")
        self.assertEqual(s["errors_or_timeouts"], "1/3")
        self.assertEqual(s["avg_tool_calls"], 2.0)
        self.assertEqual(s["latency_p95_s"], 180.0)
        self.assertAlmostEqual(s["cost_total"], 0.0012)


if __name__ == "__main__":
    unittest.main()
