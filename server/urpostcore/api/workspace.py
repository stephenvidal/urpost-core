"""Autosaves have no approval or scheduling effects."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..deps import Auth, require
from ..workspace import describe, read, write

router = APIRouter(prefix="/api/workspace", tags=["workspace"])


class Draft(BaseModel):
    version: int = Field(ge=0)
    kind: Literal["post", "broadcast"] = "post"
    title: str = Field("", max_length=500)
    body: str = Field("", max_length=100000)
    media_id: str = Field("", pattern=r"^[0-9]{0,15}$")
    plan: dict = Field(default_factory=dict)
    versions: dict[Literal["facebook", "instagram", "youtube"], str] = Field(default_factory=dict)
    use_default: bool = True


@router.get("/draft")
def draft(auth: Auth = Depends(require("content.write"))):
    return describe(read(auth, "compose", private=True))


@router.put("/draft")
def autosave(body: Draft, auth: Auth = Depends(require("content.write"))):
    if len(body.model_dump_json()) > 140000:
        raise HTTPException(413, "Draft too large to autosave. Save it as a post.")
    if not set(body.plan).issubset({"goal", "starts_on", "ends_on", "channels", "name", "brief"}):
        raise HTTPException(422, "Unknown plan fields")
    for key, value in body.plan.items():
        if key == "channels":
            if not isinstance(value, list) or any(v not in ("facebook", "instagram", "youtube") for v in value):
                raise HTTPException(422, "Unknown platform")
        elif value is not None and not isinstance(value, str):
            raise HTTPException(422, "Invalid plan")
    return describe(write(auth, "compose", body.model_dump(exclude={"version"}), body.version, private=True))


@router.delete("/draft")
def clear(version: int, auth: Auth = Depends(require("content.write"))):
    # Keep the version so an older tab can never resurrect discarded words.
    return describe(write(auth, "compose", {}, version, private=True))
