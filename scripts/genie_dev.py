"""Run the whole app with Genie's page before lead adds the router to app/main.py.
    PUBLIC_URL=http://127.0.0.1:8078 .venv/bin/uvicorn scripts.genie_dev:app --port 8078
Delete this file once app/main.py includes genie.web.router."""
from fastapi import FastAPI

from app.main import app as twiggy, lifespan
from genie.web import router

app = FastAPI(lifespan=lifespan)  # a mounted app's own lifespan does not run
app.include_router(router)
app.mount("/", twiggy)
