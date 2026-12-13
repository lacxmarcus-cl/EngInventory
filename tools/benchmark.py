"""Command-line benchmark: python -m tools.benchmark [N]
Builds N generated items in a throw-away data folder, then prints Guideline 2/3/5 evidence."""
import os
import sys
import tempfile
import time
from pathlib import Path


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["ENGINV_DATA_DIR"] = tmp                       # never touches the real database
        from src.core import auth, benchmarks
        from src.core.app_logging import setup_logging
        from src.core.database import Database
        from src.core.inventory_service import InventoryService
        from src.core.paths import get_paths

        paths = get_paths().ensure()
        setup_logging(paths)
        db = Database(paths)
        auth.ensure_default_admin(db)
        admin = auth.login(db, "admin", "ChangeMe123")
        svc = InventoryService(db, paths)
        t0 = time.perf_counter()
        svc.generate_test_items(admin, n)
        print(f"Generated {n:,} items (SQLite write + in-memory indexing): {(time.perf_counter() - t0) * 1000:.0f} ms")
        t0 = time.perf_counter()
        InventoryService(db, paths)                               # simulates app start-up (load from SQLite)
        print(f"Start-up load of {n:,} items from SQLite into memory: {(time.perf_counter() - t0) * 1000:.0f} ms\n")
        print(benchmarks.full_report(svc, 5000))
        print(f"\nA log excerpt is in: {Path(tmp) / 'logs' / 'app.log'} (deleted when this script exits)")
        db.close()


if __name__ == "__main__":
    main()
