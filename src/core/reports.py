"""F10 - Reports. CSV (built-in csv module, Excel-friendly UTF-8 BOM) and PDF (ReportLab, optional).
Rows are ordered with OUR merge sort (D8), which is stable, so ties keep their original order."""
import csv
from pathlib import Path
from typing import List, Sequence

from ..dsa import merge_sort
from .app_logging import log
from .models import Item, Loan

HISTORY_HEADERS = ["Loan ID", "Item ID", "Item", "Borrower ID", "Borrower", "Role", "Purpose", "Borrowed",
                   "Due", "Returned", "Return condition"]
INVENTORY_HEADERS = ["Item ID", "Name", "Category", "Manufacturer", "Model", "Serial No.", "Total", "Available",
                     "Condition", "Location", "Date acquired"]


class ReportError(Exception):
    """User-facing report problem (e.g. ReportLab not installed, file not writable)."""


def _safe(value) -> str:
    """Neutralise spreadsheet formula injection: a cell starting with = + - @ would be executed by Excel."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def history_rows(loans: Sequence[Loan], newest_first: bool = True) -> List[List]:
    ordered = merge_sort(loans, key=lambda l: (l.borrowed_at, l.loan_id), reverse=newest_first)
    return [[l.loan_id, l.item_id, l.item_name, l.borrower_id_no, l.borrower_name, l.borrower_role, l.purpose,
             l.borrowed_at, l.due_date, l.returned_at or "", l.return_condition or ""] for l in ordered]


def inventory_rows(items: Sequence[Item], by: str = "name") -> List[List]:
    key = (lambda i: (i.category.lower(), i.name.lower())) if by == "category" else (lambda i: (i.name.lower(), i.item_id))
    return [[i.item_id, i.name, i.category, i.manufacturer, i.model, i.serial_no, i.qty_total, i.qty_available,
             i.condition, i.location, i.date_acquired] for i in merge_sort(items, key=key)]


def export_csv(path: Path, headers: List[str], rows: List[List]) -> Path:
    try:
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(headers)
            for r in rows:
                w.writerow([_safe(v) for v in r])
    except OSError as exc:
        raise ReportError(f"Cannot write '{path}': {exc.strerror or exc}") from exc
    log.info("CSV report written: %s (%d rows)", path, len(rows))
    return path


def export_pdf(path: Path, title: str, headers: List[str], rows: List[List]) -> Path:
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise ReportError("PDF export needs the 'reportlab' package (use CSV instead).") from exc
    try:
        doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=20, rightMargin=20, topMargin=20, bottomMargin=20)
        style = getSampleStyleSheet()["BodyText"]
        style.fontSize = 6.5
        style.leading = 8
        data = [[Paragraph(f"<b>{h}</b>", style) for h in headers]]
        for r in rows:                                   # Paragraph wraps long text inside narrow cells
            data.append([Paragraph(str(v).replace("&", "&amp;").replace("<", "&lt;"), style) for v in r])
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        doc.build([Paragraph(title, getSampleStyleSheet()["Title"]), Spacer(1, 6), table])
    except OSError as exc:
        raise ReportError(f"Cannot write '{path}': {exc.strerror or exc}") from exc
    log.info("PDF report written: %s (%d rows)", path, len(rows))
    return path
