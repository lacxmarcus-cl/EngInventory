"""Centralised look & feel for EngInventory ("Precision Engineering SaaS").

* Two palettes - Midnight Slate (dark, default) and Lab Daylight (light) - and ONE stylesheet generator.
* `apply(mode)` / `toggle()` restyle the whole application live; the choice is remembered between runs.
* Widgets opt into a button / label style with dynamic properties instead of per-widget stylesheets:
      set_variant(btn, "primary" | "danger" | "ghost", size="lg")
      label.setProperty("role", "muted" | "fieldLabel" | "fieldValue" | "dialogTitle" | "notice" | "error")
"""
from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from string import Template
from typing import Dict, Optional

from PySide6.QtCore import QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPainterPath, QPalette,
                           QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QWidget

MODE_DARK, MODE_LIGHT = "dark", "light"

# Cobalt primary button colours are identical in both themes.
PRIMARY, PRIMARY_HOVER, PRIMARY_PRESSED = "#2563EB", "#1D4ED8", "#1E40AF"


@dataclass(frozen=True)
class Palette:
    mode: str
    canvas: str
    surface: str
    input: str
    border: str
    border_strong: str
    divider: str
    text: str
    muted: str
    dim: str
    accent: str
    accent_hover: str
    focus: str
    hover: str
    pressed: str
    selection: str
    danger_text: str
    danger_bg: str
    danger_bg_hover: str
    danger_border: str
    notice_text: str
    notice_bg: str
    notice_border: str
    tone_good: str
    tone_warn: str
    tone_bad: str


DARK = Palette(
    mode=MODE_DARK, canvas="#0B1120", surface="#1E293B", input="#0F172A", border="#334155", border_strong="#475569",
    divider="#2A3850", text="#F8FAFC", muted="#94A3B8", dim="#64748B", accent="#3B82F6", accent_hover="#2563EB",
    focus="#3B82F6", hover="#273549", pressed="#334155", selection="rgba(59, 130, 246, 0.20)",
    danger_text="#F87171", danger_bg="rgba(239, 68, 68, 0.15)", danger_bg_hover="rgba(239, 68, 68, 0.26)",
    danger_border="#EF4444", notice_text="#FBBF24", notice_bg="rgba(245, 158, 11, 0.12)",
    notice_border="rgba(245, 158, 11, 0.45)", tone_good="#10B981", tone_warn="#F59E0B", tone_bad="#EF4444")

LIGHT = Palette(
    mode=MODE_LIGHT, canvas="#F1F5F9", surface="#FFFFFF", input="#F8FAFC", border="#CBD5E1", border_strong="#94A3B8",
    divider="#E2E8F0", text="#0F172A", muted="#64748B", dim="#94A3B8", accent="#2563EB", accent_hover="#1D4ED8",
    focus="#3B82F6", hover="#F1F5F9", pressed="#E2E8F0", selection="rgba(59, 130, 246, 0.20)",
    # On white, #F87171 / #10B981 / #F59E0B text is too faint to read, so light mode uses the same hues one step deeper.
    danger_text="#DC2626", danger_bg="rgba(239, 68, 68, 0.15)", danger_bg_hover="rgba(239, 68, 68, 0.26)",
    danger_border="#EF4444", notice_text="#B45309", notice_bg="rgba(245, 158, 11, 0.14)",
    notice_border="rgba(217, 119, 6, 0.55)", tone_good="#059669", tone_warn="#D97706", tone_bad="#DC2626")

_mode: str = MODE_DARK
_applied: bool = False
_FONT_CANDIDATES = ("Segoe UI Variable Text", "Segoe UI", "Inter", "SF Pro Text", "Helvetica Neue", "Noto Sans",
                    "DejaVu Sans")


# --------------------------------------------------------------------------------------------- state
def palette() -> Palette:
    return LIGHT if _mode == MODE_LIGHT else DARK


def current_mode() -> str:
    return _mode


def ensure_applied() -> None:
    """Called by every top-level window so the theme is active even if the entry point never touched it."""
    if not _applied:
        saved = MODE_DARK
        try:
            saved = str(QSettings("EngInventory", "EngInventory").value("theme", MODE_DARK))
        except Exception:                                           # settings backend unavailable -> default
            pass
        apply(saved)


def toggle() -> str:
    apply(MODE_DARK if _mode == MODE_LIGHT else MODE_LIGHT)
    return _mode


def apply(mode: str) -> None:
    global _mode, _applied
    _mode = MODE_LIGHT if mode == MODE_LIGHT else MODE_DARK
    app = QApplication.instance()
    if app is None:
        return
    p = palette()
    if not _applied:
        app.setStyle("Fusion")                                      # same rendering on every OS / OS dark-mode setting
    app.setFont(_app_font())
    app.setPalette(_qpalette(p))
    app.setStyleSheet(build_stylesheet(p, _make_icons(p)))
    _applied = True
    try:
        QSettings("EngInventory", "EngInventory").setValue("theme", _mode)
    except Exception:
        pass


def _app_font() -> QFont:
    families = set(QFontDatabase.families())
    font = next((QFont(n) for n in _FONT_CANDIDATES if n in families), QFont(QApplication.font()))
    font.setPointSizeF(10.0)
    return font


def _qpalette(p: Palette) -> QPalette:
    """Palette for the few things QSS does not reach (native file dialogs fallbacks, tooltips, disabled text)."""
    qp = QPalette()
    for role, colour in ((QPalette.Window, p.canvas), (QPalette.WindowText, p.text), (QPalette.Base, p.input),
                         (QPalette.AlternateBase, p.surface), (QPalette.ToolTipBase, p.surface),
                         (QPalette.ToolTipText, p.text), (QPalette.Text, p.text), (QPalette.Button, p.surface),
                         (QPalette.ButtonText, p.text), (QPalette.PlaceholderText, p.dim),
                         (QPalette.Highlight, "#3B82F6"), (QPalette.HighlightedText, "#FFFFFF"),
                         (QPalette.Link, p.accent)):
        qp.setColor(role, QColor(colour))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        qp.setColor(QPalette.Disabled, role, QColor(p.dim))
    return qp


# --------------------------------------------------------------------------------------------- small helpers
def repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def set_variant(button: QWidget, variant: Optional[str] = None, size: Optional[str] = None) -> None:
    """variant: 'primary' | 'danger' | 'ghost' | None (secondary).  size: 'lg' for tall full-width buttons."""
    if variant:
        button.setProperty("variant", variant)
    if size:
        button.setProperty("size", size)
    button.setCursor(Qt.PointingHandCursor)


def set_tone(widget: QWidget, tone: str) -> None:
    """tone: 'good' | 'warn' | 'bad' | '' - colours a value label through the stylesheet."""
    if (widget.property("tone") or "") != tone:
        widget.setProperty("tone", tone)
        repolish(widget)


def condition_tone(text: str) -> str:
    return {"new": "good", "good": "good", "fair": "warn", "damaged": "bad"}.get((text or "").strip().lower(), "")


def tone_color(tone: str) -> Optional[str]:
    p = palette()
    return {"good": p.tone_good, "warn": p.tone_warn, "bad": p.tone_bad}.get(tone)


def condition_color(text: str) -> Optional[str]:
    """New / Good = emerald, Fair = amber, Damaged = crimson."""
    return tone_color(condition_tone(text))


def cell_color(header: str, value: str) -> Optional[str]:
    """Colour for a generic table cell, chosen from its column header (used by the QTableWidget lists)."""
    h = (header or "").strip().lower()
    if h == "condition":
        return condition_color(value)
    if h == "status":
        return {"overdue": palette().tone_bad, "on time": palette().tone_good}.get((value or "").strip().lower())
    return None


def rounded_pixmap(src: QPixmap, box: int, radius: int) -> QPixmap:
    """Fit `src` inside a box x box square (letterboxed, HiDPI aware) with rounded corners."""
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen else 1.0
    px = max(1, int(box * dpr))
    scaled = src.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    painter = QPainter(out)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, px, px), radius * dpr, radius * dpr)
    painter.setClipPath(clip)
    painter.drawPixmap((px - scaled.width()) // 2, (px - scaled.height()) // 2, scaled)
    painter.end()
    out.setDevicePixelRatio(dpr)
    return out


def eye_icon(color: str, crossed: bool = False) -> QIcon:
    """Show / hide password glyph, drawn in code so no image assets are needed."""
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    g = QPainter(pm)
    g.setRenderHint(QPainter.Antialiasing)
    g.setPen(QPen(QColor(color), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    g.setBrush(Qt.NoBrush)
    eye = QPainterPath()
    eye.moveTo(5, 20)
    eye.quadTo(20, 4, 35, 20)
    eye.quadTo(20, 36, 5, 20)
    g.drawPath(eye)
    g.drawEllipse(QPointF(20, 20), 5.2, 5.2)
    if crossed:
        g.drawLine(8, 33, 32, 7)
    g.end()
    return QIcon(pm)


# --------------------------------------------------------------------------------------------- generated glyphs
def _make_icons(p: Palette) -> Dict[str, str]:
    """Chevrons / tick used by combo boxes, spin boxes and checkboxes (QSS needs files, so write small PNGs)."""
    folder = Path(tempfile.gettempdir()) / "eninventory_theme"
    result = {"icon_down": "", "icon_up": "", "icon_check": ""}
    try:
        folder.mkdir(parents=True, exist_ok=True)
        specs = {"icon_down": ([(6, 9), (12, 15), (18, 9)], p.muted), "icon_up": ([(6, 15), (12, 9), (18, 15)], p.muted),
                 "icon_check": ([(5, 12.5), (10, 17), (19, 7)], "#FFFFFF")}
        for key, (points, colour) in specs.items():
            pm = QPixmap(24, 24)
            pm.fill(Qt.transparent)
            g = QPainter(pm)
            g.setRenderHint(QPainter.Antialiasing)
            g.setPen(QPen(QColor(colour), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for a, b in zip(points, points[1:]):
                g.drawLine(QPointF(*a), QPointF(*b))
            g.end()
            target = folder / f"{p.mode}_{key}.png"
            if pm.save(str(target), "PNG"):
                result[key] = target.as_posix()
    except OSError:
        pass
    return result


# --------------------------------------------------------------------------------------------- stylesheet
_QSS = Template(r"""
/* ============================================================ base */
QWidget { color: $text; }
QWidget:disabled { color: $dim; }
QMainWindow, QDialog { background: $canvas; }
QMessageBox { background: $surface; }
QMessageBox QLabel { color: $text; }
QLabel { background: transparent; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 6px 10px; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QSplitter::handle { background: transparent; }

/* ============================================================ typography roles */
QLabel[role="dialogTitle"] { font-size: 15pt; font-weight: 700; }
QLabel[role="detailTitle"] { font-size: 13pt; font-weight: 700; }
QLabel[role="muted"] { color: $muted; }
QLabel[role="fieldLabel"] { color: $muted; font-weight: 600; }
QLabel[role="fieldValue"] { color: $text; font-weight: 700; }
QLabel[tone="good"] { color: $tone_good; }
QLabel[tone="warn"] { color: $tone_warn; }
QLabel[tone="bad"] { color: $tone_bad; }
QLabel[role="notice"] { color: $notice_text; background: $notice_bg; border: 1px solid $notice_border; border-radius: 6px; padding: 8px 12px; }
QLabel[role="error"] { color: $danger_text; background: $danger_bg; border: 1px solid $danger_border; border-radius: 6px; padding: 8px 12px; font-weight: 600; }
QLabel#Brand { font-size: 14pt; font-weight: 800; }
QLabel#BrandSub { color: $muted; font-size: 9pt; }
QLabel#StatusLabel { color: $muted; }
QLabel#BrandMark { background: $primary; color: #FFFFFF; border-radius: 12px; font-size: 18pt; font-weight: 800; }
QLabel#LoginTitle { font-size: 20pt; font-weight: 800; }

/* ============================================================ cards */
QFrame#Card { background: $surface; border: 1px solid $border; border-radius: 10px; }
QFrame#LoginCard { background: $surface; border: 1px solid $border; border-radius: 12px; }
QLabel#PhotoFrame { background: $input; border: 1px solid $border; border-radius: 8px; color: $muted; }

/* ============================================================ buttons: secondary (default) */
QPushButton, QToolBar QToolButton {
    background: $surface; color: $text; border: 1px solid $border; border-radius: 6px;
    padding: 8px 16px; font-weight: 600; min-height: 18px;
}
QPushButton:hover, QToolBar QToolButton:hover { background: $hover; border-color: $border_strong; }
QPushButton:pressed, QToolBar QToolButton:pressed { background: $pressed; }
QPushButton:focus, QToolBar QToolButton:focus { border-color: $focus; }
QPushButton:disabled, QToolBar QToolButton:disabled { background: transparent; color: $dim; border-color: $divider; }
QPushButton[size="lg"] { padding: 11px 16px; }
QDialogButtonBox QPushButton { min-width: 88px; }
QMessageBox QPushButton { min-width: 84px; }

/* primary - solid cobalt */
QPushButton[variant="primary"], QToolBar QToolButton[variant="primary"] {
    background: $primary; color: #FFFFFF; border: 1px solid $primary; font-weight: 700;
}
QPushButton[variant="primary"]:hover, QToolBar QToolButton[variant="primary"]:hover { background: $primary_hover; border-color: $primary_hover; }
QPushButton[variant="primary"]:pressed, QToolBar QToolButton[variant="primary"]:pressed { background: $primary_pressed; border-color: $primary_pressed; }
QPushButton[variant="primary"]:focus, QToolBar QToolButton[variant="primary"]:focus { border-color: #93C5FD; }
QPushButton[variant="primary"]:disabled, QToolBar QToolButton[variant="primary"]:disabled { background: $primary_off; color: rgba(255, 255, 255, 0.55); border-color: transparent; }
QMessageBox QPushButton:default { background: $primary; color: #FFFFFF; border-color: $primary; font-weight: 700; }
QMessageBox QPushButton:default:hover { background: $primary_hover; border-color: $primary_hover; }

/* urgent / destructive - soft crimson */
QPushButton[variant="danger"], QToolBar QToolButton[variant="danger"] {
    background: $danger_bg; color: $danger_text; border: 1px solid $danger_border; font-weight: 700;
}
QPushButton[variant="danger"]:hover, QToolBar QToolButton[variant="danger"]:hover { background: $danger_bg_hover; border-color: $danger_border; }
QPushButton[variant="danger"]:pressed, QToolBar QToolButton[variant="danger"]:pressed { background: $danger_bg_hover; }
QPushButton[variant="danger"]:disabled, QToolBar QToolButton[variant="danger"]:disabled { background: transparent; color: $dim; border-color: $divider; }

/* ghost - text-only link-style button */
QPushButton[variant="ghost"] { background: transparent; border: 1px solid transparent; color: $accent; padding: 6px 10px; }
QPushButton[variant="ghost"]:hover { background: $hover; border-color: transparent; }

/* ============================================================ inputs */
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QComboBox {
    background: $input; color: $text; border: 1px solid $border; border-radius: 6px; padding: 8px 12px;
    selection-background-color: $focus; selection-color: #FFFFFF; min-height: 18px;
}
QLineEdit:hover, QPlainTextEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover, QComboBox:hover { border-color: $border_strong; }
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QComboBox:focus { border: 2px solid $focus; padding: 7px 11px; }
QLineEdit:read-only { background: transparent; color: $muted; }
QLineEdit:disabled, QSpinBox:disabled, QDateEdit:disabled, QComboBox:disabled { background: $canvas; color: $dim; border-color: $divider; }
QLineEdit[invalid="true"] { border: 1px solid $danger_border; }
QLineEdit[invalid="true"]:focus { border: 2px solid $danger_border; padding: 7px 11px; }
QPlainTextEdit { padding: 12px; font-family: "Cascadia Mono", "Consolas", "SF Mono", "DejaVu Sans Mono", monospace; font-size: 9.5pt; }
QPlainTextEdit:focus { padding: 11px; }
QAbstractSpinBox QLineEdit, QAbstractSpinBox QLineEdit:focus, QAbstractSpinBox QLineEdit:hover, QAbstractSpinBox QLineEdit:read-only,
QComboBox QLineEdit, QComboBox QLineEdit:focus { background: transparent; border: none; padding: 0; margin: 0; min-height: 0; }

QComboBox, QDateEdit { padding: 8px 36px 8px 12px; }
QComboBox:focus, QDateEdit:focus { padding: 7px 35px 7px 11px; }
QComboBox::drop-down, QDateEdit::drop-down { subcontrol-origin: padding; subcontrol-position: center right; width: 32px; border: none; background: transparent; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("$icon_down"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: $surface; color: $text; border: 1px solid $border; selection-background-color: $selection; selection-color: $text; outline: 0; padding: 4px; }

QSpinBox, QDoubleSpinBox { padding: 8px 30px 8px 12px; }
QSpinBox:focus, QDoubleSpinBox:focus { padding: 7px 29px 7px 11px; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none; background: transparent; margin: 3px 3px 0 0; border-radius: 4px; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none; background: transparent; margin: 0 3px 3px 0; border-radius: 4px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover { background: $hover; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("$icon_up"); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("$icon_down"); width: 10px; height: 10px; }

QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid $border_strong; border-radius: 4px; background: $input; }
QCheckBox::indicator:hover { border-color: $focus; }
QCheckBox::indicator:checked { background: $primary; border-color: $primary; image: url("$icon_check"); }

QListView { background: $surface; color: $text; border: 1px solid $border; outline: 0; selection-background-color: $selection; selection-color: $text; }

QCalendarWidget QWidget#qt_calendar_navigationbar { background: $surface; }
QCalendarWidget QToolButton { background: transparent; color: $text; border: none; border-radius: 6px; padding: 4px 8px; font-weight: 600; min-height: 0; }
QCalendarWidget QToolButton:hover { background: $hover; }
QCalendarWidget QAbstractItemView:enabled { background: $surface; color: $text; selection-background-color: $primary; selection-color: #FFFFFF; outline: 0; }
QCalendarWidget QAbstractItemView:disabled { color: $dim; }

/* ============================================================ tabs */
QTabWidget::pane { border: none; border-top: 1px solid $border; top: -1px; background: transparent; }
QTabWidget::tab-bar { left: 12px; }
QTabBar { background: transparent; qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: $muted; padding: 11px 16px 9px 16px; margin: 0 4px 0 0; border: none; border-bottom: 2px solid transparent; font-weight: 600; }
QTabBar::tab:hover { color: $text; }
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $focus; }

/* ============================================================ menus & header bar */
QMenuBar { background: $canvas; border: none; padding: 2px 12px; }
QMenuBar::item { background: transparent; padding: 6px 12px; border-radius: 6px; }
QMenuBar::item:selected { background: $hover; }
QMenu { background: $surface; border: 1px solid $border; padding: 6px; }
QMenu::item { padding: 8px 28px 8px 14px; border-radius: 6px; }
QMenu::item:selected { background: $selection; }
QMenu::item:disabled { color: $dim; background: transparent; }
QMenu::separator { height: 1px; background: $border; margin: 6px 8px; }
QToolBar { background: $surface; border: none; border-top: 1px solid $border; border-bottom: 1px solid $border; spacing: 8px; padding: 10px 20px; }
QToolBar::separator { background: $border; width: 1px; margin: 4px 8px; }
QToolBar QToolButton::menu-indicator { image: none; width: 0px; }

/* ============================================================ tables */
QTableView {
    background: $surface; alternate-background-color: $surface; border: 1px solid $border; border-radius: 10px;
    gridline-color: $divider; outline: 0; selection-background-color: transparent; selection-color: $text;
}
QTableView::item { padding: 0 12px; border: none; border-bottom: 1px solid $divider; }
QTableView::item:selected, QTableView::item:selected:!active { background: $selection; }
QHeaderView { background: $surface; border: none; }
QHeaderView::section { background: $surface; color: $muted; border: none; border-bottom: 1px solid $border; padding: 12px 12px; font-size: 9pt; font-weight: 700; }
QTableView QTableCornerButton::section { background: $surface; border: none; border-bottom: 1px solid $border; }

/* ============================================================ scrollbars */
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 4px; min-height: 32px; margin: 0 2px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 4px; min-width: 32px; margin: 2px 0; }
QScrollBar::handle:horizontal:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
""")


def build_stylesheet(p: Palette, icons: Optional[Dict[str, str]] = None) -> str:
    values = asdict(p)
    values.update(primary=PRIMARY, primary_hover=PRIMARY_HOVER, primary_pressed=PRIMARY_PRESSED,
                  primary_off="rgba(37, 99, 235, 0.35)")
    values.update(icons or {"icon_down": "", "icon_up": "", "icon_check": ""})
    return _QSS.substitute(values)
