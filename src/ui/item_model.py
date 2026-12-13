"""Qt table model for the inventory list. Qt only asks data() for ROWS THAT ARE VISIBLE, so thumbnails are
loaded lazily - a 8,000-row result costs nothing until the user scrolls."""
from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor, QPixmap

from ..core.models import Item

HEADERS = ["Photo", "Name", "Category", "Available", "Condition", "Location"]


class ItemTableModel(QAbstractTableModel):
    def __init__(self, thumb_dir: Path) -> None:
        super().__init__()
        self._dir = thumb_dir
        self._items: List[Item] = []
        self._cache: Dict[str, QPixmap] = {}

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
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return HEADERS[section]
        return None

    def _thumb(self, name: str) -> Optional[QPixmap]:
        if not name:
            return None
        pm = self._cache.get(name)
        if pm is None:
            pm = QPixmap(str(self._dir / Path(name).name))
            self._cache[name] = pm
        return None if pm.isNull() else pm

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._items):
            return None
        it, col = self._items[index.row()], index.column()
        if role == Qt.DisplayRole:
            return (None, it.name, it.category, f"{it.qty_available} / {it.qty_total}", it.condition, it.location)[col]
        if role == Qt.DecorationRole and col == 0:
            return self._thumb(it.image_file)
        if role == Qt.ForegroundRole and col == 3 and it.qty_available == 0:
            return QBrush(QColor("#c0392b"))                          # red = none left
        if role == Qt.TextAlignmentRole and col == 3:
            return int(Qt.AlignCenter)
        if role == Qt.ToolTipRole:
            return f"#{it.item_id}  {it.manufacturer} {it.model}  (serial {it.serial_no})"
        return None
