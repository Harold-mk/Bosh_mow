"""Start the app: the AI workers and the local API server in threads, then the
window."""

import argparse
import ctypes
import mimetypes
import os
import socket
import sys
import threading
import time
from contextlib import closing
from datetime import UTC, date, datetime
from functools import partial
from pathlib import Path

import uvicorn
import webview
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from bosh_mow import reminder
from bosh_mow.ai.claude import ClaudeEngine
from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.ollama import OllamaEngine
from bosh_mow.ai.tasks import start_worker
from bosh_mow.api import create_app
from bosh_mow.content import preparation, translation, user_questions
from bosh_mow.db import backup
from bosh_mow.db.connection import connect
from bosh_mow.db.migrate import apply_migrations
from bosh_mow.exams import contests, marking, planning
from bosh_mow.grading.open_answers import grade_open, grade_with_fallback
from bosh_mow.paths import app_files, default_data_folder
from bosh_mow.settings import get_settings
from bosh_mow.study import assistant, claims, gradings
from bosh_mow.subjects import descriptions, proposal

HOST = "127.0.0.1"
# Seconds: an open answer is graded in about 6 (T6), a passage explained in about 15
# (T10); a call that hangs fails sooner than a background task, and the local model
# answers instead, or the grading waits for Claude.
GRADING_TIMEOUT = 60
# Seconds: a translation in the background may be long, a practical case (T9).
TRANSLATION_TIMEOUT = 300
# In --dev mode the window shows the Vite dev server, which forwards /api to this
# fixed port (see frontend/vite.config.ts).
DEV_API_PORT = 8765
DEV_FRONTEND_URL = "http://localhost:5173"
FRONTEND_DIST = app_files() / "frontend" / "dist"
# The logo of the app (docs/charte.md), on its window and in the taskbar.
ICON = Path(__file__).with_name("icon.ico")
# From the sources, Windows would group the window in the taskbar with those of
# Python: this name gives it its own place and icon. The built app needs none: its
# window and its shortcuts (shortcuts.ps1) go together, as those of Bosh mow.exe.
APP_ID = "BoshMow"


def serve_frontend(api: FastAPI, folder: Path) -> None:
    """Serve the built interface. Its .mjs files, such as the worker of PDF.js, go as
    JavaScript: Windows may know them as text, and a browser then refuses them."""
    mimetypes.add_type("text/javascript", ".mjs")
    api.mount("/", StaticFiles(directory=folder, html=True))


class WindowApi:
    """What the interface may ask of its window, as window.pywebview.api in JavaScript:
    a study session runs in full screen (R16), and the data folder opens in the file
    explorer (Paramètres)."""

    def __init__(self, data: Path) -> None:
        self._fullscreen = False
        self._data = data

    def fullscreen(self, on: bool) -> None:
        if on != self._fullscreen:
            webview.windows[0].toggle_fullscreen()
            self._fullscreen = on

    def open_folder(self) -> None:
        os.startfile(self._data)  # Windows opens it in the file explorer


def main() -> None:
    """Prepare the database, start the worker and the API server, open the window."""
    parser = argparse.ArgumentParser(prog="bosh_mow")
    parser.add_argument(
        "--dev", action="store_true", help="show the Vite dev server (npm run dev)"
    )
    parser.add_argument(
        "--reminder",
        action="store_true",
        help="remind the plan if the minimum session is not done, then end (R25)",
    )
    arguments = parser.parse_args()
    dev = arguments.dev

    folder = default_data_folder()
    if arguments.reminder:
        with closing(connect(folder.database)) as connection:
            apply_migrations(connection)
            reminder.remind(
                connection, folder, date.today(), reminder.show_toast, reminder.app_open
            )
        return
    # The copy of the day, before the migrations or the tasks change anything.
    backup.back_up_daily(folder.database, folder.backups, datetime.now())
    with closing(connect(folder.database)) as connection:
        apply_migrations(connection)
        gradings.resume_gradings(connection)  # those cut by the end of the app
        assistant.end_unanswered(connection)  # the student asks again
        preparation.request_missing_exercises(connection)  # notions prepared before T3
        planning.catch_up(connection, date.today(), datetime.now(UTC))  # T7, T8
        translation.queue_missing(connection)  # T9: what is not translated yet
        settings = get_settings(connection)
    if settings is not None:
        reminder.follow_program(settings)  # the reminder starts the program running
    # An open answer is graded at once by Claude, or by the local model when Claude
    # cannot (D6); Claude alone checks those gradings later, and judges the claims.
    # The assistant of the reader answers the same way (T10).
    claude = Gateway(ClaudeEngine(timeout_seconds=GRADING_TIMEOUT), folder.ai_log)
    local = Gateway(OllamaEngine(), folder.ai_log)
    grade = grade_with_fallback(claude, local)
    check = partial(grade_open, claude)
    explain = assistant.explain_with_fallback(claude, local)
    api = create_app(
        folder, grade, reminder.schedule, explain, OllamaEngine().installed_models
    )

    if dev:
        port, url = DEV_API_PORT, DEV_FRONTEND_URL
    else:
        if not FRONTEND_DIST.is_dir():
            raise SystemExit(
                "frontend/dist is missing: run `npm run build` in frontend/ first."
            )
        serve_frontend(api, FRONTEND_DIST)
        port = free_port()
        url = f"http://{HOST}:{port}/"

    # The worker ends with the app; a task cut short is run again at the next start.
    gateway = Gateway(ClaudeEngine(), folder.ai_log)
    handlers = {
        proposal.TASK: proposal.proposal_handler(gateway),
        descriptions.TASK: descriptions.description_handler(gateway, folder.resources),
        preparation.NOTIONS_TASK: preparation.notions_handler(gateway),
        preparation.QUESTIONS_TASK: preparation.questions_handler(gateway),
        preparation.EXERCISES_TASK: preparation.exercises_handler(gateway),
        user_questions.TASK: user_questions.completion_handler(gateway),
        gradings.TASK: gradings.grading_handler(grade),
        gradings.VERIFY_TASK: gradings.verification_handler(check),
        claims.TASK: claims.claim_handler(check),
        planning.COMPOSE_TASK: planning.composition_handler(gateway),
        marking.GRADE_TASK: marking.grading_handler(gateway),
        contests.CONTEST_TASK: contests.contest_handler(gateway),
    }
    start_worker(folder.database, handlers, threading.Event())
    # Translations have their own worker, on the local model (T9): they never wait for
    # Claude, and Claude's tasks never wait for them.
    translator = Gateway(
        OllamaEngine(timeout_seconds=TRANSLATION_TIMEOUT), folder.ai_log
    )
    start_worker(
        folder.database,
        {translation.TASK: translation.translation_handler(translator)},
        threading.Event(),
    )
    start_server(api, port)
    # While it is open, the app reminds the plan itself, not Windows (R25).
    folder.running.write_text(str(port))
    if not getattr(sys, "frozen", False):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    webview.create_window("Bosh mow", url, js_api=WindowApi(folder.root))
    webview.start(icon=str(ICON))  # returns when the window is closed: the app ends
    folder.running.unlink(missing_ok=True)


def free_port() -> int:
    """Return a TCP port that is free on this computer."""
    with socket.socket() as sock:
        sock.bind((HOST, 0))  # port 0: the system picks a free port
        return sock.getsockname()[1]


def start_server(api: FastAPI, port: int) -> None:
    """Run the API server in a thread and wait until it accepts requests."""
    server = uvicorn.Server(uvicorn.Config(api, host=HOST, port=port))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            raise SystemExit(f"The local server could not start on port {port}.")
        time.sleep(0.05)
