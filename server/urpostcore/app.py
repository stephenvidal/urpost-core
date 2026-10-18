from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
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

    _serve_web(app, settings.web_root)
    return app


def _serve_web(app: FastAPI, root) -> None:  # noqa: ANN001
    """Serves the built web app from the same origin as the API. Skipped when it hasn't been built."""
    if not (root / "index.html").is_file():
        return
    root = root.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        target = (root / path).resolve()
        if path and target.is_file() and root in target.parents:
            return FileResponse(target)
        return FileResponse(root / "index.html")
