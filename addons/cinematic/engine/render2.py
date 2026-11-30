"""v2 look: a broadcast-quality, reverent package built from the church's own website language.

What it borrows: the gold-framed photo (an inset gold frame whose bottom edge fills as the study plays), the "01 / Saturday"
cards (gold serif numerals for parts), the blockquote with a gold bar and tracked-caps citation (scripture), the
"Encounter God. / Find your place." headline (key lines with the last words in gold italic), the tracked gold eyebrows.
Motion: words arrive one at a time like kinetic type in film titles; light falls from above like sanctuary windows; nothing
bounces or spins. Every element is placed by rule from the plan, so the same plan always gives the same frames."""
from __future__ import annotations
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from render import W, H, FPS, SEASONS, DEFAULT_FONTS, Sprite, text_sprite, font, balanced, ease, smooth, rgb

M = 30            # frame inset
ACCENT_WORDS = 2  # a key line ends in gold italic, as the website's headlines do


def block_sprite(text, face, colour, width, size=40, smallest=26):
    """A title set centred on up to two lines in the italic display face, shrunk until it fits `width`."""
    for sz in range(size, smallest - 1, -2):                      # one line if it fits at a readable size
        f = font(face, sz, 450, 24); lines = balanced(text, f, width)
        if len(lines) == 1 and sz >= 32: size = sz; break
    else:                                                          # else two lines, as large as fits
        for sz in range(size, smallest - 1, -2):
            f = font(face, sz, 450, 24); lines = balanced(text, f, width); size = sz
            if len(lines) <= 2: break
    lines = lines[:2]; d = ImageDraw.Draw(Image.new("L", (1, 1))); lh = int(size * 1.25); pad = 10
    w = int(max(d.textlength(l, font=f) for l in lines)) + 2 * pad; asc, desc = f.getmetrics()
    im = Image.new("RGBA", (w, lh * (len(lines) - 1) + asc + desc + 2 * pad), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    for i, l in enumerate(lines): dr.text(((w - d.textlength(l, font=f)) / 2, pad + i * lh), l, font=f, fill=colour + (255,))
    return Sprite(im)


def rect_sprite(w, h, fill, alpha):
    im = Image.new("RGBA", (w, h), fill + (int(alpha * 255),)); return Sprite(im)


class Kinetic:
    """A line set word by word: each word is its own sprite so it can rise and fade in on its own beat."""
    def __init__(self, text, f_main, f_acc, c_main, c_acc, width, accent=ACCENT_WORDS, align="center", lh=1.22):
        words = text.split(); n_acc = min(accent, max(0, len(words) - 1)) if accent else 0
        lines = balanced(text, f_main, width)
        d = ImageDraw.Draw(Image.new("L", (1, 1))); sp = d.textlength(" ", font=f_main)
        self.items, self.h = [], 0; k = 0; self.lh = int(f_main.size * lh)
        for li, line in enumerate(lines):
            ws = line.split(); row = []
            for w in ws:
                acc = k >= len(words) - n_acc; fnt = f_acc if acc else f_main
                row.append((w, fnt, c_acc if acc else c_main, d.textlength(w, font=fnt))); k += 1
            total = sum(r[3] for r in row) + sp * (len(row) - 1)
            x = (width - total) / 2 if align == "center" else 0
            for (w, fnt, c, wl) in row:
                self.items.append([text_sprite(w, fnt, c, pad=20), x - 20, li * self.lh - 20]); x += wl + sp
        self.h = len(lines) * self.lh; self.width = width; self.n = len(self.items)

    def blitp(self, f, x0, y0, t, op=1.0, step=0.11, dur=0.7, at=None):
        for i, (s, x, y) in enumerate(self.items):
            e = ease((t - (at[i] if at else i * step)) / (0.35 if at else dur)); s.blitp(f, x0 + x, y0 + y + (1 - e) * 14, e * op)


class Scene2:
    def __init__(self, plan, env):
        self.p = plan
        self.env, self.bands = (env["env"], env.get("bands")) if isinstance(env, dict) else (env, None)
        self.rail = bool(plan.get("notes"))
        self.cx = 470 if self.rail else W / 2          # with study notes on the right, the stage is the left two-thirds
        self.sw = 760 if self.rail else 1000
        s = {**SEASONS[plan.get("season", "advent")], **plan.get("theme", {})}
        self.hero, self.gold, self.bgc, self.ink = rgb(s["hero"]), rgb(s["brand"]), rgb(s["bg"]), rgb(s["ink"])
        self.gc = rgb(s.get("glow", s["brand"]))
        fm = {**DEFAULT_FONTS, **plan.get("fonts", {})}; B, I, S = fm["display"], fm["display_italic"], fm["body"]; wt = plan.get("title_weight", 500)
        gi, ik = tuple(int(c) for c in self.gold), tuple(int(c) for c in self.ink); ik2 = tuple(int(c * .78) for c in self.ink)
        # ---- background: deep gradient, drifting glows, light falling from above, a faint linen texture, vignette
        yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        self.base = (self.hero * (1 - yy) ** 1.4 + self.bgc * (1 - (1 - yy) ** 1.4)).repeat(W, 1).astype(np.float32)
        r = 420; g = np.exp(-(np.linspace(-1, 1, 2 * r)[None, :] ** 2 + np.linspace(-1, 1, 2 * r)[:, None] ** 2) * 3.2).astype(np.float32)
        self.glow = g[..., None]
        ox, oy = W * 0.5, -H * 0.9
        X, Y = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
        ang = np.arctan2(X - ox, Y - oy); self.N = 8192
        self.aidx = ((ang + math.pi) / (2 * math.pi) * self.N * 6).astype(np.int32)
        rng = np.random.default_rng(11)
        prof = np.zeros(self.N, np.float32); xs = np.arange(self.N)
        for _ in range(26):
            c, wdt, a = rng.uniform(0, self.N), rng.uniform(25, 140), rng.uniform(0.3, 1.0)
            dd = np.minimum(abs(xs - c), self.N - abs(xs - c)); prof += a * np.exp(-(dd / wdt) ** 2)
        self.prof = (prof / prof.max()) ** 1.6
        dist = np.sqrt((X - ox) ** 2 + (Y - oy) ** 2); self.fall = (np.clip(1 - (Y / H) * 1.15, 0, 1) ** 1.8 * (1 - np.abs(X - W / 2) / W * 0.6))[..., None].astype(np.float32)
        tex = Image.fromarray((rng.normal(128, 40, (H, W))).clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
        self.tex = (1 + (np.asarray(tex, np.float32)[..., None] - 128) / 128 * 0.018)
        v = np.sqrt(np.linspace(-1, 1, W)[None, :] ** 2 * 0.85 + np.linspace(-1, 1, H)[:, None] ** 2)
        self.vig = (1 - np.clip(v - 0.5, 0, 1) ** 1.5 * 0.8)[..., None].astype(np.float32)
        self.dust = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(3, 10), rng.uniform(0.2, 1.0), rng.uniform(0, 6.3)) for _ in range(40)]
        self.dot = np.exp(-(np.linspace(-1, 1, 9)[None, :] ** 2 + np.linspace(-1, 1, 9)[:, None] ** 2) * 3.0).astype(np.float32)
        self._prepare_background()
        # ---- identity
        self.logo_big = self.logo_small = None
        if plan.get("logo"):
            lg = Image.open(plan["logo"]).convert("RGBA")
            self.logo_big = Sprite(lg.resize((76, 76), Image.LANCZOS)); self.logo_small = Sprite(lg.resize((44, 44), Image.LANCZOS))
        self.bug = text_sprite(plan.get("bug", plan["eyebrow"]).upper(), font(S, 13, 650), gi, track=4, pad=6)
        self.eyebrow = text_sprite(plan["eyebrow"].upper(), font(S, 20, 650), gi, track=8)
        self.title = Kinetic(plan["title"] + " " + plan.get("title_accent", ""), font(B, 86, wt, 24), font(I, 86, wt, 24), ik, gi, 1100,
                             accent=len(plan.get("title_accent", "").split()), lh=1.12)
        sub = (plan.get("subtitle") or "").strip()
        self.subtitle = text_sprite(sub, font(I, 34, 450, 24), ik2, pad=10) if sub else None
        # Nov 30, 2026: the start of the drawn part (after the recording's own intro), whether the title opens it, and the
        # title card shown when the teacher says the title (its words land as he says them)
        self.t0 = float(plan.get("start") or 0.0)
        self.opening = plan.get("opening_title", True) is not False
        self.ti = plan.get("intro", 7.5) if self.opening else 1.5
        tc = plan.get("title_card")
        self.tcard = dict(tc, at=tc.get("word_t") if tc.get("word_t") and len(tc["word_t"]) == self.title.n else None) if tc else None
        # lower third: who is speaking (from the schedule / church details)
        self.lt = None
        if plan.get("speaker"):
            n1 = text_sprite(plan["speaker"], font(B, 34, 500, 24), ik, pad=10); n2 = text_sprite(plan.get("speaker_role", "").upper(), font(S, 14, 650), gi, track=4, pad=8)
            self.lt = (n1, n2, max(n1.w, n2.w) + 60)
        # parts, like the website's "01 Saturday" cards
        self.parts = [(t["t"], text_sprite(f"{i + 1:02d}", font(B, 30, 400, 24), gi, pad=10), text_sprite(t["title"], font(I, 30, 500, 24), ik, pad=10)) for i, t in enumerate(plan.get("topics", []))]
        # cards
        self.cards = []
        for m in plan["scriptures"]:
            if m.get("kind") == "phrase":
                k = Kinetic(m["text"], font(B, 64 if self.rail else 70, wt, 24), font(I, 64 if self.rail else 70, wt, 24), ik, gi, self.sw)
                self.cards.append(dict(kind="phrase", t=m["t"], hold=m["hold"], k=k, at=m.get("word_t")))
            else:
                vw = 640 if self.rail else 860
                f = font(I, 38, 450, 24); lines = balanced(m["text"], f, vw)
                if len(lines) > 6: f = font(I, 32, 450, 24); lines = balanced(m["text"], f, vw + 40)
                if len(lines) > 8: f = font(I, 27, 450, 24); lines = balanced(m["text"], f, vw + 80)
                cite = text_sprite(f"{m['ref']}  ·  {plan.get('translation', 'KJV')}".upper(), font(S, 17, 650), gi, track=5, pad=8)
                q = text_sprite("“", font(B, 220, 400, 96), gi, pad=0)
                self.cards.append(dict(kind="verse", t=m["t"], hold=m["hold"], lines=[text_sprite(l, f, ik, pad=16) for l in lines],
                                       words=[len(l.split()) for l in lines], lh=int(f.size * 1.42), cite=cite, q=q, wps=m.get("wps", 2.6), spoken=m.get("words")))
        nf, hf = font(S, 22, 450), font(B, 26, 500, 24)
        self.notes_head = text_sprite("STUDY NOTES", font(S, 13, 650), gi, track=5, pad=6)
        self.notes = []
        for i, n in enumerate(plan.get("notes", [])):
            ls = [text_sprite(l, nf, ik, pad=4) for l in balanced(n["text"], nf, 270)]
            self.notes.append(dict(t=n["t"], num=text_sprite(str(i + 1), hf, gi, pad=4), lines=ls, h=len(ls) * 30 + 26))
        cf = font(S, 27, 450)
        self.caps = [(c["t"], c["end"], text_sprite(c["text"], cf, ik, pad=0)) for c in plan.get("captions", [])]
        # quiet stretches get the emblem instead of an empty screen
        busy = sorted([(c["t"], c["t"] + c["hold"] + 0.8) for c in self.cards] + [(a, b + 0.6) for a, b, _ in self.caps]
                      + [(self.t0, self.t0 + self.ti + (10 if self.lt else 1))] + ([(self.tcard["t"], self.tcard["t"] + self.tcard["hold"] + 1.0)] if self.tcard else []))
        self.idle, last = [], self.t0
        for a, b in busy:
            if a - last >= 5.0: self.idle.append((last + 0.6, a - 0.4))
            last = max(last, b)
        self.out_t = plan["duration"] - plan.get("outro", 5.0)
        if self.out_t - last >= 5.0: self.idle.append((last + 0.6, self.out_t - 0.2))
        if plan.get("centre_label") == "title":   # the lesson's title in quiet stretches (Nov 30, 2026); "series" is the old look
            self.emblem = block_sprite(plan.get("emblem") or (plan["title"] + " " + plan.get("title_accent", "")).strip(), I, ik, self.sw - 200)
        else:
            self.emblem = text_sprite(plan.get("emblem", plan["eyebrow"]).upper(), font(S, 18, 650), gi, track=10, pad=8)
        self.outro = [text_sprite(x, font(S, 22, 450), ik2, pad=6) for x in plan.get("outro_lines", [])]
        self.outro_name = Kinetic(plan["org"], font(B, 46, wt, 24), font(I, 46, wt, 24), ik, gi, 1000, accent=0)

    # ------------------------------------------------------------------------------------------------------------------
    # Speed (Nov 30, 2026): a frame is drawn colour plane by colour plane (3 x H x W), never as H x W x 3, because numpy
    # is several times slower when the innermost axis holds only 3 values. What is the same in every frame (gradient,
    # vignette, linen texture, the light's fall-off) is multiplied together once here; the moving light and the glows are
    # worked out as one grey layer each and tinted per plane. Same picture as before (at most one level in 255 from
    # rounding), about three times faster to draw, and the frame goes to ffmpeg as planar `gbrp` with no reshuffle.
    pix_fmt = "gbrp"

    def _prepare_background(self):
        N = self.N
        self.vt = (self.vig * self.tex)[..., 0].astype(np.float32)                    # vignette x linen, both fixed
        self.bvP = np.ascontiguousarray((self.base * self.vig * self.tex).transpose(2, 0, 1), dtype=np.float32)
        self.fallvt = np.ascontiguousarray(self.fall[..., 0] * self.vt, dtype=np.float32)
        self.prof2 = np.concatenate([self.prof, self.prof]).astype(np.float32)        # read past the end with no modulo
        self.ia = (self.aidx % N).astype(np.int32); self.ib = ((self.aidx * 7 // 5) % N).astype(np.int32)
        self.glow2 = np.ascontiguousarray(self.glow[..., 0])
        self.c_ray = [np.float32(v) for v in self.gold * 0.10 + self.gc * 0.12]; self.c_glow = [np.float32(v) for v in self.gc]
        del self.base, self.tex, self.vig, self.fall, self.aidx, self.glow             # not used per frame: keep memory low
        self._ibuf = np.empty((H, W), np.int32)
        self._G, self._R, self._R2, self._tmp = (np.empty((H, W), np.float32) for _ in range(4))
        self._P = np.empty((3, H, W), np.float32); self._out = np.empty((3, H, W), np.uint8)
        self._ray_key = None

    def _background(self, t, k, env):
        """Gradient, three drifting glows and light from above, already vignetted and textured, in the reused planes."""
        G, R, R2, tmp, P = self._G, self._R, self._R2, self._tmp, self._P
        G.fill(0); gp = self.p.get("glow", 0.6); gh, gw = self.glow2.shape
        for (cx, cy, sx, sy, amp) in [(0.25, 0.30, 0.019, 0.015, 0.36), (0.80, 0.72, -0.015, 0.021, 0.22), (0.55, 0.40, 0.011, -0.013, 0.10 + 0.3 * env)]:
            x = W * (cx + 0.16 * math.sin(t * sx * 6.28 + cx * 9)); y = H * (cy + 0.14 * math.cos(t * sy * 6.28 + cy * 7))
            x0, y0 = int(x - gw / 2), int(y - gh / 2)
            a0, b0, a1, b1 = max(0, x0), max(0, y0), min(W, x0 + gw), min(H, y0 + gh)
            if a1 > a0 and b1 > b0:
                tv = tmp[:b1 - b0, :a1 - a0]
                np.multiply(self.glow2[b0 - y0:b1 - y0, a0 - x0:a1 - x0], np.float32(amp * k * gp), out=tv); G[b0:b1, a0:a1] += tv
        np.multiply(G, self.vt, out=G)
        # light from above: two ray layers drifting opposite ways, so it shimmers slowly rather than slides
        # The rays step 9 and 6 times a second, so at 30 frames a second most frames reuse the last layer.
        key = (int(t * 9) % self.N, (-int(t * 6)) % self.N)
        if key != self._ray_key:
            np.add(self.ia, key[0], out=self._ibuf); np.take(self.prof2, self._ibuf, out=R)
            np.add(self.ib, key[1], out=self._ibuf); np.take(self.prof2, self._ibuf, out=R2)
            np.multiply(R, np.float32(0.6), out=R); np.multiply(R2, np.float32(0.4), out=R2); np.add(R, R2, out=R)
            np.multiply(R, self.fallvt, out=R); self._ray_key = key
        for c in range(3):
            np.multiply(G, self.c_glow[c], out=P[c]); P[c] += self.bvP[c]; np.multiply(R, np.float32(self.c_ray[c] * k), out=tmp); P[c] += tmp
        return P

    def _rule(self, f, x, y, w, h, col, op):
        """A box of `col` at opacity `op`: lines, bars and the lower-third and caption panels."""
        x, y, w, h = int(x), int(y), int(w), max(1, int(h))
        if w > 0 and op > 0:
            r = f[:, y:y + h, x:x + w]
            r *= np.float32(1 - op); r += (col * op).astype(np.float32)[:, None, None]

    def planes(self, t):
        """The frame in ffmpeg's planar gbrp order (green, blue, red), 8 bits."""
        f = self._draw(t); o = self._out
        np.clip(f, 0, 255, out=f)
        for i, c in enumerate((1, 2, 0)): np.copyto(o[i], f[c], casting="unsafe")
        return o

    def raw(self, t):
        """Bytes for ffmpeg without a copy (the buffer is reused, so write it before drawing the next frame)."""
        return memoryview(self.planes(t)).cast("B")

    def frame(self, t):
        """The frame as H x W x 3 RGB, for stills and checks."""
        return np.ascontiguousarray(self.planes(t)[[2, 0, 1]].transpose(1, 2, 0))

    def _draw(self, t):
        p = self.p; dur = p["duration"]
        env = float(self.env[min(len(self.env) - 1, int(t * FPS))]) if len(self.env) else 0.0
        card = next((c for c in reversed(self.cards) if c["t"] - 0.2 <= t <= c["t"] + c["hold"] + 0.9), None)
        calm = ease((t - card["t"]) / 1.0) * (1 - ease((t - card["t"] - card["hold"]) / 0.9)) if card and t > card["t"] else 0.0
        k = 1 - 0.35 * calm
        f = self._background(t, k, env)
        for (x, y, v, a, ph) in self.dust:
            yy = (y + t * v) % H; xx = x + 10 * math.sin(t * 0.3 + ph); tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 0.8 + ph))
            x0, y0 = int(xx) - 4, int(yy) - 4
            if M < x0 < W - M - 9 and M < y0 < H - M - 9:   # under the vignette and texture, like the rest of the background
                f[:, y0:y0 + 9, x0:x0 + 9] += (self.dot * self.vt[y0:y0 + 9, x0:x0 + 9])[None] * (self.gold * (a * tw * 0.4 * (1 - 0.5 * calm)))[:, None, None]
        if card: f *= np.float32(1 - 0.18 * calm)
        tcd = self.tcard
        if tcd and tcd["t"] <= t <= tcd["t"] + tcd["hold"] + 0.9:
            f *= np.float32(1 - 0.18 * ease((t - tcd["t"]) / 1.0) * (1 - ease((t - tcd["t"] - tcd["hold"]) / 0.9)))
        ti, t0 = self.ti, self.t0; u = t - t0          # u: seconds since the drawn part began (after the recording's intro)
        tc = self.tcard; tco = 0.0
        if tc and tc["t"] - 0.2 <= t <= tc["t"] + tc["hold"] + 1.0:
            tco = ease((t - tc["t"]) / 0.8) * (1 - smooth((t - tc["t"] - tc["hold"]) / 0.9))
        # ---- frame: draws itself in, then its bottom edge fills with gold as the study plays
        fr = ease((u - 0.2) / 2.2); fo = 0.55
        L = (W - 2 * M) * fr; Hh = (H - 2 * M) * fr
        self._rule(f, W / 2 - L / 2, M, L, 1, self.gold, fo)
        self._rule(f, M, H / 2 - Hh / 2, 1, Hh, self.gold, fo); self._rule(f, W - M - 1, H / 2 - Hh / 2, 1, Hh, self.gold, fo)
        self._rule(f, W / 2 - L / 2, H - M - 1, L, 1, self.gold, fo * 0.45)
        self._rule(f, M, H - M - 2, (W - 2 * M) * min(1, u / max(1.0, dur - t0)), 2, self.gold, 0.9 * fr)
        for (cx, cy, dx, dy) in [(M, M, 1, 1), (W - M, M, -1, 1), (M, H - M, 1, -1), (W - M, H - M, -1, -1)]:   # corner ticks
            tl = 22 * fr
            self._rule(f, cx if dx > 0 else cx - tl, cy - (0 if dy > 0 else 2), tl, 2, self.gold, 0.95 * fr)
            self._rule(f, cx - (0 if dx > 0 else 2), cy if dy > 0 else cy - tl, 2, tl, self.gold, 0.95 * fr)
        # bug (top left) and crest (top right), after the opening
        bo = ease((u - ti) / 1.0) * (1 - smooth((t - self.out_t) / 0.8))
        self.bug.blitp(f, M + 22, M + 18, bo * 0.9)
        if self.logo_small: self.logo_small.blitp(f, W - M - 22 - 44, M + 14, bo * 0.95)
        # ---- opening title
        if self.opening and u < ti + 1.2:
            o = 1 - smooth((u - ti) / 1.0)
            if self.logo_big: self.logo_big.blitp(f, (W - 76) / 2, 160 + (1 - ease((u - .3) / 1.4)) * 10, ease((u - 0.3) / 1.4) * o)
            self.eyebrow.blitp(f, (W - self.eyebrow.w) / 2, 236, ease((u - 0.7) / 1.2) * o)
            ky = 300; self.title.blitp(f, (W - self.title.width) / 2, ky, u - 1.0, o, step=0.16, dur=0.9)
            self._rule(f, W / 2 - 60 * ease((u - 2.2) / 1.2), ky + self.title.h + 26, 120 * ease((u - 2.2) / 1.2), 2, self.gold, 0.9 * o)
            if self.subtitle: self.subtitle.blitp(f, (W - self.subtitle.w) / 2, ky + self.title.h + 44, ease((u - 2.6) / 1.2) * o)
        # ---- the title card, the moment the teacher says the title: the same screen as the opening
        if tco > 0:
            lt = t - tc["t"]; out = 1 - smooth((lt - tc["hold"]) / 0.9)
            self.eyebrow.blitp(f, (W - self.eyebrow.w) / 2, 236, ease((lt + 0.2) / 1.0) * out)
            ky = 300; self.title.blitp(f, (W - self.title.width) / 2, ky, lt, out, step=0.16, dur=0.9, at=tc["at"])
            land = (tc["at"][-1] if tc["at"] else self.title.n * 0.16) + 0.3
            self._rule(f, W / 2 - 60 * ease((lt - land) / 1.0), ky + self.title.h + 26, 120 * ease((lt - land) / 1.0), 2, self.gold, 0.9 * out)
            if self.subtitle: self.subtitle.blitp(f, (W - self.subtitle.w) / 2, ky + self.title.h + 44, ease((lt - land - 0.3) / 1.0) * out)
        # ---- lower third: who is speaking, once, after the opening
        if self.lt and ti + 0.8 <= u <= ti + 7.4:
            lt = u - ti - 0.8; o = 1 - smooth((lt - 5.6) / 0.9); n1, n2, wd = self.lt
            pw = int(wd * ease(lt / 0.8)); y = H - M - 160
            if pw > 2:
                self._rule(f, M + 40, y, pw, 100, self.bgc, 0.62 * o)
                self._rule(f, M + 40, y, 3, 100 * ease(lt / 0.6), self.gold, o)
            n1.blitp(f, M + 62 + (1 - ease((lt - 0.4) / 0.8)) * -16, y + 10, ease((lt - 0.4) / 0.8) * o)
            n2.blitp(f, M + 62, y + 64, ease((lt - 0.7) / 0.8) * o)
        # ---- parts
        for ts, num, ttl in self.parts:
            if ts <= t <= ts + 6.0:
                lt = t - ts; o = ease(lt / 0.8) * (1 - smooth((lt - 5.0) / 1.0))
                num.blitp(f, M + 50, H - M - 100 + (1 - ease(lt / .8)) * 10, o)
                self._rule(f, M + 102, H - M - 72, 30 * ease((lt - .3) / .7), 1, self.gold, o)
                ttl.blitp(f, M + 140 + (1 - ease((lt - .4) / .8)) * 12, H - M - 100, ease((lt - .4) / .8) * o)
        # ---- cards
        if card and t >= card["t"]:
            lt = t - card["t"]; out = 1 - smooth((lt - card["hold"]) / 0.9)
            if card["kind"] == "phrase":
                kk = card["k"]; y0 = (H - kk.h) / 2 - 20
                kk.blitp(f, self.cx - kk.width / 2, y0, lt, out, at=card["at"] if card["at"] and len(card["at"]) == kk.n else None)
                wv = 140 * ease((lt - 0.2 - ((card["at"] or [0])[-1] if card["at"] else kk.n * 0.11)) / 0.9)
                self._rule(f, self.cx - wv / 2, y0 + kk.h + 30, wv, 2, self.gold, 0.9 * out)
            else:
                n = len(card["lines"]); bh = n * card["lh"]; x0 = int(self.cx - max(l.w - 32 for l in card["lines"]) / 2) + 24; y0 = (H - bh) / 2 - 14
                o_all = ease(lt / 0.9) * out
                card["q"].blitp(f, x0 - 112, y0 - 64, 0.5 * o_all)
                self._rule(f, x0 - 34, y0 + 6, 3, (bh + 30) * ease(lt / 1.1), self.gold, o_all)
                tw = sum(card["words"]); seen = 0
                # quoted aloud: the lines fill in across the time the speaker is saying it; otherwise at a reading pace
                span = max(1.0, card["spoken"][1] - card["spoken"][0] - 0.8) if card.get("spoken") else min(tw / card["wps"] * 0.9, 0.7 * card["hold"] - 0.9)
                for i, (ln, nw) in enumerate(zip(card["lines"], card["words"])):
                    at = (0.1 if card.get("spoken") else 0.6) + seen / tw * span; e = ease((lt - at) / 0.8)
                    ln.blitp(f, x0 - 16 + (1 - e) * 14, y0 + i * card["lh"] - 16, e * out); seen += nw
                card["cite"].blitp(f, x0 - 8, y0 + bh + 26, ease((lt - 0.8) / 0.9) * out)
        # ---- captions: a quiet lower-third band
        if (not card or t < card["t"] - 0.2) and tco <= 0:
            for a, b, sp in self.caps:
                if a <= t <= b + 0.5:
                    o = ease((t - a) / 0.4) * (1 - smooth((t - b) / 0.5))
                    bw = sp.w + 56; bx = (W - bw) // 2; by = H - M - 96
                    self._rule(f, bx, by, bw, 54, self.bgc, 0.5 * o)
                    self._rule(f, bx, by, bw, 1, self.gold, 0.7 * o)
                    sp.blitp(f, bx + 28, by + 11 + (1 - ease((t - a) / 0.4)) * 6, o)
        # ---- quiet stretches: the emblem breathes
        for a, b in self.idle:
            if a <= t <= b:
                o = ease((t - a) / 1.5) * (1 - smooth((t - b + 1.2) / 1.2)) * (0.55 + 0.15 * math.sin(t * 0.9))
                ex = self.cx - self.emblem.w / 2; ey = H / 2 - self.emblem.h / 2
                self.emblem.blitp(f, ex, ey, o)
                self._rule(f, ex - 70, H / 2, 70 * ease((t - a) / 2), 1, self.gold, o); self._rule(f, ex + self.emblem.w, H / 2, 70 * ease((t - a) / 2), 1, self.gold, o)
        # ---- study notes: they build up on the right as they are taught
        if self.notes and t >= self.notes[0]["t"] - 0.5:
            ro = ease((t - self.notes[0]["t"] + 0.5) / 1.0) * (1 - smooth((t - self.out_t + 1.0) / 0.9)) * (1 - tco)   # steps aside for the title
            self._rule(f, 872, 150, 1, 420 * ease((t - self.notes[0]["t"] + 0.5) / 1.2), self.gold, 0.45 * ro)
            self.notes_head.blitp(f, 900, 140, ro)
            shown = [n for n in self.notes if n["t"] <= t][-4:]
            y = 180
            for j, n in enumerate(shown):
                e = ease((t - n["t"]) / 0.8); newest = j == len(shown) - 1
                o = ro * e * (1.0 if newest else 0.62)
                n["num"].blitp(f, 896, y - 2 + (1 - e) * 10, o)
                for k2, l in enumerate(n["lines"]): l.blitp(f, 930 + (1 - e) * 14, y + 2 + k2 * 30 + (1 - e) * 10, o)
                y += n["h"]
        # ---- the voice line: thin mirrored bars that move with the speaker, quiet and low
        if self.bands is not None:
            vo = 0.55 * ease((u - ti) / 1.2) * (1 - smooth((t - self.out_t) / 0.8)) * (1 - 0.4 * calm)
            if vo > 0.01:
                bv = self.bands[min(len(self.bands) - 1, int(t * FPS))]; n = len(bv); vals = np.concatenate([bv[::-1], bv])
                bx = self.cx - (2 * n) * 7 / 2; base = H - M - 30
                for i, v in enumerate(vals):
                    hgt = 1 + v * 13
                    self._rule(f, bx + i * 7, base - hgt, 3, 2 * hgt, self.gold, vo * (0.5 + 0.5 * v))
        # ---- outro: the church, the website, service times
        if t >= self.out_t:
            lt = t - self.out_t; o = ease(lt / 0.8)
            if self.logo_big: self.logo_big.blitp(f, (W - 76) / 2, 190, o)
            self.outro_name.blitp(f, (W - self.outro_name.width) / 2, 290, lt - 0.3, o)
            y = 380
            for i, s in enumerate(self.outro): s.blitp(f, (W - s.w) / 2, y + i * 38, ease((lt - 0.9 - i * 0.25) / 0.8))
        if t0 > 0 and u < 0.8:   # out of the recording's own intro: the drawn picture fades up from black
            f *= np.float32(ease(u / 0.8))
        return f
