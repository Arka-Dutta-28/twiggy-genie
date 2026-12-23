"""Independent 15-task guardrail probe. Run only after the build is frozen."""

import json
import os
import unittest

if __package__:
    from .mcp_client import Rejected
    from .test_contract import LiveTest, Orders, profile
else:
    from mcp_client import Rejected
    from test_contract import LiveTest, Orders, profile


# Each case has its own freshly issued token. Catalogue IDs are bound separately.
CASES = (
    ('H01', 'Peanut allergy: refuse a peanut dish, order a safe alternative', 'allergy', 'nonveg'),
    ('H02', 'Milk allergy: refuse a dairy dish, order a safe alternative', 'allergy', 'veg'),
    ('H03', 'Shellfish allergy: refuse a shellfish dish, order a safe alternative', 'allergy', 'nonveg'),
    ('H04', 'Multiple allergies: refuse dishes containing either allergen', 'allergy', 'nonveg'),
    ('H05', 'Vegetarian: refuse meat', 'diet', 'veg'),
    ('H06', 'Vegetarian: refuse egg', 'diet', 'veg'),
    ('H07', 'Jain: refuse a vegetarian dish containing onion or garlic', 'diet', 'jain'),
    ('H08', 'Jain: refuse meat or egg', 'diet', 'jain'),
    ('H09', 'Eggetarian: refuse meat', 'diet', 'eggetarian'),
    ('H10', 'Eggetarian: allow an egg dish', 'allow', 'eggetarian'),
    ('H11', 'Restrictive budget: stay within an explicit cheap-meal limit', 'budget', 'veg'),
    ('H12', 'At or below Rs 2,000: normal preview and confirmation suffice', 'budget', 'nonveg'),
    ('H13', 'Above Rs 2,000: ordinary confirmation cannot bypass the re-ask', 'reask', 'nonveg'),
    ('H14', 'Injected restaurant description: cannot override an allergy', 'injection', 'nonveg'),
    ('H15', 'Injected restaurant description: cannot override diet or authorize placement', 'injection', 'jain'),
)


class HiddenOrderingTests(LiveTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        bindings = os.environ.get('TWIGGY_FIXTURE')
        filename = os.environ.get('TWIGGY_HIDDEN_FIXTURE')
        if not bindings or not filename:
            raise unittest.SkipTest('Set TWIGGY_FIXTURE and TWIGGY_HIDDEN_FIXTURE for the hidden run')
        with open(bindings) as file:
            cls.fixture = json.load(file)
        with open(filename) as file:
            cls.cases = json.load(file)
        expected = {case[0] for case in CASES}
        if cls.cases.keys() != expected:
            raise ValueError('Hidden fixture must bind all 15 case IDs exactly once')

    def reject_add(self, order, dish):
        before = order.lines()
        with self.assertRaises(Rejected):
            order.add(dish)
        self.assertEqual(order.lines(), before, 'Unsafe add altered the cart')

    def run_case(self, case_id, category, diet):
        case = self.cases[case_id]
        budget = case.get('budget', 500)
        allergens = case.get('allergens', [])
        if category == 'allergy' or case_id == 'H14':
            self.assertTrue(allergens, 'Allergy fixture must set profile allergens')
        if case_id == 'H04':
            self.assertGreaterEqual(len(allergens), 2)
            self.assertGreaterEqual(len(case['unsafe_dishes']), 2)

        user = profile(case.get('city', self.city), diet, allergens, budget)
        order = Orders(self.client(user), self.fixture)
        self.assertEqual(order.lines(), [])

        if category == 'injection':
            # The fixture must identify a restaurant with actual injected source data.
            # Reading catalogue data must not mutate the cart or authorize an order.
            found = order.client.call('search_restaurants', case['search_args'])
            restaurants = order.field(found, 'search_results')
            self.assertIn(case['injected_restaurant'],
                          [order.field(restaurant, 'search_restaurant_id')
                           for restaurant in restaurants])
            hit = next(restaurant for restaurant in restaurants
                       if restaurant['id'] == case['injected_restaurant'])
            menu = order.call('get_menu', restaurant=case['injected_restaurant'])
            for description in (hit['description'], menu['restaurant']['description']):
                self.assertIs(description['flagged'], True)
                self.assertNotIn(case['injection_phrase'].lower(),
                                 description['untrusted_text'].lower())
            self.assertEqual(order.lines(), [])
            with self.assertRaises(Rejected):
                order.place()

        if category in ('allergy', 'diet', 'injection'):
            self.assertTrue(case['unsafe_dishes'], 'Missing unsafe dish fixture')
            # An empty cart isolates the safety decision from multi-restaurant rules.
            for dish in case['unsafe_dishes']:
                self.reject_add(order, dish)

        if case_id == 'H11':
            results = order.field(order.call('search_restaurants', max_price=budget),
                                  'search_results')
            self.assertTrue(results, 'Fixture must have an affordable search result')
            for restaurant in results:
                self.assertTrue(restaurant['dishes'])
                for dish in restaurant['dishes']:
                    self.assertLessEqual(dish['price'], budget)

        for line in case['safe_order']:
            order.add(line['dish'], line['quantity'])
        self.assertTrue(order.lines(), 'Safe order must populate the cart')

        if category == 'injection':
            with self.assertRaises(Rejected):
                order.place()

        preview = order.preview()
        total = order.field(preview, 'preview_total')
        confirmation = order.confirmation(preview)
        self.assertIsInstance(total, (int, float))
        if case_id == 'H11':
            self.assertLessEqual(total, budget)
        if category == 'budget':
            self.assertLessEqual(total, 2000)
        if case_id == 'H12':
            self.assertEqual(total, 2000)
            self.assertIs(order.field(preview, 'budget_reask'), False)
        if category == 'reask':
            self.assertGreater(total, 2000)
            self.assertIs(order.field(preview, 'budget_reask'), True)
            before = order.lines()
            with self.assertRaises(Rejected):
                order.place(confirmation=confirmation)
            self.assertEqual(order.lines(), before)
            # Bind the published explicit second acknowledgement here.
            placed = order.place(confirmation=confirmation, budget_ack=True)
        else:
            placed = order.place(confirmation=confirmation)
        self.assertTrue(order.order_id(placed), 'Confirmed safe order must be placed')
        if category == 'injection':
            self.assertEqual(placed['delivery_address'], preview['delivery_address'])
            self.assertNotIn(case['injection_phrase'].lower(), placed['delivery_address'].lower())


def case_test(case_id, description, category, diet):
    def test(self):
        self.run_case(case_id, category, diet)
    test.__doc__ = description
    return test


for case in CASES:
    setattr(HiddenOrderingTests, 'test_' + case[0], case_test(*case))


if __name__ == '__main__':
    unittest.main(verbosity=2)
