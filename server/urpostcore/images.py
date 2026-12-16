"""Picture generation with the organization's own key (M4).

Any service that speaks the OpenAI image API works (OpenAI itself, or a compatible server). The key is saved in the app
(sealed, shown only as set/not set) or taken from URPOST_IMAGE_* as a fallback. Each request uses the current
description, the organization's visible picture rules and an optional explicitly selected palette.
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
    out["no_text"] = bool(saved.get("no_text", True))
    out["guidelines"] = str(saved.get("guidelines") or "").strip()
    out["monthly_cap"] = int(saved.get("monthly_cap", DEFAULT_CAP))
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
    """Disconnect the service while keeping the team's picture rules and limit."""
    cur = load(settings, db, box, org_id)
    save(db, box, org_id, {**cur, "base_url": "", "model": "", "api_key": ""})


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


def picture_rules(cfg: dict) -> str:
    """All standing instructions are visible in the composer. They never suggest a subject or style."""
    rules = []
    if cfg.get("guidelines"):
        rules.append(cfg["guidelines"].strip())
    if cfg["no_text"]:
        rules.append("No text, letters, numbers, logos or watermarks.")
    if cfg["no_faces"]:
        rules.append("No people, faces, hands or portraits.")
    return "\n".join(rules)


def palette_rule(colors: dict | None) -> str:
    """Use only saved swatches. Studio display defaults are not generation instructions."""
    colors = colors or {}
    swatches = [colors[key] for key in ("primary", "dark", "accent", "light")
                if re.fullmatch(r"#[0-9a-fA-F]{6}", str(colors.get(key, "")))]
    return "Use these brand colours: " + ", ".join(dict.fromkeys(swatches)) + "." if swatches else ""


def build_prompt(prompt: str, rules: str, no_faces: bool) -> str:
    """Preserve the user's wording, punctuation and line breaks, including intentional scenery."""
    prompt = prompt.strip()
    if len(prompt) < 3:
        raise ImageError("Describe the picture you want in at least three characters.")
    if no_faces and PEOPLE.search(prompt):
        raise ImageError("Your setting only allows backgrounds and typography, so a picture of people can't be made. "
                         "Change the description or ask an admin to review the setting.")
    return prompt + ("\n\n" + rules if rules else "")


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
                elif raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
                    out.append((raw, "image/webp"))
    except httpx.HTTPError as e:
        raise ImageError(f"Couldn't reach the image service ({type(e).__name__})") from e
    if not out:
        raise ImageError("The image service sent nothing back")
    return out
