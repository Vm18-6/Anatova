from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.security import new_id, utcnow
from app.db.session import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")

class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend (SQLite drops tzinfo; PostgreSQL keeps it)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):  # noqa: ANN001
        if value is None:
            return None
        return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value).astimezone(timezone.utc)

    def process_result_value(self, value, dialect):  # noqa: ANN001
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)




def _pk() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=new_id)


def _fk(target: str, nullable: bool = False, ondelete: str = "CASCADE", index: bool = True):
    return mapped_column(String(36), ForeignKey(target, ondelete=ondelete), nullable=nullable, index=index)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


# ---------------------------------------------------------------- Identity


class User(Base, TimestampMixin):
    __tablename__ = "users"
    id: Mapped[str] = _pk()
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(20), default="student")  # student | editor | admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # bumped to revoke every access token at once
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)  # Google's stable account id (never the email)
    password_set: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())  # False for accounts created through Google: password_hash is then an unusable random value
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # True once Google vouched for the address

    profile: Mapped[Profile] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")
    subscription: Mapped[Subscription | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class Profile(Base, TimestampMixin):
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    level: Mapped[str] = mapped_column(String(20), default="student")  # premed|student|intern|resident|doctor
    specialty: Mapped[str] = mapped_column(String(80), default="")
    language: Mapped[str] = mapped_column(String(5), default="en")  # en|ar|ru|de
    learning_style: Mapped[str] = mapped_column(String(20), default="balanced")  # visual|concise|detailed|clinical|balanced
    country: Mapped[str] = mapped_column(String(60), default="")
    target_exam: Mapped[str] = mapped_column(String(40), default="")
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    theme: Mapped[str] = mapped_column(String(10), default="system")
    daily_goal_minutes: Mapped[int] = mapped_column(Integer, default=60)
    university: Mapped[str] = mapped_column(String(120), default="", server_default="")
    avatar_url: Mapped[str] = mapped_column(String(500), default="", server_default="")  # only ever set from a verified Google token
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    user: Mapped[User] = relationship(back_populates="profile")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Subscription(Base, TimestampMixin):
    """One row per user: the entitlement source of truth. Paid plans are only ever granted by an admin (manual billing)."""

    __tablename__ = "subscriptions"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    plan: Mapped[str] = mapped_column(String(10), default="FREE")  # FREE|PRO|PREMIUM
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | canceled | expired
    source: Mapped[str] = mapped_column(String(20), default="default")  # default | simulated | admin | admin_manual | trial | referral
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # None = does not expire
    user: Mapped[User] = relationship(back_populates="subscription")


class ManualSubscriptionRequest(Base, TimestampMixin):
    """Manual-billing MVP: a user asks for PRO/PREMIUM, contacts the admin outside ANATOVA, pays outside ANATOVA, and an
    admin activates the plan by hand (see app/services/manual_billing.py). The `subscriptions` table stays the only source
    of truth for entitlements; this table is only the request/review trail around that one manual activation action.

    Deliberately holds no user contact details (phone/handle/email the *user* provided): the contact channels shown to the
    user are the admin's own (MANUAL_BILLING_* settings), not collected here. `message` is free text the user chose to
    type and may be empty; nothing here is a payment credential.
    """

    __tablename__ = "manual_subscription_requests"
    __table_args__ = (Index("ix_manual_sub_req_user_plan_status", "user_id", "requested_plan", "status"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    requested_plan: Mapped[str] = mapped_column(String(10))  # PRO | PREMIUM
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|contacted|payment_pending|approved|rejected|cancelled
    contact_channel: Mapped[str] = mapped_column(String(20), default="")  # telegram|whatsapp|email
    message: Mapped[str] = mapped_column(String(500), default="")  # optional note the user typed
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)  # admin user id; no FK so the trail survives account changes (like AuditLog)
    admin_note: Mapped[str] = mapped_column(String(500), default="")
    payment_reference: Mapped[str] = mapped_column(String(120), default="")  # whatever the admin typed to identify the manual payment; not a card/account number
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    activated_plan: Mapped[str | None] = mapped_column(String(10), nullable=True)  # plan actually granted (admin may override the requested one)
    quote_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)  # RUB | EGP, only with daily pricing
    quote_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)  # whole units the learner was shown
    quote_rate_date: Mapped[str | None] = mapped_column(String(10), nullable=True)  # ISO date of the Bank of Russia rate
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # mirrors the expiration set on the Subscription row at activation time


class Entitlement(Base):
    """Per-user feature override that is layered on top of the plan's features."""

    __tablename__ = "entitlements"
    __table_args__ = (UniqueConstraint("user_id", "feature", name="uq_entitlement_user_feature"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    feature: Mapped[str] = mapped_column(String(40))
    granted: Mapped[bool] = mapped_column(Boolean, default=True)
    granted_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UsageCounter(Base):
    __tablename__ = "usage_counters"
    __table_args__ = (UniqueConstraint("user_id", "day", "kind", name="uq_usage_user_day_kind"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(30))
    count: Mapped[int] = mapped_column(Integer, default=0)


class UserFeedback(Base, TimestampMixin):
    """A complaint, bug report or suggestion sent by a learner from the Feedback page. Removed with the account."""

    __tablename__ = "user_feedback"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    kind: Mapped[str] = mapped_column(String(12), default="suggestion")  # complaint | bug | suggestion | praise | other
    message: Mapped[str] = mapped_column(Text)
    page: Mapped[str] = mapped_column(String(120), default="")  # the screen the learner was on, as they typed or the app sent it
    status: Mapped[str] = mapped_column(String(12), default="new", index=True)  # new | in_progress | fixed | declined
    admin_reply: Mapped[str] = mapped_column(Text, default="")
    replied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class RoadmapItem(Base, TimestampMixin):
    """What has been fixed or added, what is being worked on and what is planned: shown to every signed-in learner."""

    __tablename__ = "roadmap_items"
    id: Mapped[str] = _pk()
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="planned", index=True)  # planned | in_progress | done
    kind: Mapped[str] = mapped_column(String(12), default="improvement")  # improvement | fix | feature
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class GlobalUsage(Base):
    """AI calls made by the whole platform on one UTC day: the shared budget behind GLOBAL_DAILY_LLM_CALLS."""

    __tablename__ = "global_usage"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = _pk()
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(200), default="")
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


# ---------------------------------------------------------------- Curriculum


class Subject(Base):
    __tablename__ = "subjects"
    id: Mapped[str] = _pk()
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    icon: Mapped[str] = mapped_column(String(30), default="book")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    translations: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # {"ar": {"name": ..}}
    topics: Mapped[list[Topic]] = relationship(back_populates="subject", cascade="all, delete-orphan")


class Topic(Base):
    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("subject_id", "slug", name="uq_topic_subject_slug"),)
    id: Mapped[str] = _pk()
    subject_id: Mapped[str] = _fk("subjects.id")
    slug: Mapped[str] = mapped_column(String(100), index=True)
    name: Mapped[str] = mapped_column(String(160))
    specialty: Mapped[str] = mapped_column(String(80), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    subject: Mapped[Subject] = relationship(back_populates="topics")


# ---------------------------------------------------------------- Knowledge / RAG


class MedicalSource(Base, TimestampMixin):
    __tablename__ = "medical_sources"
    __table_args__ = (
        Index("ix_source_pmid", "pmid"),
        Index("ix_source_doi", "doi"),
        Index("ix_source_url", "url"),
        Index("ix_source_lang_tier", "language", "authority_tier"),
        Index("ix_source_origin", "origin"),
    )
    id: Mapped[str] = _pk()
    title: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(30), default="other")  # evidence classification
    evidence_rank: Mapped[int] = mapped_column(Integer, default=0)  # 0 (unknown) .. 7 (strongest)
    authority_tier: Mapped[int] = mapped_column(Integer, default=5)  # 1 (best) .. 5 (unknown)
    authority_score: Mapped[float] = mapped_column(Float, default=0.2)
    publisher: Mapped[str] = mapped_column(String(200), default="")
    domain: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(Text, default="")
    doi: Mapped[str] = mapped_column(String(200), default="")
    pmid: Mapped[str] = mapped_column(String(20), default="")
    pmcid: Mapped[str] = mapped_column(String(20), default="")
    authors: Mapped[list[str]] = mapped_column(JSONType, default=list)
    journal: Mapped[str] = mapped_column(String(300), default="")
    published_date: Mapped[str] = mapped_column(String(20), default="")  # ISO partial: YYYY[-MM[-DD]]
    updated_date: Mapped[str] = mapped_column(String(20), default="")  # last revision reported by the publisher/index
    abstract: Mapped[str] = mapped_column(Text, default="")
    language: Mapped[str] = mapped_column(String(8), default="en")
    country: Mapped[str] = mapped_column(String(8), default="")  # ISO 3166 of the publishing institution, when known
    source_kind: Mapped[str] = mapped_column(String(20), default="other")  # regulator|government|guideline_body|society|university|journal|database|reference|aggregator|consumer|other
    origin: Mapped[str] = mapped_column(String(20), default="seed")  # seed|pubmed|europepmc|openalex|who_iris|web|upload|admin|import
    is_trusted: Mapped[bool] = mapped_column(Boolean, default=True)
    retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    extra: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)


class Document(Base, TimestampMixin):
    __tablename__ = "documents"
    id: Mapped[str] = _pk()
    source_id: Mapped[str | None] = _fk("medical_sources.id", nullable=True, ondelete="SET NULL")
    owner_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    subject_id: Mapped[str | None] = _fk("subjects.id", nullable=True, ondelete="SET NULL")
    topic_id: Mapped[str | None] = _fk("topics.id", nullable=True, ondelete="SET NULL")
    title: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(String(255), default="")
    mime_type: Mapped[str] = mapped_column(String(100), default="text/plain")
    text_hash: Mapped[str] = mapped_column(String(64), index=True, default="")
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(15), default="ready")  # processing|ready|failed
    visibility: Mapped[str] = mapped_column(String(10), default="global")  # global|private
    language: Mapped[str] = mapped_column(String(8), default="en")
    error: Mapped[str] = mapped_column(Text, default="")
    chunks: Mapped[list[DocumentChunk]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (Index("ix_chunk_doc_ord", "document_id", "ordinal"),)
    id: Mapped[str] = _pk()
    document_id: Mapped[str] = _fk("documents.id")
    source_id: Mapped[str | None] = _fk("medical_sources.id", nullable=True, ondelete="SET NULL")
    ordinal: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text)
    section: Mapped[str] = mapped_column(String(200), default="")
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # subject/topic/language/visibility/owner
    document: Mapped[Document] = relationship(back_populates="chunks")


class ChunkVector(Base):
    """Embeddings live in their own table so they can be hosted in a separate vector database."""

    __tablename__ = "chunk_vectors"
    chunk_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    dim: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)


class Citation(Base):
    __tablename__ = "citations"
    id: Mapped[str] = _pk()
    message_id: Mapped[str | None] = _fk("messages.id", nullable=True)
    research_run_id: Mapped[str | None] = _fk("research_runs.id", nullable=True)
    source_id: Mapped[str] = _fk("medical_sources.id")
    chunk_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    marker: Mapped[int] = mapped_column(Integer, default=1)
    quote: Mapped[str] = mapped_column(Text, default="")
    relevance: Mapped[float] = mapped_column(Float, default=0.0)
    cited_in_text: Mapped[bool] = mapped_column(Boolean, default=False)
    validated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------------------------------------------------------------- Chat & research


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (Index("ix_conversation_user_updated", "user_id", "updated_at"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    mode: Mapped[str] = mapped_column(String(15), default="chat")  # chat|case|osce|tutor
    language: Mapped[str] = mapped_column(String(5), default="en")
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="Message.created_at"
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_message_conv_created", "conversation_id", "created_at"),)
    id: Mapped[str] = _pk()
    conversation_id: Mapped[str] = _fk("conversations.id")
    role: Mapped[str] = mapped_column(String(10))  # user|assistant|system
    content: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(20), default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)  # replaced by regenerate
    meta: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class ResearchRun(Base):
    __tablename__ = "research_runs"
    __table_args__ = (Index("ix_run_user_created", "user_id", "created_at"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    mode: Mapped[str] = mapped_column(String(10), default="research")  # search|research
    question: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(5), default="en")
    status: Mapped[str] = mapped_column(String(12), default="completed")
    plan: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    answer: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    conflicts: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class SearchHistory(Base):
    __tablename__ = "search_history"
    __table_args__ = (Index("ix_search_user_created", "user_id", "created_at"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    query: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10), default="search")
    research_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    message_id: Mapped[str | None] = _fk("messages.id", nullable=True, ondelete="SET NULL")
    target_type: Mapped[str] = mapped_column(String(20), default="message")
    target_id: Mapped[str] = mapped_column(String(36), default="")
    rating: Mapped[int] = mapped_column(Integer, default=0)  # +1 / -1
    category: Mapped[str] = mapped_column(String(30), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Bookmark(Base):
    __tablename__ = "bookmarks"
    __table_args__ = (UniqueConstraint("user_id", "kind", "ref_id", name="uq_bookmark"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    kind: Mapped[str] = mapped_column(String(20))  # message|question|flashcard|case|source|research
    ref_id: Mapped[str] = mapped_column(String(36))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CacheEntry(Base):
    __tablename__ = "cache_entries"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    namespace: Mapped[str] = mapped_column(String(30), index=True)
    value: Mapped[Any] = mapped_column(JSONType)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class ContentTranslation(Base):
    """Machine translation of one English study-content string into one language, looked up by the SHA-256 of the English text.
    Filled from the reviewed bundle shipped with the app (app/seed/translations/) and, for content that has none yet, on first use."""

    __tablename__ = "content_translations"
    __table_args__ = (UniqueConstraint("text_hash", "lang", name="uq_content_translation"),)
    id: Mapped[str] = _pk()
    text_hash: Mapped[str] = mapped_column(String(64), index=True)
    lang: Mapped[str] = mapped_column(String(5))
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------------------------------------------------------------- Question bank & exams


class Exam(Base):
    __tablename__ = "exams"
    id: Mapped[str] = _pk()
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(30), default="licensing")
    region: Mapped[str] = mapped_column(String(40), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # question_count, minutes, sections
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    min_plan: Mapped[str] = mapped_column(String(10), default="PRO")


class Question(Base, TimestampMixin):
    __tablename__ = "questions"
    id: Mapped[str] = _pk()
    stem: Mapped[str] = mapped_column(Text)
    options: Mapped[list[dict[str, str]]] = mapped_column(JSONType)  # [{"key":"A","text":"..."}]
    correct_key: Mapped[str] = mapped_column(String(2))
    explanation: Mapped[str] = mapped_column(Text, default="")
    difficulty: Mapped[int] = mapped_column(Integer, default=3)  # 1..5
    subject_id: Mapped[str | None] = _fk("subjects.id", nullable=True, ondelete="SET NULL")
    topic_id: Mapped[str | None] = _fk("topics.id", nullable=True, ondelete="SET NULL")
    specialty: Mapped[str] = mapped_column(String(80), default="")
    source: Mapped[str] = mapped_column(String(200), default="")
    references: Mapped[list[Any]] = mapped_column(JSONType, default=list)  # [{"source_id":..,"title":..,"url":..}]
    language: Mapped[str] = mapped_column(String(5), default="en")
    status: Mapped[str] = mapped_column(String(15), default="validated", index=True)  # draft|pending_review|validated|rejected
    origin: Mapped[str] = mapped_column(String(10), default="seed")  # seed|admin|ai
    validation: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class QuestionExam(Base):
    __tablename__ = "question_exams"
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True)
    exam_id: Mapped[str] = mapped_column(String(36), ForeignKey("exams.id", ondelete="CASCADE"), primary_key=True)


class PracticeSession(Base):
    __tablename__ = "practice_sessions"
    __table_args__ = (Index("ix_session_user_started", "user_id", "started_at"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    exam_id: Mapped[str | None] = _fk("exams.id", nullable=True, ondelete="SET NULL")
    mode: Mapped[str] = mapped_column(String(10))  # practice|exam|timed|review
    question_ids: Mapped[list[str]] = mapped_column(JSONType, default=list)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    time_limit_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)


class QuestionAttempt(Base):
    __tablename__ = "question_attempts"
    __table_args__ = (Index("ix_attempt_user_created", "user_id", "created_at"), Index("ix_attempt_user_question", "user_id", "question_id"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    question_id: Mapped[str] = _fk("questions.id")
    session_id: Mapped[str | None] = _fk("practice_sessions.id", nullable=True, ondelete="SET NULL")
    selected_key: Mapped[str] = mapped_column(String(2), default="")
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    time_ms: Mapped[int] = mapped_column(Integer, default=0)
    mode: Mapped[str] = mapped_column(String(10), default="practice")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


# ---------------------------------------------------------------- Flashcards


class Flashcard(Base, TimestampMixin):
    __tablename__ = "flashcards"
    __table_args__ = (Index("ix_flashcard_user_due", "user_id", "due_at"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str | None] = _fk("subjects.id", nullable=True, ondelete="SET NULL")
    topic_id: Mapped[str | None] = _fk("topics.id", nullable=True, ondelete="SET NULL")
    tags: Mapped[list[str]] = mapped_column(JSONType, default=list)
    bookmarked: Mapped[bool] = mapped_column(Boolean, default=False)
    origin: Mapped[str] = mapped_column(String(10), default="manual")  # manual|ai
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # SM-2 state
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    interval_days: Mapped[int] = mapped_column(Integer, default=0)
    repetitions: Mapped[int] = mapped_column(Integer, default=0)
    lapses: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class FlashcardReview(Base):
    __tablename__ = "flashcard_reviews"
    id: Mapped[str] = _pk()
    card_id: Mapped[str] = _fk("flashcards.id")
    user_id: Mapped[str] = _fk("users.id")
    rating: Mapped[int] = mapped_column(Integer)  # 1 again, 2 hard, 3 good, 4 easy
    prev_interval: Mapped[int] = mapped_column(Integer, default=0)
    new_interval: Mapped[int] = mapped_column(Integer, default=0)
    reviewed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


# ---------------------------------------------------------------- Cases & OSCE


class ClinicalCase(Base, TimestampMixin):
    __tablename__ = "clinical_cases"
    id: Mapped[str] = _pk()
    title: Mapped[str] = mapped_column(String(200))
    specialty: Mapped[str] = mapped_column(String(80), default="")
    subject_id: Mapped[str | None] = _fk("subjects.id", nullable=True, ondelete="SET NULL")
    difficulty: Mapped[int] = mapped_column(Integer, default=3)
    language: Mapped[str] = mapped_column(String(5), default="en")
    status: Mapped[str] = mapped_column(String(15), default="validated")
    origin: Mapped[str] = mapped_column(String(10), default="seed")
    data: Mapped[dict[str, Any]] = mapped_column(JSONType)  # stages + hidden answer key
    created_by: Mapped[str | None] = mapped_column(String(36), nullable=True)


class CaseAttempt(Base, TimestampMixin):
    __tablename__ = "case_attempts"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    case_id: Mapped[str] = _fk("clinical_cases.id")
    status: Mapped[str] = mapped_column(String(12), default="in_progress")
    stage_index: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # revealed items, answers, marks
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class OSCEStation(Base, TimestampMixin):
    __tablename__ = "osce_stations"
    id: Mapped[str] = _pk()
    title: Mapped[str] = mapped_column(String(200))
    station_type: Mapped[str] = mapped_column(String(20))  # history|examination|communication|counseling|diagnosis|emergency
    specialty: Mapped[str] = mapped_column(String(80), default="")
    difficulty: Mapped[int] = mapped_column(Integer, default=3)
    duration_min: Mapped[int] = mapped_column(Integer, default=8)
    language: Mapped[str] = mapped_column(String(5), default="en")
    candidate_instructions: Mapped[str] = mapped_column(Text, default="")
    checklist: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    patient_state: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # HIDDEN from learners
    common_mistakes: Mapped[list[str]] = mapped_column(JSONType, default=list)
    model_approach: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(15), default="validated")
    origin: Mapped[str] = mapped_column(String(10), default="seed")


class OSCEAttempt(Base, TimestampMixin):
    __tablename__ = "osce_attempts"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    station_id: Mapped[str] = _fk("osce_stations.id")
    status: Mapped[str] = mapped_column(String(12), default="in_progress")
    transcript: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    revealed_topics: Mapped[list[str]] = mapped_column(JSONType, default=list)
    submission: Mapped[str] = mapped_column(Text, default="")
    results: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


# ---------------------------------------------------------------- Study, progress


class StudyPlan(Base, TimestampMixin):
    __tablename__ = "study_plans"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    exam_name: Mapped[str] = mapped_column(String(120))
    exam_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    exam_date: Mapped[date] = mapped_column(Date)
    start_date: Mapped[date] = mapped_column(Date)
    hours_per_weekday: Mapped[float] = mapped_column(Float, default=2.0)
    hours_per_weekend_day: Mapped[float] = mapped_column(Float, default=3.0)
    subjects: Mapped[list[str]] = mapped_column(JSONType, default=list)
    weak_areas: Mapped[list[str]] = mapped_column(JSONType, default=list)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # targets, weekly overview
    status: Mapped[str] = mapped_column(String(10), default="active")
    version: Mapped[int] = mapped_column(Integer, default=1)


class StudyPlanTask(Base):
    __tablename__ = "study_plan_tasks"
    __table_args__ = (Index("ix_task_plan_date", "plan_id", "day"),)
    id: Mapped[str] = _pk()
    plan_id: Mapped[str] = _fk("study_plans.id")
    user_id: Mapped[str] = _fk("users.id")
    day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(15))  # study|questions|flashcards|revision|mock|rest
    subject: Mapped[str] = mapped_column(String(120), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    target_count: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class StudySession(Base):
    __tablename__ = "study_sessions"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    activity: Mapped[str] = mapped_column(String(20), default="study")
    subject_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    plan_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    duration_s: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str] = mapped_column(String(200), default="")


class Progress(Base):
    """Aggregated per-user mastery by subject/topic; recomputed incrementally on each activity."""

    __tablename__ = "progress"
    __table_args__ = (UniqueConstraint("user_id", "subject_id", "topic_id", name="uq_progress_scope"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    subject_id: Mapped[str] = mapped_column(String(36), default="")
    topic_id: Mapped[str] = mapped_column(String(36), default="")
    questions_answered: Mapped[int] = mapped_column(Integer, default=0)
    questions_correct: Mapped[int] = mapped_column(Integer, default=0)
    cards_reviewed: Mapped[int] = mapped_column(Integer, default=0)
    cases_completed: Mapped[int] = mapped_column(Integer, default=0)
    osce_completed: Mapped[int] = mapped_column(Integer, default=0)
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    mastery: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Goal(Base, TimestampMixin):
    __tablename__ = "goals"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    kind: Mapped[str] = mapped_column(String(20))  # questions|minutes|cards|cases|osce
    period: Mapped[str] = mapped_column(String(10), default="daily")  # daily|weekly
    target: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------- Drugs


class Drug(Base, TimestampMixin):
    __tablename__ = "drugs"
    id: Mapped[str] = _pk()
    generic_name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    brand_names: Mapped[list[str]] = mapped_column(JSONType, default=list)
    drug_class: Mapped[str] = mapped_column(String(160), default="")
    mechanism: Mapped[str] = mapped_column(Text, default="")
    indications: Mapped[list[str]] = mapped_column(JSONType, default=list)
    contraindications: Mapped[list[str]] = mapped_column(JSONType, default=list)
    adverse_effects: Mapped[list[str]] = mapped_column(JSONType, default=list)
    interactions: Mapped[list[str]] = mapped_column(JSONType, default=list)
    dosing: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)  # each item requires a source_id
    special_populations: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    monitoring: Mapped[list[str]] = mapped_column(JSONType, default=list)
    references: Mapped[list[Any]] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(15), default="validated")


# ---------------------------------------------------------------- German interview practice, weekly challenge


class FspAttempt(Base):
    """One run through a German conversation station (app/seed/fsp.py): which sentence was chosen at each step."""

    __tablename__ = "fsp_attempts"
    __table_args__ = (Index("ix_fsp_user_station", "user_id", "station_id"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    station_id: Mapped[str] = mapped_column(String(60))
    answers: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict)  # {"0": "o2", ...}: step index -> chosen option id
    status: Mapped[str] = mapped_column(String(12), default="in_progress")  # in_progress | completed
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ChallengeWeek(Base):
    """The ten questions of one ISO week, fixed when the first learner of the week opens the challenge, so that everyone answers the same ones."""

    __tablename__ = "challenge_weeks"
    week_key: Mapped[str] = mapped_column(String(10), primary_key=True)  # 2026-W42
    question_ids: Mapped[list[str]] = mapped_column(JSONType, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class ChallengeEntry(Base):
    """A learner's one attempt at the weekly challenge. The server measures the time (start to submit); the nickname is what the leaderboard shows."""

    __tablename__ = "challenge_entries"
    __table_args__ = (UniqueConstraint("week_key", "user_id", name="uq_challenge_week_user"), Index("ix_challenge_rank", "week_key", "correct"))
    id: Mapped[str] = _pk()
    week_key: Mapped[str] = mapped_column(String(10))
    user_id: Mapped[str] = _fk("users.id")
    nickname: Mapped[str] = mapped_column(String(30), default="")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    correct: Mapped[int] = mapped_column(Integer, default=0)
    total: Mapped[int] = mapped_column(Integer, default=0)
    time_s: Mapped[int] = mapped_column(Integer, default=0)
    answers: Mapped[dict[str, str]] = mapped_column(JSONType, default=dict)


class FspStation(Base, TimestampMixin):
    """A German conversation station. The three shipped stations are copied here the first time they are needed (origin 'seed'); an administrator can edit them,
    unpublish them and add others (origin 'admin') from the admin console. `data` holds the whole script (see app/seed/fsp.py for the shape)."""

    __tablename__ = "fsp_stations"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    published: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    review: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)  # {"status": "draft"|"reviewed", "by": "...", "on": "YYYY-MM-DD", "note": "..."}
    origin: Mapped[str] = mapped_column(String(10), default="seed")  # seed | admin
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class DailyAnswer(Base):
    """A learner's answer to the case of the day (one per learner per UTC day); the days in a row make the streak."""

    __tablename__ = "daily_answers"
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_daily_user_day"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    day: Mapped[date] = mapped_column(Date)
    question_id: Mapped[str] = mapped_column(String(36))
    selected_key: Mapped[str] = mapped_column(String(2), default="")
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class StudyGroup(Base):
    """A study group (a class, a faculty chat): members share a code and see each other's weekly-challenge results under their nicknames."""

    __tablename__ = "study_groups"
    id: Mapped[str] = _pk()
    name: Mapped[str] = mapped_column(String(60))
    code: Mapped[str] = mapped_column(String(8), unique=True, index=True)
    owner_id: Mapped[str] = _fk("users.id")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


class GroupMember(Base):
    __tablename__ = "group_members"
    group_id: Mapped[str] = mapped_column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)


# ---------------------------------------------------------------- question reports, referrals, Telegram


class QuestionReport(Base):
    """A learner reports that a question is wrong, unclear, out of date or misspelt, for the editors to resolve."""

    __tablename__ = "question_reports"
    __table_args__ = (Index("ix_qreport_status_created", "status", "created_at"),)
    id: Mapped[str] = _pk()
    question_id: Mapped[str] = _fk("questions.id")
    user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    kind: Mapped[str] = mapped_column(String(12))  # wrong_answer | unclear | outdated | typo | other
    message: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(10), default="open")  # open | accepted | rejected | fixed
    reviewer_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # no FK: the trail survives account changes
    reviewer_note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class ReferralCode(Base):
    __tablename__ = "referral_codes"
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    code: Mapped[str] = mapped_column(String(8), unique=True, index=True)


class Referral(Base):
    """Someone signed up with a friend code. Both get a week of PRO once the invitee is a real learner (see app/services/referrals.py)."""

    __tablename__ = "referrals"
    id: Mapped[str] = _pk()
    inviter_id: Mapped[str] = _fk("users.id")
    invitee_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | rewarded
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    rewarded_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TelegramLink(Base):
    """A Telegram chat linked by the learner with a one-time code; the case of the day goes there only while `notify` is on."""

    __tablename__ = "telegram_links"
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    chat_id: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    notify: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    linked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    last_sent_day: Mapped[date | None] = mapped_column(Date, nullable=True)


class TelegramLinkCode(Base):
    __tablename__ = "telegram_link_codes"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    user_id: Mapped[str] = _fk("users.id")
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


# ---------------------------------------------------------------- settings and content an administrator manages from the console


class AppSetting(Base):
    """A platform setting an administrator changed from the console (see app/services/runtime_settings.py). Absent = the value of the environment."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONType)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Lesson(Base, TimestampMixin):
    """An interactive lesson (the shipped ones are copied here the first time they are needed; an administrator can edit, hide, add and delete)."""

    __tablename__ = "lessons"
    slug: Mapped[str] = mapped_column(String(60), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    published: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    origin: Mapped[str] = mapped_column(String(10), default="seed")  # seed | admin


class GlossaryTerm(Base, TimestampMixin):
    """A term of the public glossary (the shipped ones are copied here the first time they are needed)."""

    __tablename__ = "glossary_terms"
    slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    published: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    origin: Mapped[str] = mapped_column(String(10), default="seed")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
