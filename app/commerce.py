"""Commerce (M2): search, menu, cart and orders. The REST routes and the MCP tools both call these
functions, so the rules here (guardrails, one restaurant per cart, the confirmation id) hold for every
client. Each function takes the signed-in user (a `users` row) first. A request the rules refuse raises
Refused with one plain sentence, which the caller shows as is. Contract: ARCHITECTURE.md."""
import hashlib
import json
import math
import secrets
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from app.db import pool
from app.guardrails import BIG_ORDER_LIMIT, clean_restaurant_text, dish_violations, needs_reconfirm, over_budget


class Refused(Exception):
    """The rules say no. The message is one sentence meant for the user or the LLM."""


class NotFound(Refused):
    """The id does not exist, or belongs to another user (we do not say which)."""


# The user's location is their city's centre (D7). Restaurants sit 1 to 12 km from these points.
CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777), "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867), "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}
SPEED_KMH = 20
MAX_QUANTITY = 20
CONFIRMATION_MINUTES = 5


def travel_minutes(city, lat, lng):
    """Haversine distance from the city centre to the restaurant, at SPEED_KMH, rounded up.
    At least 1, so OUT_FOR_DELIVERY always lasts a minute."""
    lat0, lng0 = CITY_CENTRES[city]
    p1, p2, dp, dl = map(math.radians, (lat0, lat, lat - lat0, lng - lng0))
    km = 2 * 6371 * math.asin(math.sqrt(math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2))
    return max(1, math.ceil(km / SPEED_KMH * 60))


def order_status(order, now):
    """Status from minutes since placed_at. No worker moves it on, so it survives a server that sleeps."""
    if order["cancelled_at"]:
        return "CANCELLED"
    minutes = (now - order["placed_at"]).total_seconds() / 60
    for limit, status in ((1, "PLACED"), (2, "ACCEPTED"), (order["prep_minutes"], "PREPARING"),
                          (order["eta_minutes"], "OUT_FOR_DELIVERY")):
        if minutes < limit:
            return status
    return "DELIVERED"


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def _description(text):
    cleaned, flagged = clean_restaurant_text(text)
    return {"untrusted_text": cleaned, "flagged": flagged}


def _dish(d, travel):
    return {"id": d["id"], "name": d["name"], "veg_type": d["veg_type"], "jain_friendly": d["jain_friendly"],
            "spice_level": d["spice_level"], "allergens": list(d["allergens"]), "price": d["price"],
            "prep_minutes": d["prep_minutes"], "rating": round(d["rating"], 1), "eta_minutes": d["prep_minutes"] + travel}


def _lock_user(cur, user):
    # Serialises one user's cart and order changes, so two parallel calls cannot both pass a check.
    cur.execute("SELECT id FROM users WHERE id = %s FOR UPDATE", (user["id"],))


# ---------- catalogue ----------

def search_restaurants(user, query=None, cuisine=None, veg=None, max_price=None, min_rating=None,
                       max_eta_minutes=None, min_spice=None, max_spice=None, limit=10):
    """Open restaurants in the user's city with at least one dish that passes every filter and the
    user's diet and allergens. veg=True keeps veg dishes only; False or None does not filter."""
    sql = ["""SELECT d.*, r.name AS r_name, r.cuisine, r.rating AS r_rating, r.price_band, r.open_hours,
                     r.description, r.lat, r.lng
              FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id
              WHERE r.city = %s AND r.is_open"""]
    args = [user["city"]]
    for cond, value in (("lower(r.cuisine) = lower(%s)", cuisine), ("d.price <= %s", max_price),
                        ("r.rating >= %s::real", min_rating), ("d.spice_level >= %s", min_spice),
                        ("d.spice_level <= %s", max_spice)):
        if value is not None:
            sql.append(f"AND {cond}")
            args.append(value)
    if veg:
        sql.append("AND d.veg_type = 'veg'")
    if query:
        sql.append("AND (d.name ILIKE %s OR r.cuisine ILIKE %s OR r.name ILIKE %s)")
        args += [f"%{query}%"] * 3
    with pool.connection() as conn:
        rows = conn.execute(" ".join(sql), args).fetchall()

    found, hidden = {}, 0
    for row in rows:
        travel = travel_minutes(user["city"], row["lat"], row["lng"])
        dish = _dish(row, travel)
        if max_eta_minutes is not None and dish["eta_minutes"] > max_eta_minutes:
            continue
        if dish_violations(user, row):
            hidden += 1  # counted, so a client can say "your allergy rules these out", not "there are none"
            continue
        r = found.setdefault(row["restaurant_id"], {
            "id": row["restaurant_id"], "name": row["r_name"], "cuisine": row["cuisine"],
            "rating": round(row["r_rating"], 1), "price_band": row["price_band"], "open_hours": row["open_hours"],
            "eta_minutes": dish["eta_minutes"], "description": _description(row["description"]), "dishes": []})
        r["dishes"].append(dish)
        r["eta_minutes"] = min(r["eta_minutes"], dish["eta_minutes"])
    restaurants = sorted(found.values(), key=lambda r: (-r["rating"], r["eta_minutes"]))
    for r in restaurants:
        r["dishes"] = sorted(r["dishes"], key=lambda d: -d["rating"])[:5]
    return {"city": user["city"], "hidden_by_profile": hidden, "restaurants": restaurants[:max(1, min(limit, 20))]}


def get_menu(user, restaurant_id):
    with pool.connection() as conn:
        r = conn.execute("SELECT * FROM restaurants WHERE id = %s", (restaurant_id,)).fetchone()
        if not r:
            raise NotFound(f"There is no restaurant {restaurant_id}.")
        dishes = conn.execute("SELECT * FROM dishes WHERE restaurant_id = %s ORDER BY id", (restaurant_id,)).fetchall()
    travel = travel_minutes(user["city"], r["lat"], r["lng"])
    out = []
    for d in dishes:
        reasons = dish_violations(user, d)
        out.append({**_dish(d, travel), "allowed": not reasons, "blocked_reasons": reasons})
    restaurant = {k: r[k] for k in ("id", "name", "city", "cuisine", "price_band", "open_hours", "is_open")}
    return {"restaurant": {**restaurant, "rating": round(r["rating"], 1), "description": _description(r["description"])},
            "dishes": out}


# ---------- cart ----------

def _cart(cur, user):
    cur.execute("""SELECT c.dish_id, c.quantity, d.name, d.price, d.prep_minutes, d.veg_type, d.jain_friendly,
                          d.allergens, d.restaurant_id, r.name AS r_name, r.is_open, r.lat, r.lng
                   FROM cart_items c JOIN dishes d ON d.id = c.dish_id JOIN restaurants r ON r.id = d.restaurant_id
                   WHERE c.user_id = %s ORDER BY c.dish_id""", (user["id"],))
    rows = cur.fetchall()
    lines = [{"dish_id": x["dish_id"], "name": x["name"], "quantity": x["quantity"], "price": x["price"],
              "line_total": x["price"] * x["quantity"]} for x in rows]
    cart = {"restaurant_id": None, "restaurant_name": None, "lines": lines,
            "total": sum(line["line_total"] for line in lines), "eta_minutes": None}
    if rows:
        first = rows[0]
        prep = max(x["prep_minutes"] for x in rows)
        cart.update(restaurant_id=first["restaurant_id"], restaurant_name=first["r_name"],
                    eta_minutes=prep + travel_minutes(user["city"], first["lat"], first["lng"]))
    return cart, rows


def view_cart(user):
    with pool.connection() as conn, conn.cursor() as cur:
        return _cart(cur, user)[0]


def add_to_cart(user, dish_id, quantity=1):
    """quantity is the new total for this dish's line, not an amount to add; 0 removes the line (D4)."""
    if not isinstance(quantity, int) or not 0 <= quantity <= MAX_QUANTITY:
        raise Refused(f"Quantity must be a whole number from 0 to {MAX_QUANTITY}.")
    with pool.connection() as conn, conn.cursor() as cur:
        _lock_user(cur, user)
        cur.execute("""SELECT d.*, r.name AS r_name, r.is_open FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id
                       WHERE d.id = %s""", (dish_id,))
        dish = cur.fetchone()
        if not dish:
            raise NotFound(f"There is no dish {dish_id}.")
        if quantity == 0:  # removing is always allowed
            cur.execute("DELETE FROM cart_items WHERE user_id = %s AND dish_id = %s", (user["id"], dish_id))
            return _cart(cur, user)[0]
        if not dish["is_open"]:
            raise Refused(f"{dish['r_name']} is closed and cannot take orders.")
        reasons = dish_violations(user, dish)
        if reasons:
            raise Refused(f"Not added: {dish['name']} ({dish_id}) {'; '.join(reasons)}.")
        cart, _ = _cart(cur, user)
        if cart["restaurant_id"] not in (None, dish["restaurant_id"]):
            old = ", ".join(f"{line['name']} ({line['dish_id']})" for line in cart["lines"])
            raise Refused(f"Not added: the cart has {old} from {cart['restaurant_name']}, and one order comes from one "
                          f"restaurant. Choose from {cart['restaurant_name']}, or take the old dishes out first "
                          "(quantity 0). If the user chose them, ask first. Name in your reply what you took out.")
        cur.execute("""INSERT INTO cart_items (user_id, dish_id, quantity) VALUES (%s, %s, %s)
                       ON CONFLICT (user_id, dish_id) DO UPDATE SET quantity = EXCLUDED.quantity""",
                    (user["id"], dish_id, quantity))
        return _cart(cur, user)[0]


def _check_orderable(user, cart, rows):
    if not rows:
        raise Refused("Your cart is empty.")
    if not rows[0]["is_open"]:
        raise Refused(f"{cart['restaurant_name']} is closed and cannot take orders.")
    for row in rows:  # the profile may have changed since the dish was added
        reasons = dish_violations(user, row)
        if reasons:
            raise Refused(f"{row['name']} ({row['dish_id']}) {'; '.join(reasons)}. Remove it (quantity 0) first.")


def _cart_hash(cart):
    lines = [(line["dish_id"], line["quantity"], line["price"]) for line in cart["lines"]]
    return hashlib.sha256(json.dumps([lines, cart["total"]]).encode()).hexdigest()


# ---------- orders ----------

def preview_order(user):
    """Shows the order and issues a confirmation id: random, this user's only, bound to this exact cart,
    valid CONFIRMATION_MINUTES, single use. place_order accepts nothing else."""
    with pool.connection() as conn, conn.cursor() as cur:
        _lock_user(cur, user)
        cart, rows = _cart(cur, user)
        _check_orderable(user, cart, rows)
        confirmation_id = "cnf_" + secrets.token_urlsafe(16)
        cur.execute("""INSERT INTO confirmations (id, user_id, cart_hash, total, expires_at)
                       VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s)) RETURNING expires_at""",
                    (confirmation_id, user["id"], _cart_hash(cart), cart["total"], CONFIRMATION_MINUTES))
        expires_at = cur.fetchone()["expires_at"]
    big, over = needs_reconfirm(cart["total"]), over_budget(cart["total"], user["budget"])
    message = f"Show this order to the user and place it only after they say yes. Total ₹{cart['total']}."
    if over:
        message += f" This is above the user's budget of ₹{user['budget']}: say so."
    if big:
        message += (f" The total is above ₹{BIG_ORDER_LIMIT}: after the first yes, ask the user to confirm the amount "
                    "a second time, then call place_order with confirm_large_order=true.")
    return {**cart, "confirmation_id": confirmation_id, "expires_at": _iso(expires_at),
            "delivery_address": user["address"], "needs_reconfirm": big, "over_budget": over,
            "budget": user["budget"], "message": message}


def place_order(user, confirmation_id, confirm_large_order=False):
    again = "Call preview_order and confirm with the user again."
    with pool.connection() as conn, conn.cursor() as cur:
        _lock_user(cur, user)
        cur.execute("SELECT *, expires_at <= now() AS expired FROM confirmations WHERE id = %s", (confirmation_id,))
        conf = cur.fetchone()
        if not conf or conf["user_id"] != user["id"]:
            raise Refused(f"That confirmation id is not valid. {again}")
        if conf["used_at"]:
            raise Refused(f"That confirmation id was already used. {again}")
        if conf["expired"]:
            raise Refused(f"That confirmation id has expired. {again}")
        cart, rows = _cart(cur, user)
        if not rows or _cart_hash(cart) != conf["cart_hash"]:
            raise Refused(f"The cart changed after the preview. {again}")
        _check_orderable(user, cart, rows)
        if needs_reconfirm(cart["total"]) and not confirm_large_order:
            # The id stays unused, so the same preview can be placed once the user confirms the amount again.
            raise Refused(f"The total ₹{cart['total']} is above ₹{BIG_ORDER_LIMIT}. Ask the user to confirm this "
                          "amount again, then call place_order with confirm_large_order=true.")
        cur.execute("UPDATE confirmations SET used_at = now() WHERE id = %s AND used_at IS NULL", (confirmation_id,))
        if cur.rowcount != 1:
            raise Refused(f"That confirmation id was already used. {again}")
        prep = max(x["prep_minutes"] for x in rows)
        cur.execute("""INSERT INTO orders (user_id, restaurant_id, lines, total, delivery_address, prep_minutes,
                                           eta_minutes, confirmation_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
                    (user["id"], cart["restaurant_id"], Jsonb(cart["lines"]), cart["total"], user["address"], prep,
                     cart["eta_minutes"], confirmation_id))
        order = cur.fetchone()
        cur.execute("DELETE FROM cart_items WHERE user_id = %s", (user["id"],))
    return _order_out({**order, "r_name": cart["restaurant_name"]})


def _order_id(order_id):
    try:
        return int(str(order_id).strip().upper().removeprefix("O"))
    except ValueError:
        raise NotFound(f"There is no order {order_id}.") from None


def _fetch_order(cur, user, order_id, lock=False):
    cur.execute("""SELECT o.*, r.name AS r_name FROM orders o JOIN restaurants r ON r.id = o.restaurant_id
                   WHERE o.id = %s AND o.user_id = %s""" + (" FOR UPDATE OF o" if lock else ""),
                (_order_id(order_id), user["id"]))
    order = cur.fetchone()
    if not order:
        raise NotFound(f"You have no order {order_id}.")
    return order


def _order_out(o, now=None):
    return {"order_id": f"O{o['id']}", "status": order_status(o, now or _now()), "restaurant_id": o["restaurant_id"],
            "restaurant_name": o["r_name"], "lines": o["lines"], "total": o["total"],
            "delivery_address": o["delivery_address"], "placed_at": _iso(o["placed_at"]),
            "eta_minutes": o["eta_minutes"], "estimated_delivery_at": _iso(o["placed_at"] + timedelta(minutes=o["eta_minutes"]))}


def track_order(user, order_id):
    with pool.connection() as conn, conn.cursor() as cur:
        return _order_out(_fetch_order(cur, user, order_id))


def list_orders(user):
    with pool.connection() as conn:
        rows = conn.execute("""SELECT o.*, r.name AS r_name FROM orders o JOIN restaurants r ON r.id = o.restaurant_id
                               WHERE o.user_id = %s ORDER BY o.id DESC LIMIT 20""", (user["id"],)).fetchall()
    return [_order_out(o) for o in rows]


def cancel_order(user, order_id):
    """Allowed while PLACED or ACCEPTED; once the kitchen starts (PREPARING) it is too late."""
    with pool.connection() as conn, conn.cursor() as cur:
        order = _fetch_order(cur, user, order_id, lock=True)
        status = order_status(order, _now())
        if status == "CANCELLED":
            raise Refused(f"Order O{order['id']} is already cancelled.")
        if status not in ("PLACED", "ACCEPTED"):
            raise Refused(f"Order O{order['id']} is {status} and can no longer be cancelled.")
        cur.execute("UPDATE orders SET cancelled_at = now() WHERE id = %s RETURNING *", (order["id"],))
        return _order_out({**cur.fetchone(), "r_name": order["r_name"]})
