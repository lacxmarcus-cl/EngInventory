"""Application entry point: paths -> logging -> single-instance lock -> DB -> seed -> login -> main window."""
import sys
import traceback

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from .core import auth
from .core.app_logging import log, setup_logging
from .core.database import Database, DatabaseError
from .core.inventory_service import InventoryService
from .core.paths import get_paths
from .core.seed import seed_sample_data
from .ui.dialogs import LoginDialog
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("EngInventory")
    paths = get_paths().ensure()                                   # first-run bootstrap: create data folders
    setup_logging(paths)

    def excepthook(exc_type, exc, tb):                              # log anything that escapes a Qt slot
        log.error("UNCAUGHT\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        QMessageBox.critical(None, "Unexpected error", f"{exc}\n\nDetails are in logs\\app.log.")
    sys.excepthook = excepthook

    lock = QLockFile(str(paths.lock_file))                         # single instance (stale locks of crashed runs are detected)
    if not lock.tryLock(100):
        QMessageBox.information(None, "EngInventory", "EngInventory is already running.")
        return 0
    try:
        db = Database(paths)
        if not db.integrity_ok():
            log.error("database integrity check FAILED")
            QMessageBox.warning(None, "EngInventory", "The database failed its integrity check.\nRestore a backup from File > Restore.")
        default_pw = auth.ensure_default_admin(db)                  # F11: first-run administrator
        service = InventoryService(db, paths)
        admin = auth.login(db, "admin", default_pw) if default_pw else None
        if admin is not None:
            seed_sample_data(service, admin, paths.root / ".seeded")
        try:                                                        # keep warning while the default password is unchanged
            auth.login(db, "admin", "ChangeMe123")
            still_default = True
        except auth.AuthError:
            still_default = False
        dlg = LoginDialog(db, first_run_hint=still_default)
        if not dlg.exec() or dlg.user is None:
            return 0
        window = MainWindow(service, dlg.user)
        window.show()
        code = app.exec()
        db.close()
        return code
    except DatabaseError as exc:
        QMessageBox.critical(None, "EngInventory", str(exc))
        return 1
    finally:
        lock.unlock()


if __name__ == "__main__":
    sys.exit(main())
#package
