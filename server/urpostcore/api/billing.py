from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import billing
from ..deps import Auth, get_db, require

router = APIRouter(prefix="/api/billing", tags=["billing"])


@router.post("/checkout")
def checkout(request: Request, auth: Auth = Depends(require("organization.manage"))):
    return billing.checkout(auth, request.app)


@router.post("/portal")
def portal(request: Request, auth: Auth = Depends(require("organization.manage"))):
    return billing.checkout(auth, request.app, portal=True)


@router.post("/stripe")
async def webhook(request: Request, db: Session = Depends(get_db)):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1_000_000:
            raise HTTPException(413, "Callback is too large.")
        raw.extend(chunk)
    await run_in_threadpool(billing.apply, request.app, db, bytes(raw), request.headers.get("stripe-signature", ""))
    return {"ok": True}
