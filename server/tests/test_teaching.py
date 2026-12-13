from email import message_from_bytes
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient

from conftest import needs_ffmpeg
from test_cinematic import transcript
from test_creative import LINES

ROOT = "/teaching/rore"


def prepare(owner, video):
    m = owner.post("/api/library", files={"file": ("lesson.mp4", video.read_bytes(), "video/mp4")},
                   data={"kind": "recording", "title": "A service"}).json()["id"]
    transcript(owner, m, [{"start": i*2, "end": i*2+1.9, "text": text} for i, text in enumerate(LINES)])
    cid = owner.post("/api/content", json={"media_id": m, "kind": "broadcast", "title": "<script>Test</script>"}).json()["id"]
    assert owner.post(f"/api/content/{cid}/revisions/1/approve").status_code == 200
    api = f"/api/teaching/{cid}"
    row = owner.get(api + "/preview?rev=1")
    assert row.status_code == 200, row.text
    return cid, api, {"rev": 1, "fingerprint": row.json()["fingerprint"]}


@needs_ffmpeg
def test_search_caption_feed_ranges_and_withdrawal(owner, app, long_video):
    app.state.settings.public_url = "https://our.example"
    public = TestClient(app)
    cid, api, pin = prepare(owner, long_video)
    assert public.get(ROOT).status_code == 404
    assert owner.post(api+"/audio", json=pin).status_code == 202
    release = {**pin, "publish_full": True, "topics": ["Welcome"], "audio": True}
    assert owner.post(api + "/release", json={**release, "fingerprint": "0"*64}).status_code == 409
    result = owner.post(api + "/release", json=release)
    assert result.status_code == 201, result.text
    path = result.json()["path"]
    assert path + "?t=2" in public.get(ROOT + "?q=Luke").text
    assert "<script>Test</script>" not in public.get(path).text
    assert "Luke 14" in public.get(path + "/captions.vtt").text
    assert public.get(path + "/recording", headers={"Range": "bytes=0-20"}).status_code == 206
    assert public.get(path + "/episode.mp3").content.startswith(b"ID3")
    xml = ET.fromstring(public.get(ROOT + "/feed.xml").content)
    assert xml.find(".//enclosure").attrib["url"] == "https://our.example" + path + "/episode.mp3"
    assert owner.delete("/api/teaching/releases/" + result.json()["key"]).status_code == 200
    for url in [ROOT, path, path + "/recording", path + "/captions.srt", path + "/episode.mp3", ROOT + "/feed.xml"]:
        assert public.get(url).status_code == 404


@needs_ffmpeg
def test_new_hide_seals_existing_release_and_approved_email_only(owner, app, long_video):
    cid, api, pin = prepare(owner, long_video)
    studio = "/api/creative/" + str(cid)
    data = owner.get(studio).json()
    letter = owner.post(studio + "/draft", json={**pin, "fingerprint": data["source"]["fingerprint"],
                                               "kind": "newsletter", "first": 0, "last": 1}).json()["content_id"]
    eml = f"/api/teaching/letters/{letter}/1.eml"
    assert owner.get(eml).status_code == 409
    owner.post(f"/api/content/{letter}/revisions/1/approve")
    draft = message_from_bytes(owner.get(eml).content)
    assert draft["X-Unsent"] == "1" and draft["To"] is None
    path = owner.post(api + "/release", json={**pin, "publish_full": True}).json()["path"]
    assert owner.post(f"/api/services/{cid}/hides", json={"start_s": 1, "end_s": 3, "note": "privacy"}).status_code == 201
    for route in [path, path + "/recording", path + "/captions.vtt", ROOT + "?q=Luke"]:
        assert TestClient(app).get(route).status_code == 404
    assert owner.get(eml).status_code == 409
