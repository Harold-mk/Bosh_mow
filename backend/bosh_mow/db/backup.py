"""The copies of the database (Paramètres, Données): one a day when the app starts,
one whenever the student asks; the last ten are kept, named by their local time."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

KEPT = 10
NAME = "bosh-%Y-%m-%d-%H%M%S.db"  # in the order of time, as the names sort


def back_up(database: Path, folder: Path, now: datetime) -> Path:
    """Copy the database into `folder` through SQLite, whole even while the app writes
    in it, then keep the last KEPT copies."""
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / now.strftime(NAME)
    with closing(sqlite3.connect(database)) as source:
        with closing(sqlite3.connect(copy)) as target:
            source.backup(target)
    for old in _copies(folder)[:-KEPT]:
        old.unlink()
    return copy


def back_up_daily(database: Path, folder: Path, now: datetime) -> Path | None:
    """The copy of the day, when the app starts, unless the day has one already, or
    before there is a database to copy."""
    if not database.exists():
        return None
    today = now.strftime("bosh-%Y-%m-%d-")
    if any(copy.name.startswith(today) for copy in _copies(folder)):
        return None
    return back_up(database, folder, now)


def last_backup(folder: Path) -> datetime | None:
    """When the last copy was made, in local time; None before the first one."""
    copies = _copies(folder)
    return datetime.strptime(copies[-1].name, NAME) if copies else None


def _copies(folder: Path) -> list[Path]:
    """The copies made by the app, oldest first: never another file of the folder."""
    if not folder.is_dir():
        return []
    return sorted(copy for copy in folder.glob("bosh-*.db") if _named(copy))


def _named(path: Path) -> bool:
    try:
        datetime.strptime(path.name, NAME)
    except ValueError:
        return False
    return True
