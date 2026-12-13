"""The text AI Ask urPost uses to turn a sentence into a plan (M4).

The organization's own key (Anthropic, OpenAI, or any OpenAI-compatible server) is saved in the app, sealed and shown only
as its last four characters, with URPOST_AI_* as a fallback. A monthly cost cap (default US$2) stops every call once the
estimated spend reaches it; the estimate comes from the tokens the service reports and the per-million rates saved with
the key, so it is an estimate, not a bill. The AI only suggests: the plan is checked in code and a person taps "Do it".
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import httpx

DEFAULTS = {
    "anthropic": {"base": "https://api.anthropic.com", "model": "claude-haiku-5-5"},
    "openai": {"base": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "compatible": {"base": "", "model": ""},
}
PROVIDERS = tuple(DEFAULTS)
DEFAULT_CAP = 2.0
DEFAULT_RATES = (1.0, 5.0)  # US$ per million tokens in, out: replace with the service's own prices


class AIError(Exception):
    pass


def _row_key(org_id: int) -> str:
    return f"ai:{org_id}"


def load(settings, db, box, org_id: int) -> dict:  # noqa: ANN001
    from .models import ServerState

    row = db.get(ServerState, _row_key(org_id))
    saved = box.open((row.value or {}).get("sealed")) if row else {}
    env = {"provider": settings.ai_provider, "api_key": settings.ai_api_key, "base_url": settings.ai_base_url, "model": settings.ai_model}
    out = {k: (saved.get(k) or env.get(k) or "") for k in env}
    out["provider"] = out["provider"] if out["provider"] in PROVIDERS else "anthropic"
    out["monthly_cap"] = float(saved["monthly_cap"]) if saved.get("monthly_cap") is not None else DEFAULT_CAP
    out["rate_in"] = float(saved.get("rate_in") or DEFAULT_RATES[0])
    out["rate_out"] = float(saved.get("rate_out") or DEFAULT_RATES[1])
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
    cur = load(settings, db, box, org_id)
    save(db, box, org_id, {**{k: cur[k] for k in ("provider", "base_url", "model", "monthly_cap", "rate_in", "rate_out")}, "api_key": ""})


def _month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def spent(db, org_id: int) -> float:
    from .models import ServerState

    row = db.get(ServerState, f"ai_used:{org_id}")
    v = (row.value if row else None) or {}
    return float(v.get("usd", 0.0)) if v.get("month") == _month() else 0.0


def add_spent(db, org_id: int, usd: float, calls: int = 1) -> None:  # noqa: ANN001
    from .models import ServerState

    key = f"ai_used:{org_id}"
    row = db.get(ServerState, key)
    prev = (row.value if row else None) or {}
    same = prev.get("month") == _month()
    value = {"month": _month(), "usd": round(spent(db, org_id) + usd, 6), "calls": (int(prev.get("calls", 0)) if same else 0) + calls}
    if row is None:
        db.add(ServerState(key=key, value=value))
    else:
        row.value = value


def calls(db, org_id: int) -> int:
    from .models import ServerState

    row = db.get(ServerState, f"ai_used:{org_id}")
    v = (row.value if row else None) or {}
    return int(v.get("calls", 0)) if v.get("month") == _month() else 0


def cost(cfg: dict, tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * cfg["rate_in"] + tokens_out * cfg["rate_out"]) / 1_000_000


def _explain(r: httpx.Response, key: str) -> str:
    if r.status_code in (401, 403):
        return "The AI service refused the key. Check it in Settings › AI providers › Writing."
    if r.status_code == 429:
        return "The AI service is busy or out of credit. Try again later."
    try:
        err = r.json().get("error")
        msg = str(err.get("message") if isinstance(err, dict) else err or "")
    except ValueError:
        msg = ""
    msg = msg.replace(key, "…") if key else msg
    return f"The AI service answered {r.status_code}" + (f": {msg[:200]}" if msg else "")


def chat(cfg: dict, system: str, user: str, transport: httpx.BaseTransport | None = None, max_tokens: int = 1500) -> tuple[str, int, int]:
    """One question, one answer. Returns (text, tokens in, tokens out); raises AIError in plain words."""
    if not cfg.get("api_key"):
        raise AIError("Add an AI key in Settings › AI providers › Writing first.")
    prov = cfg["provider"]
    base = (cfg.get("base_url") or DEFAULTS[prov]["base"]).rstrip("/")
    model = cfg.get("model") or DEFAULTS[prov]["model"]
    if not base or not model:
        raise AIError("Say which address and model to use in Settings › AI providers › Writing.")
    try:
        with httpx.Client(transport=transport, timeout=httpx.Timeout(20, read=90)) as c:
            if prov == "anthropic":
                r = c.post(f"{base}/v1/messages", headers={"x-api-key": cfg["api_key"], "anthropic-version": "2023-06-01"},
                           json={"model": model, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]})
                if r.status_code >= 400:
                    raise AIError(_explain(r, cfg["api_key"]))
                j = r.json()
                text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
                u = j.get("usage") or {}
                return text, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0))
            # OpenAI refuses response_format json_object unless the words say "json".
            if "json" not in f"{system} {user}".lower():
                user = f"{user}\n\nReply as JSON."
            body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "response_format": {"type": "json_object"}}
            # Newer OpenAI models (gpt-5, o-series) take max_completion_tokens, and their hidden reasoning counts against it.
            reasoning = bool(re.match(r"(gpt-5|o\d)", model))
            body["max_completion_tokens"] = max_tokens + (4000 if reasoning else 0)
            r = c.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {cfg['api_key']}"}, json=body)
            if r.status_code == 400 and "max_completion_tokens" in r.text:  # older or compatible servers
                body["max_tokens"] = body.pop("max_completion_tokens")
                r = c.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {cfg['api_key']}"}, json=body)
            if r.status_code >= 400:
                raise AIError(_explain(r, cfg["api_key"]))
            j = r.json()
            u = j.get("usage") or {}
            return ((j.get("choices") or [{}])[0].get("message") or {}).get("content") or "", int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0))
    except httpx.HTTPError as e:
        raise AIError(f"Couldn't reach the AI service ({type(e).__name__})") from e


def parse_json(text: str) -> dict:
    """The first JSON object in a model's answer, which may come wrapped in prose or a code fence."""
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise AIError("The AI didn't answer in a form urPost could use. Try rewording.")
    try:
        out = json.loads(m.group(0))
    except ValueError as e:
        raise AIError("The AI didn't answer in a form urPost could use. Try rewording.") from e
    if not isinstance(out, dict):
        raise AIError("The AI didn't answer in a form urPost could use. Try rewording.")
    return out
