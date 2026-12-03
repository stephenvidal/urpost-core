"""Batch 3: thumbnail series tags and "used on", learning the voice from edits, and reach numbers."""
import io
import json
from datetime import timedelta

from PIL import Image

from conftest import add_person, needs_ffmpeg, signed_in
from test_comments import go_live
from urpostcore import brand, comments
from urpostcore.models import Broadcast, ContentItem, Organization, ReachStat, Revision, now as utcnow


def jpeg(w=1280, h=720) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), (20, 40, 90)).save(b, "JPEG")
    return b.getvalue()


def make_design(c, name="Sunday look", series_id=None):
    doc = {"w": 1280, "h": 720, "bg": {"color": "#112233"}, "layers": [{"id": "t", "type": "text", "text": "Hi", "slot": "title"}]}
    data = {"name": name, "doc": json.dumps(doc)}
    if series_id:
        data["series_id"] = str(series_id)
    r = c.post("/api/designs", data=data, files={"file": ("d.jpg", jpeg(), "image/jpeg")})
    assert r.status_code == 201, r.text
    return r.json()


def make_series(c, name="Sunday Service"):
    r = c.post("/api/series", json={"name": name, "weekday": 6, "time": "10:00", "destinations": []})
    assert r.status_code in (200, 201), r.text
    return r.json()


# ---- Thumbnails: series tags and "used on" ---------------------------------------------------------------------
def test_a_thumbnail_takes_a_schedule_and_tags_and_says_where_it_is_used(owner):
    s = make_series(owner)
    d = make_design(owner, series_id=s["id"])
    assert d["series_id"] == s["id"] and d["tags"] == []
    r = owner.patch(f"/api/designs/{d['id']}", json={"tags": ["Advent", " advent ", "Speaker", ""], "name": "Advent speaker"})
    assert r.status_code == 200, r.text
    assert r.json()["tags"] == ["Advent", "Speaker"] and r.json()["name"] == "Advent speaker" and r.json()["used_on"] == []
    assert owner.patch(f"/api/designs/{d['id']}", json={"series_id": 9999}).status_code == 422
    assert owner.patch(f"/api/designs/{d['id']}", json={"series_id": None}).json()["series_id"] is None

    # a post uses it as its thumbnail: "used on" names the post
    item = owner.post("/api/content", json={"kind": "broadcast", "title": "Walking in the Spirit", "body": "Join us"}).json()
    r = owner.put(f"/api/content/{item['id']}/covers", json={"expected_rev": 1, "upcoming_mode": "custom", "upcoming_thumbnail_id": d["media_id"]})
    assert r.status_code == 200, r.text
    row = next(x for x in owner.get("/api/designs").json() if x["id"] == d["id"])
    assert [u["title"] for u in row["used_on"]] == ["Walking in the Spirit"] and row["used_on"][0]["at"] is None

    # changing the design keeps the old picture for the post, and "used on" still finds it
    doc = {"w": 1280, "h": 720, "bg": {"color": "#000000"}, "layers": []}
    r = owner.put(f"/api/designs/{d['id']}", data={"name": "Advent speaker", "doc": json.dumps(doc), "version": str(row["version"])},
                  files={"file": ("d.jpg", jpeg(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["kept_previous"] is True
    assert owner.get(f"/api/designs/{d['id']}").json()["used_on"][0]["content_id"] == item["id"]


def test_tagging_needs_library_write(owner, app):
    d = make_design(owner)
    add_person(owner, "viewer@example.org", "viewer")
    v = signed_in(app, "viewer@example.org")
    assert v.patch(f"/api/designs/{d['id']}", json={"tags": ["x"]}).status_code == 403
    assert v.get("/api/designs").status_code == 200


# ---- Learning from edits ---------------------------------------------------------------------------------------
AI_TEXT = "Friends, what an EPIC service today guys!! 🙏 Bishop Curtis opened Romans 8 and showed how the Spirit leads us. Come back next week and bring someone with you! #RORE #Sunday"
MINE = "Bishop Curtis opened Romans 8: the Spirit leads us step by step."


def ai_draft(app, body=AI_TEXT, edit: str | None = MINE) -> int:
    """A post the AI drafts add-on wrote (revision 1), and optionally a person's edit of it (revision 2)."""
    with app.state.session_factory() as db:
        o = db.query(Organization).first()
        c = ContentItem(org_id=o.id, kind="post", title="Clip caption")
        db.add(c)
        db.flush()
        db.add(Revision(org_id=o.id, content_id=c.id, rev=1, body=body, author_kind="addon"))
        if edit is not None:
            db.add(Revision(org_id=o.id, content_id=c.id, rev=2, body=edit, author_kind="user"))
        db.commit()
        return c.id


def test_an_edit_offers_what_it_noticed_and_only_the_draft_changes(owner, app):
    cid = ai_draft(app)
    got = owner.get(f"/api/brand/learn/{cid}").json()
    ids = [s["id"] for s in got["suggestions"]]
    assert ids[:4] == ["shorter", "no_emoji", "no_hashtags", "calmer"] and "example" in ids
    assert "avoid:epic" in ids  # a word taken out that isn't a common one
    assert all(not i.startswith("avoid:friends") for i in ids)  # common words are never offered
    shorter = next(s for s in got["suggestions"] if s["id"] == "shorter")
    assert shorter["label"] == "Keep posts short"

    r = owner.post(f"/api/brand/learn/{cid}", json={"ids": ["shorter", "no_emoji", "avoid:epic", "example", "made-up"], "platform": "facebook"})
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["approved"] is None and st["draft"] is not None  # only a draft: an Admin approves it
    d = st["draft"]["data"]
    assert d["tone"]["detail"] == 1 and d["emoji"] == "none" and "EPIC" in d["avoid_words"]
    assert d["learned"] == ["Keep posts short: one or two sentences"]
    assert d["examples"][-1] == {"platform": "facebook", "text": MINE}
    assert "Learned from our own edits: Keep posts short" in st["preview"]
    # asked once per edit: the offer is gone now
    assert owner.get(f"/api/brand/learn/{cid}").json() == {"suggestions": [], "done": True, "can": True}


def test_nothing_to_learn_without_an_ai_draft_and_a_change(owner, app):
    same = ai_draft(app, edit=None)
    assert owner.get(f"/api/brand/learn/{same}").json()["suggestions"] == []
    assert owner.post(f"/api/brand/learn/{same}/dismiss").status_code == 404
    mine = owner.post("/api/content", json={"kind": "post", "title": "Mine", "body": "Hello"}).json()
    assert owner.get(f"/api/brand/learn/{mine['id']}").json()["suggestions"] == []
    assert owner.post(f"/api/brand/learn/{mine['id']}", json={"ids": ["shorter"]}).status_code == 422


def test_not_now_hides_the_offer_until_the_next_edit(owner, app):
    cid = ai_draft(app)
    assert owner.post(f"/api/brand/learn/{cid}/dismiss").status_code == 200
    assert owner.get(f"/api/brand/learn/{cid}").json()["done"] is True
    with app.state.session_factory() as db:
        o = db.get(ContentItem, cid)
        db.add(Revision(org_id=o.org_id, content_id=cid, rev=3, body="Shorter still.", author_kind="user"))
        db.commit()
    assert owner.get(f"/api/brand/learn/{cid}").json()["suggestions"]  # a new edit asks again


def test_thumbs_down_keeps_the_words_and_why_in_the_draft(owner, app):
    cid = ai_draft(app, edit=None)
    r = owner.post("/api/brand/not-like-us", json={"content_id": cid, "reasons": ["hype", "casual", "nonsense"], "note": "We never say guys"})
    assert r.status_code == 200, r.text
    miss = r.json()["draft"]["data"]["not_like_us"]
    assert miss == [{"platform": "", "text": AI_TEXT, "why": "too much hype, too casual, We never say guys"}]
    assert "Not our voice, don't write like this (too much hype" in r.json()["preview"]
    # again for the same words replaces, never duplicates
    again = owner.post("/api/brand/not-like-us", json={"content_id": cid, "reasons": ["long"]}).json()["draft"]["data"]["not_like_us"]
    assert len(again) == 1 and again[0]["why"] == "too long"
    mine = owner.post("/api/content", json={"kind": "post", "title": "Mine", "body": "Hello"}).json()
    assert owner.post("/api/brand/not-like-us", json={"content_id": mine["id"]}).status_code == 422


def test_learning_needs_brand_write_and_never_approves(owner, app):
    cid = ai_draft(app)
    add_person(owner, "contrib@example.org", "contributor")
    c = signed_in(app, "contrib@example.org")
    assert c.get(f"/api/brand/learn/{cid}").json()["can"] is False
    assert c.post(f"/api/brand/learn/{cid}", json={"ids": ["shorter"]}).status_code == 403
    assert c.post("/api/brand/not-like-us", json={"content_id": cid}).status_code == 403


def test_old_brand_versions_read_with_the_new_fields():
    d = brand.clean({"name": "RORE"})
    assert d.learned == [] and d.not_like_us == []
    assert len(brand.clean({"not_like_us": [{"text": str(i)} for i in range(10)]}).not_like_us) == brand.MAX_MISSES


# ---- Reach -----------------------------------------------------------------------------------------------------
class FakeReach:
    def __init__(self):
        self.yt = 0
        self.viewers = 40
        self.fail = False

    def token(self, secrets):
        return "at"

    def stats(self, token, vid):
        self.yt += 1
        if self.fail:
            raise RuntimeError("YouTube videos: 500 backend error")
        return {"live_now": self.viewers, "views": 300 + self.yt, "likes": 12, "comments": 4}


@needs_ffmpeg
def test_reach_reads_viewers_while_live_then_the_replay_four_times(live, short_video):
    e = go_live(live, short_video)
    rd = live.app.state.reach
    f = FakeReach()
    rd.yt_token, rd.yt_stats = f.token, f.stats
    rd.tick()
    rd.tick()  # not again within the minute
    assert f.yt == 1
    room = live.get("/api/live").json()["broadcast"]
    assert room["destinations"][0]["viewers"] == 40 and room["destinations"][0]["peak_viewers"] == 40
    rd._next_live.clear()
    f.viewers = 65
    rd.tick()
    rd._next_live.clear()
    f.viewers = 50
    rd.tick()
    r = live.get(f"/api/reach/entry/{e['id']}").json()
    assert r["totals"]["live_now"] == 50 and r["totals"]["peak_live"] == 65 and r["channels"][0]["views"] == 303
    with live.app.state.session_factory() as db:
        assert comments.units_used(db, 1) == 3  # one unit a read, on the same ledger as live comments

    # it ends: replay reads 15 min, 1, 3 and 7 days after, then stops
    end = utcnow()
    with live.app.state.session_factory() as db:
        b = db.get(Broadcast, e["bid"])
        b.status, b.ended_at = "completed", end
        db.commit()
    rd.tick(now=end + timedelta(minutes=5))
    assert f.yt == 3
    for step, at in enumerate([timedelta(minutes=16), timedelta(days=1, minutes=1), timedelta(days=3, minutes=1), timedelta(days=7, minutes=1)]):
        rd.tick(now=end + at)
        rd.tick(now=end + at)
        assert f.yt == 4 + step
    rd.tick(now=end + timedelta(days=7, hours=5))
    assert f.yt == 7
    r = live.get(f"/api/reach/entry/{e['id']}").json()
    assert r["totals"]["live_now"] is None and r["totals"]["peak_live"] == 65 and r["totals"]["views"] == 307
    assert r["channels"][0]["next_read_at"] is None
    last = live.get("/api/reach/last").json()
    assert last["last"]["entry_id"] == e["id"] and last["last"]["title"] == "Sunday" and last["change"] is None


@needs_ffmpeg
def test_a_failed_read_keeps_the_numbers_and_never_loops(live, short_video):
    e = go_live(live, short_video)
    rd = live.app.state.reach
    f = FakeReach()
    rd.yt_token, rd.yt_stats = f.token, f.stats
    rd.tick()
    end = utcnow()
    with live.app.state.session_factory() as db:
        b = db.get(Broadcast, e["bid"])
        b.status, b.ended_at = "completed", end
        db.commit()
    f.fail = True
    rd.tick(now=end + timedelta(minutes=20))
    rd.tick(now=end + timedelta(minutes=21))
    assert f.yt == 2  # one try at that step, not a loop
    ch = live.get(f"/api/reach/entry/{e['id']}").json()["channels"][0]
    assert ch["peak_live"] == 40 and ch["views"] == 301 and "500" in ch["error"]
    with live.app.state.session_factory() as db:
        assert db.query(ReachStat).one().reads == 1


@needs_ffmpeg
def test_reach_stops_at_the_daily_youtube_allowance(live, short_video):
    go_live(live, short_video)
    rd = live.app.state.reach
    f = FakeReach()
    rd.yt_token, rd.yt_stats = f.token, f.stats
    with live.app.state.session_factory() as db:
        comments.add_units(db, 1, comments.DAILY_UNITS)
        db.commit()
    rd.tick()
    assert f.yt == 0


def test_platform_reach_calls_read_the_right_fields():
    import httpx

    from urpostcore.broadcast import facebook, youtube
    from urpostcore.platforms import http

    seen = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.path, dict(req.url.params)))
        if req.url.path.endswith("/videos"):
            return httpx.Response(200, json={"items": [{"statistics": {"viewCount": "120", "likeCount": "9"},
                                                        "liveStreamingDetails": {"concurrentViewers": "31"}}]})
        if req.url.path.endswith("/live-1"):
            return httpx.Response(200, json={"live_views": 17, "status": "LIVE", "video": {"id": "v-9"},
                                             "comments": {"summary": {"total_count": 5}}, "reactions": {"summary": {"total_count": 22}}})
        if req.url.path.endswith("/v-9/video_insights"):
            return httpx.Response(200, json={"data": [{"name": "total_video_views", "values": [{"value": 410}]}]})
        raise AssertionError(req.url)

    http.set_transport(httpx.MockTransport(handle))
    try:
        assert youtube.video_stats("t", "yt-1") == {"live_now": 31, "views": 120, "likes": 9, "comments": None}
        assert facebook.live_stats("live-1", "p") == {"live_now": 17, "video_id": "v-9", "comments": 5, "likes": 22}
        assert facebook.video_views("v-9", "p") == 410
    finally:
        http.set_transport(None)
    assert seen[0][1]["part"] == "statistics,liveStreamingDetails" and seen[2][1]["metric"] == "total_video_views"
