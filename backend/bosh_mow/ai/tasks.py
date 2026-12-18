"""Background AI tasks (T1, T2…), saved in the database and done one by one.

A worker thread runs the tasks of its kinds in order: one for Claude's, one for the
local model's (T9), so that neither waits for the other. A task that cannot reach its
engine (offline, Pro limit) waits and is tried again later instead of failing, and the
other tasks of its kind wait with it; a task whose answer stays invalid fails, and says
why. Interrupted tasks resume at the next start.
"""

import json
import sqlite3
import threading
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from bosh_mow.ai.gateway import EngineUnavailable
from bosh_mow.db.connection import connect

RETRY_DELAY = timedelta(minutes=10)  # before trying an unavailable engine again
IDLE_WAIT_SECONDS = 60  # the worker checks for due tasks at least this often

type Handler = Callable[[sqlite3.Connection, dict[str, Any]], dict[str, Any]]

# One per worker, set when a task is added, so that the workers start at once.
_wakes: list[threading.Event] = []


@dataclass(frozen=True)
class Task:
    id: int
    kind: str
    subject_id: int | None
    status: str  # pending, running, done or failed
    attempts: int
    result: dict[str, Any] | None
    error: str | None  # why it failed, or why it waits


def add_task(
    connection: sqlite3.Connection,
    kind: str,
    data: dict[str, Any],
    subject_id: int | None = None,
) -> int:
    """Queue a task for the worker and return its id."""
    with connection:
        task_id = connection.execute(
            "INSERT INTO ai_task (kind, subject_id, input) VALUES (?, ?, ?)",
            (kind, subject_id, json.dumps(data, ensure_ascii=False)),
        ).lastrowid
    wake_worker()
    return task_id


def get_task(connection: sqlite3.Connection, task_id: int) -> Task | None:
    row = connection.execute(
        "SELECT id, kind, subject_id, status, attempts, result, error"
        " FROM ai_task WHERE id = ?",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    task_id, kind, subject_id, status, attempts, result, error = row
    result = json.loads(result) if result else None
    return Task(task_id, kind, subject_id, status, attempts, result, error)


def latest_task(
    connection: sqlite3.Connection, kind: str, subject_id: int
) -> Task | None:
    """The last task of this kind asked for a subject, or None."""
    row = connection.execute(
        "SELECT id FROM ai_task WHERE kind = ? AND subject_id = ?"
        " ORDER BY id DESC LIMIT 1",
        (kind, subject_id),
    ).fetchone()
    return get_task(connection, row[0]) if row else None


def latest_task_with(
    connection: sqlite3.Connection, kind: str, key: str, value: int
) -> Task | None:
    """The last task of a kind whose input has `key` equal to `value`, or None."""
    row = connection.execute(
        "SELECT id FROM ai_task WHERE kind = ? AND json_extract(input, ?) = ?"
        " ORDER BY id DESC LIMIT 1",
        (kind, f"$.{key}", value),
    ).fetchone()
    return get_task(connection, row[0]) if row else None


def retry_now(connection: sqlite3.Connection, task_id: int) -> None:
    """Make a task that waits for its engine due at once (e.g. after a login)."""
    _update(connection, task_id, "not_before = NULL")
    wake_worker()


def retry_failed(
    connection: sqlite3.Connection, kind: str, key: str, today: date
) -> None:
    """Ask again, once a day at most, the tasks of a kind for an active subject that
    failed before `today` (local time): of the tasks with the same `key` in their
    input, the last one only."""
    path = f"$.{key}"
    rows = connection.execute(
        "SELECT t.subject_id, t.input FROM ai_task t"
        " JOIN subject s ON s.id = t.subject_id AND s.status = 'active'"
        " WHERE t.kind = ? AND t.status = 'failed'"
        " AND date(t.updated_at, 'localtime') < ? AND t.id = (SELECT MAX(id)"
        " FROM ai_task WHERE kind = t.kind"
        " AND json_extract(input, ?) = json_extract(t.input, ?))",
        (kind, today.isoformat(), path, path),
    ).fetchall()
    for subject_id, data in rows:
        add_task(connection, kind, json.loads(data), subject_id)


def run_next_task(
    connection: sqlite3.Connection, handlers: Mapping[str, Handler], now: datetime
) -> bool:
    """Run the oldest task of the kinds of `handlers` that is due; return False when
    there is none. The tasks of other kinds are left to their own worker."""
    kinds = list(handlers)
    row = connection.execute(
        "SELECT id, kind, input FROM ai_task WHERE status = 'pending'"
        f" AND kind IN ({', '.join('?' * len(kinds))})"
        " AND (not_before IS NULL OR not_before <= ?) ORDER BY id LIMIT 1",
        (*kinds, _iso(now)),
    ).fetchone()
    if row is None:
        return False
    task_id, kind, data = row
    _update(connection, task_id, "status = 'running', attempts = attempts + 1")
    try:
        result = handlers[kind](connection, json.loads(data))
    except EngineUnavailable as error:
        # Its engine is away for the others of its kind too: they wait as well.
        with connection:
            connection.execute(
                "UPDATE ai_task SET status = 'pending', not_before = ?, error = ?,"
                " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
                " WHERE id = ? OR (kind = ? AND status = 'pending')",
                (_iso(now + RETRY_DELAY), str(error), task_id, kind),
            )
    except Exception as error:  # an invalid answer, or a bug: say why it failed
        _update(connection, task_id, "status = 'failed', error = ?", (str(error),))
    else:
        _update(
            connection,
            task_id,
            "status = 'done', result = ?, error = NULL",
            (json.dumps(result, ensure_ascii=False),),
        )
    return True


def start_worker(
    db_path: Path, handlers: Mapping[str, Handler], stop: threading.Event
) -> threading.Thread:
    """Start a worker for the tasks of `handlers`, which runs until `stop` is set
    (with wake_worker)."""
    wake = threading.Event()
    _wakes.append(wake)
    thread = threading.Thread(
        target=_work,
        args=(db_path, handlers, stop, wake),
        name="ai-worker",
        daemon=True,
    )
    thread.start()
    return thread


def wake_worker() -> None:
    for wake in _wakes:
        wake.set()


def _work(
    db_path: Path,
    handlers: Mapping[str, Handler],
    stop: threading.Event,
    wake: threading.Event,
) -> None:
    kinds = list(handlers)
    with closing(connect(db_path)) as connection:
        with connection:  # its tasks cut by a restart are run again
            connection.execute(
                "UPDATE ai_task SET status = 'pending' WHERE status = 'running'"
                f" AND kind IN ({', '.join('?' * len(kinds))})",
                kinds,
            )
        while not stop.is_set():
            if not run_next_task(connection, handlers, datetime.now(UTC)):
                wake.wait(IDLE_WAIT_SECONDS)
                wake.clear()


def _update(
    connection: sqlite3.Connection,
    task_id: int,
    changes: str,
    values: tuple[Any, ...] = (),
) -> None:
    with connection:
        connection.execute(
            f"UPDATE ai_task SET {changes},"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (*values, task_id),
        )


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
