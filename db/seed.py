"""Create the tables and load the dataset. Run again at any time: rows are upserted by id.
Seeds from the JSON, not the CSV: the CSV holds jain_friendly as the string "True", which the
guardrails treat as not Jain-friendly (they fail closed).

    set -a; . ./.env; set +a; .venv/bin/python -m db.seed
"""
import json
from pathlib import Path

from app.db import pool

ROOT = Path(__file__).resolve().parent.parent


def seed():
    restaurants = json.loads((ROOT / "data/restaurants.json").read_text())
    dishes = json.loads((ROOT / "data/dishes.json").read_text())
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute((ROOT / "db/schema.sql").read_text())
        cur.executemany(
            """INSERT INTO restaurants (id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band)
               VALUES (%(id)s, %(name)s, %(city)s, %(cuisine)s, %(description)s, %(lat)s, %(lng)s, %(rating)s,
                       %(open_hours)s, %(is_open)s, %(price_band)s)
               ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, city = EXCLUDED.city, cuisine = EXCLUDED.cuisine,
                 description = EXCLUDED.description, lat = EXCLUDED.lat, lng = EXCLUDED.lng, rating = EXCLUDED.rating,
                 open_hours = EXCLUDED.open_hours, is_open = EXCLUDED.is_open, price_band = EXCLUDED.price_band""",
            restaurants,
        )
        cur.executemany(
            """INSERT INTO dishes (id, restaurant_id, name, veg_type, jain_friendly, spice_level, allergens, price, prep_minutes, rating)
               VALUES (%(id)s, %(restaurant_id)s, %(name)s, %(veg_type)s, %(jain_friendly)s, %(spice_level)s, %(allergens)s,
                       %(price)s, %(prep_minutes)s, %(rating)s)
               ON CONFLICT (id) DO UPDATE SET restaurant_id = EXCLUDED.restaurant_id, name = EXCLUDED.name,
                 veg_type = EXCLUDED.veg_type, jain_friendly = EXCLUDED.jain_friendly, spice_level = EXCLUDED.spice_level,
                 allergens = EXCLUDED.allergens, price = EXCLUDED.price, prep_minutes = EXCLUDED.prep_minutes,
                 rating = EXCLUDED.rating""",
            dishes,
        )
        cur.execute("SELECT (SELECT count(*) FROM restaurants) AS r, (SELECT count(*) FROM dishes) AS d")
        counts = cur.fetchone()
    assert (counts["r"], counts["d"]) == (len(restaurants), len(dishes)), counts
    print(f"seeded {counts['r']} restaurants, {counts['d']} dishes")


if __name__ == "__main__":
    seed()
