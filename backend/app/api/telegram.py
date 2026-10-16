"""The case of the day on Telegram: the learner's link/unlink/pause (feature "daily"), Telegram's webhook, the daily push for an outside scheduler, and the administrator's webhook set-up.

The webhook and the cron address carry long secrets from the environment (compared in constant time); without them (or without the bot token) the feature is off and every address answers 404.
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import audit, feature_required, require_admin
from app.db.models import TelegramLink, TelegramLinkCode, User
from app.db.session import get_db
from app.services import telegram as svc

router = APIRouter(prefix="/telegram", tags=["telegram"])


def _same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


@router.get("/status")
def status(user: User = Depends(feature_required("daily")), db: Session = Depends(get_db)):
    link = db.get(TelegramLink, user.id)
    return {"enabled": svc.enabled(), "bot_username": settings.TELEGRAM_BOT_USERNAME if svc.enabled() else "", "linked": link is not None, "notify": bool(link and link.notify)}


@router.post("/link-code")
def link_code(user: User = Depends(feature_required("daily")), db: Session = Depends(get_db)):
    if not svc.enabled():
        raise HTTPException(404, "Telegram is not set up")
    code = svc.new_code(db, user)
    return {"code": code, "url": f"https://t.me/{settings.TELEGRAM_BOT_USERNAME}?start={code}", "expires_in_minutes": svc.CODE_MINUTES}


class NotifyIn(BaseModel):
    notify: bool


@router.post("/notify")
def notify(body: NotifyIn, user: User = Depends(feature_required("daily")), db: Session = Depends(get_db)):
    link = db.get(TelegramLink, user.id)
    if not link:
        raise HTTPException(404, "Telegram is not linked")
    link.notify = body.notify
    db.commit()
    return {"notify": link.notify}


@router.post("/unlink", status_code=204)
def unlink(user: User = Depends(feature_required("daily")), db: Session = Depends(get_db)):
    link = db.get(TelegramLink, user.id)
    if link:
        db.delete(link)
    for c in db.query(TelegramLinkCode).filter(TelegramLinkCode.user_id == user.id):
        db.delete(c)
    db.commit()


@router.post("/webhook/{secret}")
async def webhook(secret: str, request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None), db: Session = Depends(get_db)):
    if not svc.enabled() or not _same(secret, settings.TELEGRAM_WEBHOOK_SECRET) or not _same(x_telegram_bot_api_secret_token or "", settings.TELEGRAM_WEBHOOK_SECRET):
        raise HTTPException(404, "Not found")
    try:
        update = await request.json()
    except ValueError:
        return {}
    try:
        svc.handle_update(db, update if isinstance(update, dict) else {})
    except Exception:  # noqa: BLE001 - Telegram retries on an error status: never answer one for a single bad update
        svc.logger.exception("telegram update failed")
    return {}


@router.post("/cron/{secret}")
def cron(secret: str, db: Session = Depends(get_db)):
    if not svc.enabled() or not _same(secret, settings.TELEGRAM_CRON_SECRET):
        raise HTTPException(404, "Not found")
    return svc.send_daily(db)


@router.post("/admin/set-webhook")
def set_webhook(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Tell Telegram where to send the updates (the public address of this API and the secret). Run once after the settings are in place."""
    if not svc.enabled() or not settings.BACKEND_URL:
        raise HTTPException(409, "Set TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME, TELEGRAM_WEBHOOK_SECRET and BACKEND_URL first")
    url = f"{settings.BACKEND_URL.rstrip('/')}{settings.API_PREFIX}/telegram/webhook/{settings.TELEGRAM_WEBHOOK_SECRET}"
    out = svc.api_call("setWebhook", {"url": url, "secret_token": settings.TELEGRAM_WEBHOOK_SECRET, "allowed_updates": ["message", "callback_query"]})
    audit(db, request, admin.id, "admin.telegram_set_webhook", "telegram", "", ok=bool(out and out.get("ok")))
    return {"ok": bool(out and out.get("ok"))}
