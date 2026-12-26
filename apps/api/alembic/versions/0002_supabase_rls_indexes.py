"""Add Supabase RLS policies and lookup indexes for Postgres deployments.

Revision ID: 0002_supabase_rls_indexes
Revises: 0001_initial_tenant_schema
Create Date: 2026-11-27 15:50:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_supabase_rls_indexes"
down_revision: str | Sequence[str] | None = "0001_initial_tenant_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_TABLES = (
    "users",
    "documents",
    "document_chunks",
    "sessions",
    "session_participants",
    "canvas_snapshots",
    "student_persona_memories",
    "interaction_events",
    "evaluation_reports",
    "approval_mutations",
    "sre_incidents",
)

_WS_EXPR = "NULLIF((SELECT current_setting('app.workspace_id', true)), '')"


def upgrade() -> None:
    op.create_index("ix_document_chunks_chunk_sha256", "document_chunks", ["chunk_sha256"])
    op.create_index(
        "ix_student_persona_memories_lookup",
        "student_persona_memories",
        ["workspace_id", "user_id", "topic_name"],
    )

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute("REVOKE ALL ON TABLE public.workspaces FROM anon")
    op.execute("ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY workspaces_tenant_isolation ON public.workspaces
        FOR ALL TO authenticated
        USING (id = {_WS_EXPR})
        WITH CHECK (id = {_WS_EXPR})
        """
    )

    for table in _TENANT_TABLES:
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM anon")
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON public.{table}
            FOR ALL TO authenticated
            USING (workspace_id = {_WS_EXPR})
            WITH CHECK (workspace_id = {_WS_EXPR})
            """
        )

    op.execute(
        """
        DO $$
        BEGIN
            IF to_regclass('public.alembic_version') IS NOT NULL THEN
                REVOKE ALL ON TABLE public.alembic_version FROM anon, authenticated;
                ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY;
                DROP POLICY IF EXISTS alembic_version_no_client_access ON public.alembic_version;
                CREATE POLICY alembic_version_no_client_access ON public.alembic_version
                    FOR ALL TO authenticated
                    USING (false)
                    WITH CHECK (false);
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS workspaces_tenant_isolation ON public.workspaces")
        op.execute("ALTER TABLE public.workspaces DISABLE ROW LEVEL SECURITY")
        for table in _TENANT_TABLES:
            op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON public.{table}")
            op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_student_persona_memories_lookup", table_name="student_persona_memories")
    op.drop_index("ix_document_chunks_chunk_sha256", table_name="document_chunks")
