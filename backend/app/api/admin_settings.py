"""The platform settings and the plans, editable by an administrator (see app/services/runtime_settings.py for what is and is not here, and why)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.deps import audit, require_admin
from app.db.models import User
from app.db.session import get_db
from app.services import runtime_settings as rs

router = APIRouter(prefix="/admin/settings", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("")
def read(db: Session = Depends(get_db)):
    rs.maybe_refresh(db)
    return rs.overview(db)


class PlansIn(BaseModel):
    features: dict[str, str] | None = None
    quotas: dict[str, dict[str, int | None]] | None = None


# the plan routes come before /{key}, which would otherwise take "plans" for a setting name
@router.put("/plans/all")
def save_plans(body: PlansIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        rs.save_plans(db, body.features, body.quotas, admin.id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    audit(db, request, admin.id, "admin.plans_set", "plans", "", features=body.features is not None, quotas=body.quotas is not None)
    return rs.overview(db)["plans"]


@router.delete("/plans/all")
def reset_plans(request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rs.reset_plans(db)
    audit(db, request, admin.id, "admin.plans_reset", "plans", "")
    return rs.overview(db)["plans"]


class ValueIn(BaseModel):
    value: Any


@router.put("/{key}")
def set_value(key: str, body: ValueIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if key not in rs.BY_KEY:
        raise HTTPException(404, "Unknown setting")
    old = rs.BY_KEY[key].get()
    try:
        v = rs.set_value(db, key, body.value, admin.id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    audit(db, request, admin.id, "admin.setting_set", "setting", key, old=old, new=v)
    return {"key": key, "value": v}


@router.delete("/{key}")
def reset_value(key: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if key not in rs.BY_KEY:
        raise HTTPException(404, "Unknown setting")
    rs.reset_value(db, key)
    audit(db, request, admin.id, "admin.setting_reset", "setting", key)
    return {"key": key, "value": rs.BY_KEY[key].get()}
