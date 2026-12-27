# Architecture

Twiggy is one FastAPI app on Vercel and one Postgres database on Neon, both in Singapore. The app has three parts: the Commerce API, the MCP server at `/mcp`, and Genie, the web chat. The REST routes and the MCP tools call the same functions in `app/commerce.py`, and Genie calls the MCP tools. So each rule exists once and holds for every client.

## Diagram

```mermaid
flowchart TB
    browser["Browser: Genie's page"]
    client["MCP client: Claude Desktop, Cursor, Inspector"]
    gemini["Gemini, free tier"]
    subgraph app["One FastAPI app on Vercel"]
        genie["Genie: agent loop and yes gate<br/>genie/web.py, genie/agent.py"]
        mcp["MCP server: eight tools<br/>app/mcp_server.py"]
        rest["REST routes<br/>app/main.py"]
        core["Shared code: token to user, commerce rules,<br/>guardrails, confirmation id<br/>app/auth.py, app/commerce.py, app/guardrails.py"]
    end
    db[("Postgres on Neon")]
    browser -->|"chat message, events back"| genie
    browser -->|"login, profile, cart"| rest
    client -->|"/mcp with the user's token"| mcp
    genie -->|"/mcp with the same user's token"| mcp
    genie <-->|"chat and tool list, text and tool calls"| gemini
    genie -->|"token to user"| core
    mcp --> core
    rest --> core
    core --> db
    genie -->|"chat history"| db
```

Genie has no private way to the cart. It sends the user's own token to `/mcp`, so the server refuses the same things for Genie and for Claude Desktop. Genie has two tools of its own: `ask_user`, which never leaves the loop, and `save_to_profile`, which uses the same profile route as the page. [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) follows one request through the code for each part.

## Data model

Eight tables ([db/schema.sql](db/schema.sql)). The diagram shows the columns that matter for the rules.

```mermaid
erDiagram
    users ||--o{ tokens : "signs in with"
    users ||--o{ cart_items : "has in the cart"
    users ||--o{ confirmations : "gets from preview_order"
    users ||--o{ orders : "places"
    users ||--o| genie_sessions : "chats in"
    restaurants ||--o{ dishes : "serves"
    restaurants ||--o{ orders : "cooks"
    dishes ||--o{ cart_items : "is in"
    confirmations ||--o| orders : "allows one"
    users {
        bigint id PK
        text email UK "null for a test-token user"
        text password_hash "scrypt"
        text address
        text city
        text diet
        text[] allergens
        int budget
    }
    tokens {
        text token_hash PK "SHA-256, never the token"
        bigint user_id FK
        timestamptz expires_at "30 days"
    }
    cart_items {
        bigint user_id PK, FK
        text dish_id PK, FK
        int quantity "1 to 20"
    }
    confirmations {
        text id PK "random"
        bigint user_id FK
        text cart_hash "SHA-256 of lines and total"
        timestamptz expires_at "5 minutes"
        timestamptz used_at "null until used"
    }
    orders {
        bigint id PK
        bigint user_id FK
        text restaurant_id FK
        text confirmation_id FK, UK
        jsonb lines "a copy of the cart"
        int total
        timestamptz placed_at
        timestamptz cancelled_at
    }
    genie_sessions {
        bigint user_id PK, FK
        json state "messages and pending preview"
    }
    restaurants {
        text id PK "R001"
        text city
        boolean is_open
        text description "can hold injected text"
    }
    dishes {
        text id PK "D0001"
        text restaurant_id FK
        text veg_type
        boolean jain_friendly
        text[] allergens
        int spice_level "0 to 5"
        int price
        int prep_minutes
    }
```

- **One owner.** Each cart line, confirmation, order and chat has a `user_id`, and the code checks it on every read. The order of another user gives the same 404 as an order that does not exist.
- **Tokens and passwords.** The database holds only a SHA-256 of each token and a scrypt hash of each password. A copy of the database cannot sign in.
- **Confirmations.** One id fits one user and one exact cart. It works once, for 5 minutes. `orders.confirmation_id` is unique, so the database also refuses a second order.
- **Orders are receipts.** `lines` is a copy with names and prices. A later menu change cannot rewrite an old order.
- **No status column.** The code computes the status from `placed_at`, so no worker must run.
- **`genie_sessions`.** One row per user, with the messages and the preview that waits for a yes. It is in the database because Vercel can run several copies of the app, and memory belongs to one copy only. The cart is not in it: `cart_items` is the only cart.

## Trade-offs

| We chose | Not | Why | What it costs |
|---|---|---|---|
| Safety checks in code | Rules in the prompt only | A prompt is a request to the model. A user of Claude Desktop never sees our prompt | One more call per order, `preview_order` |
| Genie calls `/mcp` over HTTP | Direct function calls | Genie gets the same tools, token and refusals as every other client | One more request per tool call: 50 to 330 ms in the live test |
| An allergy from the chat is saved to the profile | A note in the chat only | The server knows the profile, not the chat. After one call, code enforces it (D15) | The profile changes because of a chat message. Genie says so, and the page shows it |
| Voice in the browser | A speech service | No key, no cost and no new server code. A spoken yes meets the same checks as a typed one (D16) | Firefox has no speech recognition, so it shows no button |
| Order status from the clock | A background worker | Nothing runs between two requests on a free serverless host | The server cannot push a status. A client asks with `track_order`, and Genie's page asks twice a minute after an order |
| A stateless MCP server with JSON answers | Sessions with a long stream | Any copy of the app can answer any request | The server cannot send a message first |
| Random tokens in the database | JWT | There is no signing key to leak, and one deleted row ends a token | One database read per request |
| Vercel and Neon | Render | Vercel does not sleep after quiet minutes, and Neon's free database has no 30-day limit (D3) | 4 CPU hours a month |
| `gemini-3.5-flash-lite` | `gemini-3.8-flash` | 500 free calls a day, not 20 (D12) | A smaller model, so the checks in code matter more |
| Plain SQL and one HTML file | An ORM and a page framework | I can explain each query and each line (D11) | More code by hand |
| One restaurant per cart | Several | One kitchen gives one ETA (D6) | The user must empty the cart to change the restaurant |

**Known limits**
- The code enforces the allergens and the diet in the profile. If the user names an allergy only in the chat, Genie first saves it to the profile (`save_to_profile`), and then the server enforces it for every client. The model must make that one call. If it does not, only the model avoids the food in that chat. A chat can only forbid more: to remove an allergy, the user edits the profile on the page.
- A user can order from another city. The ETA shows the distance (D8).
- The user's location is the centre of their city, not their address (D7).
- The filter for injected text is a list of patterns. It finds all 8 bad descriptions in the dataset and changes none of the other 112. A new style of text can pass it, but the confirmation id, the address and the open or closed check do not depend on text.
- Login has no rate limit. "Log out" removes the token from the browser, and the token itself ends after 30 days.
- If one user chats in two tabs at the same time, the last message wins. A double order stays impossible, because a confirmation id works once.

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
| `search_restaurants` | all optional: `query` (str: dish name, cuisine or restaurant name), `cuisine` (str), `veg` (bool), `max_price` (int, per dish), `min_rating` (float, restaurant), `max_eta_minutes` (int), `min_spice`, `max_spice` (int 0 to 5; 0 is not spicy), `limit` (int, default 10, max 20) | `city`, `hidden_by_profile` (int), `restaurants` [`id, name, cuisine, rating, price_band, open_hours, eta_minutes, description, dishes`] | never; an empty list is an answer |
| `get_menu` | `restaurant_id` (str) | `restaurant` {`id, name, city, cuisine, rating, price_band, open_hours, is_open, description`}, `dishes` [Dish + `allowed, blocked_reasons`] | unknown restaurant |
| `add_to_cart` | `dish_id` (str), `quantity` (int 0 to 20, default 1) | Cart | unknown dish; restaurant closed; dish breaks the user's diet or allergens; cart holds another restaurant's dishes |
| `view_cart` | none | Cart | never |
| `preview_order` | none | Cart fields + `confirmation_id, expires_at, delivery_address, needs_reconfirm, over_budget, budget, message` | empty cart; restaurant closed; any line now breaks diet or allergens |
| `place_order` | `confirmation_id` (str, required), `confirm_large_order` (bool, default false) | Order | id missing, unknown, expired, used, or another user's; cart changed since preview; total above ₹2,000 without `confirm_large_order`; restaurant closed |
| `track_order` | `order_id` (str) | Order | unknown order, or another user's |
| `cancel_order` | `order_id` (str) | Order with `status: "CANCELLED"` | unknown or another user's; status is PREPARING or later; already cancelled |

**`add_to_cart` quantity rule (Arka, 22 Dec):** `quantity` is the new total for that dish's line, not an amount to add. `0` removes the line. So "make it two" is `add_to_cart(dish_id, 2)`, and calling `add_to_cart(D0001)` twice leaves one.

**Search:** the city is the user's profile city. Only open restaurants are returned, and only dishes the user's diet and allergens allow. A restaurant appears when at least one of its dishes passes every filter; `dishes` lists those (best rated first, at most 5), and the restaurant's `eta_minutes` is the fastest of them. `hidden_by_profile` (added 24 Dec) counts the dishes that pass every filter but break the user's diet or allergens. So a client can give the true reason for an empty list.

**ETA** = the longest `prep_minutes` among the dishes + travel time. Travel = straight-line (haversine) distance from the restaurant to the user at 20 km/h, rounded up to whole minutes. The user's location is the centre of their city. One function computes it for filters, menus, the cart and orders.

**Order lifecycle** (minutes since `placed_at`; no background worker, status is computed when asked): PLACED below 1, ACCEPTED below 2, PREPARING below the order's longest prep time, OUT_FOR_DELIVERY below `eta_minutes`, then DELIVERED. Cancel works in PLACED and ACCEPTED only. `CANCELLED` is final.

**Confirmation id**: `preview_order` stores a random id with the user, a SHA-256 hash of the cart lines and total, and an expiry 5 minutes later. `place_order` marks it used in the same statement that checks it is unused, so two parallel calls cannot both succeed.

## REST (Commerce API and auth)

All JSON. Every route except the first three, `GET /` and `GET /health` needs `Authorization: Bearer <token>`.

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
| `GET /health` | | `{"ok": true}` |
| `POST /api/genie/chat` | `{"text", "new"}`; `new: true` starts a new chat | server-sent events: `delta`, `tool_call`, `tool_result`, `final`, `error` |
