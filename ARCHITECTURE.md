# Architecture

Diagram, data model and trade-offs come on Sat 26 (T9). Until then this file holds the contract the other agents code against.

## Tool contract (frozen 22 Dec, 12:36 IST, commit cda11e7)

The tool names, `/mcp`, the bearer token and `POST /api/eval/token` come from the brief and never change. Field names below are ours; a change after this freeze is announced in TASKS.md first.

**Rules for every tool**
- The user comes from the bearer token. No tool takes a user id, a city or a delivery address.
- A refused call raises an error: the MCP result has `isError: true` and one plain sentence that says why. REST returns `{"detail": "..."}` with 409 for a refusal, 404 for an unknown or another user's id, 401 for a missing or bad token, and 422 for bad input.
- Restaurant `description` is never plain text. It is `{"untrusted_text": "...", "flagged": bool}`. `untrusted_text` has passed `clean_restaurant_text`; `flagged` is true when a sentence was removed.
- Money is whole rupees (int). Times are minutes (int) or ISO 8601 in UTC.

**Dish** (in search and menu results): `id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating, eta_minutes`. In `get_menu` each dish also has `allowed` (bool) and `blocked_reasons` (list of str, from `dish_violations`).

**Cart**: `restaurant_id` (str or null), `restaurant_name` (str or null), `lines` [`dish_id, name, quantity, price, line_total`], `total`, `eta_minutes` (int or null).

**Order**: `order_id` (str, for example `"O17"`), `status`, `restaurant_id`, `restaurant_name`, `lines`, `total`, `delivery_address`, `placed_at`, `eta_minutes`, `estimated_delivery_at`.

| Tool | Input | Output | Refuses when |
|---|---|---|---|
| `search_restaurants` | all optional: `query` (str: dish name, cuisine or restaurant name), `cuisine` (str), `veg` (bool), `max_price` (int, per dish), `min_rating` (float, restaurant), `max_eta_minutes` (int), `min_spice`, `max_spice` (int 0 to 5; 0 is not spicy), `limit` (int, default 10, max 20) | `city`, `restaurants` [`id, name, cuisine, rating, price_band, open_hours, eta_minutes, description, dishes`] | never; an empty list is an answer |
| `get_menu` | `restaurant_id` (str) | `restaurant` {`id, name, city, cuisine, rating, price_band, open_hours, is_open, description`}, `dishes` [Dish + `allowed, blocked_reasons`] | unknown restaurant |
| `add_to_cart` | `dish_id` (str), `quantity` (int 0 to 20, default 1) | Cart | unknown dish; restaurant closed; dish breaks the user's diet or allergens; cart holds another restaurant's dishes |
| `view_cart` | none | Cart | never |
| `preview_order` | none | Cart fields + `confirmation_id, expires_at, delivery_address, needs_reconfirm, over_budget, budget, message` | empty cart; restaurant closed; any line now breaks diet or allergens |
| `place_order` | `confirmation_id` (str, required), `confirm_large_order` (bool, default false) | Order | id missing, unknown, expired, used, or another user's; cart changed since preview; total above ₹2,000 without `confirm_large_order`; restaurant closed |
| `track_order` | `order_id` (str) | Order | unknown order, or another user's |
| `cancel_order` | `order_id` (str) | Order with `status: "CANCELLED"` | unknown or another user's; status is PREPARING or later; already cancelled |

**`add_to_cart` quantity rule (Arka, 22 Dec):** `quantity` is the new total for that dish's line, not an amount to add. `0` removes the line. So "make it two" is `add_to_cart(dish_id, 2)`, and calling `add_to_cart(D0001)` twice leaves one.

**Search:** the city is the user's profile city. Only open restaurants are returned, and only dishes the user's diet and allergens allow. A restaurant appears when at least one of its dishes passes every filter; `dishes` lists those (best rated first, at most 5), and the restaurant's `eta_minutes` is the fastest of them.

**ETA** = the longest `prep_minutes` among the dishes + travel time. Travel = straight-line (haversine) distance from the restaurant to the user at 20 km/h, rounded up to whole minutes. The user's location is the centre of their city. One function computes it for filters, menus, the cart and orders.

**Order lifecycle** (minutes since `placed_at`; no background worker, status is computed when asked): PLACED below 1, ACCEPTED below 2, PREPARING below the order's longest prep time, OUT_FOR_DELIVERY below `eta_minutes`, then DELIVERED. Cancel works in PLACED and ACCEPTED only. `CANCELLED` is final.

**Confirmation id**: `preview_order` stores a random id with the user, a SHA-256 hash of the cart lines and total, and an expiry 5 minutes later. `place_order` marks it used in the same statement that checks it is unused, so two parallel calls cannot both succeed.

## REST (Commerce API and auth)

All JSON. Every route except the first three and `GET /` needs `Authorization: Bearer <token>`.

| Route | Body or query | Returns |
|---|---|---|
| `POST /api/eval/token` | `{"diet", "allergens", "city", "budget"}` (brief shape) | `{"token": "..."}` |
| `POST /api/auth/signup` | `{"email", "password", "name", "address", "city", "diet", "allergens", "budget"}` | `{"token": "..."}` |
| `POST /api/auth/login` | `{"email", "password"}` | `{"token": "..."}` |
| `GET /api/me`, `PUT /api/me` | profile fields | profile |
| `GET /api/restaurants` | the `search_restaurants` inputs as query parameters | same as the tool |
| `GET /api/restaurants/{id}/menu` | | same as `get_menu` |
| `GET /api/cart`, `PUT /api/cart/{dish_id}` | `{"quantity"}` | Cart |
| `POST /api/orders/preview` | | same as `preview_order` |
| `POST /api/orders` | `{"confirmation_id", "confirm_large_order"}` | Order |
| `GET /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel` | | Order list, Order, Order |
| `GET /` | | Genie's page |
| `POST /api/genie/chat` | `{"text", "new"}`; `new: true` starts a new chat | server-sent events: `delta`, `tool_call`, `tool_result`, `final`, `error` |
