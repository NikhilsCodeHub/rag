import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path


class MetricsStore:
    """SQLite-backed question/usage history for the dashboard.

    Written by the API Gateway (record_question on /ask, complete_question on
    ai_response) and read by the /dashboard route. A dedicated SQLite file
    persists history that would otherwise be lost once answers expire from
    Redis.
    """

    def __init__(self, path: str = "./metrics.db") -> None:
        self._path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        # check_same_thread=False: FastAPI handlers and the background answer
        # consumer thread share one store instance. Serialised by self._lock.
        conn = sqlite3.connect(self._path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS questions (
                    unique_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    asked_at TEXT NOT NULL,
                    completed_at TEXT,
                    status TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_questions_asked_at
                    ON questions (asked_at);
                """
            )

    def record_question(self, unique_id: str, user_id: str, question: str, asked_at: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO questions (unique_id, user_id, question, asked_at, status) "
                "VALUES (?, ?, ?, ?, 'processing')",
                (unique_id, user_id, question, asked_at),
            )

    def complete_question(self, unique_id: str, completed_at: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE questions SET status = 'completed', completed_at = ? WHERE unique_id = ?",
                (completed_at, unique_id),
            )

    def count(self, status: str | None = None) -> int:
        with self._lock, self._connect() as conn:
            if status is None:
                row = conn.execute("SELECT COUNT(*) FROM questions").fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE status = ?", (status,)
                ).fetchone()
        return int(row[0])

    def recent_questions(self, limit: int = 20) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT unique_id, user_id, question, asked_at, completed_at, status "
                "FROM questions ORDER BY asked_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def weekly_counts(self, weeks: int = 8) -> list[dict]:
        # Buckets questions by the ISO week their asked_at falls in. Weeks are
        # returned oldest-first with zero-filled gaps so the chart is stable.
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT asked_at FROM questions WHERE asked_at IS NOT NULL"
            ).fetchall()

        buckets: dict[str, int] = {}
        for row in rows:
            try:
                asked = datetime.fromisoformat(row["asked_at"])
            except ValueError:
                continue
            key = f"{asked.isocalendar()[0]}-W{asked.isocalendar()[1]:02d}"
            buckets[key] = buckets.get(key, 0) + 1

        today = datetime.now(timezone.utc)
        iso_year, iso_week, _ = today.isocalendar()
        result: list[dict] = []
        for offset in range(weeks - 1, -1, -1):
            key = _shift_iso_week(iso_year, iso_week, -offset)
            result.append({"week": key, "count": buckets.get(key, 0)})
        return result


def _shift_iso_week(year: int, week: int, delta: int) -> str:
    # Move to the Monday of the given ISO week, shift by delta*7 days, then
    # read the (year, week) back out.
    jan4 = datetime(year, 1, 4, tzinfo=timezone.utc)
    monday = jan4 - timedelta(days=jan4.isoweekday() - 1)
    target = monday + timedelta(weeks=week - 1, days=7 * delta)
    iso = target.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"