"""The reminder of the plan (R25): at the hour each evening starts (R36), a Windows
notification that says the plan, unless the minimum session is already done, or the
app is open, which then reminds it itself.

Two scheduled tasks of Windows, one for the weekdays and one for the weekend, run the
app with --reminder at the hour of their evenings: the built app itself, or
`pythonw -m bosh_mow` from the sources. A click on the notification opens the app
through the address boshmow:, known to Windows for this user only. Nothing to
install: schtasks, PowerShell and the registry of the user come with Windows.
"""

import base64
import sqlite3
import subprocess
import sys
import urllib.request
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from bosh_mow.paths import DataFolder
from bosh_mow.settings import Settings, get_settings
from bosh_mow.study.days import successful_days
from bosh_mow.study.repository import day_sessions

TASKS = {
    r"Bosh mow\Rappel en semaine": "MON,TUE,WED,THU,FRI",
    r"Bosh mow\Rappel le week-end": "SAT,SUN",
}
PROTOCOL = "boshmow"
# Windows shows a notification for an app it knows: PowerShell, which shows it.
NOTIFIER = (
    r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def task_commands(settings: Settings, program: str) -> list[list[str]]:
    """The schtasks commands that set the reminders as the settings ask: a task for
    the weekdays and one for the weekend at the hour of their evenings, or none."""
    if not settings.reminder:
        return [["schtasks", "/Delete", "/F", "/TN", name] for name in TASKS]
    starts = (settings.weekday_start, settings.weekend_start)
    return [
        ["schtasks", "/Create", "/F", "/TN", name, "/SC", "WEEKLY", "/D", days]
        + ["/ST", f"{start // 60:02}:{start % 60:02}", "/TR", program]
        for (name, days), start in zip(TASKS.items(), starts, strict=True)
    ]


def to_schedule(before: Settings | None, after: Settings) -> bool:
    """Whether Windows is asked again: the reminder switched, or its hours moved."""
    if before is None:
        return after.reminder
    if after.reminder != before.reminder:
        return True
    hours = (after.weekday_start, after.weekend_start)
    return after.reminder and hours != (before.weekday_start, before.weekend_start)


def toast_xml(text: str) -> str:
    """The notification: the plan, a button that opens the app, and one that waits;
    as a reminder, it stays on the screen until one is chosen."""
    return (
        f'<toast activationType="protocol" launch="{PROTOCOL}:" scenario="reminder">'
        '<visual><binding template="ToastGeneric">'
        "<text>C'est l'heure de ton plan</text>"
        f"<text>{escape(' '.join(text.split()))}</text>"
        "</binding></visual><actions>"
        f'<action content="Ouvrir Bosh mow" activationType="protocol"'
        f' arguments="{PROTOCOL}:"/>'
        '<action content="Plus tard" activationType="system" arguments="dismiss"/>'
        "</actions></toast>"
    )


def remind(
    connection: sqlite3.Connection,
    folder: DataFolder,
    day: date,
    show: Callable[[str], None],
    is_open: Callable[[DataFolder], bool],
) -> None:
    """At the hour of the plan: say the plan, unless the reminder is off, the minimum
    session of the day done (R25), or the app open."""
    settings = get_settings(connection)
    if settings is None or not settings.reminder:
        return
    if day in successful_days(day_sessions(connection)) or is_open(folder):
        return
    show(f"Si {settings.plan_if}, alors {settings.plan_then}.")


def app_open(folder: DataFolder) -> bool:
    """Whether the app is open: it answers on the port it noted."""
    try:
        port = int(folder.running.read_text())
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2):
            return True
    except (OSError, ValueError):
        return False


# What Windows is asked: not run by the tests.


def schedule(settings: Settings) -> None:
    """Set the scheduled tasks as the settings ask, and the address that opens the
    app from the notification."""
    for command in task_commands(settings, program("--reminder")):
        done = subprocess.run(command, capture_output=True, creationflags=NO_WINDOW)
        if done.returncode and settings.reminder:
            raise ValueError("Le rappel n'a pas pu être programmé dans Windows.")
    if settings.reminder:
        _register_protocol(program())
    else:
        _unregister_protocol()


def show_toast(text: str) -> None:
    """Show the notification through PowerShell, which Windows knows."""
    script = "\n".join(
        [
            "[Windows.UI.Notifications.ToastNotificationManager,"
            " Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null",
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom,"
            " ContentType = WindowsRuntime] | Out-Null",
            "$content = @'",
            toast_xml(text),
            "'@",
            "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument",
            "$xml.LoadXml($content)",
            "$toast = New-Object Windows.UI.Notifications.ToastNotification $xml",
            "[Windows.UI.Notifications.ToastNotificationManager]::"
            f"CreateToastNotifier('{NOTIFIER}').Show($toast)",
        ]
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        check=True,
        capture_output=True,
        creationflags=NO_WINDOW,
        timeout=60,
    )


def command_line(executable: Path, built: bool, arguments: Sequence[str]) -> str:
    """The command that runs the app without a console window: the built app itself
    (PyInstaller), else the Python of its environment with no window, pythonw."""
    if built:
        return subprocess.list2cmdline([str(executable), *arguments])
    windowless = executable.with_name("pythonw.exe")
    python = windowless if windowless.exists() else executable
    return subprocess.list2cmdline([str(python), "-m", "bosh_mow", *arguments])


def program(*arguments: str) -> str:
    """The command that runs the app now running, without a console window."""
    built = bool(getattr(sys, "frozen", False))
    return command_line(Path(sys.executable), built, arguments)


def follow_program(settings: Settings) -> None:
    """At the start of the app: when the reminder is on but Windows would start
    another program for it (the app built since, or moved), ask Windows again, so
    that its tasks and the notification start the program running now. If Windows
    refuses, the app starts all the same, the reminder keeping its last program."""
    if not settings.reminder or _registered_program() == program():
        return
    try:
        schedule(settings)
    except (OSError, ValueError):
        pass  # switching the reminder off and on again in Paramètres sets it


def _registered_program() -> str | None:
    """The command the address boshmow: runs, None if it is not set."""
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, rf"Software\Classes\{PROTOCOL}\shell\open\command"
        ) as key:
            return str(winreg.QueryValueEx(key, "")[0])
    except OSError:
        return None


def _register_protocol(command: str) -> None:
    """The address boshmow: opens the app, for this user only."""
    import winreg

    key = rf"Software\Classes\{PROTOCOL}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as root:
        winreg.SetValueEx(root, "", 0, winreg.REG_SZ, "URL:Bosh mow")
        winreg.SetValueEx(root, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, rf"{key}\shell\open\command"
    ) as open_:
        winreg.SetValueEx(open_, "", 0, winreg.REG_SZ, command)


def _unregister_protocol() -> None:
    import winreg

    key = rf"Software\Classes\{PROTOCOL}"
    for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key + sub)
        except FileNotFoundError:
            pass
