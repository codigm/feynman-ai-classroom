"""Tenant-isolated SQLAlchemy 2.0 ORM models matching Blueprint v1.2 (12 tables)."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

_JSON_COL = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid4())


class EmbeddingVector(TypeDecorator[list[float]]):
    """Cross-dialect vector column: pgvector on Postgres, JSON array on SQLite."""

    impl = JSON
    cache_ok = True
    comparator_factory = Vector.Comparator

    def __init__(self, dimensions: int = 768) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dimensions))
        return dialect.type_descriptor(JSON())


class Base(DeclarativeBase):
    """Declarative base for all ORM entities."""


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tier: Mapped[str] = mapped_column(String(32), nullable=False, default="solo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    clerk_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="teacher")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", _JSON_COL, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    document_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    chunk_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingVector(768), nullable=True)
    chunk_metadata: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    host_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    active_presenter_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    target_level: Mapped[str] = mapped_column(String(64), nullable=False, default="beginner")
    syllabus_dag: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    invite_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    replay_audio_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SessionParticipant(Base):
    __tablename__ = "session_participants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    session_role: Mapped[str] = mapped_column(String(32), nullable=False, default="student")
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CanvasSnapshot(Base):
    __tablename__ = "canvas_snapshots"
    __table_args__ = (Index("ix_canvas_snapshots_session_seq", "session_id", "seq_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    seq_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    semantic_graph: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    tldraw_document: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    image_storage_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class StudentPersonaMemory(Base):
    __tablename__ = "student_persona_memories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    persona_id: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    topic_name: Mapped[str] = mapped_column(Text, nullable=False)
    comprehension_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    persistent_notes: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class InteractionEvent(Base):
    __tablename__ = "interaction_events"
    __table_args__ = (Index("ix_interaction_events_session_seq", "session_id", "seq_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    seq_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EvaluationReport(Base):
    __tablename__ = "evaluation_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("sessions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    syllabus_coverage: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    strengths: Mapped[list[str]] = mapped_column(_JSON_COL, default=list)
    gaps_identified: Mapped[list[str]] = mapped_column(_JSON_COL, default=list)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    pdf_report_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ApprovalMutation(Base):
    __tablename__ = "approval_mutations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    requested_by_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_table: Mapped[str] = mapped_column(String(64), nullable=False)
    diff_preview: Mapped[dict[str, Any]] = mapped_column(_JSON_COL, default=dict)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    approved_by_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SreIncident(Base):
    __tablename__ = "sre_incidents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    fingerprint_sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    sentry_issue_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="triaging")
    pr_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
