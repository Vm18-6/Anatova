"""Remembering what an administrator deleted from the shipped content.

The shipped lessons, doctor conversations and glossary terms are copied into the database the first time they are needed. If an administrator deletes one, it must not come back on the
next start, so its id is kept in a small list (in `app_settings`, key `deleted.<kind>`). Content an administrator added themselves is simply deleted.
"""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AppSetting


def _key(kind: str) -> str:
    return f"deleted.{kind}"


def deleted(db: Session, kind: str) -> set[str]:
    row = db.get(AppSetting, _key(kind))
    return set(row.value) if row and isinstance(row.value, list) else set()


def mark(db: Session, kind: str, item_id: str) -> None:
    ids = deleted(db, kind) | {item_id}
    row = db.get(AppSetting, _key(kind))
    if row:
        row.value = sorted(ids)
    else:
        db.add(AppSetting(key=_key(kind), value=sorted(ids)))
    db.flush()


def unmark(db: Session, kind: str, item_id: str) -> None:
    """A deleted id that an administrator creates again is allowed back."""
    ids = deleted(db, kind) - {item_id}
    row = db.get(AppSetting, _key(kind))
    if row:
        row.value = sorted(ids)
        db.flush()


def commit_seed(db: Session) -> None:
    """Commit freshly copied shipped content. Two requests can arrive together on the first visit and both try to copy it; the second one loses the race, which is fine:
    the content is there, so its failed insert is rolled back instead of becoming an error page."""
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
