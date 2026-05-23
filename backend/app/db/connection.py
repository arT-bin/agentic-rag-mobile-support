from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from app.models.schemas import DocumentChunk, DocumentSource
from app.services.vector_store import vector_point_id


INIT_SQL_PATH = Path(__file__).with_name("init_db.sql")


def psycopg_url(database_url: str) -> str:
    return database_url.replace("postgresql+psycopg://", "postgresql://", 1)


def get_connection(settings: Settings):
    return psycopg.connect(psycopg_url(settings.database_url), row_factory=dict_row)


def init_db(settings: Settings) -> None:
    sql = INIT_SQL_PATH.read_text(encoding="utf-8")
    with get_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()


def document_count(settings: Settings) -> int:
    with get_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS count FROM documents WHERE status = 'active'")
            row = cur.fetchone()
    return int(row["count"])


def table_counts(settings: Settings) -> dict[str, int]:
    tables = ["documents", "document_chunks", "sessions", "messages"]
    counts: dict[str, int] = {}
    with get_connection(settings) as conn:
        with conn.cursor() as cur:
            for table in tables:
                cur.execute(f"SELECT COUNT(*) AS count FROM {table}")
                counts[table] = int(cur.fetchone()["count"])
    return counts


def upsert_documents_and_chunks(
    settings: Settings,
    documents: list[DocumentSource],
    chunks: list[DocumentChunk],
    force: bool = False,
) -> None:
    with get_connection(settings) as conn:
        with conn.cursor() as cur:
            if force:
                ids = [document.doc_id for document in documents]
                if ids:
                    cur.execute("DELETE FROM documents WHERE id = ANY(%s)", (ids,))

            for document in documents:
                metadata = document.metadata or {}
                cur.execute(
                    """
                    INSERT INTO documents (id, title, content, source, source_url, doc_type, status, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, 'active', CURRENT_TIMESTAMP)
                    ON CONFLICT (id) DO UPDATE SET
                        title = EXCLUDED.title,
                        content = EXCLUDED.content,
                        source = EXCLUDED.source,
                        source_url = EXCLUDED.source_url,
                        doc_type = EXCLUDED.doc_type,
                        status = 'active',
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        document.doc_id,
                        document.title[:500],
                        document.content,
                        metadata.get("source", metadata.get("brand", "seed")),
                        document.source_url,
                        metadata.get("doc_type") or metadata.get("category"),
                    ),
                )

            for chunk in chunks:
                cur.execute(
                    """
                    INSERT INTO document_chunks (id, doc_id, chunk_index, content, token_count, vector_id)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        content = EXCLUDED.content,
                        token_count = EXCLUDED.token_count,
                        vector_id = EXCLUDED.vector_id
                    """,
                    (
                        chunk.chunk_id,
                        chunk.doc_id,
                        chunk.chunk_index,
                        chunk.text,
                        len(chunk.text),
                        vector_point_id(chunk.chunk_id),
                    ),
                )
        conn.commit()


def search_exact_chunks(settings: Settings, query: str, limit: int = 20) -> list[dict]:
    like = f"%{query[:80]}%"
    with get_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    c.id AS chunk_id,
                    c.doc_id,
                    d.title,
                    c.content AS text,
                    d.source_url,
                    d.doc_type
                FROM document_chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE d.status = 'active'
                  AND (c.content ILIKE %s OR d.title ILIKE %s)
                ORDER BY c.created_at DESC
                LIMIT %s
                """,
                (like, like, limit),
            )
            return list(cur.fetchall())


def load_all_chunks(settings: Settings, limit: int = 2000) -> list[dict]:
    with get_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    c.id AS chunk_id,
                    c.doc_id,
                    d.title,
                    c.content AS text,
                    d.source_url,
                    d.doc_type
                FROM document_chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE d.status = 'active'
                ORDER BY c.created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            return list(cur.fetchall())
