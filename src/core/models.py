"""Plain data records + domain constants shared by services and UI."""
from dataclasses import dataclass, field
from typing import List, Optional

ITEM_CONDITIONS = ("New", "Good", "Fair", "Damaged")
RETURN_CONDITIONS = ("Good", "Damaged", "Lost")
BORROWER_ROLES = ("Student", "Faculty")
MAX_LOAN_DAYS = {"Student": 30, "Faculty": 90}      # policy limits per role
DEFAULT_LOAN_DAYS = 7                              # used when a promoted request's date has already passed
MAX_ACTIVE_LOANS_PER_BORROWER = 5


@dataclass
class Item:
    item_id: int
    name: str
    category: str
    manufacturer: str
    model: str
    serial_no: str
    qty_total: int
    qty_available: int
    condition: str
    location: str
    date_acquired: str
    image_file: str = ""

    @property
    def qty_out(self) -> int:
        return self.qty_total - self.qty_available


@dataclass
class Loan:
    loan_id: int
    item_id: int
    item_name: str
    borrower_id_no: str
    borrower_name: str
    borrower_role: str
    borrower_user: str          # username of whoever recorded the loan
    purpose: str
    borrowed_at: str
    due_date: str
    returned_at: Optional[str] = None
    return_condition: Optional[str] = None


@dataclass
class WaitEntry:
    wait_id: int
    item_id: int
    borrower_id_no: str
    borrower_name: str
    borrower_role: str
    borrower_user: str
    purpose: str
    due_date: str
    queued_at: str


@dataclass
class Promotion:
    """A waitlist entry that automatically became a loan."""
    loan: Loan
    entry: WaitEntry
    note_id: int


@dataclass
class ReturnResult:
    loan: Loan
    promoted: List[Promotion] = field(default_factory=list)


@dataclass
class UndoRecord:
    """Everything needed to reverse one return (pushed on the undo Stack)."""
    actor: str
    loan: Loan
    unit_restored: bool                 # True when the unit went back on the shelf (Good / Damaged)
    lost: bool                          # True when qty_total was reduced
    old_condition: Optional[str]        # item condition BEFORE the return, if the return changed it
    set_condition: Optional[str]        # condition the return wrote (so undo only reverts its own change)
    promoted: List[Promotion] = field(default_factory=list)
