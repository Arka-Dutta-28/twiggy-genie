"""Public M4 regressions found while reviewing the committed team agent."""

import json
import unittest

try:
    from genie.agent import Session, run_turn
except ModuleNotFoundError as error:
    if error.name not in ('genie', 'genie.agent'):
        raise
    raise unittest.SkipTest('Genie implementation is not on this branch yet')


def call(name, arguments):
    return {'id': name, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(arguments)}}


def use(*calls):
    return {'role': 'assistant', 'content': None, 'tool_calls': list(calls)}


def say(text):
    return {'role': 'assistant', 'content': text}


class GenieContractReview(unittest.TestCase):
    def setUp(self):
        self.session = Session(profile={'diet': 'veg', 'allergens': [],
                                        'city': 'Bengaluru', 'budget': 500})
        self.calls = []

    def tool(self, name, args):
        self.calls.append((name, args))
        if name == 'preview_order':
            return {'confirmation_id': 'test-preview', 'total': 2401, 'needs_reconfirm': True}
        if name == 'place_order':
            return {'order_id': 'O1', 'total': 2401}
        return {'lines': [], 'total': 0}

    def turn(self, text, *responses, tool=None):
        script = iter(responses)
        return list(run_turn(self.session, text, lambda messages, tools: next(script),
                             tool or self.tool, []))

    def test_question_stops_other_calls_in_same_batch(self):
        events = self.turn('something nice', use(
            call('ask_user', {'question': 'What cuisine?'}),
            call('add_to_cart', {'dish_id': 'D0001', 'quantity': 1}),
        ))
        self.assertEqual(events[-1]['reason'], 'question')
        self.assertEqual(self.calls, [], 'Tool acted after asking the user to clarify')

    def test_non_object_tool_arguments_return_error_instead_of_crashing(self):
        events = self.turn('something nice', use(call('ask_user', [])), say('Can you clarify?'))
        self.assertEqual(events[-1]['reason'], 'answer')
        self.assertTrue(any(message['role'] == 'tool' and 'error' in message['content']
                            for message in self.session.messages))

    def test_cart_refresh_failure_does_not_abort_after_successful_mutation(self):
        def failing_refresh(name, args):
            if name == 'view_cart':
                raise ConnectionError('simulated refresh failure')
            return self.tool(name, args)

        events = self.turn('one dosa', use(call('add_to_cart', {'dish_id': 'D0001'})),
                           say('Added.'), tool=failing_refresh)
        self.assertEqual(events[-1]['type'], 'final')
        self.assertIn(('add_to_cart', {'dish_id': 'D0001'}), self.calls)

    def test_declining_large_order_clears_prior_yes(self):
        self.turn('seven dosas', use(call('preview_order', {})), say('₹2,401. Yes?'))
        place = use(call('place_order', {'confirmation_id': 'test-preview'}))
        self.turn('yes', place, say('₹2,401. Please say yes again.'))
        self.turn('no, do not order', say('Okay, order not placed. Would you like to see the menu?'))
        # The next yes answers the menu question, after a clear refusal of the order.
        self.turn('yes', place, say('Here is the menu.'))
        self.assertFalse(any(name == 'place_order' for name, _ in self.calls),
                         'A declined order was placed using an unrelated yes')


if __name__ == '__main__':
    unittest.main()
