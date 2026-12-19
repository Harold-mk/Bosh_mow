"""Tests of what the Paramètres screen says of the AIs, without spending a call: the
local model as Ollama lists it, Claude as the log of its last calls tells, and the
tasks still to do."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bosh_mow.ai import status
from bosh_mow.ai.status import ClaudeState, claude_state, local_state, waiting_tasks
from bosh_mow.ai.tasks import add_task
from bosh_mow.api import create_app
from bosh_mow.paths import DataFolder


def call(engine: str, outcome: str, at: str, detail: str = "") -> dict[str, Any]:
    return {
        "at": at,
        "prompt": "t2_v1",
        "engine": engine,
        "duration_ms": 1200,
        "outcome": outcome,
        "detail": detail,
    }


def log(tmp_path: Path, *calls: dict[str, Any]) -> Path:
    path = tmp_path / "logs" / "ai_calls.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(one) + "\n" for one in calls), encoding="utf-8")
    return path


def test_claude_not_asked_yet(tmp_path: Path) -> None:
    assert claude_state(tmp_path / "none.jsonl", True) == ClaudeState(
        True, None, None, ""
    )


def test_claude_answered_at_its_last_call_whatever_the_local_model_did(
    tmp_path: Path,
) -> None:
    path = log(
        tmp_path,
        call("claude", "unavailable", "2026-12-19T08:00:00Z", "Claude ne répond pas."),
        call("claude", "rejected", "2026-12-19T09:00:00Z", "options: too few"),
        call("local", "unavailable", "2026-12-19T10:00:00Z", "Ollama n'est pas lancé."),
    )

    assert claude_state(path, True) == ClaudeState(
        True, "2026-12-19T09:00:00Z", True, ""
    )


def test_claude_away_at_its_last_call_says_why(tmp_path: Path) -> None:
    path = log(
        tmp_path,
        call("claude", "accepted", "2026-12-19T08:00:00Z"),
        call("claude", "timeout", "2026-12-19T09:00:00Z", "Claude n'a pas répondu."),
    )

    assert claude_state(path, False) == ClaudeState(
        False, "2026-12-19T09:00:00Z", False, "Claude n'a pas répondu."
    )


def test_the_local_model_is_ready_once_ollama_has_it() -> None:
    assert local_state(["llama3:8b", "qwen3.5:4b"], "qwen3.5:4b") == "ready"
    assert local_state(["llama3:8b"], "qwen3.5:4b") == "missing"
    assert local_state(None, "qwen3.5:4b") == "off"


def test_the_tasks_still_to_do_for_claude_and_for_the_local_model(
    db: sqlite3.Connection,
) -> None:
    add_task(db, "t2", {"notion": 1})
    add_task(db, "t3", {"notion": 1})
    add_task(db, "t9", {"question": 1})
    done = add_task(db, "t2", {"notion": 2})
    db.execute("UPDATE ai_task SET status = 'done' WHERE id = ?", (done,))
    db.commit()

    assert waiting_tasks(db, {"t9"}) == (2, 1)


def test_the_state_of_the_ais_for_the_settings_screen(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(status, "claude_installed", lambda: True)
    log(tmp_path, call("claude", "accepted", "2026-12-19T09:00:00Z"))
    add_task(db, "t9", {"question": 1})
    client = TestClient(
        create_app(DataFolder(tmp_path), local_models=lambda: ["qwen3.5:4b"])
    )

    assert client.get("/api/ai").json() == {
        "local": "ready",
        "claude": {
            "installed": True,
            "last_call": "2026-12-19T09:00:00Z",
            "answered": True,
            "detail": "",
        },
        "waiting_for_claude": 0,
        "translations_waiting": 1,
    }


def test_without_ollama_asked_the_local_model_is_off(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(status, "claude_installed", lambda: False)
    client = TestClient(create_app(DataFolder(tmp_path)))

    found = client.get("/api/ai").json()

    assert found["local"] == "off"
    assert found["claude"]["installed"] is False
