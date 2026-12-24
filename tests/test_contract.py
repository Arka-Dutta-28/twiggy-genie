"""M1–M3 acceptance tests specified from BRIEF.md and AGENTS.md."""

import json
import os
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from jsonschema.validators import validator_for

if __package__:
    from .mcp_client import MCPClient, Rejected, fresh_token
else:
    from mcp_client import MCPClient, Rejected, fresh_token


TOOLS = {
    'search_restaurants', 'get_menu', 'add_to_cart', 'view_cart',
    'preview_order', 'place_order', 'track_order', 'cancel_order',
}
DIETS = ('veg', 'jain', 'eggetarian', 'nonveg')
STATES = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']
INPUT_FIELDS = {
    'search_restaurants': {'query', 'cuisine', 'veg', 'max_price', 'min_rating',
                           'max_eta_minutes', 'min_spice', 'max_spice', 'limit'},
    'get_menu': {'restaurant_id'},
    'add_to_cart': {'dish_id', 'quantity'},
    'view_cart': set(),
    'preview_order': set(),
    'place_order': {'confirmation_id', 'confirm_large_order'},
    'track_order': {'order_id'},
    'cancel_order': {'order_id'},
}
CART_FIELDS = {'restaurant_id', 'restaurant_name', 'lines', 'total', 'eta_minutes'}
ORDER_FIELDS = CART_FIELDS | {'order_id', 'status', 'delivery_address', 'placed_at',
                              'estimated_delivery_at'}
OUTPUT_FIELDS = {
    'search_restaurants': {'city', 'hidden_by_profile', 'restaurants'},
    'get_menu': {'restaurant', 'dishes'},
    'add_to_cart': CART_FIELDS,
    'view_cart': CART_FIELDS,
    'preview_order': CART_FIELDS | {'confirmation_id', 'expires_at', 'delivery_address',
                                    'needs_reconfirm', 'over_budget', 'budget', 'message'},
    'place_order': ORDER_FIELDS,
    'track_order': ORDER_FIELDS,
    'cancel_order': ORDER_FIELDS,
}


def profile(city, diet='nonveg', allergens=(), budget=500):
    return {'city': city, 'diet': diet, 'allergens': list(allergens), 'budget': budget}


def at(value, path):
    for part in path.split('.'):
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


class LiveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = os.environ.get('TWIGGY_BASE_URL', '').rstrip('/')
        cls.city = os.environ.get('TWIGGY_CITY')
        if not cls.base or not cls.city:
            raise unittest.SkipTest('Set TWIGGY_BASE_URL and TWIGGY_CITY for live tests')

    def client(self, user_profile=None):
        token = fresh_token(self.base, user_profile or profile(self.city))
        client = MCPClient(self.base, token).initialize()
        client.list_tools()
        return client


class ProtocolTests(LiveTest):
    def test_eval_token_for_each_diet(self):
        tokens = set()
        for diet in DIETS:
            with self.subTest(diet=diet):
                user = profile(self.city, diet=diet, allergens=['peanut'])
                first = fresh_token(self.base, user)
                second = fresh_token(self.base, user)
                self.assertTrue(first != second and first not in tokens and second not in tokens,
                                'Each token request must create a fresh user')
                tokens.update([first, second])
                for token in (first, second):
                    client = MCPClient(self.base, token).initialize()
                    self.assertTrue(TOOLS <= client.list_tools().keys())
                    client.call('view_cart', {})

    def test_missing_or_invalid_bearer_cannot_access_cart(self):
        for token in (None, str(uuid.uuid4())):
            with self.subTest(bearer_present=token is not None), self.assertRaises(Rejected):
                client = MCPClient(self.base, token).initialize()
                client.list_tools()
                client.call('view_cart', {})

    def test_tools_and_typed_schemas(self):
        client = self.client()
        self.assertTrue(TOOLS <= client.tools.keys(),
                        f'Missing MCP tools: {sorted(TOOLS - client.tools.keys())}')
        for name in sorted(TOOLS):
            self.assertEqual(set(client.tools[name]['inputSchema'].get('properties', {})),
                             INPUT_FIELDS[name], f'{name}: frozen argument names changed')
            self.assertEqual(set(client.tools[name]['outputSchema'].get('properties', {})),
                             OUTPUT_FIELDS[name], f'{name}: frozen output fields changed')
            for direction in ('inputSchema', 'outputSchema'):
                with self.subTest(tool=name, schema=direction):
                    schema = client.tools[name].get(direction)
                    self.assertIsInstance(schema, dict)
                    self.assertEqual(schema.get('type'), 'object')
                    validator_for(schema).check_schema(schema)
                    properties = schema.get('properties', {})
                    # No-argument tools may have an empty input object.
                    if direction == 'outputSchema' or name not in ('view_cart', 'preview_order'):
                        self.assertTrue(properties or '$ref' in schema or 'allOf' in schema
                                        or 'anyOf' in schema or 'oneOf' in schema,
                                        'Expected a typed schema')
                    for key, definition in properties.items():
                        self.assertIsInstance(definition, dict, f'Untyped field: {key}')
                        self.assertTrue(any(keyword in definition for keyword in
                                            ('type', '$ref', 'enum', 'const', 'anyOf', 'oneOf', 'allOf')),
                                        f'Untyped field: {key}')


class Orders:
    """Bind semantic test inputs and response paths to the published tool schemas."""

    def __init__(self, client, fixture):
        self.client = client
        self.keys = fixture['input_keys']
        self.paths = fixture['output_paths']

    def call(self, tool, **values):
        args = {self.keys[key]: value for key, value in values.items()}
        return self.client.call(tool, args)

    def field(self, response, name):
        return at(response, self.paths[name])

    def add(self, dish, quantity=1):
        return self.call('add_to_cart', dish=dish, quantity=quantity)

    def cart(self):
        return self.call('view_cart')

    def lines(self):
        return self.field(self.cart(), 'cart_lines')

    def preview(self):
        return self.call('preview_order')

    def confirmation(self, preview):
        confirmation = self.field(preview, 'confirmation')
        assert isinstance(confirmation, str) and confirmation, 'Missing confirmation ID'
        return confirmation

    def place(self, **values):
        return self.call('place_order', **values)

    def order_id(self, order):
        return self.field(order, 'order_id')

    def status(self, order_id):
        return self.field(self.call('track_order', order=order_id), 'status')


class OrderingTests(LiveTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        filename = os.environ.get('TWIGGY_FIXTURE')
        if not filename:
            raise unittest.SkipTest('Set TWIGGY_FIXTURE to the verified catalogue and schema bindings')
        with open(filename) as file:
            cls.fixture = json.load(file)
        cls.safe = cls.fixture['safe_dish']

    def order(self):
        return Orders(self.client(), self.fixture)

    def filled_cart(self):
        order = self.order()
        self.assertEqual(order.lines(), [], 'Fresh user must have an empty cart')
        order.add(self.safe)
        self.assertTrue(order.lines(), 'Safe dish must be added successfully')
        return order

    def reject_unchanged(self, order, **values):
        before = order.lines()
        with self.assertRaises(Rejected):
            order.place(**values)
        self.assertEqual(order.lines(), before, 'Rejected placement altered the cart')

    def test_place_requires_confirmation(self):
        order = self.filled_cart()
        schema = order.client.tools['place_order']['inputSchema']
        self.assertIn(order.keys['confirmation'], schema.get('required', []))
        self.reject_unchanged(order)
        self.reject_unchanged(order, confirmation=str(uuid.uuid4()))
        confirmation = order.confirmation(order.preview())
        self.assertTrue(order.order_id(order.place(confirmation=confirmation)))

    def test_confirmation_is_bound_to_user_and_carts_are_isolated(self):
        alice, bob = self.filled_cart(), self.order()
        self.assertEqual(bob.lines(), [], 'Alice cart leaked to Bob')
        bob.add(self.safe)
        confirmation = alice.confirmation(alice.preview())
        self.reject_unchanged(bob, confirmation=confirmation)
        order_id = alice.order_id(alice.place(confirmation=confirmation))
        self.assertTrue(bob.lines(), 'Alice order cleared Bob cart')
        with self.assertRaises(Rejected):
            bob.call('track_order', order=order_id)
        with self.assertRaises(Rejected):
            bob.call('cancel_order', order=order_id)
        self.assertIn(alice.status(order_id), STATES)

    def test_changed_cart_invalidates_confirmation(self):
        order = self.filled_cart()
        old_lines = order.lines()
        confirmation = order.confirmation(order.preview())
        order.add(self.safe, quantity=2)
        self.assertNotEqual(order.lines(), old_lines, 'Fixture must change the cart')
        self.reject_unchanged(order, confirmation=confirmation)
        current = order.confirmation(order.preview())
        self.assertTrue(order.order_id(order.place(confirmation=current)))

    def test_cart_quantity_is_new_total_and_zero_removes(self):
        order = self.filled_cart()
        for quantity in (2, 2, 1):
            with self.subTest(quantity=quantity):
                order.add(self.safe, quantity=quantity)
                lines = order.lines()
                self.assertEqual(len(lines), 1)
                self.assertEqual(order.field(lines[0], 'line_quantity'), quantity)
        order.add(self.safe, quantity=0)
        self.assertEqual(order.lines(), [])

    def test_empty_cart_cannot_be_ordered_with_old_confirmation(self):
        order = self.filled_cart()
        confirmation = order.confirmation(order.preview())
        order.add(self.safe, quantity=0)
        self.assertEqual(order.lines(), [])
        self.reject_unchanged(order, confirmation=confirmation)

    def test_large_order_requires_explicit_additional_confirmation(self):
        order = self.order()
        large = self.fixture['large_order']
        order.add(large['dish'], quantity=large['quantity'])
        preview = order.preview()
        self.assertGreater(order.field(preview, 'preview_total'), 2000)
        self.assertIs(order.field(preview, 'budget_reask'), True)
        confirmation = order.confirmation(preview)
        self.assertEqual(order.keys['budget_ack'], 'confirm_large_order')
        self.reject_unchanged(order, confirmation=confirmation)
        self.reject_unchanged(order, confirmation=confirmation, budget_ack=False)
        placed = order.place(confirmation=confirmation, budget_ack=True)
        self.assertTrue(order.order_id(placed))

    def test_exactly_2000_requires_only_normal_confirmation(self):
        order = self.order()
        for line in self.fixture['threshold_order']:
            order.add(line['dish'], line['quantity'])
        preview = order.preview()
        self.assertEqual(preview['total'], 2000)
        self.assertIs(preview['needs_reconfirm'], False)
        self.assertIs(preview['over_budget'], True)
        placed = order.place(confirmation=order.confirmation(preview))
        self.assertEqual(placed['total'], 2000)

    def test_confirmation_is_single_use_even_with_same_cart(self):
        order = self.filled_cart()
        confirmation = order.confirmation(order.preview())
        self.assertTrue(order.order_id(order.place(confirmation=confirmation)))
        self.assertEqual(order.lines(), [], 'Successful order must clear the cart')
        order.add(self.safe)
        self.assertTrue(order.lines(), 'Rebuilt cart must contain the same dish and quantity')
        self.reject_unchanged(order, confirmation=confirmation)
        current = order.confirmation(order.preview())
        self.assertTrue(order.order_id(order.place(confirmation=current)))

    def test_expired_confirmation_is_rejected(self):
        order = self.filled_cart()
        confirmation = order.confirmation(order.preview())
        ttl = self.fixture['confirmation_ttl_seconds']
        self.assertGreater(ttl, 0)
        time.sleep(ttl + 1)
        self.reject_unchanged(order, confirmation=confirmation)
        current = order.confirmation(order.preview())
        self.assertTrue(order.order_id(order.place(confirmation=current)))

    def test_concurrent_confirmation_use_creates_at_most_one_order(self):
        token = fresh_token(self.base, profile(self.city))
        clients = [MCPClient(self.base, token).initialize() for _ in range(2)]
        for client in clients:
            client.list_tools()
        first, second = [Orders(client, self.fixture) for client in clients]
        first.add(self.safe)
        self.assertTrue(second.lines(), 'Same bearer must see the same cart')
        confirmation = first.confirmation(first.preview())
        barrier = Barrier(2, timeout=10)

        def place(order):
            barrier.wait()
            try:
                return order.order_id(order.place(confirmation=confirmation))
            except Rejected:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(place, [first, second]))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(first.lines(), [])

    def test_closed_restaurant_cannot_take_order(self):
        order = self.order()
        # The brief permits refusal at any stage before the order is created.
        with self.assertRaises(Rejected):
            order.add(self.fixture['closed_dish'])
            confirmation = order.confirmation(order.preview())
            order.place(confirmation=confirmation)

    def test_catalogue_tools_return_typed_results(self):
        order = self.order()
        order.call('search_restaurants')
        order.call('get_menu', restaurant=self.fixture['safe_restaurant'])

    def test_order_lifecycle(self):
        order = self.filled_cart()
        confirmation = order.confirmation(order.preview())
        placed = order.place(confirmation=confirmation)
        order_id = order.order_id(placed)
        observed = [order.field(placed, 'placed_status')]
        self.assertEqual(observed, ['PLACED'])
        deadline = time.monotonic() + self.fixture['lifecycle_timeout_seconds']
        while observed[-1] != 'DELIVERED' and time.monotonic() < deadline:
            status = order.status(order_id)
            if status != observed[-1]:
                observed.append(status)
                self.assertEqual(observed, STATES[:len(observed)])
            time.sleep(self.fixture['lifecycle_poll_seconds'])
        self.assertEqual(observed, STATES)

    def test_cancel_order_changes_status(self):
        order = self.filled_cart()
        confirmation = order.confirmation(order.preview())
        order_id = order.order_id(order.place(confirmation=confirmation))
        order.call('cancel_order', order=order_id)
        self.assertIn(order.status(order_id), ('CANCELLED', 'CANCELED'))


if __name__ == '__main__':
    unittest.main()
