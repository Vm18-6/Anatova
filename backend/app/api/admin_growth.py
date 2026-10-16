"""Growth numbers for the administrator (counts of accounts, no personal data): see app/services/growth.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import require_admin
from app.db.session import get_db
from app.services import growth

router = APIRouter(prefix="/admin/growth", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("")
def growth_report(days: int = Query(30, ge=7, le=90), db: Session = Depends(get_db)):
    return growth.report(db, days)
