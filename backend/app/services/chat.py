"""Chat orchestration: persistence + research pipeline + streaming events."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.answer_engine import plan_answer
from app.ai.prompts import detect_language
from app.ai.providers import ChatMessage
from app.core.config import settings
from app.core.security import utcnow
from app.db.models import Citation, Conversation, MedicalSource, Message, Profile, User
from app.research.engine import ResearchOptions, research_events
from app.research.repo import source_dict
from app.services import entitlements as ent
from app.services.learner_prefs import teaching_prefs
from app.services.personalization import learner_context

logger = logging.getLogger("anatova.chat")


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def message_out(db: Session, m: Message, with_citations: bool = True) -> dict:
    d = {
        "id": m.id, "conversation_id": m.conversation_id, "role": m.role, "content": m.content, "provider": m.provider, "model": m.model,
        "latency_ms": m.latency_ms, "superseded": m.superseded, "created_at": m.created_at,
        "meta": {k: v for k, v in (m.meta or {}).items() if k in ("plan", "conflicts", "source_verified", "citation", "degraded", "emergency", "role", "timings", "answer", "quality")},
    }
    if with_citations and m.role == "assistant":
        d["citations"] = citations_out(db, m.id)
    return d


def citations_out(db: Session, message_id: str) -> list[dict]:
    rows = db.execute(
        select(Citation, MedicalSource).join(MedicalSource, MedicalSource.id == Citation.source_id).where(Citation.message_id == message_id).order_by(Citation.marker)
    ).all()
    out = []
    for c, s in rows:
        d = source_dict(s)
        d.update(marker=c.marker, quote=c.quote, relevance=round(c.relevance, 3), cited=c.cited_in_text, citation_id=c.id)
        out.append(d)
    return out


def persist_citations(db: Session, message_id: str, sources: list[dict]) -> None:
    for s in sources:
        db.add(
            Citation(
                message_id=message_id, source_id=s["id"], chunk_id=(s.get("chunk_ids") or [None])[0], marker=s["marker"],
                quote=(s.get("snippets") or [""])[0][:600], relevance=s.get("relevance", 0.0), cited_in_text=bool(s.get("cited")), validated=True,
            )
        )
    db.commit()


def build_history(db: Session, conv_id: str, before: Message | None = None, limit: int = 8) -> list[ChatMessage]:
    q = select(Message).where(Message.conversation_id == conv_id, Message.superseded.is_(False)).order_by(Message.created_at)
    msgs = list(db.scalars(q))
    if before is not None:
        msgs = [m for m in msgs if m.created_at < before.created_at and m.id != before.id]
    return [ChatMessage(m.role, m.content) for m in msgs[-limit:] if m.role in ("user", "assistant")]


def chat_events(
    user_id: str,
    conversation_id: str | None,
    text: str,
    *,
    language: str | None = None,
    regenerate_message_id: str | None = None,
    mode: str = "chat",
    answer_mode: str | None = None,
    depth: str | None = None,
    learning_format: str | None = None,
) -> Iterator[dict]:
    """Runs one chat turn with its own DB session (safe inside a StreamingResponse generator)."""
    from app.db import session as dbsession

    with dbsession.SessionLocal() as db:
        user = db.get(User, user_id)
        profile = db.get(Profile, user_id)
        lang = language or (profile.language if profile else "en")
        try:
            ent.consume_quota(db, user, "chat")
        except Exception as e:  # noqa: BLE001 - HTTPException carries the detail
            detail = getattr(e, "detail", {"message": str(e)})
            yield {"type": "error", "error": detail}
            return

        conv: Conversation | None = None
        if conversation_id:
            conv = db.get(Conversation, conversation_id)
            if not conv or conv.user_id != user_id:
                yield {"type": "error", "error": {"message": "Conversation not found"}}
                return

        old_assistant: Message | None = None
        history_cut: Message | None = None
        if regenerate_message_id:
            old_assistant = db.get(Message, regenerate_message_id)
            if not old_assistant or not conv or old_assistant.conversation_id != conv.id or old_assistant.role != "assistant":
                yield {"type": "error", "error": {"message": "Message not found"}}
                return
            prev = db.scalars(
                select(Message).where(Message.conversation_id == conv.id, Message.role == "user", Message.created_at < old_assistant.created_at).order_by(Message.created_at.desc())
            ).first()
            if not prev:
                yield {"type": "error", "error": {"message": "Nothing to regenerate from"}}
                return
            text, history_cut = prev.content, prev
        if conv is None:
            conv = Conversation(user_id=user_id, title=text.strip().replace("\n", " ")[:60] or "New conversation", language=lang, mode=mode)
            db.add(conv)
            db.commit()
        user_msg = history_cut
        if not regenerate_message_id:
            user_msg = Message(conversation_id=conv.id, role="user", content=text)
            db.add(user_msg)
            db.commit()
        if not language:  # the language the user actually writes in wins over the profile default
            lang = detect_language(text) or lang
        yield {"type": "meta", "conversation_id": conv.id, "user_message_id": user_msg.id if user_msg else None}

        if old_assistant:  # regenerate keeps the mode/depth the original answer was produced with unless the caller says otherwise
            prev_plan = (old_assistant.meta or {}).get("answer") or {}
            answer_mode = answer_mode or prev_plan.get("requested_mode")
            depth = depth or prev_plan.get("depth")
            learning_format = learning_format or prev_plan.get("format")
        aplan = plan_answer(text, mode=answer_mode, depth=depth, learning_format=learning_format, profile_prefs=(profile.preferences if profile else None))
        yield {"type": "answer_plan", "answer": aplan.meta()}

        features = ent.user_features(db, user)
        plan = ent.user_plan(db, user)
        learner = learner_context(db, user_id) if "personalization" in features else _basic_context(profile)
        if aplan.learning_format:  # an explicit choice for this request beats the saved learning style
            learner = {**learner, "learning_style": aplan.learning_format}
        opts = ResearchOptions(
            mode="chat", language=lang, allow_live="live_literature" in features and "chat" in features, plan_tier=plan,
            max_sources=3 if plan == "FREE" else 6, user_id=user_id, history=build_history(db, conv.id, before=user_msg),
            learner=learner, conflicts=False, answer_plan=aplan,
        )
        if "advanced_ai" not in features:
            opts.plan_tier = "FREE"
        final: dict | None = None
        try:
            for ev in research_events(db, text, opts):
                if ev["type"] == "done":
                    final = ev["result"]
                elif ev["type"] == "answer":
                    yield ev
                else:
                    yield ev
        except Exception as e:  # noqa: BLE001
            logger.exception("chat pipeline failed")
            yield {"type": "error", "error": {"message": f"Internal error: {type(e).__name__}"}}
            return
        if final is None:
            yield {"type": "error", "error": {"message": "No result"}}
            return
        if old_assistant:
            old_assistant.superseded = True
        diag = final["diagnostics"]
        assistant = Message(
            conversation_id=conv.id, role="assistant", content=final["answer"], provider=final["provider"], model=final["model"],
            latency_ms=diag["timings"].get("total", 0),
            meta={"plan": final["plan"], "conflicts": final["conflicts"], "source_verified": final["source_verified"], "citation": diag.get("citation"),
                  "degraded": diag.get("degraded"), "emergency": diag.get("emergency"), "role": diag.get("role"), "timings": diag["timings"],
                  "answer": diag.get("answer_engine"), "quality": diag.get("quality"),
                  "regenerated_from": regenerate_message_id},
        )
        db.add(assistant)
        conv.updated_at = utcnow()
        db.commit()
        persist_citations(db, assistant.id, final["sources"])
        yield {"type": "done", "conversation_id": conv.id, "message": message_out(db, assistant)}


def _basic_context(profile: Profile | None) -> dict:
    return {
        "level": profile.level if profile else "student", "language": profile.language if profile else "en",
        "learning_style": profile.learning_style if profile else "balanced", "specialty": "", "teaching": teaching_prefs(profile.preferences if profile else None), "weak_subjects": [], "accuracy": None, "attempts": 0,
    }


def title_from(text: str) -> str:
    return " ".join(text.split())[:60] or "New conversation"


__all__ = ["chat_events", "message_out", "citations_out", "sse", "settings"]
