import hashlib
import runpy
from pathlib import Path

import pytest

from test_thumbnail_fit import photo
from urpostcore.models import MediaItem
from urpostcore.scope import Scope
from urpostcore.storage import media_path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/thumbnail_copies.py"


def test_manual_fit_dry_run_apply_and_repeat(live, live_app):
    run = runpy.run_path(str(SCRIPT))["run"]
    settings, engine = live_app.state.settings, live_app.state.engine
    data = photo("RGB")
    with live_app.state.session_factory() as db:
        sc = Scope(db, 1)
        for i in range(2):
            item = sc.add(MediaItem(kind="image", title="Test", filename="test.png", content_type="image/png",
                                    size=len(data), generated=True, alt="Alt", sha256=hashlib.sha256(data).hexdigest()))
            f = media_path(settings.media_dir, item)
            f.parent.mkdir(parents=True, exist_ok=True)
            if i == 0:
                f.write_bytes(data)
                original = f
        db.commit()
    first = run(engine, settings)
    assert first["ready"] == first["skipped"] == 1 and first["created"] == 0
    assert len(live.get("/api/library").json()) == 2
    assert run(engine, settings, True)["created"] == 1
    repeat = run(engine, settings, True)
    assert repeat["existing"] == 1 and not repeat["created"]
    items = live.get("/api/library").json()
    assert len(items) == 3 and original.read_bytes() == data
    copy = next(x for x in items if x["title"].startswith("Thumbnail"))
    assert copy["generated"] and copy["alt"] == "Alt" and copy["size"] < 2_000_000
    assert live.put("/api/thumbnail-settings", json={"upcoming_thumbnail_id": copy["id"], "expected_version": 0}).status_code == 200


def test_manual_fit_refuses_multiple_churches(live, live_app):
    from urpostcore.models import Organization
    with live_app.state.session_factory() as db:
        db.add(Organization(slug="another", name="Other"))
        db.commit()
    with pytest.raises(SystemExit, match="single church"):
        runpy.run_path(str(SCRIPT))["run"](live_app.state.engine, live_app.state.settings, True)
