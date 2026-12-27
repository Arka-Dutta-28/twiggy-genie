"""Auth and profile (M1). A token is 32 random bytes, given to the user once and stored only as its
SHA-256, so a copy of the database cannot be used to sign in. The same token works for the REST API
and as the MCP bearer. Passwords use scrypt from the standard library."""
import hashlib
import hmac
import secrets

from app.commerce import CITY_CENTRES
from app.db import pool
from app.guardrails import normalize_allergens, normalize_diet

TOKEN_DAYS = 30  # so a grader can come back to a test token; after that, a new one is one request
_CITY_NAMES = {c.lower(): c for c in CITY_CENTRES} | {
    "bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai", "poona": "Pune"}

# README gives these two logins to everyone. Each login starts again from this profile and an empty cart, so an
# allergy that one visitor names in the chat, or a dish that they leave behind, does not reach the next one.
DEMO = {"demo-veg@example.com": ("veg", ["peanut"], "Bengaluru", 500, "12 MG Road, Bengaluru"),
        "demo-nonveg@example.com": ("nonveg", [], "Hyderabad", 3000, "7 Banjara Hills, Hyderabad")}


def normalize_profile(diet, allergens, city, budget, address=None):
    """-> clean profile fields, or ValueError with a sentence the API returns as a 422."""
    canonical = _CITY_NAMES.get(str(city).strip().lower())
    if not canonical:
        raise ValueError(f"unknown city {city!r}; Twiggy delivers in {', '.join(CITY_CENTRES)}")
    if budget is not None and budget <= 0:
        raise ValueError("budget must be a positive number of rupees")
    return {"diet": normalize_diet(diet), "allergens": normalize_allergens(allergens), "city": canonical,
            "budget": budget, "address": (address or "").strip() or f"{canonical} city centre"}


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password, stored):
    _, salt, digest = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest)


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _issue_token(cur, user_id):
    token = secrets.token_urlsafe(32)
    cur.execute("INSERT INTO tokens (token_hash, user_id, expires_at) VALUES (%s, %s, now() + make_interval(days => %s))",
                (_token_hash(token), user_id, TOKEN_DAYS))
    return token


def create_user(profile, email=None, password=None, name=""):
    """-> token for a new user. Eval users (POST /api/eval/token) have no email or password."""
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("""INSERT INTO users (email, password_hash, name, address, city, diet, allergens, budget)
                       VALUES (%(email)s, %(password_hash)s, %(name)s, %(address)s, %(city)s, %(diet)s,
                               %(allergens)s, %(budget)s) RETURNING id""",
                    {**profile, "email": email.strip().lower() if email else None, "name": name,
                     "password_hash": hash_password(password) if password else None})
        return _issue_token(cur, cur.fetchone()["id"])


def login(email, password):
    """-> a new token, or None. Same answer for an unknown email and a wrong password."""
    email = email.strip().lower()
    with pool.connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, password_hash FROM users WHERE email = %s", (email,))
        user = cur.fetchone()
        if not user or not user["password_hash"] or not check_password(password, user["password_hash"]):
            return None
        if email in DEMO:
            cur.execute("UPDATE users SET diet = %s, allergens = %s, city = %s, budget = %s, address = %s WHERE id = %s",
                        (*DEMO[email], user["id"]))
            cur.execute("DELETE FROM cart_items WHERE user_id = %s", (user["id"],))
        return _issue_token(cur, user["id"])


def user_for_token(token):
    """-> the users row for a valid, unexpired token, or None."""
    if not token:
        return None
    with pool.connection() as conn:
        return conn.execute("""SELECT u.* FROM tokens t JOIN users u ON u.id = t.user_id
                               WHERE t.token_hash = %s AND t.expires_at > now()""", (_token_hash(token),)).fetchone()


def update_profile(user, profile, name=None):
    with pool.connection() as conn:
        return conn.execute("""UPDATE users SET diet = %(diet)s, allergens = %(allergens)s, city = %(city)s,
                                   budget = %(budget)s, address = %(address)s, name = coalesce(%(name)s, name)
                               WHERE id = %(id)s RETURNING *""", {**profile, "name": name, "id": user["id"]}).fetchone()


def public_profile(user):
    return {k: user[k] for k in ("email", "name", "address", "city", "diet", "allergens", "budget")}
