"""Google Fonts for white label. The list is bundled (`google_fonts.json`, Latin fonts with their category and weights), so
the picker works offline. A font a person picks is downloaded by the server once, from the Fontsource files on jsDelivr
(Latin subset, a few weights), kept under `<data>/fonts/<org>/<id>/` and served by core itself, so people's browsers never
ask Google or a CDN for anything. When the church look is saved, every downloaded font that is no longer in use is deleted.
Nothing here is secret."""

from __future__ import annotations

import json
import re
import shutil
from functools import lru_cache
from pathlib import Path

import httpx

CDN = "https://cdn.jsdelivr.net/fontsource/fonts/{id}@latest/latin-{weight}-{style}.woff2"
MAX_FILE = 600_000
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
# What the picker suggests first. Titles are usually serif or display faces; text wants a calm, readable sans or serif.
SUGGESTED = {
    "display": ["playfair-display", "cormorant-garamond", "dm-serif-display", "libre-baskerville", "lora", "merriweather", "cinzel", "abril-fatface", "dm-sans", "poppins"],
    "body": ["inter", "open-sans", "lato", "roboto", "nunito", "poppins", "work-sans", "dm-sans", "source-serif-4", "lora"],
}
TITLE_WEIGHTS = (600, 500, 700, 400)  # in order of preference for a title


class FontError(Exception):
    pass


@lru_cache(maxsize=1)
def catalog() -> dict[str, dict]:
    path = Path(__file__).with_name("google_fonts.json")
    return {f["id"]: f for f in json.loads(path.read_text())}


def find(font_id: str) -> dict | None:
    return catalog().get(font_id)


def search(q: str = "", category: str = "", limit: int = 60, offset: int = 0) -> dict:
    q = q.strip().lower()
    rows = [f for f in catalog().values() if (not category or f["category"] == category) and (not q or q in f["family"].lower())]
    return {"total": len(rows), "fonts": [{"id": f["id"], "family": f["family"], "category": f["category"]} for f in rows[offset:offset + limit]]}


def suggested(kind: str) -> list[dict]:
    return [{"id": i, "family": catalog()[i]["family"], "category": catalog()[i]["category"]} for i in SUGGESTED.get(kind, []) if i in catalog()]


def plan(font: dict, kind: str) -> list[tuple[int, str]]:
    """Which (weight, style) files to fetch. Titles: one title weight plus its italic (service titles are italic). Text: 400, 500, 700 and the 400 italic."""
    have, ital = set(font["w"]), set(font["i"])
    if kind == "display":
        w = next((x for x in TITLE_WEIGHTS if x in have), sorted(have)[0])
        out = [(w, "normal")]
        if w in ital:
            out.append((w, "italic"))
        return out
    out = [(w, "normal") for w in (400, 500, 700) if w in have] or [(sorted(have)[0], "normal")]
    if 400 in ital:
        out.append((400, "italic"))
    return out


def folder(fonts_dir: Path, org_id: int, font_id: str) -> Path:
    return fonts_dir / str(org_id) / font_id


def download(fonts_dir: Path, org_id: int, font_id: str, kind: str, transport: httpx.BaseTransport | None = None) -> None:
    """Fetches the files this font needs (those already on disk are kept). Raises FontError with words for a person."""
    font = find(font_id)
    if not font or not ID.match(font_id):
        raise FontError("That font isn't in the list.")
    dest = folder(fonts_dir, org_id, font_id)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with httpx.Client(timeout=30, transport=transport, follow_redirects=True) as c:
            for w, style in plan(font, kind):
                f = dest / f"{w}-{style}.woff2"
                if f.exists():
                    continue
                r = c.get(CDN.format(id=font_id, weight=w, style=style))
                if r.status_code != 200 or not r.content[:4] == b"wOF2" or len(r.content) > MAX_FILE:
                    raise FontError(f"Couldn't get {font['family']} (it answered {r.status_code}). Try again, or pick another font.")
                f.write_bytes(r.content)
    except httpx.HTTPError:
        raise FontError(f"Couldn't reach the font service to get {font['family']}. Check the server's internet and try again.")
    except FontError:
        raise


def info(fonts_dir: Path, org_id: int, slug: str, font_id: str, kind: str) -> dict | None:
    """What the browser needs to use a downloaded font; None when its files aren't on disk."""
    font = find(font_id)
    dest = folder(fonts_dir, org_id, font_id)
    if not font or not dest.is_dir():
        return None
    files = []
    for f in sorted(dest.glob("*.woff2")):
        w, style = f.stem.split("-")
        files.append({"weight": int(w), "style": style, "url": f"/api/public/fonts/{slug}/{font_id}/{f.name}"})
    if not files:
        return None
    normal = [x["weight"] for x in files if x["style"] == "normal"]
    title_w = next((w for w in TITLE_WEIGHTS if w in normal), normal[0] if normal else files[0]["weight"])
    return {"family": font["family"], "category": font["category"], "files": files, "title_weight": title_w,
            "title_italic": any(x["style"] == "italic" and x["weight"] == title_w for x in files)}


def cleanup(fonts_dir: Path, org_id: int, keep: set[str]) -> int:
    """Deletes every downloaded font of this organization that isn't in `keep`. Returns how many folders went."""
    root = fonts_dir / str(org_id)
    gone = 0
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir() and d.name not in keep:
                shutil.rmtree(d, ignore_errors=True)
                gone += 1
    return gone
