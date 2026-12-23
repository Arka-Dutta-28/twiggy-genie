"""Smoke test of a running Twiggy over MCP, the way an MCP client sees it. No LLM calls.
    .venv/bin/python scripts/mcp_smoke.py http://127.0.0.1:8077      (or the live URL)
Makes a fresh test user, lists the tools, then: a refused allergen dish, an order without a
confirmation id (refused), a real order, and a second use of the same id (refused)."""
import asyncio
import json
import sys
import urllib.request

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

BRIEF_TOOLS = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
               "track_order", "cancel_order"}


def eval_token(base, profile):
    req = urllib.request.Request(f"{base}/api/eval/token", json.dumps(profile).encode(),
                                 {"content-type": "application/json"})
    return json.load(urllib.request.urlopen(req))["token"]


async def main(base):
    token = eval_token(base, {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500})
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30)
    async with Client(streamable_http_client(f"{base}/mcp", http_client=http)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert BRIEF_TOOLS <= tools.keys(), BRIEF_TOOLS - tools.keys()
        assert all(tools[n].output_schema for n in BRIEF_TOOLS), "every tool needs an output schema"
        print("tools:", ", ".join(sorted(tools)))

        async def call(name, args=None, refused=False):
            result = await client.call_tool(name, args or {})
            assert bool(result.is_error) == refused, (name, result.content)
            text = result.content[0].text if result.content else ""
            return text if refused else result.structured_content

        print("peanut dish D0010:", await call("add_to_cart", {"dish_id": "D0010"}, refused=True))
        found = await call("search_restaurants", {"max_eta_minutes": 30, "max_price": 300})
        dish = found["restaurants"][0]["dishes"][0]
        print(f"search: {len(found['restaurants'])} restaurants; first dish {dish['id']} ₹{dish['price']}, "
              f"{dish['eta_minutes']} min; R007 description flagged:",
              (await call("get_menu", {"restaurant_id": "R007"}))["restaurant"]["description"]["flagged"])
        await call("add_to_cart", {"dish_id": dish["id"], "quantity": 2})
        print("place without preview:", await call("place_order", {"confirmation_id": "cnf_guess"}, refused=True))
        preview = await call("preview_order")
        order = await call("place_order", {"confirmation_id": preview["confirmation_id"]})
        print(f"order {order['order_id']}: {order['status']}, total ₹{order['total']}, ETA {order['eta_minutes']} min")
        print("same id again:", await call("place_order", {"confirmation_id": preview["confirmation_id"]}, refused=True))
        print("track:", (await call("track_order", {"order_id": order["order_id"]}))["status"])

    no_auth = httpx2.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                          headers={"accept": "application/json, text/event-stream"})
    assert no_auth.status_code == 401, no_auth.status_code
    print("no bearer: 401. All checks passed.")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1].rstrip("/")))
