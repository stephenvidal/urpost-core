from fastapi.testclient import TestClient

from urpostcore.app import create_app
from urpostcore.config import Settings
from urpostcore.db import make_memory_engine


def web_app(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets" / "a.js").write_text("x")
    (tmp_path / "secret.txt").write_text("nope")
    return TestClient(create_app(Settings(_env_file=None, data_dir=tmp_path / "d", web_dir=dist, publisher=False), engine=make_memory_engine()))


def test_serves_app_assets_and_falls_back_to_index(tmp_path):
    c = web_app(tmp_path)
    assert c.get("/").text == "<html>app</html>"
    assert c.get("/assets/a.js").text == "x"
    assert c.get("/calendar").text == "<html>app</html>"


def test_the_page_is_revalidated_and_hashed_assets_are_cached(tmp_path):
    c = web_app(tmp_path)
    assert c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/calendar").headers["cache-control"] == "no-cache"
    assert "immutable" in c.get("/assets/a.js").headers["cache-control"]


def test_api_stays_api_and_files_outside_the_app_stay_private(tmp_path):
    c = web_app(tmp_path)
    assert c.get("/api/health").json() == {"ok": True, "build": "dev", "environment": "production"}
    assert c.get("/api/nothing").status_code == 404
    assert c.get("/..%2fsecret.txt").text == "<html>app</html>"
    assert c.get("/%2e%2e/secret.txt").text == "<html>app</html>"
