"""Initial 12-table tenant-isolated schema with pgvector HNSW support.

Revision ID: 0001_initial_tenant_schema
Revises:
Create Date: 2026-11-25 14:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

_JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

revision: str = "0001_initial_tenant_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ws_fk() -> sa.Column[str]:
    return sa.Column(
        "workspace_id",
        sa.String(64),
        sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )


def _session_fk(*, unique: bool = False) -> sa.Column[str]:
    return sa.Column(
        "session_id",
        sa.String(64),
        sa.ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=unique,
    )


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions")

    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("tier", sa.String(32), nullable=False, server_default="solo"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column("clerk_id", sa.String(128), nullable=False, unique=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("role", sa.String(32), nullable=False, server_default="teacher"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_workspace_id", "users", ["workspace_id"])

    op.create_table(
        "documents",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("storage_path", sa.String(512), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("metadata", _JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_workspace_id", "documents", ["workspace_id"])
    op.create_index("ix_documents_file_sha256", "documents", ["file_sha256"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column(
            "document_id",
            sa.String(64),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", _JSON_TYPE, nullable=True),
        sa.Column("chunk_metadata", _JSON_TYPE, nullable=False),
    )
    if is_pg:
        op.execute(
            "ALTER TABLE document_chunks ALTER COLUMN embedding TYPE extensions.vector(768) "
            "USING NULL"
        )
        op.execute(
            "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks "
            "USING hnsw (embedding extensions.vector_cosine_ops)"
        )
    op.create_index("ix_document_chunks_workspace_id", "document_chunks", ["workspace_id"])
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column("host_user_id", sa.String(64), nullable=False),
        sa.Column("active_presenter_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("target_level", sa.String(64), nullable=False),
        sa.Column("syllabus_dag", _JSON_TYPE, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("invite_code", sa.String(32), nullable=False, unique=True),
        sa.Column("replay_audio_url", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_sessions_workspace_id", "sessions", ["workspace_id"])

    op.create_table(
        "session_participants",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        _session_fk(),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("session_role", sa.String(32), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_session_participants_workspace_id", "session_participants", ["workspace_id"]
    )
    op.create_index("ix_session_participants_session_id", "session_participants", ["session_id"])

    op.create_table(
        "canvas_snapshots",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        _session_fk(),
        sa.Column("seq_id", sa.BigInteger(), nullable=False),
        sa.Column("semantic_graph", _JSON_TYPE, nullable=False),
        sa.Column("tldraw_document", _JSON_TYPE, nullable=False),
        sa.Column("image_storage_path", sa.Text(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_canvas_snapshots_workspace_id", "canvas_snapshots", ["workspace_id"])
    op.create_index("ix_canvas_snapshots_session_seq", "canvas_snapshots", ["session_id", "seq_id"])

    op.create_table(
        "student_persona_memories",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column("persona_id", sa.String(32), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("topic_name", sa.Text(), nullable=False),
        sa.Column("comprehension_score", sa.Float(), nullable=False),
        sa.Column("persistent_notes", _JSON_TYPE, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_student_persona_memories_workspace_id", "student_persona_memories", ["workspace_id"]
    )

    op.create_table(
        "interaction_events",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        _session_fk(),
        sa.Column("seq_id", sa.BigInteger(), nullable=False),
        sa.Column("actor_type", sa.String(32), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload", _JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_interaction_events_workspace_id", "interaction_events", ["workspace_id"])
    op.create_index(
        "ix_interaction_events_session_seq", "interaction_events", ["session_id", "seq_id"]
    )

    op.create_table(
        "evaluation_reports",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        _session_fk(unique=True),
        sa.Column("syllabus_coverage", _JSON_TYPE, nullable=False),
        sa.Column("strengths", _JSON_TYPE, nullable=False),
        sa.Column("gaps_identified", _JSON_TYPE, nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=False),
        sa.Column("pdf_report_url", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_evaluation_reports_workspace_id", "evaluation_reports", ["workspace_id"])

    op.create_table(
        "approval_mutations",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column("requested_by_id", sa.String(64), nullable=False),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column("target_table", sa.String(64), nullable=False),
        sa.Column("diff_preview", _JSON_TYPE, nullable=False),
        sa.Column("payload_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approved_by_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_approval_mutations_workspace_id", "approval_mutations", ["workspace_id"])

    op.create_table(
        "sre_incidents",
        sa.Column("id", sa.String(64), primary_key=True),
        _ws_fk(),
        sa.Column("fingerprint_sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("sentry_issue_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("pr_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sre_incidents_workspace_id", "sre_incidents", ["workspace_id"])


def downgrade() -> None:
    for table in (
        "sre_incidents",
        "approval_mutations",
        "evaluation_reports",
        "interaction_events",
        "student_persona_memories",
        "canvas_snapshots",
        "session_participants",
        "sessions",
        "document_chunks",
        "documents",
        "users",
        "workspaces",
    ):
        op.drop_table(table)
