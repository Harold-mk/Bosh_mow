"""Free reading (R37): the passages highlighted in a file, the page where it was left,
and the time spent reading it. The file itself is never changed."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime

STAMP = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class Highlight:
    """A passage highlighted on a page: its place in the text of the page, in
    characters, as the reader shows it, and its text."""

    id: int
    page: int  # a page of a PDF, a section of a Markdown file
    start: int
    stop: int
    text: str


def get_highlights(connection: sqlite3.Connection, resource_id: int) -> list[Highlight]:
    """The highlights of a file, page after page."""
    rows = connection.execute(
        "SELECT id, page, start, stop, text FROM highlight WHERE resource_id = ?"
        " ORDER BY page, start",
        (resource_id,),
    )
    return [Highlight(*row) for row in rows]


def add_highlight(
    connection: sqlite3.Connection,
    resource_id: int,
    page: int,
    start: int,
    stop: int,
    text: str,
) -> Highlight:
    """Highlight a passage of a page, unless a part of it already is: the reader
    removes a highlight before it highlights the passage again."""
    if not 1 <= page <= _page_count(connection, resource_id):
        raise ValueError("Cette page n'existe pas dans ce fichier.")
    if not 0 <= start < stop or not text.strip():
        raise ValueError("Sélectionne d'abord un passage dans la page.")
    overlap = connection.execute(
        "SELECT 1 FROM highlight WHERE resource_id = ? AND page = ?"
        " AND start < ? AND ? < stop",
        (resource_id, page, stop, start),
    ).fetchone()
    if overlap is not None:
        raise ValueError("Une partie de ce passage est déjà surlignée.")
    with connection:
        highlight_id = connection.execute(
            "INSERT INTO highlight (resource_id, page, start, stop, text)"
            " VALUES (?, ?, ?, ?, ?)",
            (resource_id, page, start, stop, text),
        ).lastrowid
    assert highlight_id is not None
    return Highlight(highlight_id, page, start, stop, text)


def remove_highlight(connection: sqlite3.Connection, highlight_id: int) -> None:
    with connection:
        connection.execute("DELETE FROM highlight WHERE id = ?", (highlight_id,))


def save_position(
    connection: sqlite3.Connection, resource_id: int, page: int, now: datetime
) -> None:
    """Note the page being read: free reading opens the file there again (R37)."""
    if not 1 <= page <= _page_count(connection, resource_id):
        raise ValueError("Cette page n'existe pas dans ce fichier.")
    with connection:
        connection.execute(
            "UPDATE resource SET last_page = ?, read_at = ? WHERE id = ?",
            (page, now.astimezone(UTC).strftime(STAMP), resource_id),
        )


def start_reading(
    connection: sqlite3.Connection, resource_id: int, day: date, now: datetime
) -> int:
    """A free reading of a file starts: its time counts from nothing."""
    _page_count(connection, resource_id)  # the file exists
    with connection:
        reading_id = connection.execute(
            "INSERT INTO reading (resource_id, day, started_at) VALUES (?, ?, ?)",
            (resource_id, day.isoformat(), now.astimezone(UTC).strftime(STAMP)),
        ).lastrowid
    assert reading_id is not None
    return reading_id


def count_reading(
    connection: sqlite3.Connection, reading_id: int, seconds: int, now: datetime
) -> None:
    """The seconds of actual reading so far, as the reader counts them: they never go
    down, and never beyond the time since the reading started."""
    row = connection.execute(
        "SELECT started_at, seconds FROM reading WHERE id = ?", (reading_id,)
    ).fetchone()
    if row is None:
        raise LookupError("Cette lecture n'existe pas.")
    started_at, counted = row
    started = datetime.strptime(started_at, STAMP).replace(tzinfo=UTC)
    elapsed = max(0, int((now - started).total_seconds()))
    with connection:
        connection.execute(
            "UPDATE reading SET seconds = ? WHERE id = ?",
            (max(counted, min(seconds, elapsed)), reading_id),
        )


def _page_count(connection: sqlite3.Connection, resource_id: int) -> int:
    """The pages of a file; LookupError if it does not exist."""
    row = connection.execute(
        "SELECT (SELECT COUNT(*) FROM page WHERE resource_id = r.id)"
        " FROM resource r WHERE r.id = ?",
        (resource_id,),
    ).fetchone()
    if row is None:
        raise LookupError("Ce fichier n'existe pas.")
    return row[0]
