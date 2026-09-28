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
    """One row per user: the entitlement source of truth. Rows created by a payment provider are only ever changed by verified webhooks."""

    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("provider", "provider_subscription_id", name="uq_subscription_provider_sub"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    plan: Mapped[str] = mapped_column(String(10), default="FREE")  # FREE|PRO|PREMIUM
    # active | trialing | past_due | canceled | incomplete | unpaid | paused | expired | refunded  (legacy "cancelled" is treated like canceled)
    status: Mapped[str] = mapped_column(String(20), default="active")
    source: Mapped[str] = mapped_column(String(20), default="default")  # default | simulated | admin | stripe | paddle
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # admin / simulated grants only
    provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    provider_customer_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    provider_subscription_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    price_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    current_period_start: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    current_period_end: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    canceled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    grace_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # access kept after a failed payment until then
    # Ordering markers. They are deliberately separate: an invoice/transaction event must never make an older-but-unapplied
    # subscription event look stale. provider_updated_at: newest applied subscription-state event (and a refund that revoked access).
    provider_updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    payment_event_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # newest applied invoice/transaction event
    user: Mapped[User] = relationship(back_populates="subscription")


class PaymentCustomer(Base, TimestampMixin):
    """Link between a user and the customer object at a payment provider. Contains no card or bank data."""

    __tablename__ = "payment_customers"
    __table_args__ = (
        UniqueConstraint("provider", "provider_customer_id", name="uq_payment_customer_provider_id"),
        UniqueConstraint("user_id", "provider", name="uq_payment_customer_user_provider"),
    )
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _fk("users.id")
    provider: Mapped[str] = mapped_column(String(20))
    provider_customer_id: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254), default="")


class PaymentEvent(Base):
    """Every webhook delivery, keyed by (provider, event id): the basis of idempotency, replay protection and auditing."""

    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_payment_event_provider_event"), Index("ix_payment_event_status", "status", "received_at"))
    id: Mapped[str] = _pk()
    provider: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(12), default="received")  # received | processed | ignored | failed
    outcome: Mapped[str] = mapped_column(String(80), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    subscription_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    occurred_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=1)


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
