from __future__ import annotations

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import Engine

from .alerts import Alerter
from .backup import Backups
from .api import creative, operations, teaching, insights, billing, pilot, team_work, workspace
from .api import blackouts as blackouts_api, cinematic as cinematic_api, program as program_api, proofread as proofread_api, appearance as appearance_api, church as church_api, activity, addons, getstarted, ask, alerts, auth, bin as bin_api, brand, broadcasts, calendar, channels, connect, content, cutover as cutover_api, designs, live as live_api, heartbeat as heartbeat_api, limits as limits_api, offsite as offsite_api, planb as planb_api, studio, images as images_api, library, people, player, postplan as postplan_api, postai as postai_api, public, reach as reach_api, recording as recording_api, series, services as services_api, share as share_api, storage as storage_api, streambox as streambox_api, thumbnail_settings
from .config import Settings
from .crypto import SecretBox
from .db import init_db, make_engine, make_session_factory
from . import approved_program, services as services_mod, share, writing
from .broadcast.engine import Broadcaster
from .publisher import Publisher
from .offload import OffloadRunner
from .cinematic import CinematicRunner
from . import offsite, r2
from .comments import CommentReader
from .limits import LimitsWatcher
from .logins import LoginWatcher
from .reach import ReachReader
from .series import SeriesRunner
from .streambox import StreamboxWatcher
from .videolink import VideoLinker


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = engine or make_engine(settings)
    init_db(engine)
    factory = make_session_factory(engine)
    with factory() as db:  # Phase 2: a `services` row for every live service (idempotent)
        services_mod.backfill(db)
        approved_program.backfill(db, settings)
        share.backfill(db)
        writing.reconcile(db)
    box = SecretBox(settings.key_file, settings.secret_key)
    from . import preview_repair
    with factory() as db:
        preview_repair.run(db, settings, box)
    publisher = Publisher(settings, factory, box)
    broadcaster = Broadcaster(settings, factory, box)
    alerter = Alerter(settings, factory, box)
    backups = Backups(settings, after=lambda zp: offsite.run_all(settings, factory, box, zp, transport=getattr(app.state, "r2_transport", None)))
    series_runner = SeriesRunner(factory, broadcaster)
    offloader = OffloadRunner(settings, factory)
    cinematic_runner = CinematicRunner(settings, factory)
    video_linker = VideoLinker(factory)
    comment_reader = CommentReader(settings, factory, box)
    login_watcher = LoginWatcher(factory, box)
    reach_reader = ReachReader(factory, box)
    limits_watcher = LimitsWatcher(settings, factory, box, transport_for=lambda: getattr(app.state, "r2_transport", None))
    streambox_watcher = StreamboxWatcher(settings, factory, r2_for=lambda db, org_id: r2.client(settings, db, box, org_id))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.publisher:
            threading.Thread(target=publisher.run_forever, name="urpost-publisher", daemon=True).start()
            threading.Thread(target=broadcaster.run_forever, name="urpost-broadcaster", daemon=True).start()
            threading.Thread(target=alerter.run_forever, name="urpost-alerts", daemon=True).start()
            threading.Thread(target=backups.run_forever, name="urpost-backups", daemon=True).start()
            threading.Thread(target=series_runner.run_forever, name="urpost-series", daemon=True).start()
            threading.Thread(target=offloader.run_forever, name="urpost-offload", daemon=True).start()
            threading.Thread(target=cinematic_runner.run_forever, name="urpost-cinematic", daemon=True).start()
            threading.Thread(target=video_linker.run_forever, name="urpost-videolink", daemon=True).start()
            threading.Thread(target=streambox_watcher.run_forever, name="urpost-streambox", daemon=True).start()
            threading.Thread(target=comment_reader.run_forever, name="urpost-comments", daemon=True).start()
            threading.Thread(target=limits_watcher.run_forever, name="urpost-limits", daemon=True).start()
            threading.Thread(target=login_watcher.run_forever, name="urpost-logins", daemon=True).start()
            threading.Thread(target=reach_reader.run_forever, name="urpost-reach", daemon=True).start()
        yield
        publisher.stop()
        broadcaster.stop_clock()
        alerter.stop()
        backups.stop()
        series_runner.stop()
        offloader.stop()
        cinematic_runner.stop()
        video_linker.stop()
        streambox_watcher.stop()
        comment_reader.stop()
        limits_watcher.stop()
        login_watcher.stop()
        reach_reader.stop()

    app = FastAPI(title="urPost Core", lifespan=lifespan)
    app.state.settings, app.state.engine, app.state.session_factory = settings, engine, factory
    app.state.restore_lock = threading.Lock()
    app.state.audio_lock = threading.Lock()
    app.state.signal_lock = threading.Lock()
    app.state.box, app.state.publisher, app.state.broadcaster = box, publisher, broadcaster
    app.state.alerter, app.state.streambox = alerter, streambox_watcher
    app.state.comments = comment_reader
    app.state.cinematic = cinematic_runner
    app.state.limits = limits_watcher
    app.state.reach = reach_reader
    for module in (creative, operations, teaching, insights, billing, pilot, workspace, team_work, blackouts_api, cinematic_api, program_api, proofread_api, appearance_api, church_api, bin_api, activity, getstarted, ask, auth, people, library, content, calendar, channels, cutover_api, broadcasts, live_api, heartbeat_api, limits_api, offsite_api, planb_api, connect, public, addons, brand, alerts, designs, studio, images_api, player, postplan_api, postai_api, reach_api, recording_api, series, services_api, share_api, storage_api, streambox_api, thumbnail_settings):
        app.include_router(module.router)

    @app.get("/api/health")
    def health():
        # The deploy timer checks `build` against the commit it just switched to (deploy/vps/autodeploy.sh smoke).
        return {"ok": True, "build": settings.build, "environment": settings.environment}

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
            if path.startswith("assets/"):  # Vite names these by content hash, so they never change
                return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"})
            return FileResponse(target)
        # Always asked again: a page cached from before a deploy names asset files the new image doesn't have.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
