"""MCPTools against an in-process MCP server (no network, no database), and one optional live check.
Run: ../twiggy-genie/.venv/bin/python -m unittest tests.test_mcp_client -v
Live: TWIGGY_BASE_URL=http://127.0.0.1:8077 (makes a test user; no LLM calls)."""
import json
import os
import unittest
import urllib.request

try:
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from genie.mcp_client import MCPTools
except ModuleNotFoundError:
    raise unittest.SkipTest("MCP SDK not installed (use the project .venv)")

from pydantic import BaseModel

from genie.agent import Session, run_turn


class Cart(BaseModel):  # lead's tools return models like this, so the result is the object itself
    lines: list[dict]
    total: int


def fake_server():
    s = MCPServer("fake")

    @s.tool()
    def view_cart() -> Cart:
        """The cart."""
        return Cart(lines=[], total=0)

    @s.tool()
    def add_to_cart(dish_id: str, quantity: int = 1) -> Cart:
        """Set a dish's quantity."""
        if dish_id == "D0010":
            raise ToolError("D0010 contains peanut, which is in your allergens.")
        return Cart(lines=[{"dish_id": dish_id, "quantity": quantity}], total=343 * quantity)

    return s


class InProcess(unittest.TestCase):
    def setUp(self):
        self.tools = MCPTools(fake_server())
        self.addCleanup(self.tools.close)

    def test_tools_listed_in_openai_format(self):
        names = {t["function"]["name"] for t in self.tools.openai_tools}
        self.assertEqual(names, {"view_cart", "add_to_cart"})
        add = next(t for t in self.tools.openai_tools if t["function"]["name"] == "add_to_cart")
        self.assertEqual(add["function"]["parameters"]["required"], ["dish_id"])

    def test_result_and_refusal(self):
        self.assertEqual(self.tools("add_to_cart", {"dish_id": "D0001", "quantity": 2})["total"], 686)
        refused = self.tools("add_to_cart", {"dish_id": "D0010"})
        self.assertEqual(list(refused), ["error"])
        self.assertIn("D0010 contains peanut, which is in your allergens.", refused["error"])

    def test_agent_loop_over_mcp(self):
        steps = iter([
            {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {
                "name": "add_to_cart", "arguments": json.dumps({"dish_id": "D0010"})}}]},
            {"role": "assistant", "content": "That dish has peanut. Try another?"},
        ])
        s = Session(profile={"diet": "veg", "allergens": ["peanut"]})
        ev = list(run_turn(s, "lemon rice", lambda m, t: next(steps), self.tools, self.tools.openai_tools))
        self.assertIn("peanut", s.messages[-2]["content"])
        self.assertEqual(ev[-1]["reason"], "answer")


@unittest.skipUnless(os.environ.get("TWIGGY_BASE_URL"), "set TWIGGY_BASE_URL to check a running server")
class Live(unittest.TestCase):
    def test_eight_tools_and_a_cart(self):
        base = os.environ["TWIGGY_BASE_URL"].rstrip("/")
        req = urllib.request.Request(f"{base}/api/eval/token", json.dumps(
            {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}).encode(),
            {"content-type": "application/json"})
        tools = MCPTools.connect(base, json.load(urllib.request.urlopen(req, timeout=30))["token"])
        self.addCleanup(tools.close)
        self.assertEqual({t["function"]["name"] for t in tools.openai_tools} >= {
            "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}, True)
        self.assertIn("error", tools("add_to_cart", {"dish_id": "D0010"}))  # peanut dish refused
        self.assertEqual(tools("add_to_cart", {"dish_id": "D0001", "quantity": 2})["lines"][0]["quantity"], 2)
