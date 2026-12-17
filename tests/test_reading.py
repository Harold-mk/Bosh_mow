"""Tests of free reading (R37): the passages highlighted, the page where a file was
left, and the time spent reading, which the statistics count but never the day (R26)."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_sessions import make_subject

from bosh_mow.api import create_app
from bosh_mow.paths import DataFolder
from bosh_mow.stats.figures import StudyDay, statistics, study_days, subject_figures
from bosh_mow.study.reading import (
    Highlight,
    add_highlight,
    count_reading,
    get_highlights,
    remove_highlight,
    save_position,
    start_reading,
)
from bosh_mow.study.repository import minutes_studied

TODAY = date(2026, 12, 17)
NOW = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)


def file_of(db: sqlite3.Connection) -> int:
    """The PDF of 12 pages of the subject of variance."""
    make_subject(db)
    (resource_id,) = db.execute("SELECT id FROM resource").fetchone()
    return resource_id


# Highlights


def test_r37_a_highlight_keeps_its_page_its_place_and_its_text(
    db: sqlite3.Connection,
) -> None:
    resource_id = file_of(db)

    added = add_highlight(db, resource_id, 3, 120, 162, "La somme des écarts est nulle")

    assert get_highlights(db, resource_id) == [
        Highlight(added.id, 3, 120, 162, "La somme des écarts est nulle")
    ]


def test_a_highlight_cannot_overlap_another_one(db: sqlite3.Connection) -> None:
    resource_id = file_of(db)
    add_highlight(db, resource_id, 3, 120, 162, "La somme des écarts est nulle")
    add_highlight(db, resource_id, 4, 120, 162, "Same place, another page")

    with pytest.raises(ValueError, match="déjà surligné"):
        add_highlight(db, resource_id, 3, 150, 200, "est nulle, donc")
    add_highlight(db, resource_id, 3, 162, 170, "touching")  # next to it: allowed


@pytest.mark.parametrize(
    ("page", "start", "stop", "text"),
    [(13, 0, 4, "page"), (0, 0, 4, "page"), (3, 8, 8, "x"), (3, 0, 4, "  ")],
)
def test_a_highlight_needs_a_page_of_the_file_and_some_text(
    db: sqlite3.Connection, page: int, start: int, stop: int, text: str
) -> None:
    resource_id = file_of(db)

    with pytest.raises(ValueError):
        add_highlight(db, resource_id, page, start, stop, text)


def test_a_highlight_is_removed(db: sqlite3.Connection) -> None:
    resource_id = file_of(db)
    added = add_highlight(db, resource_id, 3, 120, 162, "La somme des écarts est nulle")

    remove_highlight(db, added.id)

    assert get_highlights(db, resource_id) == []


# Where the reading stopped


def test_r37_the_file_remembers_the_last_page_read(db: sqlite3.Connection) -> None:
    resource_id = file_of(db)

    save_position(db, resource_id, 7, NOW)

    assert db.execute("SELECT last_page, read_at FROM resource").fetchone() == (
        7,
        "2026-12-17T18:00:00Z",
    )
    with pytest.raises(ValueError):
        save_position(db, resource_id, 13, NOW)


# Time spent reading


def test_reading_time_grows_but_never_beyond_the_time_since_it_started(
    db: sqlite3.Connection,
) -> None:
    reading = start_reading(db, file_of(db), TODAY, NOW)

    count_reading(db, reading, 240, NOW + timedelta(minutes=5))
    count_reading(db, reading, 120, NOW + timedelta(minutes=6))  # late: stays 240
    count_reading(db, reading, 9000, NOW + timedelta(minutes=10))  # beyond: 600

    assert db.execute("SELECT seconds FROM reading").fetchone() == (600,)


def test_r37_reading_counts_in_the_statistics_but_not_for_the_day(
    db: sqlite3.Connection,
) -> None:
    resource_id = file_of(db)
    reading = start_reading(db, resource_id, TODAY, NOW)
    count_reading(db, reading, 25 * 60 + 30, NOW + timedelta(minutes=30))

    assert study_days(db) == [StudyDay(TODAY, 0, 0, 25, False)]
    assert statistics(db, "four_weeks", TODAY).minutes == 25
    assert statistics(db, "four_weeks", TODAY).successful_days == 0
    (subject_id,) = db.execute("SELECT id FROM subject").fetchone()
    assert subject_figures(db, subject_id).minutes == 25
    assert minutes_studied(db, TODAY) == 0  # the minimum of the day: sessions only


# The API


def test_the_reader_saves_highlights_position_and_time(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id = file_of(db)
    client = TestClient(create_app(DataFolder(tmp_path)))

    added = client.post(
        f"/api/resources/{resource_id}/highlights",
        json={"page": 2, "start": 0, "stop": 6, "text": "Page 2"},
    )
    overlapping = client.post(
        f"/api/resources/{resource_id}/highlights",
        json={"page": 2, "start": 3, "stop": 6, "text": "e 2"},
    )
    position = client.put(f"/api/resources/{resource_id}/position", json={"page": 5})
    reading = client.post("/api/readings", json={"resource_id": resource_id})
    counted = client.put(f"/api/readings/{reading.json()['id']}", json={"seconds": 0})

    assert added.status_code == 200
    assert overlapping.status_code == 400
    assert position.status_code == 204
    assert counted.status_code == 204
    assert client.get(f"/api/resources/{resource_id}").json()["last_page"] == 5
    listed = client.get(f"/api/resources/{resource_id}/highlights").json()
    assert listed == [added.json()]
    removed = client.delete(f"/api/highlights/{added.json()['id']}")
    assert removed.status_code == 204
    assert client.get(f"/api/resources/{resource_id}/highlights").json() == []
    assert client.post("/api/readings", json={"resource_id": 99}).status_code == 404
