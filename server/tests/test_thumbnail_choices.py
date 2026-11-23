import base64

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/afoAAAAASUVORK5CYII=')


def image(owner, data=PNG, mime='image/png'):
    response = owner.post('/api/library', files={'file': ('art.png', data, mime)}, data={'kind': 'image'})
    assert response.status_code == 201, response.text
    return response.json()['id']


def test_settings_start_empty_for_signed_in_user(owner, client):
    response = owner.get('/api/thumbnail-settings')
    assert response.status_code == 200
    assert response.json() == {'upcoming_thumbnail_id': None, 'version': 0}


def test_settings_require_valid_image_and_version_and_protect_asset(owner):
    art = image(owner)
    bad = image(owner, b'not an image')
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': bad, 'expected_version': 0}).status_code == 422
    response = owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0})
    assert response.status_code == 200, response.text
    assert response.json() == {'upcoming_thumbnail_id': art, 'version': 1}
    assert owner.delete(f'/api/library/{art}').status_code == 409
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': None, 'expected_version': 0}).status_code == 409
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': None, 'expected_version': 1}).json() == {'upcoming_thumbnail_id': None, 'version': 2}


def test_create_broadcast_pins_reviewed_default_without_backfill(owner):
    a, b = image(owner), image(owner)
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': a, 'expected_version': 0}).status_code == 200
    legacy = owner.post('/api/content', json={'kind': 'broadcast'}).json()
    first = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).json()
    revision = first['revisions'][-1]
    assert revision['thumbnail_id'] == a
    assert revision['upcoming_thumbnail_mode'] == 'inherit'
    assert revision['thumbnail_default_version'] == 1
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': b, 'expected_version': 1}).status_code == 200
    assert owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).status_code == 409
    second = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 2}).json()
    assert second['revisions'][-1]['thumbnail_id'] == b
    assert owner.get(f"/api/content/{first['id']}").json()['revisions'][-1]['thumbnail_id'] == a
    assert legacy['revisions'][-1]['thumbnail_id'] is None


def test_cover_slots_are_immutable_and_retry_safe(owner):
    a, b = image(owner), image(owner)
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': a, 'expected_version': 0})
    item = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).json()
    cid = item['id']
    owner.post(f'/api/content/{cid}/revisions/1/approve')
    payload = {'expected_rev': 1, 'replay_thumbnail_id': b}
    response = owner.put(f'/api/content/{cid}/covers', json=payload)
    assert response.status_code == 200, response.text
    first, latest = response.json()['revisions']
    assert first['approved'] and first['replay_thumbnail_id'] is None
    assert latest['thumbnail_id'] == a and latest['replay_thumbnail_id'] == b
    assert latest['replay_thumbnail_intent'] == 'draft_only' and not latest['approved']
    retry = owner.put(f'/api/content/{cid}/covers', json=payload)
    assert retry.status_code == 200 and retry.json()['latest_rev'] == 2
    assert owner.delete(f'/api/library/{b}').status_code == 409
    changed = owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 2, 'upcoming_mode': 'leave_unchanged'}).json()
    assert changed['revisions'][-1]['thumbnail_id'] is None
    assert changed['revisions'][-1]['replay_thumbnail_id'] == b
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': None}).status_code == 409


def test_edits_keep_choices_and_old_client_override_clears_inheritance(owner):
    a, b = image(owner), image(owner)
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': a, 'expected_version': 0})
    cid = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).json()['id']
    owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': b})
    r = owner.post(f'/api/content/{cid}/revisions', json={'body': 'new words'}).json()['revisions'][-1]
    assert (r['thumbnail_id'], r['upcoming_thumbnail_mode'], r['thumbnail_default_version'], r['replay_thumbnail_id']) == (a, 'inherit', 1, b)
    r = owner.post(f'/api/content/{cid}/revisions', json={'body': 'new words', 'thumbnail_id': None}).json()['revisions'][-1]
    assert (r['thumbnail_id'], r['upcoming_thumbnail_mode'], r['thumbnail_default_version'], r['replay_thumbnail_id']) == (None, 'leave_unchanged', None, b)


def test_post_cover_is_custom_but_replay_and_inherit_are_rejected(owner):
    a = image(owner)
    cid = owner.post('/api/content', json={'kind': 'post'}).json()['id']
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': a}).status_code == 422
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'upcoming_mode': 'inherit', 'thumbnail_default_version': 0}).status_code == 422
    response = owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'upcoming_mode': 'custom', 'upcoming_thumbnail_id': a})
    assert response.status_code == 200 and response.json()['revisions'][-1]['thumbnail_id'] == a


def test_addon_revision_keeps_both_cover_choices(app, owner):
    from test_addons import addon_client, make_token
    a, b = image(owner), image(owner)
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': a, 'expected_version': 0})
    cid = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).json()['id']
    owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': b})
    addon = addon_client(app, make_token(owner, scopes=['drafts.create'])['token'])
    assert addon.post('/api/addon/drafts', json={'content_id': cid, 'body': 'addon'}).status_code == 201
    r = owner.get(f'/api/content/{cid}').json()['revisions'][-1]
    assert (r['thumbnail_id'], r['upcoming_thumbnail_mode'], r['thumbnail_default_version'], r['replay_thumbnail_id']) == (a, 'inherit', 1, b)


def test_videolink_preserves_cover_choices(app, owner, monkeypatch):
    from test_addons import addon_client, make_token
    from urpostcore import videolink
    from urpostcore.scope import Scope
    art = image(owner)
    cid = owner.post('/api/content', json={'kind': 'post'}).json()['id']
    owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'upcoming_mode': 'custom', 'upcoming_thumbnail_id': art})
    addon = addon_client(app, make_token(owner, scopes=['drafts.create'])['token'])
    data = {'ai': {'part': 'article', 'recording_id': 1, 'article': {'template': 'Watch {{video}}'}}}
    assert addon.post('/api/addon/drafts', json={'content_id': cid, 'body': 'Watch {{video}}', 'data': data}).status_code == 201
    monkeypatch.setattr(videolink, 'youtube_video', lambda *args: {'url': 'https://example.test/video', 'source': 'upload', 'privacy': 'public'})
    with app.state.session_factory() as db:
        assert videolink.link_org(Scope(db, 1)) == 1
        db.commit()
    r = owner.get(f'/api/content/{cid}').json()['revisions'][-1]
    assert (r['thumbnail_id'], r['upcoming_thumbnail_mode']) == (art, 'custom')


def test_new_write_responses_only_start_after_commit(live_app):
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from conftest import setup_org
    seen = []

    @live_app.middleware('http')
    async def observe_commit(request, call_next):
        response = await call_next(request)
        if request.method == 'PUT' and request.url.path == '/api/thumbnail-settings':
            with live_app.state.engine.connect() as conn:
                seen.append(('settings', conn.execute(text('select thumbnail_settings_version from organizations')).scalar()))
        elif request.method == 'POST' and request.url.path == '/api/content':
            with live_app.state.engine.connect() as conn:
                seen.append(('create', conn.execute(text('select max(rev) from revisions')).scalar()))
        elif request.method == 'PUT' and request.url.path.endswith('/covers'):
            with live_app.state.engine.connect() as conn:
                seen.append(('covers', conn.execute(text('select max(rev) from revisions')).scalar()))
        return response

    owner = setup_org(TestClient(live_app))
    art = image(owner)
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0}).status_code == 200
    item = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).json()
    assert owner.put(f"/api/content/{item['id']}/covers", json={'expected_rev': 1, 'replay_thumbnail_id': art}).status_code == 200
    assert seen == [('settings', 1), ('create', 1), ('covers', 2)]


def test_clip_addon_keeps_chosen_cover(app, owner):
    from test_addons import addon_client, make_token
    from test_clips import clip_post, recording
    rec = recording(owner, app, transcript=False)
    cid = clip_post(owner, rec)
    art = image(owner)
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'upcoming_mode': 'custom', 'upcoming_thumbnail_id': art}).status_code == 200
    addon = addon_client(app, make_token(owner, scopes=['jobs.work', 'drafts.create', 'media.attach'], kinds=('clip',))['token'])
    job = owner.post(f'/api/content/{cid}/clip', json={'start': 4, 'end': 11}).json()['job_id']
    assert addon.post('/api/addon/jobs/lease', json={'kinds': ['clip']}).json()['job']['id'] == job
    clip = addon.post(f'/api/addon/media/{rec}/derived', params={'filename': 'clip.mp4', 'kind': 'clip'}, content=b'fake video', headers={'content-type': 'video/mp4'}).json()['id']
    assert addon.post(f'/api/addon/jobs/{job}/clip-video', json={'media_id': clip}).status_code == 201
    r = owner.get(f'/api/content/{cid}').json()['revisions'][-1]
    assert (r['thumbnail_id'], r['upcoming_thumbnail_mode']) == (art, 'custom')


def test_explicit_null_create_does_not_inherit(owner):
    art = image(owner)
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0})
    item = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_id': None, 'thumbnail_default_version': 1}).json()
    assert item['revisions'][0]['thumbnail_id'] is None


def test_concurrent_conflicting_covers_and_settings(live):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    a, b = image(live), image(live)
    barrier = Barrier(2)
    def set_default(art):
        barrier.wait()
        return live.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(set_default, [a, b])) == [200, 409]
    cid = live.post('/api/content', json={'kind': 'broadcast'}).json()['id']
    barrier = Barrier(2)
    def set_cover(art):
        barrier.wait()
        return live.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': art}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(set_cover, [a, b])) == [200, 409]
    assert live.get(f'/api/content/{cid}').json()['latest_rev'] == 2
    cid2 = live.post('/api/content', json={'kind': 'broadcast'}).json()['id']
    barrier = Barrier(2)
    def same_cover(_):
        barrier.wait()
        return live.put(f'/api/content/{cid2}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': a}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(same_cover, [1, 2])) == [200, 200]
    assert live.get(f'/api/content/{cid2}').json()['latest_rev'] == 2


def test_scoped_permissions_and_image_bytes(app, owner):
    from conftest import add_person, signed_in, PASSWORD
    from urpostcore.models import Membership, Organization, User
    from urpostcore.security import hash_password
    art = image(owner)
    add_person(owner, 'viewer@example.org', 'viewer')
    viewer = signed_in(app, 'viewer@example.org')
    assert viewer.get('/api/thumbnail-settings').status_code == 200
    assert viewer.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0}).status_code == 403
    with app.state.session_factory() as db:
        org = Organization(slug='other', name='Other')
        user = User(email='other@example.org', password_hash=hash_password(PASSWORD))
        db.add_all([org, user]); db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role='owner')); db.commit()
    other = signed_in(app, 'other@example.org')
    assert other.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0}).status_code == 422
    cid = other.post('/api/content', json={'kind': 'broadcast'}).json()['id']
    assert other.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': art}).status_code == 422
    fake = image(owner, PNG, 'image/jpeg')
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': fake, 'expected_version': 0}).status_code == 422


def test_old_schema_upgrade_preserves_approved_scheduled_snapshot(tmp_path):
    from datetime import datetime, timezone
    from sqlalchemy import MetaData, create_engine, select
    from urpostcore.db import Base, init_db
    from urpostcore.models import Revision

    engine = create_engine(f'sqlite:///{tmp_path / "old.db"}')
    old = MetaData()
    for table in Base.metadata.sorted_tables:
        table.to_metadata(old)
    for table, names in {'organizations': ('upcoming_thumbnail_id', 'thumbnail_settings_version'),
                         'revisions': ('upcoming_thumbnail_mode', 'thumbnail_default_version', 'replay_thumbnail_id', 'replay_thumbnail_intent')}.items():
        for name in names:
            old.tables[table]._columns.remove(old.tables[table].c[name])
    old.create_all(engine)
    org, user, content, revision, approval, calendar = (old.tables[n] for n in ('organizations', 'users', 'content_items', 'revisions', 'approvals', 'calendar_entries'))
    when = datetime(2030, 1, 1, tzinfo=timezone.utc)
    with engine.begin() as db:
        db.execute(org.insert().values(id=1, slug='old', name='Old'))
        db.execute(user.insert().values(id=1, email='old@example.org', name='Old', password_hash='unused'))
        db.execute(content.insert().values(id=1, org_id=1, kind='broadcast', title='Existing', created_by=1))
        db.execute(revision.insert().values(id=1, org_id=1, content_id=1, rev=1, body='approved words', thumbnail_id=42))
        db.execute(approval.insert().values(id=1, org_id=1, revision_id=1, approved_by=1))
        db.execute(calendar.insert().values(id=1, org_id=1, content_id=1, revision_id=1, scheduled_at=when, destinations=[9], status='scheduled'))
    init_db(engine)
    with engine.connect() as db:
        row = db.execute(select(Revision.__table__)).mappings().one()
        assert (row['body'], row['thumbnail_id'], row['upcoming_thumbnail_mode'], row['replay_thumbnail_id']) == ('approved words', 42, None, None)
        assert db.execute(select(approval.c.revision_id)).scalar_one() == 1
        entry = db.execute(select(calendar)).mappings().one()
        assert (entry['revision_id'], entry['destinations'], entry['status']) == (1, [9], 'scheduled')
        assert db.execute(select(org.c.id, org.c.name)).one() == (1, 'Old')


def test_setting_default_cannot_race_image_deletion(live, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from urpostcore.api import library
    art = image(live)
    entered, release = Event(), Event()
    original = library.in_use
    def paused(scope, media_id):
        result = original(scope, media_id)
        entered.set()
        assert release.wait(10)
        return result
    monkeypatch.setattr(library, 'in_use', paused)
    with ThreadPoolExecutor(max_workers=2) as pool:
        delete = pool.submit(live.delete, f'/api/library/{art}')
        assert entered.wait(10)
        setting = pool.submit(live.put, '/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0})
        try:
            result = setting.result(timeout=1)
        except TimeoutError:
            result = None
        release.set()
        assert delete.result().status_code == 200
        result = result or setting.result()
        assert result.status_code == 422


def test_old_binary_can_insert_organization_on_fresh_schema(app):
    from sqlalchemy import text
    with app.state.engine.begin() as db:
        db.execute(text("insert into organizations (slug, name, timezone, created_at) values ('legacy', 'Legacy', 'UTC', CURRENT_TIMESTAMP)"))
        assert db.execute(text("select thumbnail_settings_version from organizations where slug = 'legacy' ")).scalar_one() == 0


def test_clip_poster_does_not_override_explicit_unchanged(app, owner):
    from test_addons import addon_client, make_token
    from test_clips import clip_post, recording
    rec = recording(owner, app, transcript=False)
    cid = clip_post(owner, rec)
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'upcoming_mode': 'leave_unchanged'}).status_code == 200
    addon = addon_client(app, make_token(owner, scopes=['jobs.work', 'drafts.create', 'media.attach'], kinds=('clip',))['token'])
    job = owner.post(f'/api/content/{cid}/clip', json={'start': 4, 'end': 11}).json()['job_id']
    addon.post('/api/addon/jobs/lease', json={'kinds': ['clip']})
    clip = addon.post(f'/api/addon/media/{rec}/derived', params={'filename': 'clip.mp4', 'kind': 'clip'}, content=b'fake video', headers={'content-type': 'video/mp4'}).json()['id']
    poster = addon.post(f'/api/addon/media/{rec}/derived', params={'filename': 'poster.png', 'kind': 'image'}, content=PNG, headers={'content-type': 'image/png'}).json()['id']
    assert addon.post(f'/api/addon/jobs/{job}/clip-video', json={'media_id': clip, 'poster_id': poster}).status_code == 201
    r = owner.get(f'/api/content/{cid}').json()['revisions'][-1]
    assert r['thumbnail_id'] is None and r['upcoming_thumbnail_mode'] == 'leave_unchanged'


def test_scheduled_approved_broadcast_remains_on_exact_snapshot(app, owner):
    from test_clips import recording
    rec = recording(owner, app, transcript=False)
    a, b = image(owner), image(owner)
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': a, 'expected_version': 0})
    cid = owner.post('/api/content', json={'kind': 'broadcast', 'media_id': rec, 'thumbnail_default_version': 1}).json()['id']
    assert owner.post(f'/api/content/{cid}/revisions/1/approve').status_code == 200
    scheduled = owner.post('/api/calendar', json={'content_id': cid, 'rev': 1, 'scheduled_at': '2030-01-01T12:00:00Z'})
    assert scheduled.status_code == 201, scheduled.text
    before = owner.get('/api/calendar').json()
    change = owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': b})
    assert change.status_code == 200
    r1, r2 = change.json()['revisions']
    assert r1['approved'] and r1['thumbnail_id'] == a and r1['replay_thumbnail_id'] is None
    assert not r2['approved'] and r2['replay_thumbnail_id'] == b
    assert owner.get('/api/calendar').json() == before
    assert before[0]['rev'] == 1 and before[0]['status'] == 'scheduled' and before[0]['deliveries'] == []


def test_replay_edit_survives_disabled_default_and_explicit_null_removes(owner):
    a, b = image(owner), image(owner)
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': a, 'expected_version': 0})
    cid = owner.post('/api/content', json={'kind': 'broadcast', 'thumbnail_default_version': 1}).json()['id']
    owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': None, 'expected_version': 1})
    response = owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': b})
    assert response.status_code == 200
    r = response.json()['revisions'][-1]
    assert (r['thumbnail_id'], r['thumbnail_default_version'], r['replay_thumbnail_id']) == (a, 1, b)
    response = owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 2, 'replay_thumbnail_id': None})
    r = response.json()['revisions'][-1]
    assert (r['thumbnail_id'], r['replay_thumbnail_id'], r['replay_thumbnail_intent']) == (a, None, None)
    assert owner.delete(f'/api/library/{b}').status_code == 409  # historical revision still owns it
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 3, 'upcoming_mode': 'inherit', 'thumbnail_default_version': 2}).status_code == 422


def test_new_cover_validation_rejects_oversize_decoded_bytes(owner):
    art = image(owner, PNG + b'x' * (2 * 1024 * 1024))
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0}).status_code == 422
    cid = owner.post('/api/content', json={'kind': 'broadcast'}).json()['id']
    assert owner.put(f'/api/content/{cid}/covers', json={'expected_rev': 1, 'replay_thumbnail_id': art}).status_code == 422
    # Legacy attachment intentionally keeps its old, MIME-only contract.
    assert owner.post('/api/content', json={'thumbnail_id': art}).status_code == 201


def test_new_cover_validation_bounds_pixels_before_decode(owner):
    import struct
    import zlib
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    header = struct.pack('>IIBBBBB', 10000, 5000, 8, 2, 0, 0, 0)
    raw = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(b'')) + chunk(b'IEND', b'')
    art = image(owner, raw)
    assert owner.put('/api/thumbnail-settings', json={'upcoming_thumbnail_id': art, 'expected_version': 0}).status_code == 422
