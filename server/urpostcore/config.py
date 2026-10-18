from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="URPOST_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    secure_cookies: bool = False
    session_days: int = 30
    # The built web app. Docker builds it into the image; from a checkout it is ../web/dist.
    web_dir: Path | None = None

    @property
    def web_root(self) -> Path:
        return self.web_dir or Path(__file__).resolve().parents[2] / "web" / "dist"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "core.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"
