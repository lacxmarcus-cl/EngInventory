"""Main window. Every mandatory action is at most 2 clicks away (toolbar / buttons / tabs)."""
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QSize, QStringListModel, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCompleter, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPushButton, QSplitter, QTableView, QTableWidget,
                               QTabWidget, QToolBar, QVBoxLayout, QWidget)

from ..core import backup, image_service, reports
from ..core.app_logging import log
from ..core.auth import User
from ..core.inventory_service import InventoryService, OutOfStock, ServiceError
from ..core.models import Item
from .dialogs import (BorrowDialog, ChangePasswordDialog, ItemDialog, OverdueDialog, PerformanceLabDialog,
                      ReturnDialog, fill_table, selected_id, warn)
from .item_model import ItemTableModel


class MainWindow(QMainWindow):
    def __init__(self, service: InventoryService, user: User) -> None:
        super().__init__()
        self.svc, self.user, self.paths = service, user, service.paths
        self.setWindowTitle(f"EngInventory - {user.full_name} ({user.role})")
        self.resize(1180, 720)
        self._build_ui()
        self._build_menus()
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.undo_return)       # F9 keyboard shortcut
        QShortcut(QKeySequence("Ctrl+F"), self, activated=lambda: self.search.setFocus())
        self.refresh_all()
        QTimer.singleShot(400, self._on_launch)                                      # F8: alerts on launch

    # ============================================================== construction
    def _build_ui(self) -> None:
        self.model = ItemTableModel(self.paths.thumbnails)
        tabs = QTabWidget()
        self.setCentralWidget(tabs)

        # ---- inventory tab (F3, F4)
        inv = QWidget(); tabs.addTab(inv, "Inventory")
        v = QVBoxLayout(inv)
        bar = QHBoxLayout()
        self.search = QLineEdit(); self.search.setPlaceholderText("Search: name prefix, Item ID or serial number...   (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.suggestions = QStringListModel(self)
        completer = QCompleter(self.suggestions, self)                                # Trie-powered autocomplete
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setCompletionMode(QCompleter.PopupCompletion)
        self.search.setCompleter(completer)
        self.category = QComboBox(); self.category.setMinimumWidth(160)
        self.sort = QComboBox(); self.sort.addItems(["Sort: A-Z", "Sort: by category"])
        bar.addWidget(self.search, 1); bar.addWidget(self.category); bar.addWidget(self.sort)
        v.addLayout(bar)
        split = QSplitter()
        self.table = QTableView(); self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setDefaultSectionSize(56)
        self.table.setIconSize(QSize(48, 48))
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 70)
        self.table.doubleClicked.connect(lambda _: self.borrow_selected())
        split.addWidget(self.table)
        side = QWidget(); sv = QVBoxLayout(side)
        self.photo = QLabel("No image"); self.photo.setAlignment(Qt.AlignCenter); self.photo.setMinimumSize(260, 200)
        self.photo.setStyleSheet("border:1px solid #888")
        self.details = QLabel("Select an item"); self.details.setWordWrap(True); self.details.setTextFormat(Qt.RichText)
        self.details.setAlignment(Qt.AlignTop)
        sv.addWidget(self.photo); sv.addWidget(self.details, 1)
        split.addWidget(side); split.setStretchFactor(0, 3); split.setStretchFactor(1, 1)
        v.addWidget(split, 1)
        btns = QHBoxLayout()
        self.btn_borrow = QPushButton("Borrow / Reserve"); self.btn_borrow.clicked.connect(self.borrow_selected)
        self.btn_add = QPushButton("Add item..."); self.btn_add.clicked.connect(self.add_item)
        self.btn_edit = QPushButton("Edit..."); self.btn_edit.clicked.connect(self.edit_item)
        self.btn_del = QPushButton("Delete"); self.btn_del.clicked.connect(self.delete_item)
        for b in (self.btn_borrow, self.btn_add, self.btn_edit, self.btn_del):
            btns.addWidget(b)
        for b in (self.btn_add, self.btn_edit, self.btn_del):
            b.setVisible(self.user.is_admin)                                          # F11 roles
        btns.addStretch()
        self.status = QLabel("")
        btns.addWidget(self.status)
        v.addLayout(btns)

        # ---- loans tab (F7)
        self.loans_table = QTableWidget()
        tabs.addTab(self._with_button(self.loans_table, "Return selected...", self.return_selected), "My loans" if not self.user.is_admin else "Active loans")
        # ---- waitlist tab (F6)
        self.wait_table = QTableWidget()
        tabs.addTab(self._with_button(self.wait_table, "Cancel selected reservation", self.cancel_wait), "Waitlists")
        # ---- overdue tab (F8)
        self.overdue_table = QTableWidget()
        tabs.addTab(self.overdue_table, "Overdue")
        # ---- history tab (admin)
        self.history_table = QTableWidget()
        if self.user.is_admin:
            tabs.addTab(self.history_table, "History")
        self.tabs = tabs

        self.search.textChanged.connect(self._on_search_text)
        self.category.currentIndexChanged.connect(self.refresh_items)
        self.sort.currentIndexChanged.connect(self.refresh_items)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._show_details())
        tabs.currentChanged.connect(lambda _: self.refresh_tables())

    @staticmethod
    def _with_button(table: QTableWidget, text: str, slot: Callable) -> QWidget:
        w = QWidget(); lay = QVBoxLayout(w)
        lay.addWidget(table)
        b = QPushButton(text); b.clicked.connect(slot)
        row = QHBoxLayout(); row.addStretch(); row.addWidget(b)
        lay.addLayout(row)
        return w

    def _build_menus(self) -> None:
        def act(menu, text, slot, shortcut=None, enabled=True):
            a = QAction(text, self); a.triggered.connect(slot); a.setEnabled(enabled)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            menu.addAction(a)
            return a
        admin = self.user.is_admin
        m = self.menuBar().addMenu("&File")
        act(m, "Export borrowing history (CSV)...", lambda: self.export("history", "csv"), enabled=admin)
        act(m, "Export borrowing history (PDF)...", lambda: self.export("history", "pdf"), enabled=admin)
        act(m, "Export current inventory (CSV)...", lambda: self.export("inventory", "csv"))
        act(m, "Export current inventory (PDF)...", lambda: self.export("inventory", "pdf"))
        m.addSeparator()
        act(m, "Backup data...", self.do_backup, enabled=admin)
        act(m, "Restore from backup...", self.do_restore, enabled=admin)
        m.addSeparator()
        act(m, "Exit", self.close, "Alt+F4")
        t = self.menuBar().addMenu("&Tools")
        self.act_undo = act(t, "Undo last return\tCtrl+Z", self.undo_return)
        act(t, "Show overdue items", self.show_overdue)
        act(t, "Notifications", self.show_notifications)
        t.addSeparator()
        act(t, "Performance Lab...", self.open_lab)
        self.act_slow = QAction("Use deliberately SLOW linear-scan build (demo)", self, checkable=True)
        self.act_slow.toggled.connect(self.toggle_slow); self.act_slow.setEnabled(admin)
        t.addAction(self.act_slow)
        a = self.menuBar().addMenu("&Account")
        act(a, "Change password...", lambda: ChangePasswordDialog(self.svc.db, self.user, self).exec())
        h = self.menuBar().addMenu("&Help")
        act(h, "About", lambda: QMessageBox.about(self, "About EngInventory",
            "EngInventory 1.0\nSchool of Engineering equipment & tools inventory.\nRuns fully offline.\n"
            "Data: " + str(self.paths.root)))
        tb = QToolBar("Main"); tb.setMovable(False); self.addToolBar(tb)
        for text, slot in (("Borrow", self.borrow_selected), ("Return", self.return_from_toolbar),
                           ("Undo return", self.undo_return), ("Overdue", self.show_overdue)):
            a = QAction(text, self); a.triggered.connect(slot); tb.addAction(a)
            if text == "Undo return":
                self.tb_undo = a

    # ============================================================== helpers
    def _safely(self, fn: Callable, *args, **kwargs):
        """Run fn; show friendly dialogs for expected errors, log + generic dialog for unexpected ones."""
        try:
            return fn(*args, **kwargs)
        except (ServiceError, backup.BackupError, reports.ReportError, image_service.ImageError) as exc:
            warn(self, "EngInventory", str(exc))
        except Exception as exc:                                    # last line of defence - never crash the GUI
            log.exception("unexpected error")
            QMessageBox.critical(self, "Unexpected error", f"Something went wrong:\n{exc}\n\nDetails are in logs\\app.log.")
        return None

    def selected_item(self) -> Optional[Item]:
        idx = self.table.currentIndex()
        return self.model.item_at(idx.row()) if idx.isValid() else None

    # ============================================================== refreshing
    def refresh_all(self) -> None:
        current = self.category.currentText()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("All categories")
        self.category.addItems(self.svc.categories())
        i = self.category.findText(current)
        self.category.setCurrentIndex(max(i, 0))
        self.category.blockSignals(False)
        self.refresh_items()
        self.refresh_tables()
        self._update_undo_state()

    def refresh_items(self) -> None:
        cat = "" if self.category.currentIndex() <= 0 else self.category.currentText()
        items = self.svc.search(self.search.text(), cat, "category" if self.sort.currentIndex() == 1 else "name")
        self.model.set_items(items)
        build = "  [SLOW linear-scan build]" if self.svc.slow_mode else ""
        self.status.setText(f"{len(items):,} of {self.svc.item_count():,} items  -  {self.svc.last_search_ms:.2f} ms{build}")
        self._show_details()

    def _on_search_text(self, text: str) -> None:
        self.suggestions.setStringList(self.svc.suggest(text) if text.strip() else [])
        self.refresh_items()                                       # live: results update on every keystroke

    def _show_details(self) -> None:
        it = self.selected_item()
        if it is None:
            self.photo.setText("No image"); self.photo.setPixmap(QPixmap()); self.details.setText("Select an item")
            return
        pm = QPixmap(str(self.paths.images / Path(it.image_file).name)) if it.image_file else QPixmap()
        if pm.isNull():
            self.photo.setPixmap(QPixmap()); self.photo.setText("No image")
        else:
            self.photo.setPixmap(pm.scaled(280, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        waiting = len(self.svc.waitlist_for(it.item_id))
        self.details.setText(
            f"<h3>{it.name}</h3><b>Item ID:</b> {it.item_id}<br><b>Category:</b> {it.category}<br>"
            f"<b>Manufacturer:</b> {it.manufacturer}<br><b>Model:</b> {it.model}<br><b>Serial:</b> {it.serial_no}<br>"
            f"<b>Condition:</b> {it.condition}<br><b>Location:</b> {it.location}<br><b>Acquired:</b> {it.date_acquired}<br>"
            f"<b>Available:</b> {it.qty_available} / {it.qty_total}<br><b>Waiting:</b> {waiting}")

    def refresh_tables(self) -> None:
        loans = self.svc.active_loans(self.user)
        today = self.svc.today()
        fill_table(self.loans_table, ["Loan ID", "Item", "Borrower", "ID", "Role", "Borrowed", "Due", "Status"],
                   [[l.loan_id, l.item_name, l.borrower_name, l.borrower_id_no, l.borrower_role, l.borrowed_at, l.due_date,
                     "OVERDUE" if l.due_date < today else "On time"] for l in loans], [l.loan_id for l in loans])
        waits = self.svc.all_waitlists(self.user)
        fill_table(self.wait_table, ["Wait ID", "Item", "Position", "Borrower", "ID", "Queued", "Wanted until"],
                   [[e.wait_id, it.name, pos, e.borrower_name, e.borrower_id_no, e.queued_at, e.due_date] for it, pos, e in waits],
                   [e.wait_id for _, _, e in waits])
        rows = self._my_overdue()
        fill_table(self.overdue_table, ["Days late", "Item", "Borrower", "ID", "Due date"],
                   [[d, l.item_name, l.borrower_name, l.borrower_id_no, l.due_date] for d, l in rows])
        if self.user.is_admin:
            hist = self.svc.history()[-1000:][::-1]                  # newest 1000 rows (full history via export)
            fill_table(self.history_table, ["Loan ID", "Item", "Borrower", "Borrowed", "Due", "Returned", "Condition"],
                       [[l.loan_id, l.item_name, l.borrower_name, l.borrowed_at, l.due_date, l.returned_at or "", l.return_condition or ""] for l in hist])

    def _my_overdue(self):
        return [(d, l) for d, l in self.svc.overdue_loans() if self.svc.can_manage(self.user, l)]

    def _update_undo_state(self) -> None:
        ok = self.svc.can_undo(self.user)
        self.act_undo.setEnabled(ok); self.tb_undo.setEnabled(ok)

    # ============================================================== launch alerts (F8)
    def _on_launch(self) -> None:
        notes = self.svc.notifications(self.user)
        if notes:
            QMessageBox.information(self, "Waitlist update", "\n\n".join(n["message"] for n in notes))
            self.svc.mark_notifications_seen(self.user)
        self.show_overdue(only_if_any=True)

    def show_overdue(self, _checked: bool = False, only_if_any: bool = False) -> None:
        rows = self._my_overdue()
        if rows or not only_if_any:
            OverdueDialog(rows, self).exec()

    def show_notifications(self) -> None:
        notes = self.svc.notifications(self.user, unseen_only=False)[:20]
        QMessageBox.information(self, "Notifications", "\n\n".join(f"{n['created_at']}  {n['message']}" for n in notes) or "No notifications.")
        self.svc.mark_notifications_seen(self.user)

    # ============================================================== item actions (F1, F2)
    def add_item(self) -> None:
        def submit(data, image, _remove):
            self.svc.add_item(self.user, data, image)
        if ItemDialog(submit, thumb_dir=self.paths.thumbnails, parent=self).exec():
            self.refresh_all()

    def edit_item(self) -> None:
        it = self.selected_item()
        if it is None:
            return warn(self, "Edit", "Select an item first.")
        def submit(data, image, remove):
            self.svc.update_item(self.user, it.item_id, data, image, remove)
        if ItemDialog(submit, it, self.paths.thumbnails, self).exec():
            self.refresh_all()

    def delete_item(self) -> None:
        it = self.selected_item()
        if it is None:
            return warn(self, "Delete", "Select an item first.")
        if QMessageBox.question(self, "Delete item", f"Permanently delete '{it.name}' and its photo?") != QMessageBox.Yes:
            return
        if self._safely(lambda: self.svc.delete_item(self.user, it.item_id) or True):
            self.refresh_all()

    # ============================================================== borrow / return / undo (F5-F7, F9)
    def borrow_selected(self) -> None:
        it = self.selected_item()
        if it is None:
            return warn(self, "Borrow", "Select an item first.")
        waitlist = it.qty_available <= 0
        def submit(id_no, name, role, purpose, due):
            self.svc.borrow(self.user, it.item_id, id_no, name, role, purpose, due, join_waitlist=waitlist)
        if BorrowDialog(submit, self.user, it, self).exec():
            QMessageBox.information(self, "Waitlist" if waitlist else "Borrow",
                                    "You are on the waitlist; you will be promoted automatically when a unit is returned."
                                    if waitlist else "Loan recorded.")
            self.refresh_all()

    def return_from_toolbar(self) -> None:
        self.tabs.setCurrentIndex(1)
        self.return_selected()

    def return_selected(self) -> None:
        loan_id = selected_id(self.loans_table)
        if loan_id is None:
            return warn(self, "Return", "Select a loan in the list first.")
        loan = next((l for l in self.svc.active_loans(self.user) if l.loan_id == loan_id), None)
        if loan is None:
            return self.refresh_all()
        dlg = ReturnDialog(f"Return <b>{loan.item_name}</b> borrowed by {loan.borrower_name}?", self)
        if not dlg.exec():
            return
        res = self._safely(self.svc.return_loan, self.user, loan_id, dlg.cond.currentText())
        if res is not None:
            if res.promoted:
                QMessageBox.information(self, "Waitlist", "Promoted from the waitlist:\n" +
                                        "\n".join(f"{p.loan.borrower_name} ({p.loan.borrower_id_no}), due {p.loan.due_date}" for p in res.promoted))
            self.refresh_all()

    def undo_return(self) -> None:
        if not self.svc.can_undo(self.user):
            return warn(self, "Undo", "There is no return you are allowed to undo.")
        if QMessageBox.question(self, "Undo", "Reverse the most recent return?") != QMessageBox.Yes:
            return
        if self._safely(self.svc.undo_last_return, self.user) is not None:
            self.refresh_all()

    def cancel_wait(self) -> None:
        wait_id = selected_id(self.wait_table)
        if wait_id is None:
            return warn(self, "Waitlist", "Select a reservation first.")
        if QMessageBox.question(self, "Cancel", "Cancel this reservation?") == QMessageBox.Yes:
            self._safely(self.svc.cancel_wait, self.user, wait_id)
            self.refresh_all()

    # ============================================================== reports / backup (F10, F12)
    def export(self, what: str, fmt: str) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        default = f"{'borrowing_history' if what == 'history' else 'inventory'}_{stamp}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(self, "Export report", str(Path.home() / default), "CSV (*.csv)" if fmt == "csv" else "PDF (*.pdf)")
        if not path:
            return
        if what == "history":
            headers, rows, title = reports.HISTORY_HEADERS, reports.history_rows(self.svc.history()), "Borrowing history"
        else:
            headers, rows, title = reports.INVENTORY_HEADERS, reports.inventory_rows(self.svc.list_sorted()), "Current inventory"
        out = self._safely(reports.export_csv if fmt == "csv" else reports.export_pdf,
                           *( (Path(path), headers, rows) if fmt == "csv" else (Path(path), title, headers, rows) ))
        if out:
            QMessageBox.information(self, "Export", f"Saved {len(rows):,} rows to\n{out}")

    def do_backup(self) -> None:
        default = self.paths.backups / f"backup_{datetime.now():%Y%m%d_%H%M%S}.zip"
        path, _ = QFileDialog.getSaveFileName(self, "Backup to...", str(default), "Backup (*.zip)")
        if path:
            out = self._safely(backup.create_backup, self.svc.db, self.paths, Path(path), self.user.username)
            if out:
                QMessageBox.information(self, "Backup", f"Backup saved:\n{out}")

    def do_restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose backup", str(self.paths.backups), "Backup (*.zip)")
        if not path:
            return
        if QMessageBox.warning(self, "Restore", "This REPLACES all current data with the backup.\n(A safety backup of the current data is made first.)\nContinue?",
                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if self._safely(lambda: backup.restore_backup(self.svc, Path(path), self.user.username) or True):
            self.refresh_all()
            QMessageBox.information(self, "Restore", "Data restored.")

    # ============================================================== performance lab
    def open_lab(self) -> None:
        PerformanceLabDialog(self.svc, self.user, self.refresh_all, self).exec()

    def toggle_slow(self, on: bool) -> None:
        self.svc.set_slow_mode(on)
        self.refresh_items()
