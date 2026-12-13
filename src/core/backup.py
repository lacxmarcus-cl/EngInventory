"""F12 - Backup / Restore. A backup is a ZIP holding inventory.db + images\\ + thumbnails\\.
The database is copied with SQLite's online-backup API, so the copy is consistent even while the app is running.
Restore validates the archive completely BEFORE touching live data (zip-slip, integrity_check, schema check)."""
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Optional

from .app_logging import audit, log
from .database import Database
from .paths import AppPaths

_MAX_UNPACKED = 2 * 1024 ** 3        # refuse "zip bombs" larger than 2 GB when unpacked


class BackupError(Exception):
    """User-facing backup/restore error."""


def create_backup(db: Database, paths: AppPaths, dest: Optional[Path] = None, user: str = "-") -> Path:
    dest = Path(dest) if dest else paths.backups / f"backup_{datetime.now():%Y%m%d_%H%M%S}.zip"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=paths.root) as tmp:
            snap = Path(tmp) / "inventory.db"
            target = sqlite3.connect(snap)
            try:
                db.conn.backup(target)                              # consistent snapshot, no need to stop the app
            finally:
                target.close()
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(snap, "inventory.db")
                for folder in (paths.images, paths.thumbnails):
                    for f in folder.glob("*"):
                        if f.is_file():
                            z.write(f, f"{folder.name}/{f.name}")
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        log.exception("backup failed")
        raise BackupError(f"Backup failed: {exc}") from exc
    audit(user, "BACKUP", str(dest))
    return dest


def restore_backup(service, zip_path: Path, user: str = "-") -> None:
    """Replace the live data with the archive's content, then rebuild the in-memory structures."""
    db: Database = service.db
    paths: AppPaths = db.paths
    zip_path = Path(zip_path)
    if not zipfile.is_zipfile(zip_path):
        raise BackupError("The selected file is not a valid backup archive.")
    with tempfile.TemporaryDirectory(dir=paths.root) as tmp:
        stage = Path(tmp)
        _extract_safely(zip_path, stage)
        staged_db = stage / "inventory.db"
        if not staged_db.is_file():
            raise BackupError("The archive does not contain inventory.db - not an EngInventory backup.")
        _validate_db(staged_db)
        safety = create_backup(db, paths, paths.backups / f"pre_restore_{datetime.now():%Y%m%d_%H%M%S}.zip", user)
        try:
            db.close()
            for suffix in ("", "-wal", "-shm"):
                Path(str(paths.db) + suffix).unlink(missing_ok=True)
            shutil.copy2(staged_db, paths.db)
            for name, live in (("images", paths.images), ("thumbnails", paths.thumbnails)):
                shutil.rmtree(live, ignore_errors=True)
                if (stage / name).is_dir():
                    shutil.copytree(stage / name, live)
                else:
                    live.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.exception("restore failed midway")
            raise BackupError(f"Restore failed midway ({exc}). Your previous data is saved in {safety}.") from exc
        finally:
            db.reopen()
            service.reload()
    audit(user, "RESTORE", str(zip_path))


def _extract_safely(zip_path: Path, stage: Path) -> None:
    try:
        with zipfile.ZipFile(zip_path) as z:
            if sum(i.file_size for i in z.infolist()) > _MAX_UNPACKED:
                raise BackupError("The archive is unreasonably large.")
            for info in z.infolist():
                p = PurePosixPath(info.filename)
                if info.is_dir():
                    continue
                if p.is_absolute() or ".." in p.parts:               # zip-slip protection
                    raise BackupError("The archive contains unsafe file paths.")
                if not (info.filename == "inventory.db" or (len(p.parts) == 2 and p.parts[0] in ("images", "thumbnails"))):
                    continue                                         # ignore anything we did not write ourselves
                z.extract(info, stage)
    except zipfile.BadZipFile as exc:
        raise BackupError("The backup archive is corrupt.") from exc


def _validate_db(path: Path) -> None:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BackupError("The database inside the backup is corrupt.")
            names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"items", "loans", "waitlist", "users"} <= names:
                raise BackupError("The database inside the backup has an unexpected structure.")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise BackupError(f"The database inside the backup cannot be read: {exc}") from exc
