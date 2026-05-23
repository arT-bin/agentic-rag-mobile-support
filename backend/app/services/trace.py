import json
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from app.core.config import Settings
from app.db.connection import get_connection

logger = logging.getLogger(__name__)

_MEMORY_TRACES: dict[str, dict[str, Any]] = {}
_MEMORY_EVENTS: dict[str, list[dict[str, Any]]] = {}
_DISABLED_DATABASE_URLS: set[str] = set()


def _project_root() -> Path:
    path = Path(__file__).resolve()
    return path.parents[3] if path.parents[2].name == "backend" else path.parents[2]


FALLBACK_TRACE_PATH = _project_root() / "logs" / "traces_fallback.jsonl"


def new_trace_id() -> str:
    return str(uuid.uuid4())


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def summarize(value: Any, limit: int = 240) -> str:
    text = str(value or "").replace("\n", " ").strip()
    return text[:limit] + ("..." if len(text) > limit else "")


class TraceRecorder:
    def __init__(self, settings: Settings):
        self.settings = settings

    def start_trace(self, trace_id: str, session_id: str | None, question: str) -> None:
        row = {
            "trace_id": trace_id,
            "session_id": session_id,
            "question_summary": summarize(question),
            "status": "running",
            "started_at": now_iso(),
            "ended_at": None,
            "latency_ms": None,
        }
        _MEMORY_TRACES[trace_id] = row
        _MEMORY_EVENTS.setdefault(trace_id, [])
        db_written = self._safe_db_execute(
            """
            INSERT INTO agent_traces (trace_id, session_id, question_summary, status, started_at)
            VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON CONFLICT (trace_id) DO UPDATE SET
                session_id = EXCLUDED.session_id,
                question_summary = EXCLUDED.question_summary,
                status = EXCLUDED.status
            """,
            (trace_id, session_id, row["question_summary"], row["status"]),
        )
        if not db_written:
            self._append_fallback_file(trace_id, "trace_start", row)

    def finalize_trace(self, trace_id: str, status: str, latency_ms: float | None = None) -> None:
        trace = _MEMORY_TRACES.setdefault(trace_id, {"trace_id": trace_id})
        trace.update({"status": status, "ended_at": now_iso(), "latency_ms": latency_ms})
        db_written = self._safe_db_execute(
            """
            UPDATE agent_traces
            SET status = %s, ended_at = CURRENT_TIMESTAMP, latency_ms = %s
            WHERE trace_id = %s
            """,
            (status, latency_ms, trace_id),
        )
        if not db_written:
            self._append_fallback_file(trace_id, "trace_finalize", trace)

    def record_event(
        self,
        trace_id: str,
        session_id: str | None,
        step: str,
        node: str,
        status: str,
        input_summary: str | None = None,
        output_summary: str | None = None,
        tool_name: str | None = None,
        tool_args: dict[str, Any] | None = None,
        tool_result: dict[str, Any] | None = None,
        latency_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
        error_type: str | None = None,
        error_message: str | None = None,
        event_type: str | None = None,
    ) -> dict[str, Any]:
        event = {
            "event_id": str(uuid.uuid4()),
            "trace_id": trace_id,
            "session_id": session_id,
            "event_type": event_type or step,
            "step": step,
            "node": node,
            "status": status,
            "input_summary": summarize(input_summary),
            "output_summary": summarize(output_summary),
            "tool_name": tool_name,
            "tool_args": tool_args or {},
            "tool_result": tool_result or {},
            "latency_ms": latency_ms,
            "metadata": metadata or {},
            "error_type": error_type,
            "error_message": summarize(error_message),
            "created_at": now_iso(),
        }
        _MEMORY_EVENTS.setdefault(trace_id, []).append(event)
        db_written = self._safe_db_execute(
            """
            INSERT INTO agent_trace_events (
                event_id, trace_id, session_id, event_type, step, node, status,
                input_summary, output_summary, tool_name, tool_args, tool_result,
                latency_ms, metadata, error_type, error_message, created_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            """,
            (
                event["event_id"],
                trace_id,
                session_id,
                event["event_type"],
                step,
                node,
                status,
                event["input_summary"],
                event["output_summary"],
                tool_name,
                Jsonb(event["tool_args"]),
                Jsonb(event["tool_result"]),
                latency_ms,
                Jsonb(event["metadata"]),
                error_type,
                event["error_message"],
            ),
        )
        if not db_written:
            self._append_fallback_file(trace_id, event["event_type"], event)
        return event

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        trace = self._fetch_trace_from_db(trace_id)
        if trace:
            events = self._fetch_events_from_db(trace_id)
            return {**trace, "events": events, "persistence_source": "postgresql"}
        trace = _MEMORY_TRACES.get(trace_id)
        if trace:
            events = _MEMORY_EVENTS.get(trace_id, [])
            return {**trace, "events": events, "persistence_source": "memory"}
        trace = self._fetch_trace_from_fallback_file(trace_id)
        if not trace:
            return None
        return trace

    def get_trace_cost(self, trace_id: str) -> float:
        trace = self.get_trace(trace_id)
        if not trace:
            return 0.0
        total = 0.0
        for event in trace.get("events", []):
            if event.get("event_type") != "llm_usage" and event.get("step") != "llm_usage":
                continue
            metadata = event.get("metadata") or {}
            cost = metadata.get("cost_cny")
            if cost is not None:
                total += float(cost)
        return round(total, 6)

    def get_session_traces(self, session_id: str) -> list[dict[str, Any]]:
        rows = self._fetch_session_traces_from_db(session_id)
        if rows:
            return rows
        return [
            trace
            for trace in _MEMORY_TRACES.values()
            if trace.get("session_id") == session_id
        ]

    def timed_event(self, trace_id: str, session_id: str | None, step: str, node: str):
        return _TraceSpan(self, trace_id, session_id, step, node)

    def _fetch_trace_from_db(self, trace_id: str) -> dict[str, Any] | None:
        if self.settings.database_url in _DISABLED_DATABASE_URLS:
            return None
        try:
            with get_connection(self.settings) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT * FROM agent_traces WHERE trace_id = %s", (trace_id,))
                    row = cur.fetchone()
                    return dict(row) if row else None
        except Exception:
            _DISABLED_DATABASE_URLS.add(self.settings.database_url)
            return None

    def _fetch_events_from_db(self, trace_id: str) -> list[dict[str, Any]]:
        if self.settings.database_url in _DISABLED_DATABASE_URLS:
            return []
        try:
            with get_connection(self.settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT * FROM agent_trace_events WHERE trace_id = %s ORDER BY created_at ASC",
                        (trace_id,),
                    )
                    return [dict(row) for row in cur.fetchall()]
        except Exception:
            _DISABLED_DATABASE_URLS.add(self.settings.database_url)
            return []

    def _fetch_session_traces_from_db(self, session_id: str) -> list[dict[str, Any]]:
        if self.settings.database_url in _DISABLED_DATABASE_URLS:
            return []
        try:
            with get_connection(self.settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT * FROM agent_traces
                        WHERE session_id = %s
                        ORDER BY started_at DESC
                        LIMIT 100
                        """,
                        (session_id,),
                    )
                    return [dict(row) for row in cur.fetchall()]
        except Exception:
            _DISABLED_DATABASE_URLS.add(self.settings.database_url)
            return []

    def _safe_db_execute(self, sql: str, params: tuple[Any, ...]) -> bool:
        if self.settings.database_url in _DISABLED_DATABASE_URLS:
            return False
        try:
            with get_connection(self.settings) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                conn.commit()
            return True
        except Exception as exc:
            _DISABLED_DATABASE_URLS.add(self.settings.database_url)
            logger.debug("trace db write skipped: %s", exc)
            return False

    def _append_fallback_file(self, trace_id: str, event_type: str, data: dict[str, Any]) -> None:
        try:
            FALLBACK_TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
            line = {
                "trace_id": trace_id,
                "event_type": event_type,
                "timestamp": now_iso(),
                "data": data,
                "source": "fallback_file",
            }
            with FALLBACK_TRACE_PATH.open("a", encoding="utf-8") as file:
                file.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")
        except Exception as exc:
            logger.debug("trace fallback file write skipped: %s", exc)

    def _fetch_trace_from_fallback_file(self, trace_id: str) -> dict[str, Any] | None:
        if not FALLBACK_TRACE_PATH.exists():
            return None
        trace: dict[str, Any] | None = None
        events: list[dict[str, Any]] = []
        try:
            with FALLBACK_TRACE_PATH.open("r", encoding="utf-8") as file:
                for line in file:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if record.get("trace_id") != trace_id:
                        continue
                    event_type = record.get("event_type")
                    data = record.get("data") or {}
                    if event_type == "trace_start":
                        trace = data
                    elif event_type == "trace_finalize":
                        trace = {**(trace or {"trace_id": trace_id}), **data}
                    else:
                        events.append(data)
        except Exception as exc:
            logger.debug("trace fallback file read skipped: %s", exc)
            return None
        if not trace and not events:
            return None
        trace = trace or {"trace_id": trace_id, "status": "unknown"}
        return {**trace, "events": events, "persistence_source": "fallback_file"}


class _TraceSpan:
    def __init__(self, recorder: TraceRecorder, trace_id: str, session_id: str | None, step: str, node: str):
        self.recorder = recorder
        self.trace_id = trace_id
        self.session_id = session_id
        self.step = step
        self.node = node
        self.started = 0.0

    def __enter__(self):
        self.started = time.perf_counter()
        self.recorder.record_event(self.trace_id, self.session_id, self.step, self.node, "start")
        return self

    def __exit__(self, exc_type, exc, _tb):
        latency_ms = round((time.perf_counter() - self.started) * 1000, 2)
        if exc:
            self.recorder.record_event(
                self.trace_id,
                self.session_id,
                self.step,
                self.node,
                "error",
                latency_ms=latency_ms,
                error_type=exc_type.__name__ if exc_type else "Error",
                error_message=str(exc),
            )
            return False
        self.recorder.record_event(
            self.trace_id,
            self.session_id,
            self.step,
            self.node,
            "success",
            latency_ms=latency_ms,
        )
        return False
