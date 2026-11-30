"""Programmatic cinematic re-render of a faceless Bible study: the original audio, over a slow animated background, with the
scripture text shown while the speaker reads it, chapter tags, an opening title and a progress line. No browser, no GPU:
numpy + Pillow draw each frame, ffmpeg encodes H.264/AAC (what YouTube and Facebook live take). Frames depend only on time,
so the video is split into pieces that render in parallel."""
from __future__ import annotations
import argparse, json, math, subprocess, sys, tempfile, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import os
ASSETS = Path(os.environ.get("URPOST_CINEMATIC_ASSETS") or Path(__file__).parent.parent / "assets")
FONTS = ASSETS / "fonts"
DEFAULT_FONTS = {"display": "BodoniModa", "display_italic": "BodoniModa-Italic", "body": "HankenGrotesk"}
W, H, FPS = 1280, 720, 30
# style guide section 2: deep hero colour, dark-mode brand, ink. (Advent violet, Feast gold, Ordinary green, Pentecost red)
SEASONS = {
    "advent":    dict(hero="#2A2570", brand="#B0AAFF", bg="#15141B", ink="#F7F5FF"),
    "feast":     dict(hero="#3A2805", brand="#EDBE57", bg="#15141B", ink="#FBF6EA"),
    "ordinary":  dict(hero="#14382A", brand="#86D3A6", bg="#101713", ink="#F2F8F4"),
    "pentecost": dict(hero="#4E1610", brand="#FF927C", bg="#1A1210", ink="#FFF4F1"),
}
ease = lambda x: 1 - (1 - min(1, max(0, x))) ** 3            # ease-out cubic
smooth = lambda x: (lambda y: y * y * (3 - 2 * y))(min(1, max(0, x)))
rgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def font(name, size, wght=400, opsz=None):
    f = ImageFont.truetype(str(FONTS / f"{name}.ttf"), size)
    vals = []
    for ax in f.get_variation_axes():
        n = ax["name"].decode().lower()
        vals.append(wght if n == "weight" else (opsz or min(ax["maximum"], max(ax["minimum"], size * 0.5))) if "optical" in n else 100)
    f.set_variation_by_axes(vals)
    return f


class Sprite:
    """Premultiplied RGB + alpha, so it can be laid over the frame at any opacity with two cheap array operations."""
    def __init__(self, im: Image.Image):
        a = np.asarray(im.convert("RGBA"), np.float32) / 255
        self.a, self.rgb = a[..., 3:4], a[..., :3] * a[..., 3:4] * 255
        self.h, self.w = self.a.shape[:2]

    def blit(self, frame, x, y, op=1.0):
        if op <= 0.003: return
        x, y = int(x), int(y)
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + self.w), min(H, y + self.h)
        if x1 <= x0 or y1 <= y0: return
        a = self.a[y0 - y:y1 - y, x0 - x:x1 - x]; c = self.rgb[y0 - y:y1 - y, x0 - x:x1 - x]
        r = frame[y0:y1, x0:x1]
        r *= 1 - a * op; r += c * op

    def blitp(self, frame, x, y, op=1.0):
        """The same onto a planar 3 x H x W frame (the v2 look draws that way; see render2.Scene2._prepare_background)."""
        if op <= 0.003: return
        if not hasattr(self, "ap"):   # planar copies made once, on first use; the packed ones are then dropped
            self.ap, self.cp = np.ascontiguousarray(self.a[..., 0]), np.ascontiguousarray(self.rgb.transpose(2, 0, 1))
            del self.a, self.rgb
        x, y = int(x), int(y)
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + self.w), min(H, y + self.h)
        if x1 <= x0 or y1 <= y0: return
        a = self.ap[y0 - y:y1 - y, x0 - x:x1 - x]; c = self.cp[:, y0 - y:y1 - y, x0 - x:x1 - x]
        r = frame[:, y0:y1, x0:x1]
        r *= 1 - a * np.float32(op); r += c * np.float32(op)


def text_sprite(text, f, fill, track=0, glow=None, pad=36):
    """One line of text. `track` adds letter spacing; `glow` is a colour for a soft halo behind it."""
    d0 = ImageDraw.Draw(Image.new("L", (1, 1)))
    adv = [d0.textlength(ch, font=f) + track for ch in text] if track else [d0.textlength(text, font=f)]
    w = int(sum(adv)) + pad * 2; asc, desc = f.getmetrics(); h = asc + desc + pad * 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    def put(im_, col):
        d = ImageDraw.Draw(im_)
        if track:
            x = pad
            for ch, a in zip(text, adv): d.text((x, pad), ch, font=f, fill=col); x += a
        else: d.text((pad, pad), text, font=f, fill=col)
    if glow:
        g = Image.new("RGBA", (w, h), (0, 0, 0, 0)); put(g, glow + (170,)); g = g.filter(ImageFilter.GaussianBlur(14)); im.alpha_composite(g)
    put(im, fill + (255,))
    return Sprite(im)


def wrap(text, f, width):
    d = ImageDraw.Draw(Image.new("L", (1, 1))); lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width or not cur: cur = t
        else: lines.append(cur); cur = w
    return lines + ([cur] if cur else [])


def balanced(text, f, width):
    """Wrap to the fewest lines, then even them out so a verse never ends on one lonely word."""
    n = len(wrap(text, f, width)); lo, hi = 200, width
    while lo < hi - 4:
        mid = (lo + hi) // 2
        if len(wrap(text, f, mid)) <= n: hi = mid
        else: lo = mid
    return wrap(text, f, hi)


class Scene:
    def __init__(self, plan: dict, audio_env: np.ndarray):
        self.p, self.env = plan, audio_env
        s = {**SEASONS[plan.get("season", "advent")], **plan.get("theme", {})}; self.s = s   # a church theme file overrides hero/brand/bg/ink
        self.hero, self.brand, self.bgc, self.ink = rgb(s["hero"]), rgb(s["brand"]), rgb(s["bg"]), rgb(s["ink"])
        self.gc = rgb(s["glow"]) if "glow" in s else self.brand      # glow colour; a church whose accent is gold wants a blue glow
        yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        self.base = (self.hero * (1 - yy) * 0.9 + self.bgc * (0.1 + yy * 0.9)).repeat(W, 1).astype(np.float32)  # lit from above
        # soft round glow, used three times at different places and speeds
        r = 460; g = np.exp(-(np.linspace(-1, 1, 2 * r)[None, :] ** 2 + np.linspace(-1, 1, 2 * r)[:, None] ** 2) * 3.2).astype(np.float32)
        self.glow = g[..., None]; self.gr = r
        # slow diagonal beam
        x = np.linspace(-1, 1, W + 600, dtype=np.float32)[None, :]; y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
        self.beam = (np.exp(-((x + y * 0.55) ** 2) * 26) * 0.5)[..., None]
        v = np.sqrt(np.linspace(-1, 1, W)[None, :] ** 2 * 0.8 + np.linspace(-1, 1, H)[:, None] ** 2)
        self.vig = (1 - np.clip(v - 0.55, 0, 1) ** 1.6 * 0.75)[..., None].astype(np.float32)
        rng = np.random.default_rng(7)
        self.dust = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(4, 14), rng.uniform(0.2, 1.0), rng.uniform(0, 6.3)) for _ in range(46)]
        dot = np.exp(-(np.linspace(-1, 1, 11)[None, :] ** 2 + np.linspace(-1, 1, 11)[:, None] ** 2) * 3.0).astype(np.float32)[..., None]
        self.dot = dot
        # text pieces (drawn once)
        fm = {**DEFAULT_FONTS, **plan.get("fonts", {})}; B, I, S = fm["display"], fm["display_italic"], fm["body"]
        self.wt = plan.get("title_weight", 600)
        bi = tuple(int(c) for c in self.brand); ik = tuple(int(c) for c in self.ink); gl = tuple(int(c * 0.6) for c in self.brand)
        self.t_eyebrow = text_sprite(plan["eyebrow"].upper(), font(S, 22, 600), bi, track=7)
        tsz = plan.get("title_size", 92)
        acc = plan.get("title_accent")
        if acc:
            self.t_title = [text_sprite(l, font(B, tsz, self.wt, 24), ik) for l in balanced(plan["title"], font(B, tsz, self.wt, 24), 1000)] + \
                           [text_sprite(l, font(I, tsz, self.wt, 24), bi) for l in balanced(acc, font(I, tsz, self.wt, 24), 1000)]
        else: self.t_title = [text_sprite(l, font(I, tsz, self.wt, 24), ik, glow=gl) for l in balanced(plan["title"], font(I, tsz, self.wt, 24), 1000)]
        self.t_sub = text_sprite(plan["subtitle"], font(S, 28, 400), tuple(int(c * 0.78) for c in self.ink))
        self.t_org = text_sprite(plan["org"].upper(), font(S, 15, 600), tuple(int(c * 0.55) for c in self.ink), track=5, pad=8)
        self.topics = [(t["t"], text_sprite(t["title"], font(I, 38, 600, 14), ik, pad=14), text_sprite(f"PART {i + 1}", font(S, 15, 700), bi, track=5, pad=6)) for i, t in enumerate(plan["topics"])]
        cf = font(S, 30, 400)
        self.caps = [(c["t"], c["end"], text_sprite(c["text"], cf, tuple(int(x * .92) for x in self.ink), pad=14)) for c in plan.get("captions", [])]
        self.logo = None
        if plan.get("logo") and Path(plan["logo"]).exists():
            lg = Image.open(plan["logo"]).convert("RGBA"); lg = lg.resize((int(lg.width * 84 / lg.height), 84), Image.LANCZOS); self.logo = Sprite(lg)
        self.scr = []
        for m in plan["scriptures"]:
            f = font(I, 46, 560, 14); lines = balanced(m["text"], f, 1020)
            if len(lines) > 7: f = font(I, 38, 560, 14); lines = balanced(m["text"], f, 1060)
            if len(lines) > 9: f = font(I, 32, 560, 14); lines = balanced(m["text"], f, 1100)
            words = [len(l.split()) for l in lines]
            if m.get("kind") == "phrase":
                pf = font(B, 76, self.wt, 24); pl = balanced(m["text"], pf, 980)
                self.scr.append(dict(phrase=True, t=m["t"], hold=m["hold"], lines=[text_sprite(l, pf, ik) for l in pl], lh=int(pf.size * 1.25))); continue
            self.scr.append(dict(t=m["t"], hold=m["hold"], ref=text_sprite(m["ref"].upper(), font(S, 26, 650), bi, track=8),
                                 tr=text_sprite(plan.get("translation", "KJV"), font(S, 15, 600), tuple(int(c * .55) for c in self.ink), track=4, pad=8),
                                 lines=[text_sprite(l, f, ik, glow=(0, 0, 0)) for l in lines], words=words, lh=int(f.size * 1.38), wps=m.get("wps", 2.6)))

    # ---- one frame -------------------------------------------------------------------------------------------------
    def frame(self, t: float) -> np.ndarray:
        p = self.p; dur = p["duration"]
        env = float(self.env[min(len(self.env) - 1, int(t * FPS))]) if len(self.env) else 0.0
        scr = next((s for s in reversed(self.scr) if s["t"] - 0.2 <= t <= s["t"] + s["hold"] + 0.9), None)
        calm = 0.0 if not scr else ease((t - scr["t"]) / 1.0) * (1 - ease((t - scr["t"] - scr["hold"]) / 0.9)) if t > scr["t"] else 0.0
        f = self.base.copy()
        # three drifting glows; the middle one breathes with the voice, and everything quiets while a verse is up
        k = 1 - 0.38 * calm
        for (cx, cy, sx, sy, sc, amp, col) in [(0.30, 0.25, 0.021, 0.017, 0.9, 0.30, self.gc), (0.78, 0.70, -0.016, 0.023, 1.1, 0.22, self.hero * 2.0), (0.52, 0.45, 0.012, -0.014, 0.8, 0.16 + 0.34 * env, self.gc)]:
            x = W * (cx + 0.18 * math.sin(t * sx * 6.28 + cx * 9)); y = H * (cy + 0.16 * math.cos(t * sy * 6.28 + cy * 7))
            r = int(self.gr * sc); gl = self.glow
            if sc != 1.0:
                gl = self.glow[:: int(round(1 / sc)) or 1, :: int(round(1 / sc)) or 1] if sc < 1 else self.glow
            gh, gw = gl.shape[:2]; x0, y0 = int(x - gw / 2), int(y - gh / 2)
            a0, b0, a1, b1 = max(0, x0), max(0, y0), min(W, x0 + gw), min(H, y0 + gh)
            if a1 > a0 and b1 > b0: f[b0:b1, a0:a1] += gl[b0 - y0:b1 - y0, a0 - x0:a1 - x0] * col * (amp * k * self.p.get('glow', 0.55))
        off = int((t * 14) % 600); f += self.beam[:, off:off + W] * self.brand * (0.07 * k)
        for (x, y, v, a, ph) in self.dust:
            yy = (y - t * v) % H; xx = x + 12 * math.sin(t * 0.3 + ph); tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 0.8 + ph))
            x0, y0 = int(xx) - 5, int(yy) - 5
            if 0 <= x0 < W - 11 and 0 <= y0 < H - 11: f[y0:y0 + 11, x0:x0 + 11] += self.dot * self.brand * (a * tw * 0.35 * (1 - 0.5 * calm))
        f *= self.vig
        if scr: f *= 1 - 0.22 * calm            # a touch darker behind the verse so it reads in a bright glow
        # opening title (0.4 s to 6.5 s)
        ti = p.get("intro", 6.5)
        if t < ti + 1:
            a_in, a_out = ease((t - 0.4) / 1.4), 1 - smooth((t - ti) / 1.0)
            o = a_in * a_out
            if o > 0:
                self.t_eyebrow.blit(f, (W - self.t_eyebrow.w) / 2, 215 + (1 - ease((t - .4) / 1.4)) * 14, o)
                y = 262
                for i, s in enumerate(self.t_title):
                    oi = ease((t - 0.8 - i * 0.28) / 1.4) * a_out
                    s.blit(f, (W - s.w) / 2, y + (1 - ease((t - 0.8 - i * 0.28) / 1.4)) * 22, oi); y += int(p.get("title_size", 92) * 1.2)
                self.t_sub.blit(f, (W - self.t_sub.w) / 2, y + 66, ease((t - 2.2) / 1.4) * a_out)
                # a hairline that draws itself under the title
                lw = int(220 * ease((t - 1.6) / 1.6)); 
                if lw > 1: f[y + 48:y + 50, int(W / 2 - lw / 2):int(W / 2 + lw / 2)] += self.brand * 0.8 * a_out
        # chapter tags (lower left, 5 s)
        for ts, tt, tp in self.topics:
            if ts <= t <= ts + 5.6:
                o = ease((t - ts) / 0.9) * (1 - smooth((t - ts - 4.6) / 1.0)); xo = (1 - ease((t - ts) / 0.9)) * -30
                bar = int(46 * ease((t - ts) / 0.8)); f[H - 160:H - 160 + bar, 72:75] += self.brand * o
                tp.blit(f, 82 + xo, H - 166, o); tt.blit(f, 82 + xo - 4, H - 146, o)
        # a spoken key line, large and alone
        if scr and scr.get("phrase") and t >= scr["t"]:
            lt = t - scr["t"]; o = ease(lt / 0.8) * (1 - smooth((lt - scr["hold"]) / 0.9)); n = len(scr["lines"])
            y0 = (H - n * scr["lh"]) / 2 - 36 + (1 - ease(lt / 0.9)) * 18
            for i, ln in enumerate(scr["lines"]): ln.blit(f, (W - ln.w) / 2, y0 + i * scr["lh"], o)
            lw = int(90 * ease((lt - 0.3) / 0.9)); yy = int(y0 + n * scr["lh"] + 58)
            if lw > 1: f[yy:yy + 2, int(W / 2 - lw / 2):int(W / 2 + lw / 2)] += self.brand * 0.9 * o
        # scripture card
        elif scr and t >= scr["t"]:
            lt = t - scr["t"]; o_all = ease(lt / 0.9) * (1 - smooth((lt - scr["hold"]) / 0.9))
            n = len(scr["lines"]); blockh = n * scr["lh"] + 150; y0 = (H - blockh) / 2 + 10
            scr["ref"].blit(f, (W - scr["ref"].w) / 2, y0 - 30 + (1 - ease(lt / 0.9)) * 10, o_all)
            lw = int(120 * ease((lt - 0.2) / 1.0)); ry = int(y0 + 52)
            if lw > 1: f[ry:ry + 2, int(W / 2 - lw / 2):int(W / 2 + lw / 2)] += self.brand * 0.9 * o_all
            seen = 0
            for i, (ln, nw) in enumerate(zip(scr["lines"], scr["words"])):
                tw = sum(scr["words"]); span = min(tw / scr["wps"] * 0.9, 0.7 * scr["hold"] - 0.9)   # about the pace of a person reading, a bit ahead, but always whole before the hold ends
                at = 0.9 + seen / tw * span
                oi = ease((lt - at) / 0.8) * o_all
                ln.blit(f, (W - ln.w) / 2, y0 + 84 + i * scr["lh"] + (1 - ease((lt - at) / 0.8)) * 16, oi); seen += nw
            scr["tr"].blit(f, (W - scr["tr"].w) / 2, y0 + 84 + n * scr["lh"] + 34, o_all * ease((lt - at) / 0.8))
        if not scr or t < scr["t"]:
            for a, b, sp in self.caps:
                if a <= t <= b + 0.5:
                    o = ease((t - a) / 0.5) * (1 - smooth((t - b) / 0.5)) * 0.95
                    if sp.w > W - 160:   # a long line: shrink-free fallback, show left-aligned within margins
                        sp.blit(f, 80, H - 150 + (1 - ease((t - a) / 0.5)) * 8, o)
                    else: sp.blit(f, (W - sp.w) / 2, H - 150 + (1 - ease((t - a) / 0.5)) * 8, o)
        # footer: church name and a progress hairline
        self.t_org.blit(f, (W - self.t_org.w) / 2, H - 46, 0.9)
        if self.logo: self.logo.blit(f, W - self.logo.w - 44, 36, 0.92 * ease((t - 0.2) / 1.5))
        pw = int(W * t / dur); f[H - 3:H, :pw] += self.brand * 0.8; f[H - 3:H, pw:] += self.ink * 0.06
        return np.clip(f, 0, 255).astype(np.uint8)


# ---- plumbing --------------------------------------------------------------------------------------------------------
def envelope(audio: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768; n = 8000 // FPS; m = len(x) // n
    e = np.sqrt((x[:m * n].reshape(m, n) ** 2).mean(1)); e = e / (np.percentile(e, 95) + 1e-6)
    k = np.exp(-np.linspace(-2, 2, 13) ** 2); k /= k.sum()
    return np.clip(np.convolve(e, k, "same"), 0, 1)


def bands(audio: Path, n=20) -> np.ndarray:
    """Per-frame loudness in n log-spaced bands (80 Hz to 5 kHz), 0..1, with a soft attack and slow release, for the voice line."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-ac", "1", "-ar", "22050", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16); hop = 22050 // FPS; win = 2048; m = max(1, (len(x) - win) // hop)
    edges = np.geomspace(80, 5000, n + 1); fr = np.fft.rfftfreq(win, 1 / 22050); idx = [np.where((fr >= a) & (fr < b))[0] for a, b in zip(edges, edges[1:])]
    w = np.hanning(win).astype(np.float32); out = np.zeros((m + 1, n), np.float32)
    for i in range(m):
        sp = np.abs(np.fft.rfft(x[i * hop:i * hop + win].astype(np.float32) / 32768 * w)); out[i] = [sp[j].mean() if len(j) else 0 for j in idx]
    db = 20 * np.log10(out + 1e-6); lo, hi = np.percentile(db, 20), np.percentile(db, 99)
    v = np.clip((db - lo) / (hi - lo + 1e-6), 0, 1); s = np.zeros_like(v)
    for i in range(1, len(v)): s[i] = np.where(v[i] > s[i - 1], s[i - 1] + (v[i] - s[i - 1]) * 0.55, s[i - 1] * 0.86)
    return s


def analyse(audio: Path, plan: dict):
    env = envelope(audio)
    return {"env": env, "bands": bands(audio)} if plan.get("style") == "v2" else env


def make_scene(plan, env):
    if plan.get("style") == "v2":
        from render2 import Scene2
        return Scene2(plan, env)
    return Scene(plan, env)


_scene = None


def _init(plan, env):
    """Each worker process builds the scene once (its backgrounds are the slow part), from one copy of the plan."""
    global _scene
    _scene = make_scene(plan, env)


def _piece(args):
    a, b, out = args
    fmt = getattr(_scene, "pix_fmt", "rgb24"); raw = _scene.raw if hasattr(_scene, "raw") else (lambda t: _scene.frame(t).tobytes())
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", fmt, "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                            *ENC, "-x264-params", "scenecut=0:threads=1", out], stdin=subprocess.PIPE)
    for i in range(a, b): enc.stdin.write(raw(i / FPS))
    enc.stdin.close()
    if enc.wait() != 0: raise RuntimeError(f"ffmpeg could not encode frames {a} to {b}")
    return out


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-g", str(FPS * 2), "-video_track_timescale", "15360"]


def intro_piece(source: Path, frames: int, out: str) -> str:
    """The recording's own first `frames` frames (its stream intro), fitted to 1280x720 at 30 fps and encoded with the
    same settings as the drawn pieces, so the pieces join without re-encoding. Its sound is the recording's, laid on
    with the rest."""
    vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS}"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-map", "0:v:0", "-an", "-sn", "-vf", vf, "-frames:v", str(frames),
                    *ENC, "-x264-params", "scenecut=0:threads=1", out], check=True)
    return out


def render(plan: dict, audio: Path, out: Path, workers: int = 4, limit: float | None = None, on_progress=None, source: Path | None = None):
    """Frames in 10-second pieces across `workers` processes, joined without re-encoding, the sound laid on once.
    With `plan["start"]` and the recording as `source`, the first seconds are the recording's own picture (its intro)
    and drawing starts there. `on_progress(done, total)` is called as pieces finish (in order)."""
    env = analyse(audio, plan); dur = plan["duration"] = min(plan["duration"], limit) if limit else plan["duration"]
    total = int(dur * FPS); step = FPS * 10; tmp = Path(tempfile.mkdtemp(prefix="cine_"))
    first = min(total, int(round(float(plan.get("start") or 0) * FPS))) if source else 0
    jobs = [(a, min(total, a + step), str(tmp / f"p{a:07d}.mp4")) for a in range(first, total, step)]
    t0 = time.time(); pieces = [intro_piece(source, first, str(tmp / "intro.mp4"))] if first else []
    try:
        with ProcessPoolExecutor(max(1, workers), initializer=_init, initargs=(plan, env)) as ex:
            for p in ex.map(_piece, jobs):
                pieces.append(p)
                if on_progress: on_progress(len(pieces) - (1 if first else 0), len(jobs))
        (tmp / "list.txt").write_text("".join(f"file '{p}'\n" for p in pieces))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-i", str(audio), "-t", f"{dur:.2f}",
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-movflags", "+faststart", str(out)], check=True)
    finally:
        for p in tmp.iterdir(): p.unlink(missing_ok=True)
        tmp.rmdir()
    el = time.time() - t0
    return dict(video_s=round(dur, 1), render_s=round(el, 1), x_realtime=round(dur / el, 2), workers=workers, frames=total, fps_total=round(total / el, 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("plan"); ap.add_argument("audio"); ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=4); ap.add_argument("--limit", type=float); ap.add_argument("--still", type=float, nargs="*")
    a = ap.parse_args(); plan = json.loads(Path(a.plan).read_text())
    if a.still is not None:
        sc = make_scene(plan, analyse(Path(a.audio), plan))
        for t in a.still: Image.fromarray(sc.frame(t)).save(f"{a.out}_{t:05.1f}.png")
    else: print(json.dumps(render(plan, Path(a.audio), Path(a.out), a.workers, a.limit)))
