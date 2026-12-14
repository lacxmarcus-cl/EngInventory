"""Qt table model for the inventory list. Qt only asks data() for ROWS THAT ARE VISIBLE, so thumbnails are
loaded lazily - a 8,000-row result costs nothing until the user scrolls."""
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPalette, QPixmap
from PySide6.QtWidgets import QStyledItemDelegate

from ..core.models import Item
from . import theme

HEADERS = ["Photo", "Name", "Category", "Available", "Condition", "Location"]
THUMB_PX = 40                                                      # thumbnail edge, matches table.setIconSize


class ToneDelegate(QStyledItemDelegate):
    """Keeps colour-coded text (Condition, Status, 'none left') readable when its row is selected: Qt would
    otherwise repaint selected text in the single highlight colour and lose the colour coding."""

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        brush = index.data(Qt.ForegroundRole)
        if isinstance(brush, QBrush):
            option.palette.setBrush(QPalette.HighlightedText, brush)


class ItemTableModel(QAbstractTableModel):
    def __init__(self, thumb_dir: Path) -> None:
        super().__init__()
        self._dir = thumb_dir
        self._items: List[Item] = []
        self._cache: Dict[str, QPixmap] = {}
        self._bold: Optional[QFont] = None

    def set_items(self, items: List[Item]) -> None:
        self.beginResetModel()
        self._items = items
        if len(self._cache) > 600:                  # keep memory bounded
            self._cache.clear()
        self.endResetModel()

    def item_at(self, row: int) -> Optional[Item]:
        return self._items[row] if 0 <= row < len(self._items) else None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section: int, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal:
            return None
        if role == Qt.DisplayRole:
            return HEADERS[section].upper()                    # spec-sheet style uppercase column headers
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter if section == 3 else Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def _thumb(self, name: str) -> Optional[QPixmap]:
        if not name:
            return None
        pm = self._cache.get(name)
        if pm is None:
            raw = QPixmap(str(self._dir / Path(name).name))
            pm = QPixmap() if raw.isNull() else theme.rounded_pixmap(raw, THUMB_PX, 6)
            self._cache[name] = pm
        return None if pm.isNull() else pm

    def _semibold(self) -> QFont:
        if self._bold is None:
            self._bold = QFont()
            self._bold.setWeight(QFont.DemiBold)
        return self._bold

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._items):
            return None
        it, col = self._items[index.row()], index.column()
        if role == Qt.DisplayRole:
            return (None, it.name, it.category, f"{it.qty_available} / {it.qty_total}", it.condition, it.location)[col]
        if role == Qt.DecorationRole and col == 0:
            return self._thumb(it.image_file)
        if role == Qt.ForegroundRole:
            if col == 3 and it.qty_available == 0:
                return QBrush(QColor(theme.palette().tone_bad))                # red = none left
            if col == 4:
                colour = theme.condition_color(it.condition)                  # Emerald / Amber / Crimson
                if colour:
                    return QBrush(QColor(colour))
            return None
        if role == Qt.FontRole and col in (1, 3, 4):
            return self._semibold()
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignCenter if col == 3 else Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.ToolTipRole:
            return f"#{it.item_id}  {it.manufacturer} {it.model}  (serial {it.serial_no})"
        return None
