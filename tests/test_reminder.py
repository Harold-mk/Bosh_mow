"""Tests of the reminder of the plan (R25): which scheduled tasks Windows is asked
for, the notification, and when it is shown. Neither schtasks nor PowerShell nor the
registry is called: the commands and the text are checked."""

import sqlite3
import subprocess
from dataclasses import asdict, replace
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bosh_mow import reminder
from bosh_mow.api import create_app
from bosh_mow.paths import DataFolder
from bosh_mow.reminder import (
    app_open,
    command_line,
    follow_program,
    remind,
    task_commands,
    to_schedule,
    toast_xml,
)
from bosh_mow.settings import Settings, save_settings

PLAN = Settings(90, 180, "je rentre et que j'ai dîné", "je lance la file du jour")
ON = replace(PLAN, reminder=True, weekday_start=19 * 60 + 30)
TODAY = date(2027, 1, 4)


def test_r25_a_task_a_week_part_at_the_hour_of_its_evenings() -> None:
    weekdays, weekend = task_commands(ON, "pythonw.exe -m bosh_mow --reminder")

    assert weekdays == [
        "schtasks",
        "/Create",
        "/F",
        "/TN",
        r"Bosh mow\Rappel en semaine",
        "/SC",
        "WEEKLY",
        "/D",
        "MON,TUE,WED,THU,FRI",
        "/ST",
        "19:30",
        "/TR",
        "pythonw.exe -m bosh_mow --reminder",
    ]
    assert weekend[8:11] == ["SAT,SUN", "/ST", "10:00"]


def test_r25_the_built_app_runs_itself_for_the_reminder() -> None:
    built = Path(r"C:\Apps\Bosh mow\Bosh mow.exe")

    assert command_line(built, True, ["--reminder"]) == (
        r'"C:\Apps\Bosh mow\Bosh mow.exe" --reminder'
    )
    assert command_line(built, True, []) == r'"C:\Apps\Bosh mow\Bosh mow.exe"'


def test_r25_from_the_sources_the_reminder_runs_python_without_a_window(
    tmp_path: Path,
) -> None:
    python = tmp_path / "python.exe"
    alone = subprocess.list2cmdline([str(python), "-m", "bosh_mow"])
    assert command_line(python, False, []) == alone  # no pythonw.exe beside it

    (tmp_path / "pythonw.exe").touch()

    windowless = tmp_path / "pythonw.exe"
    assert command_line(python, False, ["--reminder"]) == subprocess.list2cmdline(
        [str(windowless), "-m", "bosh_mow", "--reminder"]
    )


def test_r25_at_its_start_the_app_moves_the_reminder_to_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[Settings] = []
    monkeypatch.setattr(reminder, "schedule", asked.append)  # Windows is not asked
    monkeypatch.setattr(reminder, "program", lambda: '"Bosh mow.exe"')
    registered = {"command": "pythonw.exe -m bosh_mow"}
    monkeypatch.setattr(reminder, "_registered_program", lambda: registered["command"])

    follow_program(ON)  # the reminder starts the sources: the built app takes it
    registered["command"] = '"Bosh mow.exe"'
    follow_program(ON)  # it already starts this app
    follow_program(PLAN)  # no reminder

    assert asked == [ON]


def test_r25_the_app_starts_even_if_windows_refuses_the_reminder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(settings: Settings) -> None:
        raise ValueError("Le rappel n'a pas pu être programmé dans Windows.")

    monkeypatch.setattr(reminder, "schedule", refuse)
    monkeypatch.setattr(reminder, "_registered_program", lambda: None)

    follow_program(ON)  # no error: the reminder keeps its last program


def test_the_tasks_go_when_the_reminder_is_switched_off() -> None:
    assert task_commands(PLAN, "pythonw.exe") == [
        ["schtasks", "/Delete", "/F", "/TN", r"Bosh mow\Rappel en semaine"],
        ["schtasks", "/Delete", "/F", "/TN", r"Bosh mow\Rappel le week-end"],
    ]


def test_windows_is_asked_only_when_the_reminder_changes() -> None:
    assert to_schedule(PLAN, ON)  # switched on
    assert to_schedule(ON, PLAN)  # switched off
    assert to_schedule(ON, replace(ON, weekend_start=9 * 60))  # its hour moved
    assert not to_schedule(None, PLAN)  # the first launch: nothing to remove
    assert not to_schedule(PLAN, replace(PLAN, weekend_start=9 * 60))  # still off
    assert not to_schedule(ON, replace(ON, sidebar_collapsed=True))


def test_the_notification_says_the_plan_and_opens_the_app() -> None:
    xml = toast_xml("Si je rentre & que j'ai <dîné>, alors je lance la file.")

    assert "Si je rentre &amp; que j'ai &lt;dîné&gt;, alors je lance la file." in xml
    assert 'launch="boshmow:"' in xml
    assert "Ouvrir Bosh mow" in xml
    assert "\n" not in xml  # inside a here-string of PowerShell, on one line


def save(db: sqlite3.Connection, settings: Settings) -> None:
    save_settings(db, settings)


def test_r25_the_reminder_shows_the_plan_at_its_hour(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    save(db, ON)
    shown: list[str] = []

    remind(db, DataFolder(tmp_path), TODAY, shown.append, lambda _: False)

    assert shown == ["Si je rentre et que j'ai dîné, alors je lance la file du jour."]


def test_r25_no_reminder_once_the_minimum_session_is_done(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    save(db, ON)
    db.execute(
        "INSERT INTO study_session (kind, planned, day, completed)"
        " VALUES ('queue', 3, ?, 1)",
        (TODAY.isoformat(),),
    )
    db.commit()
    shown: list[str] = []

    remind(db, DataFolder(tmp_path), TODAY, shown.append, lambda _: False)

    assert shown == []


def test_no_notification_while_the_app_is_open_or_the_reminder_off(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    shown: list[str] = []
    save(db, ON)
    remind(db, DataFolder(tmp_path), TODAY, shown.append, lambda _: True)
    save(db, PLAN)
    remind(db, DataFolder(tmp_path), TODAY, shown.append, lambda _: False)

    assert shown == []


def test_the_app_is_closed_without_its_port_or_when_it_does_not_answer(
    tmp_path: Path,
) -> None:
    folder = DataFolder(tmp_path)
    assert not app_open(folder)

    folder.running.write_text("1")  # nothing listens on port 1

    assert not app_open(folder)


# The API


def test_the_settings_ask_windows_only_when_the_reminder_changes(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    asked: list[Settings] = []
    client = TestClient(create_app(DataFolder(tmp_path), schedule=asked.append))
    settings = asdict(PLAN)

    client.put("/api/settings", json=settings)
    client.put("/api/settings", json={**settings, "reminder": True})
    client.put(
        "/api/settings", json={**settings, "reminder": True, "sidebar_collapsed": True}
    )

    assert [s.reminder for s in asked] == [True]


def test_the_settings_stay_as_they_were_when_windows_refuses(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    def refuse(settings: Settings) -> None:
        raise ValueError("Le rappel n'a pas pu être programmé dans Windows.")

    client = TestClient(create_app(DataFolder(tmp_path), schedule=refuse))
    client.put("/api/settings", json=asdict(PLAN))

    refused = client.put("/api/settings", json={**asdict(PLAN), "reminder": True})

    assert refused.status_code == 400
    assert client.get("/api/settings").json()["reminder"] is False
