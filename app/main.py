"""The web app: REST routes for auth, profile and the Commerce API. Each route only reads the
request, finds the user from the bearer token and calls app.commerce or app.auth; the rules live
there. Contract: ARCHITECTURE.md. Interactive docs at /docs."""
from contextlib import asynccontextmanager
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app import auth, commerce
from app.mcp_server import mcp, mcp_app
from genie.web import router as genie_router


@asynccontextmanager
async def lifespan(app):
    # A mounted app's own startup does not run, so start the MCP session manager here.
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy", description="Commerce API, auth and the Twiggy MCP server at /mcp.", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)


@app.exception_handler(commerce.Refused)
def refused(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=404 if isinstance(exc, commerce.NotFound) else 409)


def profile_or_422(*fields):
    try:
        return auth.normalize_profile(*fields)
    except ValueError as exc:  # unknown diet or city, bad budget
        raise HTTPException(422, str(exc)) from None


def current_user(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    user = auth.user_for_token(creds.credentials if creds else None)
    if not user:
        raise HTTPException(401, "Missing or invalid bearer token.", headers={"WWW-Authenticate": "Bearer"})
    return user


User = Annotated[dict, Depends(current_user)]


class Profile(BaseModel):
    diet: str
    allergens: list[str] = []
    city: str
    budget: int | None = Field(None, gt=0)


class Signup(Profile):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    name: str = ""
    address: str = ""


class Login(BaseModel):
    email: str
    password: str


class ProfileUpdate(Profile):
    name: str | None = None
    address: str = ""


class Quantity(BaseModel):
    quantity: int = Field(ge=0, le=commerce.MAX_QUANTITY)


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_large_order: bool = False


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/api/eval/token")
def eval_token(p: Profile):
    """Brief contract: a fresh user with this profile, and its token (also the MCP bearer)."""
    return {"token": auth.create_user(profile_or_422(p.diet, p.allergens, p.city, p.budget))}


@app.post("/api/auth/signup")
def signup(s: Signup):
    profile = profile_or_422(s.diet, s.allergens, s.city, s.budget, s.address)
    try:
        return {"token": auth.create_user(profile, email=s.email, password=s.password, name=s.name)}
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "That email is already registered; log in instead.") from None


@app.post("/api/auth/login")
def login(body: Login):
    token = auth.login(body.email, body.password)
    if not token:
        raise HTTPException(401, "Wrong email or password.")
    return {"token": token}


@app.get("/api/me")
def me(user: User):
    return auth.public_profile(user)


@app.put("/api/me")
def update_me(p: ProfileUpdate, user: User):
    profile = profile_or_422(p.diet, p.allergens, p.city, p.budget, p.address or user["address"])
    return auth.public_profile(auth.update_profile(user, profile, p.name))


@app.get("/api/restaurants")
def search(user: User, query: str | None = None, cuisine: str | None = None, veg: bool | None = None,
           max_price: int | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None,
           min_spice: int | None = None, max_spice: int | None = None, limit: int = 10):
    return commerce.search_restaurants(user, query, cuisine, veg, max_price, min_rating, max_eta_minutes,
                                       min_spice, max_spice, limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: User):
    return commerce.get_menu(user, restaurant_id)


@app.get("/api/cart")
def cart(user: User):
    return commerce.view_cart(user)


@app.put("/api/cart/{dish_id}")
def set_line(dish_id: str, body: Quantity, user: User):
    return commerce.add_to_cart(user, dish_id, body.quantity)


@app.post("/api/orders/preview")
def preview(user: User):
    return commerce.preview_order(user)


@app.post("/api/orders")
def place(body: PlaceOrder, user: User):
    return commerce.place_order(user, body.confirmation_id, body.confirm_large_order)


@app.get("/api/orders")
def orders(user: User):
    return commerce.list_orders(user)


@app.get("/api/orders/{order_id}")
def track(order_id: str, user: User):
    return commerce.track_order(user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, user: User):
    return commerce.cancel_order(user, order_id)


app.include_router(genie_router)  # Genie's page at / and its chat API

# Last, so every route above matches first; mcp_app serves /mcp.
app.mount("/", mcp_app)
