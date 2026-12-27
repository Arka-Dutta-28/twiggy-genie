"""Agent loop tests with fake tools and a scripted LLM. Run: python3 -m unittest tests.test_agent -v"""
import json
import unittest

from genie.agent import YES, Session, _place_order_gate, run_turn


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


class FakeTools:
    """Stands in for /mcp: one dosa at ₹343. It places every order it is asked to place, so here only
    Genie's own gate can stop one. (The server's checks have their own tests; test_web uses the real tools.)"""
    def __init__(self):
        self.quantity, self.previews, self.orders = 0, 0, []

    def __call__(self, name, args):
        if name == "track_order":
            return {"error": "no such order"}
        if name == "add_to_cart":
            self.quantity = args.get("quantity", 1)
        elif name == "place_order":
            self.orders.append(args)
        cart = {"lines": [{"name": "Mysore Masala Dosa", "quantity": self.quantity}], "total": 343 * self.quantity}
        if name == "preview_order":
            self.previews += 1
            cart["confirmation_id"] = f"cnf_{self.previews}"
        elif name == "place_order":
            cart |= {"order_id": "O1", "restaurant_name": "Dosa Point 1", "eta_minutes": 31}
        return cart


def last_preview_id(messages):
    for m in reversed(messages):
        if m["role"] == "tool" and "confirmation_id" in m["content"]:
            return json.loads(m["content"])["confirmation_id"]


def place_with_preview_id(messages):
    return use(call("place_order", confirmation_id=last_preview_id(messages)))


class Base(unittest.TestCase):
    def setUp(self):
        self.tools = FakeTools()
        self.s = Session(profile={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500})

    def turn(self, text, llm, **kw):
        return list(run_turn(self.s, text, llm, self.tools, [], **kw))


class Loop(Base):
    def test_every_result_goes_back_and_loop_continues(self):
        llm = ScriptedLLM(use(call("view_cart")), use(call("track_order", order_id="nope")), say("Try the dosa."))
        ev = self.turn("south indian please", llm)
        self.assertEqual(len(llm.seen), 3)
        self.assertIn("Mysore Masala Dosa", llm.seen[1][-1]["content"])
        self.assertIn("no such order", llm.seen[2][-1]["content"])
        self.assertEqual(ev[-1], {"type": "final", "text": "Try the dosa.", "reason": "answer"})

    def test_step_cap_ends_after_the_loop(self):
        llm = ScriptedLLM()  # always calls a tool, never answers
        ev = self.turn("hi", llm, max_steps=3)
        self.assertEqual(len(llm.seen), 3)
        self.assertEqual(ev[-1]["reason"], "step_cap")

    def test_last_step_gets_no_tools_so_the_model_answers(self):
        """T7b: eight empty searches used to end in "I could not finish that"."""
        search = [{"type": "function", "function": {"name": "search_restaurants"}}]
        llm = ScriptedLLM(*[use(call("search_restaurants"))] * 7, say("No dessert here."))
        ev = list(run_turn(self.s, "a dessert", llm, self.tools, search))
        self.assertEqual([len(names) for names in llm.offered], [2] * 7 + [0])  # the search and ask_user, then nothing
        self.assertIn("no more tool calls", llm.seen[-1][0]["content"])
        self.assertEqual((ev[-1]["text"], ev[-1]["reason"]), ("No dessert here.", "answer"))

    def test_bad_json_and_a_crashing_tool_are_fed_back(self):
        def crash(name, args):
            raise ConnectionError("no network")
        self.tools = crash
        llm = ScriptedLLM(use(call("get_menu", raw="{oops")), use(call("view_cart")), say("done"))
        self.assertEqual(self.turn("x", llm)[-1]["reason"], "answer")
        self.assertIn("JSONDecodeError", llm.seen[1][-1]["content"])
        self.assertIn("no network", llm.seen[2][-1]["content"])

    def test_history_carries_across_turns(self):
        self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), say("Added.")))
        llm = ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=2)), say("Now two."))
        self.turn("make it two", llm)
        self.assertTrue(any("Mysore Masala Dosa" in (m.get("content") or "") for m in llm.seen[0]))
        self.assertEqual(self.tools.quantity, 2)


class Prompt(Base):
    def test_model_is_told_what_to_say_when_the_named_food_is_missing(self):
        """T7c, T7e, T7g. This proves only that the rules reach the model; the eval shows if the model obeys."""
        llm = ScriptedLLM(say("ok"))
        self.turn("order from a place that is not there", llm)
        for rule in ("say so first", "name the diet and every allergy", "end with one question", "that a tool returned"):
            self.assertIn(rule, llm.seen[0][0]["content"])


    def test_a_saved_allergy_is_in_the_next_prompt(self):
        self.tools = lambda name, args: {"diet": "veg", "allergens": ["peanut"]}
        llm = ScriptedLLM(use(call("save_to_profile", allergens=["peanut"])), say("Saved."))
        self.turn("no peanuts, I am allergic", llm)
        self.assertNotIn('"allergens": ["peanut"]', llm.seen[0][0]["content"])
        self.assertIn('"allergens": ["peanut"]', llm.seen[1][0]["content"])


class YesGate(Base):
    def preview(self):
        self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), use(call("preview_order")), say("Total 343. Reply yes.")))

    def test_blocked_in_the_same_turn_as_preview(self):
        llm = ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), use(call("preview_order")), place_with_preview_id, say("?"))
        self.turn("order a dosa", llm)
        self.assertIn("blocked", llm.seen[3][-1]["content"])
        self.assertEqual(self.tools.orders, [])

    def test_blocked_without_a_plain_yes(self):
        self.preview()
        for reply in ["yes but make it two", "maybe", "ok", "haan do kar do"]:  # the last one: yes, make it two
            llm = ScriptedLLM(place_with_preview_id, say("ok"))
            self.turn(reply, llm)
            self.assertIn("blocked", llm.seen[1][-1]["content"], reply)
        self.assertEqual(self.tools.orders, [])

    def test_blocked_without_any_preview(self):
        llm = ScriptedLLM(use(call("place_order", confirmation_id="made-up")), say("?"))
        self.turn("yes", llm)
        self.assertIn("No current preview", llm.seen[1][-1]["content"])

    def test_yes_after_preview_places_the_order_and_the_code_writes_the_receipt(self):
        """T7f: after a real order, the model's whole reply was once the word "Order"."""
        self.preview()
        ev = self.turn("Yes!", ScriptedLLM(place_with_preview_id, say("Order")))
        self.assertEqual(self.tools.orders, [{"confirmation_id": "cnf_1"}])
        for fact in ("O1", "Dosa Point 1", "₹343", "31 minutes"):
            self.assertIn(fact, ev[-1]["text"])
        self.assertEqual(self.s.messages[-1], say(ev[-1]["text"]))  # the model reads it in the next turn

    def test_which_words_are_a_yes(self):
        for text in ("yes", "Yes please!", "yes, place the order", "go ahead", "haan", "ji haan", "haan kar do",
                     "Haan, order kar do.", "order kardo", "kar do", "हाँ"):
            self.assertTrue(YES.match(text), text)
        for text in ("no", "nahi", "ok", "sure", "please", "!", "do kar do", "haan do kar do", "order mat kar do",
                     "haan lekin paneer wala", "yes, cancel it", "place the order for two"):
            self.assertFalse(YES.match(text), text)

    def test_a_hinglish_yes_orders_and_gets_a_hinglish_reply(self):
        self.preview()
        ev = self.turn("haan kar do", ScriptedLLM(place_with_preview_id))
        self.assertEqual(self.tools.orders, [{"confirmation_id": "cnf_1"}])
        for fact in ("O1", "Dosa Point 1", "₹343", "31 minute mein"):
            self.assertIn(fact, ev[-1]["text"])

    def test_a_yes_counts_only_for_the_preview_the_user_saw(self):
        made_up = use(call("place_order", confirmation_id="cnf_9", confirm_large_order=True))
        for quantity in (1, 7):  # ₹343, and ₹2,401 with its two yeses
            for sneak, reason in (([use(call("preview_order")), place_with_preview_id], "has not seen this preview"),
                                  ([use(call("add_to_cart", quantity=9)), place_with_preview_id], "No current preview"),
                                  ([made_up], "the latest preview_order")):
                self.setUp()
                self.turn("dosa", ScriptedLLM(use(call("add_to_cart", quantity=quantity)), use(call("preview_order")), say("Yes?")))
                if quantity == 7:
                    self.turn("yes", ScriptedLLM())
                llm = ScriptedLLM(*sneak, say("?"))
                self.turn("yes", llm)
                self.assertIn(reason, llm.seen[-1][-1]["content"])
                self.assertEqual(self.tools.orders, [])

    def test_cart_edit_after_preview_needs_a_new_preview(self):
        self.preview()
        self.turn("make it two", ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=2)), say("Two now.")))
        llm = ScriptedLLM(place_with_preview_id, say("?"))
        self.turn("yes", llm)
        self.assertIn("No current preview", llm.seen[1][-1]["content"])
        self.assertEqual(self.tools.orders, [])


class LargeOrder(Base):
    """Above ₹2,000 (7 dosas = ₹2,401) the user must say yes twice; code sets confirm_large_order."""
    def preview_big(self):
        self.turn("7 dosas", ScriptedLLM(use(call("add_to_cart", dish_id="D0001", quantity=7)), use(call("preview_order")), say("₹2,401. Yes?")))

    def test_code_asks_for_the_second_yes_and_the_second_yes_places(self):
        """T7a: the model does not run on the first yes, so it can neither order nor miscount the yeses."""
        self.preview_big()
        llm = ScriptedLLM(place_with_preview_id, say("Placed."))
        ev = self.turn("yes", llm)
        self.assertEqual((llm.seen, self.tools.orders), ([], []))
        self.assertIn("₹2,401", ev[-1]["text"])
        self.assertEqual(self.s.messages[-1], say(ev[-1]["text"]))
        self.turn("yes", llm)
        self.assertEqual(self.tools.orders, [{"confirmation_id": "cnf_1", "confirm_large_order": True}])

    def test_the_second_yes_is_asked_in_hinglish_after_haan(self):
        self.preview_big()
        text = self.turn("haan", ScriptedLLM())[-1]["text"]
        self.assertIn("₹2,401", text)
        self.assertIn("ek baar aur haan", text)
        self.assertEqual(self.tools.orders, [])

    def test_the_gate_sets_the_flag_only_after_a_first_yes(self):
        """Without the flag the server refuses (test_contract), so this holds even if run_turn's own check breaks."""
        self.preview_big()
        self.s.turn += 1
        for first_yes, sent in ((None, {"confirmation_id": "cnf_1"}),
                                (1, {"confirmation_id": "cnf_1", "confirm_large_order": True})):
            self.s.preview["first_yes_turn"] = first_yes
            args = {"confirmation_id": "cnf_1", "confirm_large_order": True}  # the model sends the flag itself
            self.assertIsNone(_place_order_gate(self.s, args, "yes"))
            self.assertEqual(args, sent)

    def test_small_order_never_sends_the_flag(self):
        self.turn("dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001")), use(call("preview_order")), say("Yes?")))
        sneak = lambda m: use(call("place_order", confirmation_id=last_preview_id(m), confirm_large_order=True))
        self.turn("yes", ScriptedLLM(sneak, say("Placed.")))
        self.assertEqual(self.tools.orders, [{"confirmation_id": "cnf_1"}])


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
            self.assertEqual(self.tools.orders, [], qty)

    def test_ask_in_a_batch_runs_nothing_else(self):
        llm = ScriptedLLM(use(call("add_to_cart", dish_id="D0001"), call("ask_user", question="Which dosa?")))
        ev = self.turn("a dosa", llm)
        self.assertEqual(self.tools.quantity, 0)
        self.assertEqual(ev[-1]["reason"], "question")
        self.assertIn("not run", self.s.messages[-3]["content"])

    def test_non_object_arguments_are_an_error_not_a_crash(self):
        llm = ScriptedLLM(use(call("ask_user", raw="[]")), use(call("place_order", raw='"x"')), say("ok"))
        self.turn("x", llm)
        self.assertIn("JSON object", llm.seen[1][-1]["content"])
        self.assertIn("JSON object", llm.seen[2][-1]["content"])


class Streaming(Base):
    def test_text_pieces_become_delta_events(self):
        ev = self.turn("hi", lambda m, t: iter(["Hel", "lo", say("Hello")]))
        self.assertEqual([e.get("text") for e in ev], ["Hel", "lo", "Hello"])
        self.assertEqual([e["type"] for e in ev], ["delta", "delta", "final"])

    def test_a_turn_cut_off_in_a_step_leaves_no_call_without_a_result(self):
        cut = run_turn(self.s, "dosa", ScriptedLLM(use(call("add_to_cart", dish_id="D0001"))), self.tools, [])
        self.assertEqual(next(cut)["type"], "tool_call")
        cut.close()  # the connection drops before the result exists
        self.assertEqual([m["role"] for m in self.s.messages], ["user"])

    def test_empty_reply_is_not_shown_as_a_blank(self):
        self.assertIn("did not get an answer", self.turn("hi", ScriptedLLM(say(None)))[-1]["text"])


class TakenOut(Base):
    """One order comes from one restaurant, so Genie sometimes takes an old dish out. It must say so."""
    def setUp(self):
        super().setUp()
        self.cart = {"D1": "Masala Dosa (Large)"}
        names = {**self.cart, "D2": "Kadai Paneer"}

        def tools(name, args):
            if name == "add_to_cart" and args.get("quantity") == 0:
                del self.cart[args["dish_id"]]
            elif name == "add_to_cart":
                self.cart[args["dish_id"]] = names[args["dish_id"]]
            return {"lines": [{"dish_id": d, "name": n} for d, n in self.cart.items()]}
        self.tools = tools

    def swap(self, *last, text="something else"):
        return self.turn(text, ScriptedLLM(use(call("add_to_cart", dish_id="D1", quantity=0)),
                                           use(call("add_to_cart", dish_id="D2")), *last))[-1]["text"]

    def test_the_code_names_a_dish_that_the_model_took_out_in_silence(self):
        self.assertEqual(self.swap(say("My suggestion is Kadai Paneer.")),
                         "My suggestion is Kadai Paneer.\n\nI took Masala Dosa (Large) out of your cart.")

    def test_in_hinglish_too_and_before_a_question(self):
        self.assertEqual(self.swap(use(call("ask_user", question="Kadai Paneer chalega?")), text="kuch aur kar do"),
                         "Maine cart se Masala Dosa (Large) hata diya. Kadai Paneer chalega?")

    def test_nothing_is_added_when_the_reply_names_it_or_it_is_back(self):
        self.assertEqual(self.swap(say("I replaced the masala dosa.")), "I replaced the masala dosa.")
        self.assertEqual(self.turn("no, keep it", ScriptedLLM(use(call("add_to_cart", dish_id="D2", quantity=0)), use(
            call("add_to_cart", dish_id="D2")), say("Done.")))[-1]["text"], "Done.")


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
