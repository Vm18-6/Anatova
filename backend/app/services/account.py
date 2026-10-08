"""Deleting an account together with everything the learner created ("right to erasure").

Almost everything hangs off `users.id` with ON DELETE CASCADE (profile, conversations and messages, attempts, flashcards, plans, progress,
usage counters, sessions, subscription and billing requests), so deleting the user row removes it. Three things do not cascade and are handled here:
private documents (their foreign key is SET NULL, which would turn a private upload into an ownerless one), questions the learner generated,
and the audit trail, which stays (it is a security record) but loses everything that identifies the person.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import delete, inspect, select, update
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, Profile, Question, RefreshToken, User
from app.db.session import Base
from app.rag import ingest as rag_ingest


def delete_account(db: Session, user: User) -> None:
    user_id = user.id
    for doc in list(db.scalars(select(Document).where(Document.owner_id == user_id))):
        rag_ingest.delete_document(db, doc)  # removes the chunks and their vectors too
    db.execute(delete(Question).where(Question.created_by == user_id, Question.status != "approved"))
    db.execute(update(Question).where(Question.created_by == user_id).values(created_by=None))
    db.execute(update(AuditLog).where(AuditLog.user_id == user_id).values(user_id=None, ip="", user_agent="", meta={}))
    db.execute(update(AuditLog).where(AuditLog.entity_id == user_id).values(entity_id=""))
    db.delete(user)
    db.commit()


_NOT_EXPORTED = {RefreshToken.__tablename__}  # sign-in sessions: hashes of secrets, nothing the learner wrote or did


def _plain(value: Any) -> Any:
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    return str(value)


def export_account(db: Session, user: User) -> dict:
    """Everything the platform holds about the learner, as plain JSON (the right of access / data portability): the account, the profile and every
    table that has rows of theirs (conversations, attempts, flashcards, plans, progress, feedback, documents' metadata, ...). Secrets (password hash,
    session tokens) are never included."""
    out: dict[str, Any] = {
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "account": {"id": user.id, "email": user.email, "role": user.role, "email_verified": bool(user.email_verified), "google_linked": bool(user.google_sub), "created_at": _plain(user.created_at)},
    }
    profile = db.get(Profile, user.id)
    if profile:
        out["profile"] = _plain({c.key: getattr(profile, c.key) for c in inspect(Profile).column_attrs if c.key != "user_id"})
    for mapper in sorted(Base.registry.mappers, key=lambda m: m.class_.__tablename__):
        cls, table = mapper.class_, mapper.class_.__tablename__
        if table in _NOT_EXPORTED or cls in (User, Profile):
            continue
        owner = "user_id" if hasattr(cls, "user_id") else "owner_id" if hasattr(cls, "owner_id") else None
        if owner is None or table == "audit_logs":
            continue
        rows = list(db.scalars(select(cls).where(getattr(cls, owner) == user.id)))
        if rows:
            skip = {owner, "token_hash", "embedding", "vector"}
            out[table] = [_plain({c.key: getattr(r, c.key) for c in inspect(cls).column_attrs if c.key not in skip}) for r in rows]
    return out
