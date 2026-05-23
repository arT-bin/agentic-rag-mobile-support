import json
from uuid import uuid4

from app.core.config import Settings
from app.db.connection import get_connection, init_db

_DISABLED_DATABASE_URLS: set[str] = set()


class ConversationMemory:
    def __init__(self, settings: Settings, window_size: int = 5):
        self.settings = settings
        self.window_size = window_size

    def append(self, session_id: str, role: str, content: str, sources: list | None = None) -> None:
        if self.settings.database_url in _DISABLED_DATABASE_URLS:
            return
        try:
            init_db(self.settings)
            with get_connection(self.settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO sessions (id, updated_at)
                        VALUES (%s, CURRENT_TIMESTAMP)
                        ON CONFLICT (id) DO UPDATE SET updated_at = CURRENT_TIMESTAMP
                        """,
                        (session_id,),
                    )
                    cur.execute(
                        """
                        INSERT INTO messages (id, session_id, role, content, sources)
                        VALUES (%s, %s, %s, %s, %s::jsonb)
                        """,
                        (str(uuid4()), session_id, role, content, json.dumps(sources or [], ensure_ascii=False)),
                    )
                conn.commit()
        except Exception:
            _DISABLED_DATABASE_URLS.add(self.settings.database_url)
            return

    def recent(self, session_id: str) -> list[dict]:
        if self.settings.database_url in _DISABLED_DATABASE_URLS:
            return []
        try:
            with get_connection(self.settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT role, content
                        FROM messages
                        WHERE session_id = %s
                        ORDER BY created_at DESC
                        LIMIT %s
                        """,
                        (session_id, self.window_size * 2),
                    )
                    rows = list(cur.fetchall())
            return list(reversed(rows))
        except Exception:
            _DISABLED_DATABASE_URLS.add(self.settings.database_url)
            return []
