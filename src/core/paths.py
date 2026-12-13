"""Resolve every file/folder from the per-user app-data directory (no hard-coded absolute paths).

Windows layout (spec section 7.3):  %LOCALAPPDATA%\\EngInventory\\{inventory.db, images, thumbnails, backups, logs\\app.log}
The program folder (Program Files) is NEVER written to at runtime.
Environment variable ENGINV_DATA_DIR overrides the root (used by tests / benchmarks).
"""
import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "EngInventory"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def db(self) -> Path: return self.root / "inventory.db"
    @property
    def images(self) -> Path: return self.root / "images"
    @property
    def thumbnails(self) -> Path: return self.root / "thumbnails"
    @property
    def backups(self) -> Path: return self.root / "backups"
    @property
    def logs(self) -> Path: return self.root / "logs"
    @property
    def log_file(self) -> Path: return self.logs / "app.log"
    @property
    def lock_file(self) -> Path: return self.root / "app.lock"

    def ensure(self) -> "AppPaths":
        """Create all folders (first-run bootstrap). Safe to call repeatedly."""
        for p in (self.root, self.images, self.thumbnails, self.backups, self.logs):
            p.mkdir(parents=True, exist_ok=True)
        return self


def get_paths() -> AppPaths:
    override = os.environ.get("ENGINV_DATA_DIR")
    if override:
        root = Path(override)
    else:
        base = os.environ.get("LOCALAPPDATA")                 # Windows
        root = (Path(base) if base else Path.home() / ".local" / "share") / APP_NAME
    return AppPaths(root)


def resource_path(relative: str) -> Path:
    """Locate a bundled read-only file both from source and from a PyInstaller build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / relative
