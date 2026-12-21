r"""The data folder of the app: %LOCALAPPDATA%\BoshMow, outside the repository; and
where the app finds its own files: the built interface and the prompts."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DataFolder:
    """The data folder and the place of each thing in it."""

    root: Path

    @property
    def database(self) -> Path:
        return self.root / "bosh.db"

    @property
    def resources(self) -> Path:
        """The untouched copies of the imported files."""
        return self.root / "resources"

    @property
    def running(self) -> Path:
        """The port of the app while it is open, for the reminder (R25)."""
        return self.root / "running"

    @property
    def backups(self) -> Path:
        """The copies of the database, one a day and those asked (Paramètres)."""
        return self.root / "backups"

    @property
    def ai_log(self) -> Path:
        """The log of the AI calls, one JSON line per call."""
        return self.root / "logs" / "ai_calls.jsonl"


def default_data_folder() -> DataFolder:
    r"""%LOCALAPPDATA%\BoshMow."""
    return DataFolder(Path(os.environ["LOCALAPPDATA"]) / "BoshMow")


def app_files() -> Path:
    """Where the app finds its own files (frontend/dist, prompts): the root of the
    repository from the sources, the folder PyInstaller unpacks them in once the app
    is built."""
    built = getattr(sys, "_MEIPASS", None)
    return Path(built) if built else Path(__file__).resolve().parents[2]
