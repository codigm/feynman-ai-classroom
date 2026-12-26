"""Unit tests for Supabase PostgreSQL URL normalization, pooler flags, and pgvector SQL."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import asyncpg as sa_asyncpg
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.core.llm import decode_image_data_url
from app.db.models import DocumentChunk
from app.db.session import build_async_engine_config


def test_supabase_pooler_url_normalization_and_ssl() -> None:
    raw = (
        "postgresql://postgres.wijejovoapkyqlsxxlky:secret@aws-0-ap-southeast-1."
        "pooler.supabase.com:6543/postgres?sslmode=require&pgbouncer=true"
    )
    clean_url, kwargs = build_async_engine_config(raw)

    assert clean_url.startswith("postgresql+asyncpg://postgres.wijejovoapkyqlsxxlky:secret@")
    assert "sslmode" not in clean_url
    assert "pgbouncer" not in clean_url
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["connect_args"]["ssl"] == "require"
    assert kwargs["connect_args"]["statement_cache_size"] == 0
    assert kwargs["connect_args"]["prepared_statement_cache_size"] == 0

    settings = Settings(database_url="postgres://user:pass@db.proj.supabase.co:5432/postgres")
    assert settings.database_url.startswith("postgresql+asyncpg://")


def test_supabase_password_with_special_chars_parses_clean_host() -> None:
    raw = (
        "postgresql://postgres.wijejovoapkyqlsxxlky:p@ss#word?1@"
        "aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres"
    )
    clean_url, kwargs = build_async_engine_config(raw)
    sa_url = make_url(clean_url)

    assert sa_url.host == "aws-1-ap-southeast-1.pooler.supabase.com"
    assert sa_url.port == 5432
    assert sa_url.username == "postgres.wijejovoapkyqlsxxlky"
    assert sa_url.password == "p@ss#word?1"
    assert kwargs["connect_args"]["ssl"] == "require"
    assert kwargs["connect_args"]["statement_cache_size"] == 0


def test_pgvector_cosine_distance_compiles_for_asyncpg() -> None:
    stmt = (
        select(DocumentChunk.id, DocumentChunk.content)
        .where(
            DocumentChunk.workspace_id == "ws-1",
            DocumentChunk.chunk_metadata.op("->>")("session_id") == "sess-1",
        )
        .order_by(DocumentChunk.embedding.cosine_distance([0.1, 0.2]).asc())
        .limit(4)
    )
    sql = str(stmt.compile(dialect=sa_asyncpg.dialect()))
    assert "<=>" in sql
    assert "->>" in sql


def test_canvas_image_data_url_decoder() -> None:
    png_stub = "data:image/png;base64,iVBORw0KGgo="
    decoded = decode_image_data_url(png_stub)
    assert decoded is not None and decoded.startswith(b"\x89PNG")
    assert decode_image_data_url("not-valid-b64!!!") is None
    assert decode_image_data_url(None) is None
