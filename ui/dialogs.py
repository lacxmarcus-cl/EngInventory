"""All pop-up dialogs. Dialogs call a `submit` callback; if the service raises a ServiceError the message is shown
and the dialog STAYS OPEN with the user's input intact (no retyping).

Styling lives in ui/theme.py; this module only tags widgets (variant / role properties) and sets spacing."""
import html
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLayout,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..core import auth
from ..core.auth import AuthError, User
from ..core.models import BORROWER_ROLES, DEFAULT_LOAN_DAYS, ITEM_CONDITIONS, RETURN_CONDITIONS, Item
from ..core.inventory_service import ServiceError
from . import theme
from .item_model import ToneDelegate


def warn(parent, title: str, text: str) -> None:
    QMessageBox.warning(parent, title, text)


def fill_table(table: QTableWidget, headers, rows, ids=None) -> None:
    """Replace the content of a QTableWidget. `ids[i]` is stored on row i (Qt.UserRole) to identify the record."""
    table.setSortingEnabled(False)
    table.clear()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels([str(h).upper() for h in headers])            # uppercase spec-sheet headers
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = QTableWidgetItem(str(value))
            cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
            colour = theme.cell_color(headers[c], str(value))                     # Condition / Status colour coding
            if colour:
                cell.setForeground(QBrush(QColor(colour)))
            if c == 0 and ids is not None:
                cell.setData(Qt.UserRole, ids[r])
            table.setItem(r, c, cell)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(52)
    table.horizontalHeader().setHighlightSections(False)
    table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    if not isinstance(table.itemDelegate(), ToneDelegate):
        table.setItemDelegate(ToneDelegate(table))
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    table.resizeColumnsToContents()
    for c in range(table.columnCount()):
        table.setColumnWidth(c, table.columnWidth(c) + 24)
    table.horizontalHeader().setStretchLastSection(True)


def selected_id(table: QTableWidget):
    row = table.currentRow()
    cell = table.item(row, 0) if row >= 0 else None
    return cell.data(Qt.UserRole) if cell else None


# --------------------------------------------------------------------------------------------- shared layout bits
def _shell(dialog: QDialog, title: str, subtitle: str = "", scroll: bool = False):
    """Standard dialog frame: heading, optional muted subtitle and a spacious (12 px) form. Returns (root, form)."""
    theme.ensure_applied()
    root = QVBoxLayout(dialog)
    root.setContentsMargins(24, 24, 24, 20)
    root.setSpacing(16)
    head = QLabel(title)
    head.setProperty("role", "dialogTitle")
    root.addWidget(head)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setProperty("role", "muted")
        sub.setWordWrap(True)
        root.addWidget(sub)
    form = QFormLayout()
    form.setVerticalSpacing(12)
    form.setHorizontalSpacing(16)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
    if scroll:
        form.setContentsMargins(0, 0, 10, 0)
        body = QWidget()
        body.setLayout(form)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(body)
        root.addWidget(area, 1)
    else:
        root.addLayout(form)
    return root, form


def _row(form: QFormLayout, label: str, widget: QWidget) -> None:
    lab = QLabel(label)
    lab.setProperty("role", "fieldLabel")
    if isinstance(widget, (QComboBox, QAbstractSpinBox, QLineEdit)):          # inputs fill the row, buttons / previews do not
        widget.setSizePolicy(QSizePolicy.Expanding, widget.sizePolicy().verticalPolicy())
    form.addRow(lab, widget)


def _buttons(root: QVBoxLayout, buttons, primary) -> QDialogButtonBox:
    """Add a styled button box; `primary` is the standard button that gets the cobalt fill."""
    bb = QDialogButtonBox(buttons)
    theme.set_variant(bb.button(primary), "primary")
    for b in bb.buttons():
        b.setCursor(Qt.PointingHandCursor)
    root.addSpacing(4)
    root.addWidget(bb)
    return bb


def add_reveal_toggle(edit: QLineEdit) -> None:
    """Trailing eye icon inside a password field that shows / hides the typed text."""
    colour = theme.palette().muted
    shown, hidden = theme.eye_icon(colour, crossed=True), theme.eye_icon(colour, crossed=False)
    act = edit.addAction(hidden, QLineEdit.TrailingPosition)
    act.setCheckable(True)
    act.setToolTip("Show password")

    def toggle(on: bool) -> None:
        edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        act.setIcon(shown if on else hidden)
        act.setToolTip("Hide password" if on else "Show password")
    act.toggled.connect(toggle)


# --------------------------------------------------------------------------------------------- login
class RegisterDialog(QDialog):
    def __init__(self, db, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Register (Student / Faculty)")
        self.setMinimumWidth(440)
        root, form = _shell(self, "Create an account", "For students and faculty. Administrator accounts are managed separately.")
        self.username, self.full_name, self.id_no = QLineEdit(), QLineEdit(), QLineEdit()
        self.pw, self.pw2 = QLineEdit(), QLineEdit()
        for w in (self.pw, self.pw2):
            w.setEchoMode(QLineEdit.Password)
            add_reveal_toggle(w)
        self.role = QComboBox()
        self.role.addItems(BORROWER_ROLES)
        for label, w in (("Username", self.username), ("Full name", self.full_name), ("ID number", self.id_no),
                         ("Role", self.role), ("Password (min 8)", self.pw), ("Repeat password", self.pw2)):
            _row(form, label, w)
        bb = _buttons(root, QDialogButtonBox.Ok | QDialogButtonBox.Cancel, QDialogButtonBox.Ok)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)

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
    """Centered sign-in card. Wrong credentials are reported inline (red banner + red field border)."""

    def __init__(self, db, first_run_hint: bool = False, parent=None) -> None:
        super().__init__(parent)
        theme.ensure_applied()
        self.db, self.user = db, None
        self.setWindowTitle("EngInventory - Login")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 36, 40, 36)
        outer.setSizeConstraint(QLayout.SetFixedSize)               # window hugs the card (grows with the error banner)

        card = QFrame()
        card.setObjectName("LoginCard")
        card.setFixedWidth(400)
        outer.addWidget(card, 0, Qt.AlignHCenter)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(28, 28, 28, 24)
        lay.setSpacing(6)

        mark = QLabel("E")
        mark.setObjectName("BrandMark")
        mark.setFixedSize(48, 48)
        mark.setAlignment(Qt.AlignCenter)
        lay.addWidget(mark, 0, Qt.AlignHCenter)
        lay.addSpacing(8)
        title = QLabel("EngInventory")
        title.setObjectName("LoginTitle")
        title.setAlignment(Qt.AlignCenter)
        lay.addWidget(title)
        subtitle = QLabel("School of Engineering Equipment System")
        subtitle.setProperty("role", "muted")
        subtitle.setAlignment(Qt.AlignCenter)
        lay.addWidget(subtitle)
        lay.addSpacing(18)

        self.username, self.password = QLineEdit(), QLineEdit()
        self.username.setPlaceholderText("Enter your username")
        self.password.setPlaceholderText("Enter your password")
        self.password.setEchoMode(QLineEdit.Password)
        add_reveal_toggle(self.password)
        for text, field in (("Username", self.username), ("Password", self.password)):
            lab = QLabel(text)
            lab.setProperty("role", "fieldLabel")
            lay.addWidget(lab)
            lay.addWidget(field)
            lay.addSpacing(8)
            field.textChanged.connect(lambda _t: self._set_error(""))

        self.error = QLabel("")
        self.error.setProperty("role", "error")
        self.error.setWordWrap(True)
        self.error.setVisible(False)
        lay.addWidget(self.error)
        if first_run_hint:
            hint = QLabel("First run: administrator account  admin / ChangeMe123\n(change the password from the Account menu).")
            hint.setProperty("role", "notice")
            hint.setWordWrap(True)
            lay.addWidget(hint)
        lay.addSpacing(6)

        login = QPushButton("Sign In")
        theme.set_variant(login, "primary", "lg")
        login.setDefault(True)
        login.clicked.connect(self._login)
        lay.addWidget(login)
        lay.addSpacing(4)
        row = QHBoxLayout()
        row.addStretch()
        new = QLabel("New student or faculty?")
        new.setProperty("role", "muted")
        reg = QPushButton("Register...")
        theme.set_variant(reg, "ghost")
        reg.clicked.connect(lambda: RegisterDialog(self.db, self).exec())
        row.addWidget(new)
        row.addWidget(reg)
        row.addStretch()
        lay.addLayout(row)
        self.username.setFocus()

    def _set_error(self, message: str) -> None:
        self.error.setText(message)
        self.error.setVisible(bool(message))
        for field in (self.username, self.password):
            if bool(field.property("invalid")) != bool(message):
                field.setProperty("invalid", bool(message))
                theme.repolish(field)

    def _login(self) -> None:
        self._set_error("")
        try:
            self.user = auth.login(self.db, self.username.text(), self.password.text())
        except AuthError as exc:
            self.password.clear()
            self._set_error(str(exc))
            self.password.setFocus()
            return
        self.accept()


class ChangePasswordDialog(QDialog):
    def __init__(self, db, user: User, parent=None) -> None:
        super().__init__(parent)
        self.db, self.user = db, user
        self.setWindowTitle("Change password")
        self.setMinimumWidth(420)
        root, form = _shell(self, "Change password")
        self.old, self.new, self.new2 = QLineEdit(), QLineEdit(), QLineEdit()
        for label, w in (("Current password", self.old), ("New password (min 8)", self.new), ("Repeat new", self.new2)):
            w.setEchoMode(QLineEdit.Password)
            add_reveal_toggle(w)
            _row(form, label, w)
        bb = _buttons(root, QDialogButtonBox.Ok | QDialogButtonBox.Cancel, QDialogButtonBox.Ok)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)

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
        self.setMinimumWidth(520)
        self.resize(560, 700)
        root, form = _shell(self, "Edit item" if item else "Add item", "Fields marked * are required.", scroll=True)
        self.name, self.category, self.maker = QLineEdit(), QLineEdit(), QLineEdit()
        self.model, self.serial, self.location = QLineEdit(), QLineEdit(), QLineEdit()
        self.qty = QSpinBox(); self.qty.setRange(1, 100000)
        self.condition = QComboBox(); self.condition.addItems(ITEM_CONDITIONS); self.condition.setCurrentText("Good")
        self.acquired = QDateEdit(QDate.currentDate()); self.acquired.setCalendarPopup(True)
        self.acquired.setDisplayFormat("yyyy-MM-dd"); self.acquired.setMaximumDate(QDate.currentDate())
        self.preview = QLabel("No image"); self.preview.setObjectName("PhotoFrame")
        self.preview.setFixedSize(160, 160); self.preview.setAlignment(Qt.AlignCenter)
        pick = QPushButton("Choose image (JPG/PNG, max 2 MB)...")
        pick.setCursor(Qt.PointingHandCursor)
        pick.clicked.connect(self._pick)
        self.remove = QCheckBox("Remove current image")
        self.remove.setVisible(bool(item and item.image_file))
        id_label = QLabel(str(item.item_id) if item else "(assigned automatically)")
        id_label.setProperty("role", "fieldValue")
        for label, w in (("Item ID", id_label),
                         ("Name *", self.name), ("Category *", self.category), ("Manufacturer *", self.maker),
                         ("Model *", self.model), ("Serial No. *", self.serial), ("Quantity *", self.qty),
                         ("Condition *", self.condition), ("Storage location *", self.location),
                         ("Date acquired *", self.acquired), ("Image", self.preview), ("", pick), ("", self.remove)):
            _row(form, label, w)
        if item:
            self.name.setText(item.name); self.category.setText(item.category); self.maker.setText(item.manufacturer)
            self.model.setText(item.model); self.serial.setText(item.serial_no); self.qty.setValue(item.qty_total)
            self.condition.setCurrentText(item.condition); self.location.setText(item.location)
            self.acquired.setDate(QDate.fromString(item.date_acquired, "yyyy-MM-dd"))
            if item.image_file and thumb_dir:
                pm = QPixmap(str(thumb_dir / Path(item.image_file).name))
                if not pm.isNull():
                    self.preview.setPixmap(theme.rounded_pixmap(pm, 156, 7))
        bb = _buttons(root, QDialogButtonBox.Save | QDialogButtonBox.Cancel, QDialogButtonBox.Save)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select an image", "", "Images (*.jpg *.jpeg *.png)")
        if not path:
            return
        pm = QPixmap(path)
        if pm.isNull():
            return warn(self, "Image", "That file could not be read as an image.")
        self._image = Path(path)
        self.preview.setPixmap(theme.rounded_pixmap(pm, 156, 7))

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
        self.setMinimumWidth(460)
        root, form = _shell(self, "Join waitlist" if out_of_stock else "Borrow")
        summary = QLabel(f"<b>{html.escape(item.name)}</b><br>" + (f"{item.qty_available} of {item.qty_total} available"
                                                                   if not out_of_stock else f"0 of {item.qty_total} available"))
        summary.setWordWrap(True)
        root.insertWidget(1, summary)
        if out_of_stock:
            note = QLabel("None available - you will be added to the waitlist (first come, first served).")
            note.setProperty("role", "notice")
            note.setWordWrap(True)
            root.insertWidget(2, note)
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
            _row(form, label, w)
        bb = _buttons(root, QDialogButtonBox.Ok | QDialogButtonBox.Cancel, QDialogButtonBox.Ok)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)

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
        self.setMinimumWidth(440)
        root, form = _shell(self, "Return item")
        text = QLabel(loan_text)
        text.setWordWrap(True)
        root.insertWidget(1, text)
        self.cond = QComboBox(); self.cond.addItems(RETURN_CONDITIONS)
        _row(form, "Condition on return", self.cond)
        bb = _buttons(root, QDialogButtonBox.Ok | QDialogButtonBox.Cancel, QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)


# --------------------------------------------------------------------------------------------- overdue (F8)
class OverdueDialog(QDialog):
    def __init__(self, rows, parent=None) -> None:
        super().__init__(parent)
        theme.ensure_applied()
        self.setWindowTitle("Overdue items - most overdue first")
        self.resize(820, 440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(12)
        head = QLabel("Overdue items")
        head.setProperty("role", "dialogTitle")
        lay.addWidget(head)
        sub = QLabel(f"<b>{len(rows)} overdue loan(s)</b> (ordered by a min-heap on due date)")
        sub.setProperty("role", "muted")
        lay.addWidget(sub)
        table = QTableWidget()
        fill_table(table, ["Days late", "Item", "Borrower", "ID", "Due date"],
                   [[d, l.item_name, l.borrower_name, l.borrower_id_no, l.due_date] for d, l in rows])
        lay.addWidget(table, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.button(QDialogButtonBox.Close).setCursor(Qt.PointingHandCursor)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


# --------------------------------------------------------------------------------------------- performance lab
class PerformanceLabDialog(QDialog):
    """Guideline 2/3/5 evidence inside the app: complexity comparison, AVL rotation, slow-vs-optimized timings."""

    def __init__(self, service, user: User, on_data_changed: Callable, parent=None) -> None:
        super().__init__(parent)
        theme.ensure_applied()
        self.service, self.user, self.on_data_changed = service, user, on_data_changed
        self.setWindowTitle("Performance Lab")
        self.resize(940, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(14)
        head = QLabel("Performance Lab")
        head.setProperty("role", "dialogTitle")
        lay.addWidget(head)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.count = QSpinBox(); self.count.setRange(1, 200000); self.count.setValue(5000)
        gen = QPushButton("Generate test items")
        gen.clicked.connect(self._generate)
        gen.setEnabled(user.is_admin)
        purge = QPushButton("Remove test items")
        theme.set_variant(purge, "danger")
        purge.clicked.connect(self._purge)
        purge.setEnabled(user.is_admin)
        run = QPushButton("Run full comparison")
        theme.set_variant(run, "primary")
        run.clicked.connect(self._run)
        rot = QPushButton("Show AVL rotation")
        rot.clicked.connect(self._rotation)
        items_label = QLabel("Items:")
        items_label.setProperty("role", "fieldLabel")
        for w in (items_label, self.count, gen, purge, run, rot):
            top.addWidget(w)
        for b in (gen, rot):
            b.setCursor(Qt.PointingHandCursor)
        top.addStretch()
        lay.addLayout(top)
        self.out = QPlainTextEdit(); self.out.setReadOnly(True)
        mono = QFont("Consolas"); mono.setStyleHint(QFont.Monospace)
        self.out.setFont(mono)
        self.out.setPlainText("Generate 5,000+ test items, then press 'Run full comparison'.\nResults are also written to logs\\app.log.")
        lay.addWidget(self.out, 1)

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
