"""The faster cinematic renderer draws the same picture as the straightforward one it replaced (Nov 30, 2026).

The background used to be worked out as H x W x 3 arrays every frame; it is now precomputed where it never changes, drawn
plane by plane and the rays reused between their steps. These tests keep the old arithmetic here as the reference and
check the new frames against it to within one level of rounding, so a later speed-up can't quietly change the look."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

ENGINE = Path(__file__).parents[2] / "addons" / "cinematic" / "engine"
sys.path.insert(0, str(ENGINE))
import render
import render2

needs_assets = pytest.mark.skipif(not (render.FONTS / "Inter.ttf").exists(), reason="run addons/cinematic/fetch_assets.sh first")
W, H = render.W, render.H

PLAN = {
    "style": "v2", "duration": 60.0, "season": "ordinary", "translation": "KJV",
    "theme": {"hero": "#224A66", "brand": "#D4A540", "bg": "#101F31", "ink": "#FFF9EC", "glow": "#3F78A8"},
    "fonts": {"display": "NotoSerif", "display_italic": "NotoSerif-Italic", "body": "Inter"},
    "eyebrow": "Tuesday Bible study", "title": "Walking in the", "title_accent": "Spirit", "org": "RORE", "bug": "RORE",
    "speaker": "A speaker", "speaker_role": "RORE", "emblem": "RORE", "outro_lines": ["Sundays 11 AM"], "intro": 7.5, "outro": 5.0,
    "topics": [{"t": 12.0, "title": "The key of faith"}],
    "scriptures": [{"kind": "verse", "ref": "John 3:16", "t": 20.0, "hold": 9.0, "text": "For God so loved the world, that he gave his only begotten Son"},
                   {"kind": "phrase", "ref": "", "t": 33.0, "hold": 4.0, "text": "Satan attacks our identity."}],
    "notes": [{"t": 40.0, "text": "Faith lets the gifts move"}],
    "captions": [{"t": 45.0, "end": 48.0, "text": "a quiet caption"}],
}


def scene(keep_reference: bool = False):
    env = {"env": np.full(int(PLAN["duration"] * render.FPS), 0.4, np.float32), "bands": np.full((int(PLAN["duration"] * render.FPS), 20), 0.3, np.float32)}
    if not keep_reference:
        return render2.Scene2(dict(PLAN), env)
    prep = render2.Scene2._prepare_background
    render2.Scene2._prepare_background = lambda self: None  # keep the H x W x 3 pieces the old code read every frame
    try:
        return render2.Scene2(dict(PLAN), env)
    finally:
        render2.Scene2._prepare_background = prep


def old_background(sc, t, calm, env):
    """The Nov 29 arithmetic, as it was in Scene2.frame."""
    f = sc.base.copy(); k = 1 - 0.35 * calm
    for (cx, cy, sx, sy, amp, col) in [(0.25, 0.30, 0.019, 0.015, 0.36, sc.gc), (0.80, 0.72, -0.015, 0.021, 0.22, sc.gc), (0.55, 0.40, 0.011, -0.013, 0.10 + 0.3 * env, sc.gc)]:
        x = W * (cx + 0.16 * math.sin(t * sx * 6.28 + cx * 9)); y = H * (cy + 0.14 * math.cos(t * sy * 6.28 + cy * 7))
        gh, gw = sc.glow.shape[:2]; x0, y0 = int(x - gw / 2), int(y - gh / 2)
        a0, b0, a1, b1 = max(0, x0), max(0, y0), min(W, x0 + gw), min(H, y0 + gh)
        if a1 > a0 and b1 > b0:
            f[b0:b1, a0:a1] += sc.glow[b0 - y0:b1 - y0, a0 - x0:a1 - x0] * col * amp * k * sc.p.get("glow", 0.6)
    r1 = sc.prof[(sc.aidx + int(t * 9)) % sc.N]; r2 = sc.prof[(sc.aidx * 7 // 5 - int(t * 6)) % sc.N]
    f += ((r1 * 0.6 + r2 * 0.4)[..., None] * sc.fall) * (sc.gold * 0.10 + sc.gc * 0.12) * k
    f *= sc.vig; f *= sc.tex
    return np.clip(f, 0, 255).astype(np.uint8)


@needs_assets
def test_the_background_is_the_same_picture_as_before():
    ref, new = scene(keep_reference=True), scene()
    # out of order and repeated on purpose: the cached rays must never leak from one frame into another
    for t, calm, env in [(0.0, 0, 0.1), (3.3, 0.5, 0.9), (77.71, 1, 0.4), (3.31, 0, 0.0), (1234.5, 0.2, 0.6), (3.3, 0.5, 0.9)]:
        old = old_background(ref, t, calm, env).astype(int)
        planes = new._background(t, 1 - 0.35 * calm, env).copy()
        got = np.clip(planes, 0, 255).astype(np.uint8).transpose(1, 2, 0).astype(int)
        assert np.abs(old - got).max() <= 1, t


@needs_assets
def test_a_planar_blit_matches_the_packed_one():
    sp = render.text_sprite("Encounter God.", render.font("NotoSerif", 60, 500, 24), (240, 200, 90))
    base = np.random.default_rng(3).uniform(0, 255, (H, W, 3)).astype(np.float32)
    packed, planar = base.copy(), np.ascontiguousarray(base.transpose(2, 0, 1))
    for x, y, op in [(100, 200, 1.0), (-30, -10, 0.5), (W - 80, H - 20, 0.8)]:
        sp.blit(packed, x, y, op)
    for x, y, op in [(100, 200, 1.0), (-30, -10, 0.5), (W - 80, H - 20, 0.8)]:
        sp.blitp(planar, x, y, op)
    assert np.abs(packed - planar.transpose(1, 2, 0)).max() < 0.01


@needs_assets
def test_frames_go_to_ffmpeg_as_planar_gbr_and_stills_stay_rgb():
    sc = scene()
    assert sc.pix_fmt == "gbrp"
    rgb = sc.frame(21.0)
    assert rgb.shape == (H, W, 3) and rgb.dtype == np.uint8
    raw = np.frombuffer(bytes(sc.raw(21.0)), np.uint8).reshape(3, H, W)
    assert (raw[0] == rgb[..., 1]).all() and (raw[1] == rgb[..., 2]).all() and (raw[2] == rgb[..., 0]).all()
