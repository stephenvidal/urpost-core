from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy import Engine

from .api import auth, calendar, content, library, people
from .config import Settings
from .db import init_db, make_engine, make_session_factory


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = engine or make_engine(settings)
    init_db(engine)
    app = FastAPI(title="urPost Core")
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    for module in (auth, people, library, content, calendar):
        app.include_router(module.router)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    return app
