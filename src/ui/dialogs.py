"""All pop-up dialogs. Dialogs call a `submit` callback; if the service raises a ServiceError the message is shown
and the dialog STAYS OPEN with the user's input intact (no retyping)."""
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QHeaderView, QAbstractItemView)

from ..core import auth
from ..core.auth import AuthError, User
from ..core.models import BORROWER_ROLES, DEFAULT_LOAN_DAYS, ITEM_CONDITIONS, RETURN_CONDITIONS, Item
from ..core.inventory_service import ServiceError


def warn(parent, title: str, text: str) -> None:
    QMessageBox.warning(parent, title, text)


def fill_table(table: QTableWidget, headers, rows, ids=None) -> None:
    """Replace the content of a QTableWidget. `ids[i]` is stored on row i (Qt.UserRole) to identify the record."""
    table.setSortingEnabled(False)
    table.clear()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = QTableWidgetItem(str(value))
            cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
            if c == 0 and ids is not None:
                cell.setData(Qt.UserRole, ids[r])
            table.setItem(r, c, cell)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    table.resizeColumnsToContents()
    table.horizontalHeader().setStretchLastSection(True)


def selected_id(table: QTableWidget):
    row = table.currentRow()
    cell = table.item(row, 0) if row >= 0 else None
    return cell.data(Qt.UserRole) if cell else None


# --------------------------------------------------------------------------------------------- login
class RegisterDialog(QDialog):
    def __init__(self, db, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Register (Student / Faculty)")
        form = QFormLayout(self)
        self.username, self.full_name, self.id_no = QLineEdit(), QLineEdit(), QLineEdit()
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for w in (self.pw, self.pw2):
            w.setEchoMode(QLineEdit.Password)
        self.role = QComboBox()
        self.role.addItems(BORROWER_ROLES)
        for label, w in (("Username", self.username), ("Full name", self.full_name), ("ID number", self.id_no),
                         ("Role", self.role), ("Password (min 8)", self.pw), ("Repeat password", self.pw2)):
            form.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self) -> None:
        if self.pw.text() != self.pw2.text():
            return warn(self, "Register", "The two passwords do not match.")
        try:
            auth.create_user(self.db, self.username.text(), self.pw.text(), self.full_name.text(),
                             self.id_no.text(), self.role.currentText())
        except AuthError as exc:
            return warn(self, "Register", str(exc))
        QMessageBox.information(self, "Register", "Account created. You can log in now.")
        self.accept()


class LoginDialog(QDialog):
    def __init__(self, db, first_run_hint: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.db, self.user = db, None
        self.setWindowTitle("EngInventory - Login")
        lay = QVBoxLayout(self)
        title = QLabel("School of Engineering\nEquipment & Tools Inventory")
        title.setAlignment(Qt.AlignCenter)
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f)
        lay.addWidget(title)
        form = QFormLayout()
        self.username, self.password = QLineEdit(), QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        form.addRow("Username", self.username)
        form.addRow("Password", self.password)
        lay.addLayout(form)
        if first_run_hint:
            hint = QLabel("First run: administrator account  admin / ChangeMe123\n(change the password from the Account menu).")
            hint.setStyleSheet("color:#b9770e")
            lay.addWidget(hint)
        row = QHBoxLayout()
        login, reg = QPushButton("Login"), QPushButton("Register...")
        login.setDefault(True)
        login.clicked.connect(self._login)
        reg.clicked.connect(lambda: RegisterDialog(self.db, self).exec())
        row.addWidget(reg)
        row.addStretch()
        row.addWidget(login)
        lay.addLayout(row)

    def _login(self) -> None:
        try:
            self.user = auth.login(self.db, self.username.text(), self.password.text())
        except AuthError as exc:
            self.password.clear()
            return warn(self, "Login", str(exc))
        self.accept()


class ChangePasswordDialog(QDialog):
    def __init__(self, db, user: User, parent=None) -> None:
        super().__init__(parent)
        self.db, self.user = db, user
        self.setWindowTitle("Change password")
        form = QFormLayout(self)
        self.old, self.new, self.new2 = QLineEdit(), QLineEdit(), QLineEdit()
        for label, w in (("Current password", self.old), ("New password (min 8)", self.new), ("Repeat new", self.new2)):
            w.setEchoMode(QLineEdit.Password)
            form.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self) -> None:
        if self.new.text() != self.new2.text():
            return warn(self, "Password", "The new passwords do not match.")
        try:
            auth.change_password(self.db, self.user.username, self.old.text(), self.new.text())
        except AuthError as exc:
            return warn(self, "Password", str(exc))
        QMessageBox.information(self, "Password", "Password changed.")
        self.accept()


# --------------------------------------------------------------------------------------------- items (F1, F2)
class ItemDialog(QDialog):
    """Add / edit an item. `submit(data, image_path, remove_image)` must raise ServiceError on invalid input."""

    def __init__(self, submit: Callable, item: Optional[Item] = None, thumb_dir: Optional[Path] = None, parent=None) -> None:
        super().__init__(parent)
        self.submit, self.item = submit, item
        self._image: Optional[Path] = None
        self.setWindowTitle("Edit item" if item else "Add item")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.name, self.category, self.maker = QLineEdit(), QLineEdit(), QLineEdit()
        self.model, self.serial, self.location = QLineEdit(), QLineEdit(), QLineEdit()
        self.qty = QSpinBox(); self.qty.setRange(1, 100000)
        self.condition = QComboBox(); self.condition.addItems(ITEM_CONDITIONS); self.condition.setCurrentText("Good")
        self.acquired = QDateEdit(QDate.currentDate()); self.acquired.setCalendarPopup(True)
        self.acquired.setDisplayFormat("yyyy-MM-dd"); self.acquired.setMaximumDate(QDate.currentDate())
        self.preview = QLabel("No image"); self.preview.setFixedSize(160, 120); self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("border:1px solid #888")
        pick = QPushButton("Choose image (JPG/PNG, max 2 MB)...")
        pick.clicked.connect(self._pick)
        self.remove = QCheckBox("Remove current image")
        self.remove.setVisible(bool(item and item.image_file))
        for label, w in (("Item ID", QLabel(str(item.item_id) if item else "(assigned automatically)")),
                         ("Name *", self.name), ("Category *", self.category), ("Manufacturer *", self.maker),
                         ("Model *", self.model), ("Serial No. *", self.serial), ("Quantity *", self.qty),
                         ("Condition *", self.condition), ("Storage location *", self.location),
                         ("Date acquired *", self.acquired), ("Image", self.preview), ("", pick), ("", self.remove)):
            form.addRow(label, w)
        if item:
            self.name.setText(item.name); self.category.setText(item.category); self.maker.setText(item.manufacturer)
            self.model.setText(item.model); self.serial.setText(item.serial_no); self.qty.setValue(item.qty_total)
            self.condition.setCurrentText(item.condition); self.location.setText(item.location)
            self.acquired.setDate(QDate.fromString(item.date_acquired, "yyyy-MM-dd"))
            if item.image_file and thumb_dir:
                pm = QPixmap(str(thumb_dir / Path(item.image_file).name))
                if not pm.isNull():
                    self.preview.setPixmap(pm)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select an image", "", "Images (*.jpg *.jpeg *.png)")
        if not path:
            return
        pm = QPixmap(path)
        if pm.isNull():
            return warn(self, "Image", "That file could not be read as an image.")
        self._image = Path(path)
        self.preview.setPixmap(pm.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _save(self) -> None:
        data = dict(name=self.name.text(), category=self.category.text(), manufacturer=self.maker.text(),
                    model=self.model.text(), serial_no=self.serial.text(), qty_total=self.qty.value(),
                    condition=self.condition.currentText(), location=self.location.text(),
                    date_acquired=self.acquired.date().toString("yyyy-MM-dd"))
        try:
            self.submit(data, self._image, self.remove.isChecked())
        except ServiceError as exc:
            return warn(self, "Cannot save item", str(exc))
        self.accept()


# --------------------------------------------------------------------------------------------- borrow (F5, F6)
class BorrowDialog(QDialog):
    def __init__(self, submit: Callable, user: User, item: Item, parent=None) -> None:
        super().__init__(parent)
        self.submit = submit
        out_of_stock = item.qty_available <= 0
        self.setWindowTitle("Join waitlist" if out_of_stock else "Borrow")
        form = QFormLayout(self)
        msg = f"<b>{item.name}</b><br>" + ("<span style='color:#c0392b'>None available - you will be added to the waitlist (first come, first served).</span>"
                                            if out_of_stock else f"{item.qty_available} of {item.qty_total} available")
        form.addRow(QLabel(msg))
        self.id_no, self.name, self.purpose = QLineEdit(user.id_number), QLineEdit(user.full_name), QLineEdit()
        self.role = QComboBox(); self.role.addItems(BORROWER_ROLES)
        if user.role in BORROWER_ROLES:
            self.role.setCurrentText(user.role)
        if not user.is_admin:                                  # users can only borrow for themselves
            for w in (self.id_no, self.name):
                w.setReadOnly(True)
            self.role.setEnabled(False)
        self.due = QDateEdit(QDate.currentDate().addDays(DEFAULT_LOAN_DAYS)); self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("yyyy-MM-dd"); self.due.setMinimumDate(QDate.currentDate())
        for label, w in (("ID number *", self.id_no), ("Name *", self.name), ("Role *", self.role),
                         ("Purpose *", self.purpose), ("Due date *", self.due)):
            form.addRow(label, w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self) -> None:
        try:
            self.submit(self.id_no.text(), self.name.text(), self.role.currentText(), self.purpose.text(),
                        self.due.date().toString("yyyy-MM-dd"))
        except ServiceError as exc:
            return warn(self, "Cannot borrow", str(exc))
        self.accept()


class ReturnDialog(QDialog):
    def __init__(self, loan_text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Return item")
        form = QFormLayout(self)
        form.addRow(QLabel(loan_text))
        self.cond = QComboBox(); self.cond.addItems(RETURN_CONDITIONS)
        form.addRow("Condition on return", self.cond)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)


# --------------------------------------------------------------------------------------------- overdue (F8)
class OverdueDialog(QDialog):
    def __init__(self, rows, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Overdue items - most overdue first")
        self.resize(780, 360)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>{len(rows)} overdue loan(s)</b> (ordered by a min-heap on due date)"))
        table = QTableWidget()
        fill_table(table, ["Days late", "Item", "Borrower", "ID", "Due date"],
                   [[d, l.item_name, l.borrower_name, l.borrower_id_no, l.due_date] for d, l in rows])
        lay.addWidget(table)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


# --------------------------------------------------------------------------------------------- performance lab
class PerformanceLabDialog(QDialog):
    """Guideline 2/3/5 evidence inside the app: complexity comparison, AVL rotation, slow-vs-optimized timings."""

    def __init__(self, service, user: User, on_data_changed: Callable, parent=None) -> None:
        super().__init__(parent)
        self.service, self.user, self.on_data_changed = service, user, on_data_changed
        self.setWindowTitle("Performance Lab")
        self.resize(900, 620)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.count = QSpinBox(); self.count.setRange(1, 200000); self.count.setValue(5000)
        gen = QPushButton("Generate test items")
        gen.clicked.connect(self._generate)
        gen.setEnabled(user.is_admin)
        purge = QPushButton("Remove test items")
        purge.clicked.connect(self._purge)
        purge.setEnabled(user.is_admin)
        run = QPushButton("Run full comparison")
        run.clicked.connect(self._run)
        rot = QPushButton("Show AVL rotation")
        rot.clicked.connect(self._rotation)
        for w in (QLabel("Items:"), self.count, gen, purge, run, rot):
            top.addWidget(w)
        top.addStretch()
        lay.addLayout(top)
        self.out = QPlainTextEdit(); self.out.setReadOnly(True)
        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)
        self.out.setFont(mono)
        self.out.setPlainText("Generate 5,000+ test items, then press 'Run full comparison'.\nResults are also written to logs\\app.log.")
        lay.addWidget(self.out)

    def _generate(self) -> None:
        try:
            self.service.generate_test_items(self.user, self.count.value())
        except ServiceError as exc:
            return warn(self, "Performance Lab", str(exc))
        self.on_data_changed()
        self.out.setPlainText(f"Inventory now holds {self.service.item_count():,} items.")

    def _purge(self) -> None:
        if QMessageBox.question(self, "Remove test items", "Delete all generated test items?") == QMessageBox.Yes:
            n = self.service.purge_test_data(self.user)
            self.on_data_changed()
            self.out.setPlainText(f"Removed {n:,} test items.")

    def _run(self) -> None:
        from ..core import benchmarks
        self.setCursor(Qt.WaitCursor)
        try:
            self.out.setPlainText(benchmarks.full_report(self.service))
        finally:
            self.unsetCursor()

    def _rotation(self) -> None:
        from ..core import benchmarks
        self.out.setPlainText(benchmarks.rotation_demo())
