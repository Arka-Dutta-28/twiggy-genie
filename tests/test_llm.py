"""LLM adapter without the network. Run: python3 -m unittest -v"""
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from genie import llm as L

MSG = {"role": "assistant", "content": None, "tool_calls": [
    {"id": "1", "type": "function", "function": {"name": "view_cart", "arguments": "{}"},
     "extra_content": {"google": {"thought_signature": "sig"}}}]}


def reply():
    return io.BytesIO(json.dumps({"choices": [{"message": MSG}], "usage": {"prompt_tokens": 10, "completion_tokens": 3}}).encode())


class Adapter(unittest.TestCase):
    @mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @mock.patch("genie.llm.time.sleep")
    def test_retries_429_meters_tokens_and_keeps_the_signature(self, _sleep):
        busy = urllib.error.HTTPError("u", 429, "busy", {}, None)
        meter = {}
        with mock.patch("genie.llm.urllib.request.urlopen", side_effect=[busy, reply()]) as op:
            msg = L.make_llm(meter)([{"role": "user", "content": "hi"}], [])
        self.assertEqual(op.call_count, 2)
        self.assertEqual(msg, MSG)
        self.assertEqual(meter, {"calls": 1, "in": 10, "out": 3})

    @mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    def test_other_http_errors_raise(self):
        bad = urllib.error.HTTPError("u", 400, "bad", {}, None)
        with mock.patch("genie.llm.urllib.request.urlopen", side_effect=bad):
            with self.assertRaises(urllib.error.HTTPError):
                L.make_llm()([], [])


class Stream(unittest.TestCase):
    """The chat page streams: text pieces first, then one whole message."""
    def read(self, *deltas):
        lines = [b"data: " + json.dumps({"choices": [{"delta": d}]}).encode() + b"\n" for d in deltas]
        return list(L.read_stream([*lines, b"\n", b"data: [DONE]\n"]))

    def test_text_pieces_then_the_message(self):
        self.assertEqual(self.read({"role": "assistant", "content": "Hel"}, {"content": "lo"}, {}),
                         ["Hel", "lo", {"role": "assistant", "content": "Hello"}])

    def test_tool_calls_whole_split_and_all_numbered_zero(self):
        sig = {"google": {"thought_signature": "s"}}
        *_, msg = self.read(
            {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "get_menu", "arguments": '{"restaurant'}, "extra_content": sig}]},
            {"tool_calls": [{"index": 0, "function": {"arguments": '_id": "R001"}'}}]},
            {"tool_calls": [{"index": 0, "id": "b", "function": {"name": "view_cart", "arguments": "{}"}}]},
            {"tool_calls": [{"index": 0, "function": {"name": "preview_order"}}]})
        first, second, third = msg["tool_calls"]
        self.assertEqual(first, {"id": "a", "type": "function", "extra_content": sig,
                                 "function": {"name": "get_menu", "arguments": '{"restaurant_id": "R001"}'}})
        self.assertEqual((second["id"], second["function"]["name"]), ("b", "view_cart"))
        self.assertTrue(third["id"])  # a call that came without an id gets one
        self.assertIsNone(msg["content"])

    @mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    def test_stream_option_asks_for_a_stream(self):
        body = io.BytesIO(b'data: {"choices": [{"delta": {"content": "Hi"}}]}\n\ndata: [DONE]\n')
        with mock.patch("genie.llm.urllib.request.urlopen", return_value=body) as op:
            self.assertEqual(list(L.make_llm(stream=True)([], []))[-1]["content"], "Hi")
        self.assertTrue(json.loads(op.call_args[0][0].data)["stream"])


if __name__ == "__main__":
    unittest.main()
