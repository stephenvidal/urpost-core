from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="URPOST_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    host: str = "127.0.0.1"  # the Docker image sets 0.0.0.0
    port: int = 8200
    secure_cookies: bool = False
    public_url: str | None = None  # the address people reach this at; sign-in redirects are built from it
    session_days: int = 30
    # Which stack this is: "production" or "staging" (deploy/staging). Staging shows a ribbon on every page and its
    # /api/health says so, so nobody mistakes it for the church's app. `build` is the commit the image was made from.
    environment: str = "production"
    build: str = "dev"
    # Reverse proxies (IPs or CIDRs, comma-separated) whose CF-Connecting-IP / X-Forwarded-For headers name the real
    # visitor, e.g. the tunnel and front containers (172.16.0.0/12 covers Docker's private networks). Empty: trust none.
    trusted_proxies: str | None = None
    # A Viewer account may read (GET only) with HTTP Basic, for monitors that can't hold a cookie. Off by default.
    basic_viewer: bool = False
    secret_key: str | None = None  # else <data_dir>/secret.key is made on first run
    backup_every_h: int = 24  # the app makes a backup when the newest is older than this; 0 turns the schedule off
    backup_keep: int = 14
    publisher: bool = True  # the background clock that sends what is due; tests turn it off
    publish_tick_s: float = 15
    alert_tick_s: float = 5  # how often new events are turned into alerts
    late_hold_s: int = 2 * 3600  # an entry that missed its time by more than this is held, not sent
    # Live broadcasts. ffmpeg and ffprobe are found on PATH unless these name them.
    ffmpeg: str | None = None
    ffprobe: str | None = None
    youtube_backup_feed: bool = False  # a second push to YouTube's backup ingest; turn on only after a rehearsal
    start_grace_s: int = 15 * 60  # a broadcast that missed its start by more than this waits for a person
    prime_lead_s: int = 24 * 3600  # platform events are set up this long ahead
    disk_reserve_mb: int = 2048
    offload_days: int = 3  # a recording that aired is offered to the NAS add-on this many days after its broadcast ended
    offload_full_pct: int = 80  # at or over this much of the disk used, aired recordings move without waiting (0: never)
    upload_limit_mb: int = 4096  # the largest library file; an owner or admin can change it for their organization
    # Add-ons that ship with this server get their keys through files here, one folder per add-on (compose.yaml
    # mounts each add-on's own key volume at <dir>/<name>). Unset: they are connected by hand like any other.
    addon_keys_dir: Path | None = None
    # Streambox ingest (M2): MediaMTX records the church box's RTMP push; core polls its API and files the recording.
    # On when the recordings folder is set (compose.yaml sets it). The token is optional extra hardening.
    streambox_dir: Path | None = None  # where MediaMTX writes (the same volume, mounted read-write here)
    streambox_api: str = "http://mediamtx:9997"
    streambox_token: str | None = None  # optional: if set, MediaMTX must present it when it asks core whether a push may start
    streambox_host: str | None = None  # the public name of the RTMP address (a name saved in Settings › Streambox wins); else the host of URPOST_PUBLIC_URL
    streambox_grace_s: int = 60  # a push that has been gone this long has ended (a box reconnecting keeps its feed)
    streambox_tick_s: float = 5
    streambox_match_h: float = 2  # a feed belongs to the schedule whose time is within this of its start
    # The outside heartbeat check (M5): a token an outside service (a Cloudflare Worker) presents to /api/heartbeat.
    # A token made in Settings › Alerts works too; this is the fallback for people who prefer the env file.
    heartbeat_token: str | None = None
    # Picture generation (M4): fallback values; a key saved in Settings › AI providers › Pictures wins.
    image_api_key: str | None = None
    image_base_url: str | None = None
    image_model: str | None = None
    # Ask urPost's text AI (M4): fallback values; a key saved in Settings › AI providers › Writing wins.
    ai_provider: str | None = None  # anthropic | openai | compatible
    ai_api_key: str | None = None
    ai_base_url: str | None = None
    ai_model: str | None = None
    # Cloudflare R2 (a second copy of streambox recordings). Fallback values: a login saved in the app wins.
    r2_account_id: str | None = None
    r2_bucket: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_prefix: str = ""
    r2_budget_gb: float = 8.0  # recording copies are removed (deleted or on the NAS first) to keep the bucket under this
    r2_free_gb: float = 10.0  # Cloudflare R2's free storage; the Limits page measures the bucket against it
    # Optional controls for an isolated installation. Existing churches stay self-managed.
    setup_code: str | None = None
    installation_slug: str | None = None
    pilot_seats: int = 0  # 0 means no extra cap
    pilot_library_mb: int = 0
    billing_mode: str = "off"  # off | test | live
    stripe_key: str | None = None
    stripe_webhook_secret: str | None = None
    stripe_price: str | None = None
    team_seats: int = 0
    team_library_mb: int = 0
    # The built web app. Docker builds it into the image; from a checkout it is ../web/dist.
    web_dir: Path | None = None
    # Optional local KJV data in the same format used by the cinematic worker.
    scripture_file: Path | None = None

    @property
    def web_root(self) -> Path:
        return self.web_dir or Path(__file__).resolve().parents[2] / "web" / "dist"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "core.db"

    @property
    def key_file(self) -> Path:
        return self.data_dir / "secret.key"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def fonts_dir(self) -> Path:
        return self.data_dir / "fonts"
