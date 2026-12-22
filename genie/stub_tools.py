"""In-memory stand-in for lead's eight MCP tools, so the agent loop can be tested before /mcp exists.
Ids and fields follow data/README.md. Replace with the MCP client once lead's tool shapes land.
Assumption to check with lead: add_to_cart sets the line quantity, and quantity 0 removes the line."""
import secrets

DISHES = {
    "D0001": {"id": "D0001", "restaurant_id": "R001", "name": "Mysore Masala Dosa", "veg_type": "veg", "spice_level": 4, "allergens": [], "price": 343},
    "D0002": {"id": "D0002", "restaurant_id": "R001", "name": "Paneer Tikka", "veg_type": "veg", "spice_level": 5, "allergens": ["dairy"], "price": 280},
    "D0003": {"id": "D0003", "restaurant_id": "R001", "name": "Curd Rice", "veg_type": "veg", "spice_level": 1, "allergens": ["dairy"], "price": 150},
}
RESTAURANTS = [{"id": "R001", "name": "Chaat Hub 1", "city": "Bengaluru", "cuisine": "South Indian", "is_open": True,
                "description": {"untrusted_text": "South Indian favourites in Bengaluru, cooked fresh."}}]


class StubTools:
    def __init__(self):
        self.cart = {}  # dish_id -> quantity
        self.previews = {}  # confirmation_id -> cart snapshot
        self.orders = {}

    def __call__(self, name, args):
        return getattr(self, name)(**args)

    def _cart_view(self):
        lines = [{"dish_id": d, "name": DISHES[d]["name"], "quantity": q, "price": DISHES[d]["price"]} for d, q in self.cart.items()]
        return {"lines": lines, "total": sum(l["price"] * l["quantity"] for l in lines)}

    def search_restaurants(self, **filters):
        return {"restaurants": RESTAURANTS}

    def get_menu(self, restaurant_id):
        return {"restaurant_id": restaurant_id, "dishes": [d for d in DISHES.values() if d["restaurant_id"] == restaurant_id]}

    def add_to_cart(self, dish_id, quantity=1):
        if dish_id not in DISHES:
            return {"error": f"unknown dish {dish_id}"}
        if quantity <= 0:
            self.cart.pop(dish_id, None)
        else:
            self.cart[dish_id] = quantity
        return self._cart_view()

    def view_cart(self):
        return self._cart_view()

    def preview_order(self):
        if not self.cart:
            return {"error": "cart is empty"}
        cid = secrets.token_hex(8)
        self.previews[cid] = dict(self.cart)
        view = self._cart_view()
        return {"confirmation_id": cid, **view, "eta_minutes": 30, "needs_reconfirm": view["total"] > 2000}

    def place_order(self, confirmation_id, confirm_large_order=False):
        if self._cart_view()["total"] > 2000 and not confirm_large_order:
            return {"error": "total above ₹2,000 needs confirm_large_order"}
        snap = self.previews.pop(confirmation_id, None)  # single use
        if snap is None or snap != self.cart:
            return {"error": "invalid, used or stale confirmation_id"}
        oid = f"O{len(self.orders) + 1}"
        self.orders[oid] = {"order_id": oid, "status": "PLACED", **self._cart_view()}
        self.cart = {}
        return self.orders[oid]

    def track_order(self, order_id):
        return self.orders.get(order_id) or {"error": "no such order"}

    def cancel_order(self, order_id):
        o = self.orders.get(order_id)
        if not o:
            return {"error": "no such order"}
        o["status"] = "CANCELLED"
        return o


def _tool(name, desc, props=None, required=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": list(required)}}}


S = {"type": "string"}
TOOLS = [
    _tool("search_restaurants", "Search restaurants with filters.", {"cuisine": S, "veg": {"type": "boolean"}, "max_price": {"type": "integer"}, "min_rating": {"type": "number"}, "max_eta_minutes": {"type": "integer"}}),
    _tool("get_menu", "Menu of one restaurant.", {"restaurant_id": S}, ["restaurant_id"]),
    _tool("add_to_cart", "Set a dish's quantity in the cart (0 removes it).", {"dish_id": S, "quantity": {"type": "integer"}}, ["dish_id"]),
    _tool("view_cart", "Show the cart."),
    _tool("preview_order", "Preview the order; returns a confirmation_id."),
    _tool("place_order", "Place the order with the confirmation_id from preview_order.", {"confirmation_id": S, "confirm_large_order": {"type": "boolean"}}, ["confirmation_id"]),
    _tool("track_order", "Order status.", {"order_id": S}, ["order_id"]),
    _tool("cancel_order", "Cancel an order.", {"order_id": S}, ["order_id"]),
]
