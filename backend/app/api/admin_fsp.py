"""Administrator tools for the German conversation stations: list, read, validate, create or change, publish or hide, mark as reviewed.

The shipped stations are copied into the table on first use; an administrator's change is never overwritten by the shipped text. An administrator can also delete a station
(a shipped one is remembered as deleted so it is not copied back in); an editor can only hide it."""

from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import audit, require_editor
from app.db.models import FspAttempt, FspStation, User
from app.db.session import get_db
from app.services import fsp as svc
from app.services import tombstones

router = APIRouter(prefix="/admin/fsp", tags=["admin"], dependencies=[Depends(require_editor)])  # administrators and physician editors

MAX_BYTES = 200_000


class ReviewIn(BaseModel):
    status: str = Field(pattern="^(draft|reviewed)$")
    by: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=500)


class StationIn(BaseModel):
    data: dict
    published: bool = True
    review: ReviewIn | None = None


def _check_id(station_id: str) -> None:
    if not svc.ID_RE.match(station_id):
        raise HTTPException(422, "The station id must be 4-60 characters: lower-case letters, digits and dashes (for example anamnese-kopfschmerz).")


def _row_out(row: FspStation, attempts: int = 0) -> dict:
    d = row.data or {}
    return {"id": row.id, "title": (d.get("title") or {}), "kind": d.get("kind"), "free": d.get("free"), "steps": len(d.get("steps") or []), "published": row.published,
            "review": row.review or {}, "origin": row.origin, "updated_at": row.updated_at, "attempts": attempts}


@router.get("/stations")
def list_stations(db: Session = Depends(get_db)):
    svc.ensure_seeded(db)
    counts = dict(db.execute(select(FspAttempt.station_id, func.count()).group_by(FspAttempt.station_id)).all())
    rows = db.scalars(select(FspStation).order_by(FspStation.sort_order, FspStation.created_at))
    return {"items": [_row_out(r, int(counts.get(r.id, 0))) for r in rows]}


@router.get("/stations/{station_id}")
def read_station(station_id: str, db: Session = Depends(get_db)):
    svc.ensure_seeded(db)
    row = db.get(FspStation, station_id)
    if not row:
        raise HTTPException(404, "Station not found")
    return {**_row_out(row), "data": row.data}


class ValidateIn(BaseModel):
    data: dict


@router.post("/validate")
def validate(body: ValidateIn):
    """A dry run: the problems of a script, without saving anything."""
    return {"issues": svc.validate_station(body.data)}


@router.put("/stations/{station_id}")
def save_station(station_id: str, body: StationIn, request: Request, admin: User = Depends(require_editor), db: Session = Depends(get_db)):
    _check_id(station_id)
    if len(json.dumps(body.data, ensure_ascii=False)) > MAX_BYTES:
        raise HTTPException(413, "The station is too large")
    issues = svc.validate_station(body.data)
    if issues:
        raise HTTPException(422, {"message": "The station has problems", "issues": issues})
    svc.ensure_seeded(db)
    row = db.get(FspStation, station_id)
    created = row is None
    tombstones.unmark(db, "fsp", station_id)
    changed = created or row.data != body.data
    if created:
        row = FspStation(id=station_id, data=body.data, origin="admin", sort_order=int(db.scalar(select(func.coalesce(func.max(FspStation.sort_order), 0))) or 0) + 1)
        db.add(row)
    else:
        row.data = body.data
    row.published = body.published
    if body.review is not None:
        if body.review.status == "reviewed" and not body.review.by.strip():
            raise HTTPException(422, "Say who reviewed it (by).")
        row.review = {"status": body.review.status, "by": body.review.by.strip(), "note": body.review.note, "on": date.today().isoformat() if body.review.status == "reviewed" else "", "by_user": admin.id if body.review.status == "reviewed" else ""}
    elif changed:
        row.review = {"status": "draft", "by": "", "note": "Changed after the last review.", "on": ""}  # an edit makes the station a draft again
    elif not row.review:
        row.review = {"status": "draft", "by": "", "note": "", "on": ""}
    db.commit()
    audit(db, request, admin.id, "admin.fsp_station_created" if created else "admin.fsp_station_saved", "fsp_station", station_id, published=row.published, review=row.review.get("status"), changed=changed, role=admin.role)
    return _row_out(row)


@router.delete("/stations/{station_id}", status_code=204)
def delete_station(station_id: str, request: Request, admin: User = Depends(require_editor), db: Session = Depends(get_db)):
    """Delete a station for good. Its attempts stay (learners keep their history numbers) but can no longer be opened. A shipped station is remembered as deleted so it does not come back."""
    if admin.role != "admin":
        raise HTTPException(403, "Only an administrator can delete a station; an editor can hide it")
    svc.ensure_seeded(db)
    row = db.get(FspStation, station_id)
    if not row:
        raise HTTPException(404, "Station not found")
    if row.origin == "seed":
        tombstones.mark(db, "fsp", station_id)
    db.delete(row)
    db.commit()
    audit(db, request, admin.id, "admin.fsp_station_deleted", "fsp_station", station_id, origin=row.origin)
