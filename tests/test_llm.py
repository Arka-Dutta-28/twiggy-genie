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


if __name__ == "__main__":
    unittest.main()
