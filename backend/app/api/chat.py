from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.languages import ACTIVE_LANGUAGE_PATTERN
from app.ai.answer_engine import DEPTHS, FORMATS, MODE_TO_INTENT, PROMPT_VERSION, TEMPLATES
from app.core.deps import feature_required, get_current_user
from app.db.models import Bookmark, Conversation, Feedback, MedicalSource, Message, User
from app.db.session import get_db
from app.services.chat import chat_events, citations_out, message_out, sse

router = APIRouter(tags=["chat"])


_MODE = "^(auto|disease|pharmacology|clinical_case|emergency|oral_exam|osce|lab_interpretation|evidence_based_medicine|mind_map|active_recall)$"
_DEPTH = "^(quick|exam|deep)$"
_FORMAT = "^(balanced|visual|concise|detailed|clinical)$"


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)
    mode: str | None = Field(default=None, pattern=_MODE)  # answer mode; null/"auto" = classify the question
    depth: str | None = Field(default=None, pattern=_DEPTH)
    learning_format: str | None = Field(default=None, pattern=_FORMAT)


class RegenerateIn(BaseModel):
    conversation_id: str
    message_id: str
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)
    mode: str | None = Field(default=None, pattern=_MODE)
    depth: str | None = Field(default=None, pattern=_DEPTH)
    learning_format: str | None = Field(default=None, pattern=_FORMAT)


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    archived: bool | None = None


class FeedbackIn(BaseModel):
    rating: int = Field(ge=-1, le=1)
    category: str = Field(default="", max_length=30)
    comment: str = Field(default="", max_length=2000)


class BookmarkIn(BaseModel):
    kind: str = Field(pattern="^(message|question|flashcard|case|source|research)$")
    ref_id: str = Field(max_length=36)
    note: str = Field(default="", max_length=1000)


def _owned_conversation(db: Session, user: User, conv_id: str) -> Conversation:
    conv = db.get(Conversation, conv_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return conv


def _stream(events):
    def gen():
        for ev in events:
            yield sse(ev)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/chat/modes")
def chat_modes(user: User = Depends(get_current_user)):
    """The answer modes the selector offers, with the prompt-template version in use. Public metadata only (no prompt text)."""
    return {
        "prompt_version": PROMPT_VERSION, "depths": list(DEPTHS), "formats": list(FORMATS),
        "modes": [{"id": "auto", "intent": None, "template": None}] + [
            {"id": m, "intent": i, "template": TEMPLATES[i].id} for m, i in MODE_TO_INTENT.items()
        ],
    }


@router.post("/chat/stream")
def chat_stream(body: ChatIn, user: User = Depends(feature_required("chat"))):
    return _stream(chat_events(user.id, body.conversation_id, body.message, language=body.language, answer_mode=body.mode, depth=body.depth, learning_format=body.learning_format))


@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(feature_required("chat"))):
    last = None
    for ev in chat_events(user.id, body.conversation_id, body.message, language=body.language, answer_mode=body.mode, depth=body.depth, learning_format=body.learning_format):
        if ev["type"] == "error":
            err = ev["error"] if isinstance(ev["error"], dict) else {}
            code = 429 if err.get("code") == "quota_exceeded" else 404 if err.get("message") == "Conversation not found" else 400
            raise HTTPException(code, ev["error"])
        if ev["type"] == "done":
            last = ev
    if not last:
        raise HTTPException(500, "No response generated")
    return last


@router.post("/chat/regenerate/stream")
def regenerate_stream(body: RegenerateIn, user: User = Depends(feature_required("chat"))):
    return _stream(chat_events(user.id, body.conversation_id, "", language=body.language, regenerate_message_id=body.message_id, answer_mode=body.mode, depth=body.depth, learning_format=body.learning_format))


@router.get("/conversations")
def list_conversations(
    q: str | None = None, archived: bool = False, limit: int = Query(50, le=200), offset: int = 0,
    user: User = Depends(feature_required("chat_history")), db: Session = Depends(get_db),
):
    stmt = select(Conversation).where(Conversation.user_id == user.id, Conversation.archived == archived, Conversation.mode == "chat")
    if q:
        like = f"%{q.strip()}%"
        matching = select(Message.conversation_id).where(Message.content.ilike(like))
        stmt = stmt.where(or_(Conversation.title.ilike(like), Conversation.id.in_(matching)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": [{"id": c.id, "title": c.title, "language": c.language, "updated_at": c.updated_at, "created_at": c.created_at, "archived": c.archived} for c in rows]}


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, user: User = Depends(feature_required("chat_history")), db: Session = Depends(get_db)):
    conv = _owned_conversation(db, user, conv_id)
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv.id, Message.superseded.is_(False)).order_by(Message.created_at)).all()
    bookmarked = set(db.scalars(select(Bookmark.ref_id).where(Bookmark.user_id == user.id, Bookmark.kind == "message")))
    fb = {f.message_id: f.rating for f in db.scalars(select(Feedback).where(Feedback.user_id == user.id, Feedback.message_id.in_([m.id for m in msgs])))}
    items = []
    for m in msgs:
        d = message_out(db, m)
        d["bookmarked"] = m.id in bookmarked
        d["feedback"] = fb.get(m.id, 0)
        items.append(d)
    return {"id": conv.id, "title": conv.title, "language": conv.language, "messages": items}


@router.patch("/conversations/{conv_id}")
def patch_conversation(conv_id: str, body: ConversationPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conversation(db, user, conv_id)
    if body.title is not None:
        conv.title = body.title.strip() or conv.title
    if body.archived is not None:
        conv.archived = body.archived
    db.commit()
    return {"id": conv.id, "title": conv.title, "archived": conv.archived}


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(_owned_conversation(db, user, conv_id))
    db.commit()


@router.post("/messages/{message_id}/feedback")
def message_feedback(message_id: str, body: FeedbackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.get(Message, message_id)
    if not m:
        raise HTTPException(404, "Message not found")
    _owned_conversation(db, user, m.conversation_id)
    existing = db.scalar(select(Feedback).where(Feedback.user_id == user.id, Feedback.message_id == message_id))
    if existing:
        existing.rating, existing.category, existing.comment = body.rating, body.category, body.comment
    else:
        db.add(Feedback(user_id=user.id, message_id=message_id, target_id=message_id, rating=body.rating, category=body.category, comment=body.comment))
    db.commit()
    return {"ok": True}


@router.get("/messages/{message_id}/sources")
def message_sources(message_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.get(Message, message_id)
    if not m:
        raise HTTPException(404, "Message not found")
    _owned_conversation(db, user, m.conversation_id)
    return {"sources": citations_out(db, message_id)}


@router.get("/bookmarks")
def list_bookmarks(kind: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Bookmark).where(Bookmark.user_id == user.id).order_by(Bookmark.created_at.desc())
    if kind:
        stmt = stmt.where(Bookmark.kind == kind)
    out = []
    for b in db.scalars(stmt.limit(200)):
        item = {"id": b.id, "kind": b.kind, "ref_id": b.ref_id, "note": b.note, "created_at": b.created_at, "preview": ""}
        if b.kind == "message":
            m = db.get(Message, b.ref_id)
            item["preview"] = (m.content[:200] if m else "(deleted)")
            item["conversation_id"] = m.conversation_id if m else None
        elif b.kind == "source":
            s = db.get(MedicalSource, b.ref_id)
            item["preview"] = s.title if s else "(deleted)"
        out.append(item)
    return {"items": out}


@router.post("/bookmarks", status_code=201)
def add_bookmark(body: BookmarkIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.kind == "message":
        m = db.get(Message, body.ref_id)
        if not m:
            raise HTTPException(404, "Message not found")
        _owned_conversation(db, user, m.conversation_id)
    existing = db.scalar(select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.kind == body.kind, Bookmark.ref_id == body.ref_id))
    if existing:
        return {"id": existing.id}
    b = Bookmark(user_id=user.id, kind=body.kind, ref_id=body.ref_id, note=body.note)
    db.add(b)
    db.commit()
    return {"id": b.id}


@router.delete("/bookmarks", status_code=204)
def remove_bookmark(kind: str, ref_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    b = db.scalar(select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.kind == kind, Bookmark.ref_id == ref_id))
    if b:
        db.delete(b)
        db.commit()
