"""Picture generation with the organization's own key (M4).

Any service that speaks the OpenAI image API works (OpenAI itself, or a compatible server). The key is saved in the app
(sealed, shown only as set/not set) or taken from URPOST_IMAGE_* as a fallback, like the other logins. Pictures are
backgrounds for posts and thumbnails: the prompt asks for no lettering, because words are added in the designer, and
a switch ("Only backgrounds and typography") stops every request that asks for people. Each picture lands in the library
marked as generated, with a description for people who can't see it (alt text).
"""

from __future__ import annotations

import base64
import re
from datetime import datetime, timezone

import httpx

DEFAULT_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-image-1"
DEFAULT_CAP = 60  # pictures a month, so a slip can't run up a bill
MAX_COUNT = 4
SHAPES = {"landscape": "1536x1024", "square": "1024x1024", "portrait": "1024x1536"}
PEOPLE = re.compile(r"\b(person|people|man|men|woman|women|boy|girl|child|children|kid|kids|face|faces|portrait|crowd|"
                    r"congregation|pastor|preacher|bishop|speaker|worshipper|worshippers|family|couple|hands?|selfie)\b", re.I)


class ImageError(Exception):
    pass


def _row_key(org_id: int) -> str:
    return f"images:{org_id}"


def load(settings, db, box, org_id: int) -> dict:  # noqa: ANN001
    """What is saved for this organization over what the server's environment says."""
    from .models import ServerState

    row = db.get(ServerState, _row_key(org_id))
    saved = box.open((row.value or {}).get("sealed")) if row else {}
    env = {"base_url": settings.image_base_url, "model": settings.image_model, "api_key": settings.image_api_key}
    out = {k: (saved.get(k) or env.get(k) or "") for k in env}
    out["no_faces"] = bool(saved.get("no_faces", False))
    out["monthly_cap"] = int(saved.get("monthly_cap") or DEFAULT_CAP)
    return out


def save(db, box, org_id: int, values: dict) -> None:  # noqa: ANN001
    from .models import ServerState

    row = db.get(ServerState, _row_key(org_id))
    sealed = box.seal(values)
    if row is None:
        db.add(ServerState(key=_row_key(org_id), value={"sealed": sealed}))
    else:
        row.value = {"sealed": sealed}


def forget_key(db, box, org_id: int, settings) -> None:  # noqa: ANN001
    """Takes the saved key away; the faces switch and the cap stay."""
    cur = load(settings, db, box, org_id)
    save(db, box, org_id, {"base_url": "", "model": "", "api_key": "", "no_faces": cur["no_faces"], "monthly_cap": cur["monthly_cap"]})


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def used(db, org_id: int) -> int:
    from .models import ServerState

    row = db.get(ServerState, f"images_used:{org_id}")
    v = (row.value if row else None) or {}
    return int(v.get("n", 0)) if v.get("month") == _month() else 0


def add_used(db, org_id: int, n: int) -> None:  # noqa: ANN001
    from .models import ServerState

    key = f"images_used:{org_id}"
    row = db.get(ServerState, key)
    value = {"month": _month(), "n": used(db, org_id) + n}
    if row is None:
        db.add(ServerState(key=key, value=value))
    else:
        row.value = value


def build_prompt(prompt: str, colors: dict | None, no_faces: bool) -> str:
    """The brief sent to the model: the person's words, the church's colours, no lettering, and the faces rule."""
    prompt = " ".join(prompt.split())[:600]
    if no_faces and PEOPLE.search(prompt):
        raise ImageError("Your setting only allows backgrounds and typography, so a picture of people can't be made. "
                         "Describe a scene, light or texture instead, or change the setting.")
    parts = ["A background image for a church social post or video thumbnail.", prompt]
    pal = [v for k, v in (colors or {}).items() if k in ("primary", "dark", "accent") and re.fullmatch(r"#[0-9a-fA-F]{6}", str(v))]
    if pal:
        parts.append("Use this colour palette: " + ", ".join(pal) + ".")
    parts.append("No text, letters, numbers, logos or watermarks anywhere in the image; words are added separately. "
                 "Leave calm space for a headline.")
    if no_faces:
        parts.append("No people, faces, hands or portraits: only light, landscapes, textures and abstract shapes.")
    return " ".join(parts)


def _explain(r: httpx.Response, key: str) -> str:
    if r.status_code in (401, 403):
        return "The image service refused the key. Check it in Settings › AI providers › Pictures."
    if r.status_code == 429:
        return "The image service is busy or out of credit. Try again later."
    try:
        msg = str((r.json().get("error") or {}).get("message") or "")
    except ValueError:
        msg = ""
    msg = msg.replace(key, "…") if key else msg
    return f"The image service answered {r.status_code}" + (f": {msg[:200]}" if msg else "")


def generate(cfg: dict, prompt: str, shape: str, n: int, transport: httpx.BaseTransport | None = None) -> list[tuple[bytes, str]]:
    """Asks the service for `n` pictures. Returns (bytes, content type) for each; raises ImageError in plain words."""
    if not cfg.get("api_key"):
        raise ImageError("Add an image service key in Settings › AI providers › Pictures first.")
    size = SHAPES.get(shape)
    if size is None:
        raise ImageError("Shape must be landscape, square or portrait")
    base = (cfg.get("base_url") or DEFAULT_BASE).rstrip("/")
    model = cfg.get("model") or DEFAULT_MODEL
    body = {"model": model, "prompt": prompt, "n": n, "size": size}
    if not model.startswith("gpt-image"):
        body["response_format"] = "b64_json"
    try:
        with httpx.Client(transport=transport, timeout=httpx.Timeout(30, read=180)) as c:
            r = c.post(f"{base}/images/generations", json=body, headers={"Authorization": f"Bearer {cfg['api_key']}"})
            if r.status_code >= 400:
                raise ImageError(_explain(r, cfg["api_key"]))
            out: list[tuple[bytes, str]] = []
            for item in (r.json().get("data") or [])[:n]:
                if item.get("b64_json"):
                    raw = base64.b64decode(item["b64_json"])
                elif item.get("url"):
                    got = c.get(item["url"])
                    got.raise_for_status()
                    raw = got.content
                else:
                    continue
                if raw.startswith(b"\x89PNG"):
                    out.append((raw, "image/png"))
                elif raw.startswith(b"\xff\xd8"):
                    out.append((raw, "image/jpeg"))
    except httpx.HTTPError as e:
        raise ImageError(f"Couldn't reach the image service ({type(e).__name__})") from e
    if not out:
        raise ImageError("The image service sent nothing back")
    return out
