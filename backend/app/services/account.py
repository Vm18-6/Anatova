"""Deleting an account together with everything the learner created ("right to erasure").

Almost everything hangs off `users.id` with ON DELETE CASCADE (profile, conversations and messages, attempts, flashcards, plans, progress,
usage counters, sessions, subscription and billing requests), so deleting the user row removes it. Three things do not cascade and are handled here:
private documents (their foreign key is SET NULL, which would turn a private upload into an ownerless one), questions the learner generated,
and the audit trail, which stays (it is a security record) but loses everything that identifies the person.
"""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, Question, User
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
