"""Central logging setup. The spec forbids print() for diagnostics -> everything goes to app.log."""
import logging
from logging.handlers import RotatingFileHandler

from .paths import AppPaths

_audit = logging.getLogger("audit")
log = logging.getLogger("enginv")


def setup_logging(paths: AppPaths) -> None:
    """Rotating file log (1 MB x 3). Idempotent: calling twice does not duplicate handlers."""
    paths.logs.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if any(getattr(h, "_enginv", False) for h in root.handlers):
        return
    handler = RotatingFileHandler(paths.log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler._enginv = True  # type: ignore[attr-defined]
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def audit(user: str, action: str, detail: str) -> None:
    """Audit trail: every add / borrow / return / delete with timestamp (added by formatter) and user."""
    _audit.info("AUDIT | user=%s | %s | %s", user or "-", action, detail)
