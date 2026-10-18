from __future__ import annotations

import uvicorn

from .config import Settings


def main() -> None:
    settings = Settings()
    from .app import create_app

    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)
