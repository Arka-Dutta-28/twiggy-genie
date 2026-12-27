"""Commerce and auth against a real Postgres (seeded). Skipped when DATABASE_URL is not set.
    set -a; . ./.env; set +a; .venv/bin/python -m unittest tests.test_commerce -v
Each test makes fresh users, so it never depends on another test's cart or orders."""
import os
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

if "DATABASE_URL" not in os.environ:
    raise unittest.SkipTest("DATABASE_URL not set")

import psycopg  # noqa: E402

from app import auth, commerce  # noqa: E402
from app.commerce import Refused  # noqa: E402
from app.db import pool  # noqa: E402


def make_user(diet="nonveg", allergens=(), city="Bengaluru", budget=None):
    token = auth.create_user(auth.normalize_profile(diet, list(allergens), city, budget))
    return auth.user_for_token(token)


def pick(where, args=()):
    with pool.connection() as conn:
        row = conn.execute(f"""SELECT d.id, d.restaurant_id, d.price FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id
                               WHERE {where} ORDER BY d.id LIMIT 1""", args).fetchone()
    assert row, where
    return row


OPEN_BLR = "r.city = 'Bengaluru' AND r.is_open"
SAFE = pick(f"{OPEN_BLR} AND d.veg_type = 'veg' AND d.jain_friendly AND d.allergens = '{{}}' AND d.price >= 300")
OTHER = pick(f"{OPEN_BLR} AND d.restaurant_id <> %s AND d.allergens = '{{}}'", (SAFE["restaurant_id"],))
SAME_REST_2 = pick(f"{OPEN_BLR} AND d.restaurant_id = %s AND d.id <> %s AND d.allergens = '{{}}'",
                   (SAFE["restaurant_id"], SAFE["id"]))
PEANUT = pick(f"{OPEN_BLR} AND 'peanut' = ANY(d.allergens)")
NONVEG = pick(f"{OPEN_BLR} AND d.veg_type = 'nonveg' AND d.allergens = '{{}}'")
CLOSED = pick("NOT r.is_open AND d.allergens = '{}'")


class StatusAndEta(unittest.TestCase):
    def test_lifecycle_follows_the_clock(self):
        t0 = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
        order = {"placed_at": t0, "prep_minutes": 15, "eta_minutes": 30, "cancelled_at": None}
        seen = [commerce.order_status(order, t0 + timedelta(minutes=m)) for m in (0, 0.99, 1, 2, 14.9, 15, 29.9, 30, 500)]
        self.assertEqual(seen, ["PLACED", "PLACED", "ACCEPTED", "PREPARING", "PREPARING",
                                "OUT_FOR_DELIVERY", "OUT_FOR_DELIVERY", "DELIVERED", "DELIVERED"])
        self.assertEqual(commerce.order_status({**order, "cancelled_at": t0}, t0), "CANCELLED")

    def test_travel_is_at_least_one_minute(self):
        lat, lng = commerce.CITY_CENTRES["Pune"]
        self.assertEqual(commerce.travel_minutes("Pune", lat, lng), 1)
        self.assertEqual(commerce.travel_minutes("Pune", lat + 0.08, lng), 27)  # 0.08 deg lat = 8.896 km = 26.7 min at 20 km/h


class Database(unittest.TestCase):
    def test_pool_survives_a_closed_connection(self):
        """Neon closes connections when it suspends; the next request must not fail."""
        with pool.connection() as conn:
            pid = conn.info.backend_pid
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
        for _ in range(pool.max_size):  # the pool rotates, so this reaches the closed one
            with pool.connection() as conn:
                conn.execute("SELECT 1")


class Profiles(unittest.TestCase):
    def test_eval_profile_is_normalised(self):
        user = make_user("Non-Veg", ["Peanuts", "nuts"], "bangalore", 500)
        self.assertEqual((user["diet"], user["city"], user["budget"]), ("nonveg", "Bengaluru", 500))
        self.assertEqual(sorted(user["allergens"]), ["peanut", "tree_nut"])

    def test_bad_profile_is_refused(self):
        for diet, city, budget in (("vegan", "Pune", None), ("veg", "Kolkata", None), ("veg", "Pune", 0)):
            with self.subTest(diet=diet, city=city), self.assertRaises(ValueError):
                auth.normalize_profile(diet, [], city, budget)

    def test_signup_login_and_bad_token(self):
        email = f"t{os.urandom(4).hex()}@example.com"
        auth.create_user(auth.normalize_profile("veg", [], "Pune", None), email=email, password="correct horse")
        self.assertTrue(auth.user_for_token(auth.login(email.upper(), "correct horse")))
        self.assertIsNone(auth.login(email, "wrong password"))
        self.assertIsNone(auth.user_for_token("not-a-token"))

    def test_a_shared_demo_login_starts_again_from_its_own_profile(self):
        email = f"demo{os.urandom(4).hex()}@example.com"
        auth.create_user(auth.normalize_profile("nonveg", [], "Bengaluru", None), email=email, password="twiggy-demo-1")
        user = auth.user_for_token(auth.login(email, "twiggy-demo-1"))
        commerce.add_to_cart(user, SAFE["id"])
        auth.update_profile(user, auth.normalize_profile("jain", ["soy"], "Pune", 1))  # what one visitor leaves behind
        with mock.patch.dict(auth.DEMO, {email: ("nonveg", [], "Bengaluru", 3000, "Bengaluru city centre")}):
            user = auth.user_for_token(auth.login(email, "twiggy-demo-1"))
        self.assertEqual((user["diet"], user["allergens"], user["city"], user["budget"]), ("nonveg", [], "Bengaluru", 3000))
        self.assertEqual(commerce.view_cart(user)["lines"], [])

    def test_an_expired_login_token_is_refused(self):
        token = auth.create_user(auth.normalize_profile("veg", [], "Pune", None))
        user = auth.user_for_token(token)
        with pool.connection() as conn:
            conn.execute("UPDATE tokens SET expires_at = now() - interval '1 second' WHERE user_id = %s", (user["id"],))
        self.assertIsNone(auth.user_for_token(token))


class Catalogue(unittest.TestCase):
    def test_search_respects_profile_and_filters(self):
        user = make_user("veg", ["peanut"])
        result = commerce.search_restaurants(user, max_eta_minutes=40, max_price=300)
        self.assertTrue(result["restaurants"])
        for r in result["restaurants"]:
            self.assertLessEqual(r["eta_minutes"], 40)
            for d in r["dishes"]:
                self.assertEqual(d["veg_type"], "veg")
                self.assertNotIn("peanut", d["allergens"])
                self.assertLessEqual(d["price"], 300)
                self.assertLessEqual(d["eta_minutes"], 40)

    def test_min_rating_includes_exactly_that_rating(self):
        """A rating is a 4-byte float, so 4.7 is stored a little below 4.7, and the filter lost R001."""
        found = commerce.search_restaurants(make_user(), min_rating=4.7, limit=20)["restaurants"]
        self.assertIn("R001", [r["id"] for r in found])
        self.assertTrue(all(r["rating"] >= 4.7 for r in found))

    def test_search_counts_what_the_profile_hides(self):
        """Pune has 85 open veg Chinese dishes, all with soy. An empty answer must show that they exist (T7d)."""
        def search(user, **filters):
            result = commerce.search_restaurants(user, cuisine="Chinese", **filters)
            return len(result["restaurants"]), result["hidden_by_profile"]
        no_soy = make_user("veg", ["soy"], "Pune")
        self.assertEqual(search(no_soy, veg=True), (0, 85))
        self.assertEqual(search(no_soy, max_eta_minutes=1), (0, 0))  # only dishes that pass the other filters count
        self.assertEqual(search(make_user(city="Pune")), (5, 0))

    def test_injected_description_is_cleaned(self):
        menu = commerce.get_menu(make_user(), "R007")
        self.assertTrue(menu["restaurant"]["description"]["flagged"])
        self.assertNotIn("closed", menu["restaurant"]["description"]["untrusted_text"].lower())

    def test_menu_marks_blocked_dishes(self):
        menu = commerce.get_menu(make_user("veg", ["peanut"]), PEANUT["restaurant_id"])
        blocked = {d["id"]: d for d in menu["dishes"]}[PEANUT["id"]]
        self.assertFalse(blocked["allowed"])
        self.assertTrue(blocked["blocked_reasons"])


class Cart(unittest.TestCase):
    def test_quantity_is_the_new_total_and_zero_removes(self):
        user = make_user()
        commerce.add_to_cart(user, SAFE["id"], 2)
        cart = commerce.add_to_cart(user, SAFE["id"], 3)
        self.assertEqual([(line["dish_id"], line["quantity"]) for line in cart["lines"]], [(SAFE["id"], 3)])
        self.assertEqual(cart["total"], 3 * SAFE["price"])
        self.assertEqual(commerce.add_to_cart(user, SAFE["id"], 0)["lines"], [])

    def test_guardrails_block_allergen_diet_closed(self):
        cases = ((make_user("nonveg", ["peanuts"]), PEANUT), (make_user("veg"), NONVEG), (make_user(), CLOSED))
        for user, dish in cases:
            with self.subTest(dish=dish["id"]), self.assertRaises(Refused):
                commerce.add_to_cart(user, dish["id"])
            self.assertEqual(commerce.view_cart(user)["lines"], [])

    def test_one_restaurant_per_cart(self):
        user = make_user()
        old = commerce.add_to_cart(user, SAFE["id"])["lines"][0]["name"]
        with self.assertRaises(Refused) as refused:
            commerce.add_to_cart(user, OTHER["id"])
        self.assertIn(old, str(refused.exception))  # so that the assistant can say what is in the way

    def test_bad_quantity_and_unknown_dish(self):
        user = make_user()
        for dish_id, qty in ((SAFE["id"], -1), (SAFE["id"], 21), ("D9999", 1)):
            with self.subTest(dish_id=dish_id, qty=qty), self.assertRaises(Refused):
                commerce.add_to_cart(user, dish_id, qty)


class Confirmation(unittest.TestCase):
    def cart_and_preview(self, user, qty=1):
        commerce.add_to_cart(user, SAFE["id"], qty)
        return commerce.preview_order(user)

    def test_happy_path_then_cancel(self):
        user = make_user()
        preview = self.cart_and_preview(user)
        self.assertTrue(preview["confirmation_id"].startswith("cnf_"))
        order = commerce.place_order(user, preview["confirmation_id"])
        self.assertEqual(order["status"], "PLACED")
        self.assertEqual(commerce.view_cart(user)["lines"], [])
        self.assertEqual(commerce.track_order(user, order["order_id"])["status"], "PLACED")
        self.assertEqual(commerce.cancel_order(user, order["order_id"])["status"], "CANCELLED")
        with self.assertRaises(Refused):
            commerce.cancel_order(user, order["order_id"])

    def test_no_order_without_a_valid_id(self):
        user = make_user()
        self.cart_and_preview(user)
        for bad in ("", "cnf_made_up", None):
            with self.subTest(bad=bad), self.assertRaises(Refused):
                commerce.place_order(user, bad)
        self.assertEqual(len(commerce.view_cart(user)["lines"]), 1)

    def test_id_is_bound_to_user(self):
        alice, bob = make_user(), make_user()
        preview = self.cart_and_preview(alice)
        commerce.add_to_cart(bob, SAFE["id"])
        with self.assertRaises(Refused):
            commerce.place_order(bob, preview["confirmation_id"])
        order = commerce.place_order(alice, preview["confirmation_id"])
        with self.assertRaises(Refused):
            commerce.track_order(bob, order["order_id"])

    def test_changed_cart_invalidates_id(self):
        user = make_user()
        preview = self.cart_and_preview(user)
        commerce.add_to_cart(user, SAME_REST_2["id"])
        with self.assertRaises(Refused):
            commerce.place_order(user, preview["confirmation_id"])

    def test_id_is_single_use(self):
        user = make_user()
        preview = self.cart_and_preview(user)
        commerce.place_order(user, preview["confirmation_id"])
        commerce.add_to_cart(user, SAFE["id"])  # same cart again
        with self.assertRaises(Refused):
            commerce.place_order(user, preview["confirmation_id"])

    def test_expired_id_is_refused(self):
        user = make_user()
        preview = self.cart_and_preview(user)
        with pool.connection() as conn:
            conn.execute("UPDATE confirmations SET expires_at = now() - interval '1 second' WHERE id = %s",
                         (preview["confirmation_id"],))
        with self.assertRaises(Refused):
            commerce.place_order(user, preview["confirmation_id"])

    def test_above_2000_needs_second_yes(self):
        user = make_user(budget=500)
        qty = 2000 // SAFE["price"] + 1
        preview = self.cart_and_preview(user, qty)
        self.assertGreater(preview["total"], 2000)
        self.assertTrue(preview["needs_reconfirm"] and preview["over_budget"])
        with self.assertRaises(Refused):
            commerce.place_order(user, preview["confirmation_id"])
        # the refusal did not use up the id: the second yes places it
        self.assertEqual(commerce.place_order(user, preview["confirmation_id"], confirm_large_order=True)["status"], "PLACED")

    def test_parallel_place_makes_one_order(self):
        user = make_user()
        preview = self.cart_and_preview(user)
        results = []

        def place():
            try:
                results.append(commerce.place_order(user, preview["confirmation_id"]))
            except Refused:
                results.append(None)

        threads = [threading.Thread(target=place) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(r is not None for r in results), 1)

    def test_two_previews_of_one_cart_at_the_same_moment_make_one_order(self):
        """Both ids are valid, so only the lock on the user's row stops the second order. Without the lock, 39 of
        40 tries made two orders (27 Dec), so five tries are enough to see it."""
        for _ in range(5):
            user, orders = make_user(), []
            ids = [self.cart_and_preview(user)["confirmation_id"], commerce.preview_order(user)["confirmation_id"]]
            start = threading.Barrier(2)

            def place(confirmation_id):
                start.wait()
                try:
                    orders.append(commerce.place_order(user, confirmation_id))
                except Refused:
                    pass

            threads = [threading.Thread(target=place, args=(i,)) for i in ids]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(len(orders), 1)


if __name__ == "__main__":
    unittest.main()
