"""Integration tests: SQLite + in-memory DSA write-through, borrow/waitlist/return/undo, overdue, search."""
import os
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from PIL import Image

from src.core import auth, image_service
from src.core.database import Database
from src.core.inventory_service import (InventoryService, NotFound, OutOfStock, PermissionDenied,
                                        ServiceError, UndoError, ValidationError)
from src.core.paths import AppPaths


def item_data(**kw):
    d = dict(name="Oscilloscope", category="Electronics", manufacturer="Rigol", model="DS1054Z",
             serial_no="SN-1", qty_total=1, condition="Good", location="Shelf A1", date_acquired="2024-01-01")
    d.update(kw)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.paths = AppPaths(self.tmp).ensure()
        self.db = Database(self.paths)
        self.now = date(2026, 6, 1)
        self.svc = InventoryService(self.db, self.paths, today_fn=lambda: self.now)
        auth.ensure_default_admin(self.db)
        self.admin = auth.login(self.db, "admin", "ChangeMe123")
        self.stu = auth.create_user(self.db, "alice", "password1", "Alice A", "2024-001", "Student")
        self.stu2 = auth.create_user(self.db, "bob", "password2", "Bob B", "2024-002", "Student")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def due(self, days=5):
        return (self.now + timedelta(days=days)).isoformat()

    def make_png(self, name="pic.png", size=(300, 200)):
        p = self.tmp / name
        Image.new("RGB", size, "red").save(p)
        return p


class TestItems(Base):
    def test_add_with_image_and_persistence(self):
        it = self.svc.add_item(self.admin, item_data(), self.make_png())
        self.assertTrue((self.paths.images / it.image_file).exists())
        self.assertTrue((self.paths.thumbnails / it.image_file).exists())
        self.assertRegex(it.image_file, rf"^{it.item_id}_[0-9a-f]{{8}}\.png$")
        # a brand-new service over the same DB (= app restart) must see identical data
        again = InventoryService(self.db, self.paths, today_fn=lambda: self.now)
        self.assertEqual(again.get_item(it.item_id).name, "Oscilloscope")
        self.assertEqual(self.svc.verify_consistency(), [])

    def test_validation_and_duplicates(self):
        self.svc.add_item(self.admin, item_data())
        with self.assertRaises(ValidationError) as cm:
            self.svc.add_item(self.admin, item_data(name="", qty_total="x", condition="Broken", date_acquired="2030-02-31"))
        self.assertGreaterEqual(len(cm.exception.problems), 4)
        with self.assertRaises(ValidationError):
            self.svc.add_item(self.admin, item_data(name="Other", serial_no="sn-1"))     # case-insensitive duplicate
        self.assertEqual(self.svc.item_count(), 1)

    def test_bad_images_rejected_and_nothing_left_behind(self):
        bad = self.tmp / "fake.png"; bad.write_text("not an image")
        with self.assertRaises(ValidationError):
            self.svc.add_item(self.admin, item_data(), bad)
        big = self.tmp / "big.png"
        big.write_bytes(self.make_png().read_bytes() + b"\0" * (2 * 1024 * 1024))
        with self.assertRaises(ValidationError):
            self.svc.add_item(self.admin, item_data(), big)
        gif = self.tmp / "x.gif"; Image.new("RGB", (5, 5)).save(gif)
        with self.assertRaises(ValidationError):
            self.svc.add_item(self.admin, item_data(), gif)
        self.assertEqual(self.svc.item_count(), 0)
        self.assertEqual(list(self.paths.images.iterdir()), [])

    def test_replace_and_delete_remove_files(self):
        it = self.svc.add_item(self.admin, item_data(), self.make_png())
        old = it.image_file
        it = self.svc.update_item(self.admin, it.item_id, item_data(name="Scope II"), self.make_png("b.png"))
        self.assertFalse((self.paths.images / old).exists())
        self.assertEqual(self.svc.search("scope")[0].item_id, it.item_id)
        self.assertEqual(self.svc.search("osc"), [])                      # old name gone from trie
        self.svc.delete_item(self.admin, it.item_id)
        self.assertEqual(list(self.paths.images.iterdir()), [])
        self.assertEqual(list(self.paths.thumbnails.iterdir()), [])

    def test_permissions(self):
        with self.assertRaises(PermissionDenied):
            self.svc.add_item(self.stu, item_data())

    def test_search_modes(self):
        a = self.svc.add_item(self.admin, item_data(name="Oscilloscope", serial_no="A"))
        b = self.svc.add_item(self.admin, item_data(name="Oscillator", serial_no="B", category="Power"))
        c = self.svc.add_item(self.admin, item_data(name="Multimeter", serial_no="C"))
        self.assertEqual([i.name for i in self.svc.search("osc")], ["Oscillator", "Oscilloscope"])
        self.assertEqual([i.item_id for i in self.svc.search(str(c.item_id))], [c.item_id])
        self.assertEqual([i.item_id for i in self.svc.search("b")], [b.item_id])           # serial "B" and nothing else
        self.assertEqual([i.name for i in self.svc.search("", "electronics")], ["Multimeter", "Oscilloscope"])
        self.assertEqual([i.name for i in self.svc.search("osc", "power")], ["Oscillator"])
        self.assertEqual([i.name for i in self.svc.list_sorted("category")], ["Multimeter", "Oscilloscope", "Oscillator"])
        self.assertEqual(self.svc.search("zzz"), [])
        self.assertEqual(self.svc.suggest("osc"), ["Oscillator", "Oscilloscope"])
        # the slow build must return exactly the same answers
        self.svc.set_slow_mode(True)
        self.assertEqual([i.name for i in self.svc.search("osc")], ["Oscillator", "Oscilloscope"])
        self.assertEqual([i.name for i in self.svc.search("", "electronics")], ["Multimeter", "Oscilloscope"])


class TestLoans(Base):
    def setUp(self):
        super().setUp()
        self.item = self.svc.add_item(self.admin, item_data(qty_total=1))

    def borrow(self, user, **kw):
        args = dict(id_no=user.id_number, name=user.full_name, role=user.role, purpose="Lab 3", due_date=self.due())
        args.update(kw)
        return self.svc.borrow(user, self.item.item_id, **args)

    def test_borrow_waitlist_return_promote_undo(self):
        loan = self.borrow(self.stu)
        self.assertEqual(self.item.qty_available, 0)
        with self.assertRaises(OutOfStock):
            self.borrow(self.stu2)
        entry = self.borrow(self.stu2, join_waitlist=True)
        self.assertEqual(entry.borrower_id_no, "2024-002")
        res = self.svc.return_loan(self.stu, loan.loan_id, "Good")
        self.assertEqual(len(res.promoted), 1)                           # bob promoted automatically
        self.assertEqual(self.item.qty_available, 0)
        self.assertEqual(len(self.svc.active_loans(self.stu2)), 1)
        self.assertEqual(len(self.svc.notifications(self.stu2)), 1)
        self.assertEqual(self.svc.verify_consistency(), [])
        # undo: alice's loan is active again, bob is back at the HEAD of the waitlist
        self.svc.undo_last_return(self.admin)
        self.assertEqual(len(self.svc.active_loans(self.stu)), 1)
        self.assertEqual(len(self.svc.active_loans(self.stu2)), 0)
        self.assertEqual([e.borrower_id_no for e in self.svc.waitlist_for(self.item.item_id)], ["2024-002"])
        self.assertEqual(self.svc.notifications(self.stu2), [])
        self.assertEqual(self.svc.verify_consistency(), [])
        with self.assertRaises(UndoError):
            self.svc.undo_last_return(self.admin)                        # stack now empty

    def test_fifo_order(self):
        users = [auth.create_user(self.db, f"user{i}", "password1", f"U{i}", f"ID-{i:03d}", "Student") for i in range(3)]
        loan = self.borrow(self.stu)
        for u in users:
            self.svc.borrow(u, self.item.item_id, u.id_number, u.full_name, u.role, "x", self.due(), join_waitlist=True)
        self.svc.return_loan(self.admin, loan.loan_id, "Good")
        self.assertEqual(self.svc.active_loans(self.admin)[0].borrower_id_no, "ID-000")      # first in, first served
        self.assertEqual([e.borrower_id_no for e in self.svc.waitlist_for(self.item.item_id)], ["ID-001", "ID-002"])

    def test_validation_rules(self):
        with self.assertRaises(ValidationError):
            self.borrow(self.admin, id_no="!", name="", role="Alien", purpose="", due_date="2026-13-40")
        with self.assertRaises(ValidationError):
            self.borrow(self.stu, due_date=(self.now - timedelta(days=1)).isoformat())
        with self.assertRaises(ValidationError):
            self.borrow(self.stu, due_date=self.due(31))                 # students max 30 days
        self.borrow(self.stu)
        with self.assertRaises(ValidationError):
            self.borrow(self.stu, join_waitlist=True)                     # already holds it
        with self.assertRaises(NotFound):
            self.svc.borrow(self.stu, 99999, "x1x", "n", "Student", "p", self.due())

    def test_return_permissions_and_conditions(self):
        loan = self.borrow(self.stu)
        with self.assertRaises(PermissionDenied):
            self.svc.return_loan(self.stu2, loan.loan_id, "Good")
        with self.assertRaises(ValidationError):
            self.svc.return_loan(self.stu, loan.loan_id, "Mint")
        self.svc.return_loan(self.stu, loan.loan_id, "Lost")             # lost => stock shrinks for good
        self.assertEqual((self.item.qty_total, self.item.qty_available), (0, 0))
        with self.assertRaises(NotFound):
            self.svc.return_loan(self.stu, loan.loan_id, "Good")          # double return
        self.svc.undo_last_return(self.admin)
        self.assertEqual((self.item.qty_total, self.item.qty_available), (1, 0))
        self.assertEqual(self.svc.verify_consistency(), [])

    def test_damaged_and_undo_blocked_when_reborrowed(self):
        loan = self.borrow(self.stu)
        self.svc.return_loan(self.stu, loan.loan_id, "Damaged")
        self.assertEqual(self.item.condition, "Damaged")
        self.borrow(self.stu2)                                            # someone grabs the returned unit
        with self.assertRaises(UndoError):
            self.svc.undo_last_return(self.admin)
        self.assertEqual(len(self.svc.active_loans(self.admin)), 1)       # failed undo changed nothing

    def test_delete_blocked_while_on_loan_and_waitlist_cascade(self):
        loan = self.borrow(self.stu)
        with self.assertRaises(ServiceError):
            self.svc.delete_item(self.admin, self.item.item_id)
        self.borrow(self.stu2, join_waitlist=True)
        self.svc.cancel_wait(self.stu2, self.svc.waitlist_for(self.item.item_id)[0].wait_id)
        self.assertEqual(self.svc.waitlist_for(self.item.item_id), [])
        self.svc.return_loan(self.stu, loan.loan_id, "Good")
        self.svc.delete_item(self.admin, self.item.item_id)
        self.assertEqual(self.svc.verify_consistency(), [])

    def test_overdue_sorted_most_overdue_first(self):
        items = [self.svc.add_item(self.admin, item_data(name=f"Tool{i}", serial_no=f"T{i}", qty_total=2)) for i in range(3)]
        for it, days in zip(items, (3, 10, 6)):
            self.svc.borrow(self.admin, it.item_id, f"ID-{days:03d}", "Zed", "Faculty", "x", self.due(days))
        self.svc.borrow(self.admin, self.item.item_id, "ID-099", "Zed", "Faculty", "x", self.due(1))
        self.now += timedelta(days=8)                                     # time passes
        overdue = self.svc.overdue_loans()
        # due +1d -> 7 days late, +3d -> 5 late, +6d -> 2 late; the +10d loan is not overdue yet
        self.assertEqual([d for d, _ in overdue], [7, 5, 2])
        self.assertEqual([l.due_date for _, l in overdue], sorted(l.due_date for _, l in overdue))

    def test_survives_restart_with_waitlist(self):
        loan = self.borrow(self.stu)
        self.borrow(self.stu2, join_waitlist=True)
        again = InventoryService(self.db, self.paths, today_fn=lambda: self.now)
        self.assertEqual(len(again.active_loans(self.admin)), 1)
        self.assertEqual(len(again.waitlist_for(self.item.item_id)), 1)
        self.assertEqual(again.verify_consistency(), [])

    def test_increasing_quantity_serves_waitlist(self):
        self.borrow(self.stu)
        self.borrow(self.stu2, join_waitlist=True)
        self.svc.update_item(self.admin, self.item.item_id, item_data(qty_total=2))
        self.assertEqual(len(self.svc.active_loans(self.stu2)), 1)
        with self.assertRaises(ValidationError):
            self.svc.update_item(self.admin, self.item.item_id, item_data(qty_total=1, serial_no="SN-1"))   # 2 on loan


class TestBulk(Base):
    def test_generate_and_purge(self):
        self.svc.generate_test_items(self.admin, 2000)
        self.assertEqual(self.svc.item_count(), 2000)
        self.assertTrue(self.svc.search("oscil"))
        self.assertTrue(self.svc.db.integrity_ok())
        self.assertEqual(self.svc.verify_consistency(), [])
        self.assertEqual(self.svc.purge_test_data(self.admin), 2000)
        self.assertEqual(self.svc.item_count(), 0)


class TestAuth(Base):
    def test_login_and_hashing(self):
        with self.assertRaises(auth.AuthError):
            auth.login(self.db, "alice", "wrongpass")
        with self.assertRaises(auth.AuthError):
            auth.login(self.db, "nobody", "password1")
        self.assertEqual(auth.login(self.db, "ALICE", "password1").role, "Student")
        row = self.db.conn.execute("SELECT pw_hash FROM users WHERE username='alice'").fetchone()
        self.assertNotIn(b"password1", bytes(row["pw_hash"]))
        with self.assertRaises(auth.AuthError):
            auth.create_user(self.db, "alice", "password1", "Dup", "1", "Student")
        with self.assertRaises(auth.AuthError):
            auth.create_user(self.db, "x", "short", "n", "1", "Student")
        auth.change_password(self.db, "alice", "password1", "newpassword")
        auth.login(self.db, "alice", "newpassword")


if __name__ == "__main__":
    unittest.main()
