"""What the Paramètres screen says of the AIs, without spending a call: the local
model as Ollama lists it, Claude as the log of its last calls tells, and the tasks
still to do."""

import json
import shutil
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ClaudeState:
    installed: bool  # Claude Code is found on this computer
    last_call: str | None  # when Claude was last asked, from the log; None: never
    answered: bool | None  # whether it answered then, even with an answer refused
    detail: str  # why it did not answer


def claude_installed() -> bool:
    """Whether the command of Claude Code is found, as the app runs it (D7)."""
    return shutil.which("claude") is not None


def claude_state(log: Path, installed: bool) -> ClaudeState:
    """Claude as its last call in the log tells: answered, or away and why."""
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    for line in reversed(lines):
        call = json.loads(line)
        if call["engine"] == "claude":
            away = call["outcome"] in ("unavailable", "timeout")
            return ClaudeState(
                installed, call["at"], not away, call["detail"] if away else ""
            )
    return ClaudeState(installed, None, None, "")


def local_state(models: list[str] | None, model: str) -> str:
    """The local model: "ready", "missing" when Ollama runs without it, or "off" when
    Ollama does not answer (`models` None)."""
    if models is None:
        return "off"
    return "ready" if model in models else "missing"


def waiting_tasks(
    connection: sqlite3.Connection, local_kinds: Collection[str]
) -> tuple[int, int]:
    """The tasks not done yet: (those for Claude, those for the local model)."""
    rows = connection.execute(
        "SELECT kind FROM ai_task WHERE status IN ('pending', 'running')"
    ).fetchall()
    local = sum(kind in local_kinds for (kind,) in rows)
    return len(rows) - local, local
