from test_postai import fake_ai, with_key

URL = "/api/designs/concepts"
BRIEF = {"title": "Faith", "direction": "Quiet", "size": "youtube"}
VALID = dict(name="Still", background="#111111", ink="#ffffff", accent="#ff00ff", font="anton",
             body="instrument", align="center", width=70, top=18, size=12, upper=True, shapes=[])


def test_concepts_cached_and_constrained(app, owner):
    with_key(owner)
    calls = []
    fake_ai(app, lambda *_: {"concepts": [dict(VALID, media_id=99), dict(VALID, font="remote")]}, calls)
    for _ in range(2):
        assert owner.post(URL, json=BRIEF).json()["concepts"] == [VALID]
    assert len(calls) == 1
    assert owner.post(URL, json=dict(BRIEF, previous=VALID)).status_code == 200
    assert len(calls) == 2


def test_invalid_layout(app, owner):
    with_key(owner)
    fake_ai(app, lambda *_: {"concepts": [dict(VALID, ink="url(bad)")]})
    assert owner.post(URL, json=BRIEF).status_code == 422
