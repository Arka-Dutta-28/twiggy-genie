-- Twiggy schema. Safe to run again: every statement is IF NOT EXISTS.
-- Catalogue tables hold the dataset unchanged (ids R001, D0001 kept). Descriptions keep their
-- injected text here; tools clean it on the way out, so the stored data stays a true copy.

CREATE TABLE IF NOT EXISTS restaurants (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    city        text NOT NULL,
    cuisine     text NOT NULL,
    description text NOT NULL,
    lat         double precision NOT NULL,
    lng         double precision NOT NULL,
    rating      real NOT NULL,
    open_hours  text NOT NULL,
    is_open     boolean NOT NULL,
    price_band  int NOT NULL
);

CREATE TABLE IF NOT EXISTS dishes (
    id            text PRIMARY KEY,
    restaurant_id text NOT NULL REFERENCES restaurants(id),
    name          text NOT NULL,
    veg_type      text NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly boolean NOT NULL,
    spice_level   int NOT NULL CHECK (spice_level BETWEEN 0 AND 5),  -- README says 1 to 5; 430 dishes are 0
    allergens     text[] NOT NULL,
    price         int NOT NULL CHECK (price > 0),
    prep_minutes  int NOT NULL CHECK (prep_minutes > 0),
    rating        real NOT NULL
);
CREATE INDEX IF NOT EXISTS dishes_restaurant ON dishes (restaurant_id);

-- email and password_hash are null for users made by POST /api/eval/token.
CREATE TABLE IF NOT EXISTS users (
    id            bigserial PRIMARY KEY,
    email         text UNIQUE,
    password_hash text,
    name          text NOT NULL DEFAULT '',
    address       text NOT NULL,
    city          text NOT NULL CHECK (city IN ('Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune')),
    diet          text NOT NULL CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens     text[] NOT NULL DEFAULT '{}',
    budget        int CHECK (budget > 0),
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- Only a SHA-256 of each token is stored, so a leaked table cannot be used to log in.
CREATE TABLE IF NOT EXISTS tokens (
    token_hash text PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);

-- One cart per user: the rows with that user_id. Prices are read from dishes when shown.
CREATE TABLE IF NOT EXISTS cart_items (
    user_id  bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id  text NOT NULL REFERENCES dishes(id),
    quantity int NOT NULL CHECK (quantity BETWEEN 1 AND 20),
    PRIMARY KEY (user_id, dish_id)
);

-- Issued by preview_order, consumed by place_order. cart_hash binds it to the exact lines and total.
CREATE TABLE IF NOT EXISTS confirmations (
    id         text PRIMARY KEY,
    user_id    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_hash  text NOT NULL,
    total      int NOT NULL,
    expires_at timestamptz NOT NULL,
    used_at    timestamptz
);

-- lines is a snapshot (name, price, quantity) so a later menu change cannot rewrite an order.
-- Status is not stored: it is computed from placed_at, prep_minutes and eta_minutes.
CREATE TABLE IF NOT EXISTS orders (
    id               bigserial PRIMARY KEY,
    user_id          bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id    text NOT NULL REFERENCES restaurants(id),
    lines            jsonb NOT NULL,
    total            int NOT NULL,
    delivery_address text NOT NULL,
    prep_minutes     int NOT NULL,
    eta_minutes      int NOT NULL,
    placed_at        timestamptz NOT NULL DEFAULT now(),
    cancelled_at     timestamptz,
    confirmation_id  text NOT NULL UNIQUE REFERENCES confirmations(id)
);
CREATE INDEX IF NOT EXISTS orders_user ON orders (user_id);

-- Genie's chat, one per user, so any copy of the app can carry on the conversation. state holds the
-- messages and the pending preview (genie/web.py). The cart itself stays in cart_items.
CREATE TABLE IF NOT EXISTS genie_sessions (
    user_id    bigint PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    state      json NOT NULL,  -- json, not jsonb: we never query inside it, and jsonb rejects NUL characters
    updated_at timestamptz NOT NULL DEFAULT now()
);
