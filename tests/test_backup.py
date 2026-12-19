"""Tests of the copies of the database (Paramètres, Données): one a day at start, one
when asked, the last 10 kept."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from bosh_mow.api import create_app
from bosh_mow.db.backup import KEPT, back_up, back_up_daily, last_backup
from bosh_mow.paths import DataFolder

MORNING = datetime(2026, 12, 19, 8, 2, 11)  # local time, as the student reads it


def database(tmp_path: Path) -> Path:
    path = tmp_path / "bosh.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE note (text TEXT)")
        db.execute("INSERT INTO note VALUES ('Variance')")
        db.commit()
    return path


def test_a_backup_is_a_copy_of_the_database_named_by_its_time(tmp_path: Path) -> None:
    folder = tmp_path / "backups"

    copy = back_up(database(tmp_path), folder, MORNING)

    assert copy == folder / "bosh-2026-12-19-080211.db"
    with closing(sqlite3.connect(copy)) as db:
        assert db.execute("SELECT text FROM note").fetchall() == [("Variance",)]
    assert last_backup(folder) == MORNING


def test_no_backup_yet(tmp_path: Path) -> None:
    assert last_backup(tmp_path / "backups") is None


def test_the_last_10_backups_are_kept_and_nothing_else_is_touched(
    tmp_path: Path,
) -> None:
    source, folder = database(tmp_path), tmp_path / "backups"
    folder.mkdir()
    (folder / "my copy.db").write_bytes(b"")
    (folder / "bosh-before-the-exam.db").write_bytes(b"")

    for day in range(12):
        back_up(source, folder, MORNING + timedelta(days=day))

    kept = sorted(path.name for path in folder.glob("bosh-2026-*.db"))
    assert len(kept) == KEPT == 10
    assert kept[0] == "bosh-2026-12-21-080211.db"
    assert (folder / "my copy.db").exists()
    assert (folder / "bosh-before-the-exam.db").exists()
    assert last_backup(folder) == MORNING + timedelta(days=11)


def test_one_backup_a_day_at_start(tmp_path: Path) -> None:
    source, folder = database(tmp_path), tmp_path / "backups"

    assert back_up_daily(source, folder, MORNING) is not None
    assert back_up_daily(source, folder, MORNING + timedelta(hours=10)) is None
    assert back_up_daily(source, folder, MORNING + timedelta(days=1)) is not None
    assert len(list(folder.iterdir())) == 2


def test_no_backup_before_the_database_exists(tmp_path: Path) -> None:
    assert back_up_daily(tmp_path / "bosh.db", tmp_path / "backups", MORNING) is None
    assert not (tmp_path / "backups").exists()


def test_the_data_folder_and_a_backup_asked_now(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    client = TestClient(create_app(DataFolder(tmp_path)))

    assert client.get("/api/data").json() == {
        "folder": str(tmp_path),
        "last_backup": None,
    }
    saved = client.post("/api/data/backup").json()

    assert saved["folder"] == str(tmp_path)
    (copy,) = (tmp_path / "backups").glob("bosh-*.db")
    assert datetime.fromisoformat(saved["last_backup"]) == last_backup(
        tmp_path / "backups"
    )
    with closing(sqlite3.connect(copy)) as backup:
        assert backup.execute("SELECT COUNT(*) FROM settings").fetchone() == (0,)
