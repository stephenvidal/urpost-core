from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import update

from ..deps import Auth, current, require
from ..models import MediaItem, Organization
from ..storage import media_path

router = APIRouter(prefix="/api/thumbnail-settings", tags=["thumbnail-settings"])


@router.get("")
def get_settings(auth: Auth = Depends(current)):
    org = auth.scope.db.get(Organization, auth.org_id)
    return {"upcoming_thumbnail_id": org.upcoming_thumbnail_id, "version": org.thumbnail_settings_version or 0}


class SettingsIn(BaseModel):
    upcoming_thumbnail_id: int | None
    expected_version: int = Field(ge=0)


def validate_image(auth: Auth, request: Request, media_id: int) -> int:
    from PIL import Image, UnidentifiedImageError
    from ..thumbnail_fit import MAX_INPUT, convert

    m = auth.scope.get(MediaItem, media_id)
    if not m or m.content_type not in ("image/jpeg", "image/png") or m.offloaded_at:
        raise HTTPException(422, "Choose a readable JPEG or PNG from this library")
    try:
        path = media_path(request.app.state.settings.media_dir, m)
        with path.open('rb') as f:
            data = f.read(MAX_INPUT + 1)
        if not data or len(data) > MAX_INPUT:
            raise ValueError("size")
        data, mime = convert(data, m.content_type)
        import io
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ('JPEG', 'PNG') or im.get_format_mimetype() != mime:
                raise ValueError("format")
            if im.width < 1 or im.height < 1 or im.width * im.height > 40_000_000:
                raise ValueError("dimensions")
            im.load()
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose a readable JPEG or PNG up to 40 megapixels") from None
    return m.id


@router.put("")
def put_settings(body: SettingsIn, request: Request, auth: Auth = Depends(require("library.settings"))):
    result = auth.scope.db.execute(
        update(Organization).where(Organization.id == auth.org_id,
                                   Organization.thumbnail_settings_version == body.expected_version)
        .values(upcoming_thumbnail_id=body.upcoming_thumbnail_id,
                thumbnail_settings_version=body.expected_version + 1)
    )
    if result.rowcount != 1:
        raise HTTPException(409, "Thumbnail settings changed; refresh and review")
    if body.upcoming_thumbnail_id is not None:
        validate_image(auth, request, body.upcoming_thumbnail_id)
    auth.scope.audit("library.thumbnail_settings", "", upcoming_thumbnail_id=body.upcoming_thumbnail_id,
                     version=body.expected_version + 1)
    auth.scope.db.commit()
    return {"upcoming_thumbnail_id": body.upcoming_thumbnail_id, "version": body.expected_version + 1}
