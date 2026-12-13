import shutil
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from PIL import Image

from src.core import auth, reports
from src.core.backup import BackupError, create_backup, restore_backup
from src.core.database import Database
from src.core.inventory_service import InventoryService
from src.core.paths import AppPaths


class TestBackupReports(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.paths = AppPaths(self.tmp / "data").ensure()
        self.db = Database(self.paths)
        self.svc = InventoryService(self.db, self.paths, today_fn=lambda: date(2026, 6, 1))
        auth.ensure_default_admin(self.db)
        self.admin = auth.login(self.db, "admin", "ChangeMe123")
        Image.new("RGB", (50, 50), "blue").save(self.tmp / "p.png")
        self.item = self.svc.add_item(self.admin, dict(name="=Evil()", category="C", manufacturer="M", model="X",
                                      serial_no="S1", qty_total=2, condition="Good", location="L",
                                      date_acquired="2024-01-01"), self.tmp / "p.png")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_backup_restore_roundtrip(self):
        zpath = create_backup(self.db, self.paths, self.tmp / "b.zip")
        with zipfile.ZipFile(zpath) as z:
            names = z.namelist()
        self.assertIn("inventory.db", names)
        self.assertTrue(any(n.startswith("images/") for n in names))
        self.svc.delete_item(self.admin, self.item.item_id)
        self.assertEqual(self.svc.item_count(), 0)
        restore_backup(self.svc, zpath, "admin")
        self.assertEqual(self.svc.item_count(), 1)
        self.assertTrue((self.paths.images / self.svc.search("")[0].image_file).exists())
        self.assertEqual(self.svc.verify_consistency(), [])

    def test_bad_archives_rejected_and_data_untouched(self):
        junk = self.tmp / "junk.zip"; junk.write_text("nope")
        with self.assertRaises(BackupError):
            restore_backup(self.svc, junk)
        empty = self.tmp / "empty.zip"
        with zipfile.ZipFile(empty, "w") as z:
            z.writestr("readme.txt", "hi")
        with self.assertRaises(BackupError):
            restore_backup(self.svc, empty)
        evil = self.tmp / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("../../evil.txt", "x")
        with self.assertRaises(BackupError):
            restore_backup(self.svc, evil)
        fake_db = self.tmp / "fake.zip"
        with zipfile.ZipFile(fake_db, "w") as z:
            z.writestr("inventory.db", b"this is not sqlite")
        with self.assertRaises(BackupError):
            restore_backup(self.svc, fake_db)
        self.assertEqual(self.svc.item_count(), 1)

    def test_csv_formula_injection_and_sorting(self):
        rows = reports.inventory_rows(self.svc.list_sorted())
        out = reports.export_csv(self.tmp / "inv.csv", reports.INVENTORY_HEADERS, rows)
        text = out.read_text(encoding="utf-8-sig")
        self.assertIn("'=Evil()", text)
        with self.assertRaises(reports.ReportError):
            reports.export_csv(self.tmp / "no_such_dir" / "x.csv", ["a"], [[1]])

    def test_pdf(self):
        out = reports.export_pdf(self.tmp / "inv.pdf", "Inventory", reports.INVENTORY_HEADERS,
                                 reports.inventory_rows(self.svc.list_sorted()))
        self.assertTrue(out.read_bytes().startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
