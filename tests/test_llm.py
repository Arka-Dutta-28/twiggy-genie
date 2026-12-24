"""The Gemini call without the network. Run: python3 -m unittest tests.test_llm -v"""
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from genie.llm import llm


def stream(*chunks):
    return io.BytesIO(b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n")


def delta(**d):
    return {"choices": [{"delta": d}]}


@mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
@mock.patch("genie.llm.time.sleep", mock.Mock())
class Gemini(unittest.TestCase):
    def ask(self, *replies, meter=None, tools=()):
        with mock.patch("genie.llm.urllib.request.urlopen", side_effect=replies) as self.post:
            return list(llm([{"role": "user", "content": "hi"}], list(tools), meter))

    def test_text_comes_in_pieces_and_tokens_count_once_with_thinking(self):
        meter = {"calls": 0, "in": 0, "out": 0}
        out = self.ask(stream({**delta(content="Hel"), "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 48}},
                              {**delta(content="lo"), "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 50}}), meter=meter)
        self.assertEqual(out, ["Hel", "lo", {"role": "assistant", "content": "Hello"}])
        self.assertNotIn("tools", json.loads(self.post.call_args[0][0].data))  # none offered, so no empty list
        self.ask(stream(delta(content="Hi")), tools=[{"type": "function"}])
        self.assertEqual(json.loads(self.post.call_args[0][0].data)["tools"], [{"type": "function"}])
        self.assertEqual(meter, {"calls": 1, "in": 10, "out": 40})

    def test_tool_calls_keep_the_signature_and_their_own_arguments(self):
        sig = {"google": {"thought_signature": "s"}}
        *_, msg = self.ask(stream(
            delta(tool_calls=[{"index": 0, "id": "a", "type": "function", "extra_content": sig,
                               "function": {"name": "get_menu", "arguments": '{"restaurant'}}]),
            delta(tool_calls=[{"index": 0, "function": {"arguments": '_id": "R001"}'}}]),
            delta(tool_calls=[{"id": "b", "type": "function", "function": {"name": "view_cart", "arguments": "{}"}}])))
        self.assertEqual(msg, {"role": "assistant", "content": None, "tool_calls": [
            {"id": "a", "type": "function", "extra_content": sig,
             "function": {"name": "get_menu", "arguments": '{"restaurant_id": "R001"}'}},
            {"id": "b", "type": "function", "function": {"name": "view_cart", "arguments": "{}"}}]})

    def test_busy_is_tried_again_and_other_errors_are_raised(self):
        busy, bad = (urllib.error.HTTPError("u", code, "", {}, None) for code in (429, 400))
        self.assertEqual(self.ask(busy, busy, stream(delta(content="Hi")))[-1]["content"], "Hi")
        for replies, calls in (((busy, busy, busy), 3), ((bad,), 1)):
            with self.assertRaises(urllib.error.HTTPError):
                self.ask(*replies)
            self.assertEqual(self.post.call_count, calls)


if __name__ == "__main__":
    unittest.main()
