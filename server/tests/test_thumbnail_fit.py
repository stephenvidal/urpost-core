import base64
import hashlib
import random
from io import BytesIO

import httpx
from PIL import Image

from test_library import _send
from test_images import KEY
from urpostcore.thumbnail_fit import convert


def photo(mode):
    buf = BytesIO()
    Image.frombytes(mode, (1280, 720), random.Random(8).randbytes(1280 * 720 * len(mode))).save(buf, "PNG")
    assert buf.tell() > 2_000_000
    return buf.getvalue()


def test_generated_and_resumable_photos_are_ready_to_attach(owner, app):
    raw = photo("RGB")
    uid = _send(owner, raw, 900000, filename="photo.png", content_type="image/png", kind="image")
    upload = owner.post(f"/api/library/uploads/{uid}/finish").json()
    owner.put("/api/studio/images", json={"api_key": KEY})
    app.state.image_transport = httpx.MockTransport(lambda req: httpx.Response(200, json={
        "data": [{"b64_json": base64.b64encode(raw).decode()}]}))
    result = owner.post("/api/studio/images/generate", json={"prompt": "Patterned wallpaper"}).json()
    generated = result["items"][0]
    assert generated["generated"] and result["used"] == 1
    for version, item in enumerate([upload, generated]):
        data = owner.get(f"/api/library/{item['id']}/file").content
        assert item["content_type"] == "image/jpeg" and item["filename"].endswith(".jpg")
        assert len(data) == item["size"] < 2_000_000
        assert hashlib.sha256(data).hexdigest() == item["sha256"]
        with Image.open(BytesIO(data)) as im:
            assert im.size == (1280, 720)
            im.load()
        assert owner.put("/api/thumbnail-settings", json={
            "upcoming_thumbnail_id": item["id"], "expected_version": version}).status_code == 200


def test_alpha_survives_and_small_files_are_not_reencoded():
    data, mime = convert(photo("RGBA"), "image/png")
    assert mime == "image/png" and len(data) < 2_000_000
    with Image.open(BytesIO(data)) as im:
        assert im.mode == "RGBA" and im.width * 9 == im.height * 16
        im.load()
    assert convert(data, mime)[0] == data
