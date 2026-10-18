from __future__ import annotations

import uvicorn

from .config import Settings


def main() -> None:
    settings = Settings()
    from .app import create_app

    uvicorn.run(create_app(settings), host="127.0.0.1", port=8200)
