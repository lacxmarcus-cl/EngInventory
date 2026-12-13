"""
InventoryService - the heart of the app.  Keeps TWO copies of the data on purpose (Guideline 4):

  * SQLite  = durability  (survives crashes / restarts)
  * in-memory hand-written DSA structures = query speed

WRITE-THROUGH: every mutation (1) runs inside one SQLite transaction and COMMITS, then
(2) updates the in-memory structures.  If step 1 fails, memory is untouched, so the two
copies can never diverge because of a failed write.

Which structure serves which operation (Guideline 1)
----------------------------------------------------
  _by_id / _by_serial  HashTable  exact lookup by Item ID / serial        O(1)
  _by_name / _by_cat   AVLTree    sorted browse (A-Z / category), range   O(log n) + O(k)
  _trie                Trie       live name-prefix search / autocomplete  O(m log s + k)
  _queues[item_id]     FIFOQueue  fair waitlist                           O(1)
  _undo                Stack      undo last return                        O(1)
  overdue_loans()      MinHeap    most-overdue-first                      O(n + k log n)
  _loans               LinkedList active-loan record store                O(1) insert/remove-by-node
  _loan_nodes          HashTable  loan_id -> list node (O(1) removal)     O(1)
"""
import itertools
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterator, List, Optional, Tuple

from ..dsa import (AVLTree, DoublyLinkedList, FIFOQueue, HashTable, MinHeap, Stack, Trie, merge_sort)
from . import image_service
from .app_logging import audit, log
from .auth import User
from .database import Database
from .models import (BORROWER_ROLES, DEFAULT_LOAN_DAYS, ITEM_CONDITIONS, MAX_ACTIVE_LOANS_PER_BORROWER,
                     MAX_LOAN_DAYS, RETURN_CONDITIONS, Item, Loan, Promotion, ReturnResult, UndoRecord,
                     WaitEntry)
from .paths import AppPaths

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_TEXT = 120
_INF_ID = 1 << 62                                  # larger than any real item id (for range queries)
_LAST_CHAR = "\U0010ffff"                          # sorts after every real character
TEST_MANUFACTURER = "TESTGEN"                      # marks generated benchmark data


# ------------------------------------------------------------------ exceptions
class ServiceError(Exception):
    """Base class: every message is safe to show to the user."""


class ValidationError(ServiceError):
    def __init__(self, problems: List[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


class NotFound(ServiceError): pass
class PermissionDenied(ServiceError): pass
class UndoError(ServiceError): pass


class OutOfStock(ServiceError):
    """No unit available; the UI may offer to join the waitlist instead."""


def _valid_iso(text: str) -> Optional[date]:
    if not _ISO.match(text or ""):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


class InventoryService:
    def __init__(self, db: Database, paths: AppPaths, today_fn: Callable[[], date] = date.today) -> None:
        self.db, self.paths, self._today_fn = db, paths, today_fn
        self.last_search_ms = 0.0
        self._linear: Optional[List[Item]] = None      # only filled in "slow linear build" mode
        self._reset_memory()
        self.reload()

    # ================================================================== memory management
    def _reset_memory(self) -> None:
        self._by_id = HashTable()
        self._by_serial = HashTable()
        self._by_name = AVLTree()
        self._by_cat = AVLTree()
        self._trie = Trie()
        self._queues = HashTable()                 # item_id -> FIFOQueue[WaitEntry]
        self._loans = DoublyLinkedList()           # active Loan records
        self._loan_nodes = HashTable()             # loan_id -> ListNode
        self._borrower_counts = HashTable()        # (id_no,) and (id_no, item_id) -> active count
        self._categories = HashTable()             # category.lower() -> [display, count]
        self._undo = Stack()

    def today(self) -> str:
        return self._today_fn().isoformat()

    def reload(self) -> None:
        """(Re)build every in-memory structure from SQLite. O(n log n). Used at start-up and after restore."""
        t0 = time.perf_counter()
        self._reset_memory()
        if self._linear is not None:
            self._linear = []
        c = self.db.conn
        for r in c.execute("SELECT * FROM items ORDER BY item_id"):
            self._index_add(Item(**dict(r)))
        for r in c.execute("SELECT * FROM loans WHERE returned_at IS NULL ORDER BY loan_id"):
            self._loan_add(Loan(**dict(r)))
        for r in c.execute("SELECT * FROM waitlist ORDER BY wait_id"):        # wait_id order == FIFO order
            entry = WaitEntry(**dict(r))
            if self._by_id.contains(entry.item_id):
                self._queue_for(entry.item_id).enqueue(entry)
        log.info("loaded %d items, %d active loans in %.1f ms", len(self._by_id), len(self._loans),
                 (time.perf_counter() - t0) * 1000)

    # ---------------------------------------------------------------- index helpers
    def _index_add(self, it: Item) -> None:
        self._by_id.insert(it.item_id, it)
        self._by_serial.insert(it.serial_no.lower(), it.item_id)
        self._by_name.insert((it.name.lower(), it.item_id), it.item_id)
        self._by_cat.insert((it.category.lower(), it.name.lower(), it.item_id), it.item_id)
        self._trie.insert(it.name, it.item_id)
        entry = self._categories.get(it.category.lower())
        if entry is None:
            self._categories.insert(it.category.lower(), [it.category, 1])
        else:
            entry[1] += 1
        if self._linear is not None:
            self._linear.append(it)

    def _index_remove(self, it: Item) -> None:
        self._by_id.delete(it.item_id)
        self._by_serial.delete(it.serial_no.lower())
        self._by_name.delete((it.name.lower(), it.item_id))
        self._by_cat.delete((it.category.lower(), it.name.lower(), it.item_id))
        self._trie.remove(it.name, it.item_id)
        entry = self._categories.get(it.category.lower())
        if entry is not None:
            entry[1] -= 1
            if entry[1] <= 0:
                self._categories.delete(it.category.lower())
        if self._linear is not None:
            self._linear = [x for x in self._linear if x.item_id != it.item_id]

    def _queue_for(self, item_id: int) -> FIFOQueue:
        q = self._queues.get(item_id)
        if q is None:
            q = FIFOQueue()
            self._queues.insert(item_id, q)
        return q

    def _count_adjust(self, loan: Loan, delta: int) -> None:
        for key in ((loan.borrower_id_no.lower(),), (loan.borrower_id_no.lower(), loan.item_id)):
            self._borrower_counts.insert(key, max(0, self._borrower_counts.get(key, 0) + delta))

    def _loan_add(self, loan: Loan) -> None:
        self._loan_nodes.insert(loan.loan_id, self._loans.insert_back(loan))
        self._count_adjust(loan, +1)

    def _loan_remove(self, loan_id: int) -> Optional[Loan]:
        node = self._loan_nodes.get(loan_id)
        if node is None:
            return None
        self._loans.remove_node(node)                    # O(1) thanks to the hash index
        self._loan_nodes.delete(loan_id)
        self._count_adjust(node.value, -1)
        return node.value

    # ================================================================== validation
    @staticmethod
    def _clean_item(data: dict) -> Tuple[dict, List[str]]:
        problems: List[str] = []
        out = {}
        for f, label in (("name", "Name"), ("category", "Category"), ("manufacturer", "Manufacturer"),
                         ("model", "Model"), ("serial_no", "Serial No."), ("location", "Storage location")):
            v = str(data.get(f, "")).strip()
            if not v:
                problems.append(f"{label} is required.")
            elif len(v) > _MAX_TEXT:
                problems.append(f"{label} must be at most {_MAX_TEXT} characters.")
            out[f] = v
        try:
            qty = int(str(data.get("qty_total", "")).strip())
            if not 1 <= qty <= 100000:
                raise ValueError
            out["qty_total"] = qty
        except ValueError:
            problems.append("Quantity must be a whole number between 1 and 100000.")
        cond = str(data.get("condition", "")).strip()
        if cond not in ITEM_CONDITIONS:
            problems.append("Condition must be one of: " + ", ".join(ITEM_CONDITIONS) + ".")
        out["condition"] = cond
        acquired = str(data.get("date_acquired", "")).strip()
        d = _valid_iso(acquired)
        if d is None:
            problems.append("Date acquired must be a real date in YYYY-MM-DD format.")
        elif d > date.today():
            problems.append("Date acquired cannot be in the future.")
        out["date_acquired"] = acquired
        return out, problems

    # ================================================================== item CRUD (write-through)
    def add_item(self, actor: User, data: dict, image_path: Optional[Path] = None) -> Item:
        """F1 + F2. Validates, rejects duplicate serials, stores the image, commits, then indexes. O(log n)."""
        self._require_admin(actor)
        clean, problems = self._clean_item(data)
        if not problems and self._by_serial.contains(clean["serial_no"].lower()):
            problems.append(f"An item with serial number '{clean['serial_no']}' already exists.")
        if image_path:
            try:
                image_service.validate(Path(image_path))
            except image_service.ImageError as exc:
                problems.append(str(exc))
        if problems:
            raise ValidationError(problems)

        stored_image = ""
        try:
            with self.db.transaction() as c:
                cur = c.execute(
                    "INSERT INTO items(name,category,manufacturer,model,serial_no,qty_total,qty_available,"
                    "condition,location,date_acquired,image_file) VALUES (?,?,?,?,?,?,?,?,?,?,'')",
                    (clean["name"], clean["category"], clean["manufacturer"], clean["model"], clean["serial_no"],
                     clean["qty_total"], clean["qty_total"], clean["condition"], clean["location"],
                     clean["date_acquired"]))
                item_id = cur.lastrowid                      # auto Item ID needed for the image file name
                if image_path:
                    stored_image = image_service.store(self.paths, Path(image_path), item_id)
                    c.execute("UPDATE items SET image_file=? WHERE item_id=?", (stored_image, item_id))
        except sqlite3.IntegrityError as exc:
            image_service.delete(self.paths, stored_image)
            raise ValidationError(["Duplicate serial number."]) from exc
        except Exception:
            image_service.delete(self.paths, stored_image)   # transaction rolled back -> drop orphan file
            raise
        item = Item(item_id, clean["name"], clean["category"], clean["manufacturer"], clean["model"],
                    clean["serial_no"], clean["qty_total"], clean["qty_total"], clean["condition"],
                    clean["location"], clean["date_acquired"], stored_image)
        self._index_add(item)                                # memory only AFTER the commit succeeded
        audit(actor.username, "ADD_ITEM", f"id={item_id} name={item.name!r} qty={item.qty_total}")
        return item

    def update_item(self, actor: User, item_id: int, data: dict, new_image: Optional[Path] = None,
                    remove_image: bool = False) -> Item:
        """Edit specs / quantity / image. Units currently on loan can never be edited away."""
        self._require_admin(actor)
        old = self._get_or_raise(item_id)
        clean, problems = self._clean_item(data)
        if not problems:
            other = self._by_serial.get(clean["serial_no"].lower())
            if other is not None and other != item_id:
                problems.append(f"Serial number '{clean['serial_no']}' belongs to another item.")
            if clean["qty_total"] < old.qty_out:
                problems.append(f"Quantity cannot be below the {old.qty_out} unit(s) currently on loan.")
        if new_image:
            try:
                image_service.validate(Path(new_image))
            except image_service.ImageError as exc:
                problems.append(str(exc))
        if problems:
            raise ValidationError(problems)

        new_total = clean["qty_total"]
        new_avail = new_total - old.qty_out
        stored = old.image_file
        created_image = ""
        try:
            with self.db.transaction() as c:
                if new_image:
                    created_image = image_service.store(self.paths, Path(new_image), item_id)
                    stored = created_image
                elif remove_image:
                    stored = ""
                c.execute("UPDATE items SET name=?,category=?,manufacturer=?,model=?,serial_no=?,qty_total=?,"
                          "qty_available=?,condition=?,location=?,date_acquired=?,image_file=? WHERE item_id=?",
                          (clean["name"], clean["category"], clean["manufacturer"], clean["model"],
                           clean["serial_no"], new_total, new_avail, clean["condition"], clean["location"],
                           clean["date_acquired"], stored, item_id))
                # more stock than before => the head of the waitlist may now be served
                promos = self._plan_promotions(c, item_id, new_avail, clean["name"]) \
                    if new_avail > old.qty_available else []
                if promos:
                    c.execute("UPDATE items SET qty_available = qty_available - ? WHERE item_id=?",
                              (len(promos), item_id))
        except Exception:
            image_service.delete(self.paths, created_image)
            raise
        if stored != old.image_file:
            image_service.delete(self.paths, old.image_file)  # old file removed only after commit
        self._index_remove(old)                               # re-index: name/category/serial may have changed
        new = Item(item_id, clean["name"], clean["category"], clean["manufacturer"], clean["model"],
                   clean["serial_no"], new_total, new_avail, clean["condition"], clean["location"],
                   clean["date_acquired"], stored)
        self._index_add(new)
        self._apply_promotions(new, promos)
        audit(actor.username, "EDIT_ITEM", f"id={item_id} name={new.name!r}")
        return new

    def delete_item(self, actor: User, item_id: int) -> None:
        """Delete an item (confirmation is the UI's job). Refused while units are on loan."""
        self._require_admin(actor)
        it = self._get_or_raise(item_id)
        if it.qty_out > 0:
            raise ServiceError(f"'{it.name}' still has {it.qty_out} unit(s) on loan - return them first.")
        with self.db.transaction() as c:
            c.execute("DELETE FROM items WHERE item_id=?", (item_id,))    # waitlist rows cascade
        image_service.delete(self.paths, it.image_file)
        self._index_remove(it)
        self._queues.delete(item_id)
        audit(actor.username, "DELETE_ITEM", f"id={item_id} name={it.name!r}")

    # ================================================================== queries
    def get_item(self, item_id: int) -> Optional[Item]:
        """Exact lookup. O(1) hash (or O(n) scan in the deliberately slow build)."""
        if self._linear is not None:
            for it in self._linear:
                if it.item_id == item_id:
                    return it
            return None
        return self._by_id.get(item_id)

    def _get_or_raise(self, item_id: int) -> Item:
        it = self._by_id.get(item_id)
        if it is None:
            raise NotFound(f"Item #{item_id} no longer exists.")
        return it

    def item_count(self) -> int:
        return len(self._by_id)

    def categories(self) -> List[str]:
        names = [v[0] for v in self._categories.values()]
        return merge_sort(names, key=str.lower)

    def list_sorted(self, sort: str = "name") -> List[Item]:
        """F4: whole inventory in order, straight from the AVL tree. O(n)."""
        tree = self._by_cat if sort == "category" else self._by_name
        return [self._by_id.get(iid) for _, iid in tree.in_order_traversal()]

    def search(self, query: str = "", category: str = "", sort: str = "name") -> List[Item]:
        """F3: live search = name prefix OR exact Item ID OR serial, optionally within a category."""
        t0 = time.perf_counter()
        q, cat = (query or "").strip(), (category or "").strip().lower()
        if self._linear is not None:
            res, mode = self._search_linear(q, cat, sort), "LINEAR-SCAN"
        else:
            res, mode = self._search_fast(q, cat, sort), "optimized"
        self.last_search_ms = (time.perf_counter() - t0) * 1000
        log.info("search q=%r category=%r over %d items -> %d results in %.3f ms [%s build]",
                 q, cat, len(self._by_id), len(res), self.last_search_ms, mode)
        return res

    def _search_fast(self, q: str, cat: str, sort: str) -> List[Item]:
        if not q:
            if not cat:
                return self.list_sorted(sort)
            # all items of one category = one range query on the AVL tree: O(log n + k)
            ids = [iid for _, iid in self._by_cat.range_query((cat, "", 0), (cat, _LAST_CHAR, _INF_ID))]
            return [self._by_id.get(i) for i in ids]
        seen, out = HashTable(), []

        def add(it: Optional[Item]) -> None:
            if it is not None and not seen.contains(it.item_id):
                seen.insert(it.item_id, True)
                if not cat or it.category.lower() == cat:
                    out.append(it)
        if q.isdigit():
            add(self._by_id.get(int(q)))                                  # exact Item ID  O(1)
        sid = self._by_serial.get(q.lower())
        if sid is not None:
            add(self._by_id.get(sid))                                     # exact serial   O(1)
        for _, iid in self._trie.search_prefix(q):                        # prefix         O(m log s + k)
            add(self._by_id.get(iid))
        if sort == "category":
            out = merge_sort(out, key=lambda i: (i.category.lower(), i.name.lower()))
        return out

    def _search_linear(self, q: str, cat: str, sort: str) -> List[Item]:
        """DELIBERATELY SLOW build used for the Guideline-5 contrast: scan everything, re-sort every time."""
        ql, out = q.lower(), []
        for it in self._linear or []:
            if cat and it.category.lower() != cat:
                continue
            if not q or (q.isdigit() and it.item_id == int(q)) or it.serial_no.lower() == ql \
                    or it.name.lower().startswith(ql):
                out.append(it)
        key = (lambda i: (i.category.lower(), i.name.lower(), i.item_id)) if sort == "category" \
            else (lambda i: (i.name.lower(), i.item_id))
        return merge_sort(out, key=key)

    def suggest(self, prefix: str, limit: int = 8) -> List[str]:
        """Autocomplete words for the search box (Trie). Distinct names only."""
        names: List[str] = []
        for word, _ in self._trie.search_prefix(prefix, limit=limit * 4):
            if word not in names:
                names.append(word)
                if len(names) >= limit:
                    break
        return names

    def set_slow_mode(self, enabled: bool) -> None:
        """Switch to the deliberately slow linear-scan build (for demonstration only)."""
        self._linear = [self._by_id.get(i) for i in sorted(self._by_id.keys())] if enabled else None
        log.info("slow linear build %s", "ENABLED" if enabled else "disabled")

    @property
    def slow_mode(self) -> bool:
        return self._linear is not None

    # ================================================================== borrow / waitlist
    def borrow(self, actor: User, item_id: int, id_no: str, name: str, role: str, purpose: str,
               due_date: str, join_waitlist: bool = False) -> "Loan | WaitEntry":
        """F5 + F6. Returns a Loan, or a WaitEntry when stock is 0 and join_waitlist=True."""
        item = self._get_or_raise(item_id)
        if not actor.is_admin:                                # students/faculty can only borrow for themselves
            id_no, name, role = actor.id_number, actor.full_name, actor.role
        id_no, name, purpose = id_no.strip(), name.strip(), purpose.strip()
        problems = []
        if not re.match(r"^[A-Za-z0-9-]{3,20}$", id_no):
            problems.append("ID number must be 3-20 letters, digits or '-'.")
        if not name:
            problems.append("Borrower name is required.")
        if role not in BORROWER_ROLES:
            problems.append("Role must be Student or Faculty.")
        if not purpose or len(purpose) > 200:
            problems.append("Purpose is required (max 200 characters).")
        due = _valid_iso(due_date)
        today = self._today_fn()
        if due is None:
            problems.append("Due date must be a real date in YYYY-MM-DD format.")
        elif due < today:
            problems.append("Due date cannot be in the past.")
        elif role in MAX_LOAN_DAYS and due > today + timedelta(days=MAX_LOAN_DAYS[role]):
            problems.append(f"{role}s may borrow for at most {MAX_LOAN_DAYS[role]} days.")
        key = id_no.lower()
        if self._borrower_counts.get((key, item_id), 0) > 0:
            problems.append("This borrower already has this item on loan.")
        if self._borrower_counts.get((key,), 0) >= MAX_ACTIVE_LOANS_PER_BORROWER:
            problems.append(f"Limit reached: at most {MAX_ACTIVE_LOANS_PER_BORROWER} active loans per borrower.")
        if join_waitlist and any(e.borrower_id_no.lower() == key for e in self._queue_for(item_id)):
            problems.append("This borrower is already on the waitlist for this item.")   # O(len) - queues aren't searchable
        if problems:
            raise ValidationError(problems)

        if item.qty_available <= 0:
            if not join_waitlist:
                raise OutOfStock(f"'{item.name}' is out of stock.")
            with self.db.transaction() as c:
                cur = c.execute("INSERT INTO waitlist(item_id,borrower_id_no,borrower_name,borrower_role,"
                                "borrower_user,purpose,due_date,queued_at) VALUES (?,?,?,?,?,?,?,?)",
                                (item_id, id_no, name, role, actor.username, purpose, due_date, self.today()))
                entry = WaitEntry(cur.lastrowid, item_id, id_no, name, role, actor.username, purpose,
                                  due_date, self.today())
            self._queue_for(item_id).enqueue(entry)           # O(1) FIFO
            audit(actor.username, "WAITLIST_JOIN", f"item={item_id} borrower={id_no}")
            return entry

        with self.db.transaction() as c:
            cur = c.execute("UPDATE items SET qty_available = qty_available - 1 "
                            "WHERE item_id=? AND qty_available > 0", (item_id,))
            if cur.rowcount != 1:
                raise OutOfStock(f"'{item.name}' is out of stock.")
            cur = c.execute("INSERT INTO loans(item_id,item_name,borrower_id_no,borrower_name,borrower_role,"
                            "borrower_user,purpose,borrowed_at,due_date) VALUES (?,?,?,?,?,?,?,?,?)",
                            (item_id, item.name, id_no, name, role, actor.username, purpose, self.today(), due_date))
            loan = Loan(cur.lastrowid, item_id, item.name, id_no, name, role, actor.username, purpose,
                        self.today(), due_date)
        item.qty_available -= 1                               # memory after commit
        self._loan_add(loan)
        audit(actor.username, "BORROW", f"loan={loan.loan_id} item={item_id} borrower={id_no} due={due_date}")
        return loan

    def cancel_wait(self, actor: User, wait_id: int) -> None:
        """Leave a waitlist (admins: anyone; users: only their own). O(n) because queues aren't searchable."""
        for q in self._queues.values():
            for e in q:
                if e.wait_id == wait_id:
                    if not actor.is_admin and e.borrower_id_no.lower() != actor.id_number.lower():
                        raise PermissionDenied("You can only cancel your own reservation.")
                    with self.db.transaction() as c:
                        c.execute("DELETE FROM waitlist WHERE wait_id=?", (wait_id,))
                    q.remove_where(lambda x: x.wait_id == wait_id)
                    audit(actor.username, "WAITLIST_CANCEL", f"wait={wait_id}")
                    return
        raise NotFound("That reservation no longer exists.")

    def waitlist_for(self, item_id: int) -> List[WaitEntry]:
        q = self._queues.get(item_id)
        return q.to_list() if q else []

    def all_waitlists(self, actor: User) -> List[Tuple[Item, int, WaitEntry]]:
        """(item, position, entry) for the notification board; users only see their own entries."""
        rows = []
        for item_id, q in self._queues.items():
            it = self._by_id.get(item_id)
            for pos, e in enumerate(q, start=1):
                if it and (actor.is_admin or e.borrower_id_no.lower() == actor.id_number.lower()):
                    rows.append((it, pos, e))
        return merge_sort(rows, key=lambda r: (r[0].name.lower(), r[1]))

    # ---------------------------------------------------------------- promotions (waitlist -> loan)
    def _plan_promotions(self, c: sqlite3.Connection, item_id: int, available: int, name: str) -> List[Promotion]:
        """Inside the caller's transaction: turn the first `available` queued requests into loans."""
        q = self._queues.get(item_id)
        if q is None or available <= 0:
            return []
        promos: List[Promotion] = []
        today = self.today()
        for e in itertools.islice(iter(q), available):                # first-come-first-served
            due = e.due_date if e.due_date >= today else (self._today_fn() + timedelta(days=DEFAULT_LOAN_DAYS)).isoformat()
            cur = c.execute("INSERT INTO loans(item_id,item_name,borrower_id_no,borrower_name,borrower_role,"
                            "borrower_user,purpose,borrowed_at,due_date) VALUES (?,?,?,?,?,?,?,?,?)",
                            (item_id, name, e.borrower_id_no, e.borrower_name, e.borrower_role, e.borrower_user,
                             e.purpose, today, due))
            loan = Loan(cur.lastrowid, item_id, name, e.borrower_id_no, e.borrower_name, e.borrower_role,
                        e.borrower_user, e.purpose, today, due)
            c.execute("DELETE FROM waitlist WHERE wait_id=?", (e.wait_id,))
            msg = f"'{name}' is now yours (promoted from the waitlist). Due {due}."
            n = c.execute("INSERT INTO notifications(username,message,created_at) VALUES (?,?,?)",
                          (e.borrower_user, msg, today))
            promos.append(Promotion(loan, e, n.lastrowid))
        return promos

    def _apply_promotions(self, item: Item, promos: List[Promotion]) -> None:
        """Memory half of a promotion (after the commit)."""
        q = self._queue_for(item.item_id)
        for p in promos:
            q.dequeue()                                               # O(1): it is the head by construction
            item.qty_available -= 1
            self._loan_add(p.loan)
            audit(p.loan.borrower_user, "PROMOTE", f"loan={p.loan.loan_id} item={item.item_id} borrower={p.loan.borrower_id_no}")

    # ================================================================== return / undo
    def can_manage(self, user: User, loan: Loan) -> bool:
        return user.is_admin or loan.borrower_id_no.lower() == user.id_number.lower()

    def active_loans(self, user: User) -> List[Loan]:
        """Active loans in insertion order (linked-list traversal, O(n)); users only see their own."""
        return [l for l in self._loans if self.can_manage(user, l)]

    def return_loan(self, actor: User, loan_id: int, condition: str) -> ReturnResult:
        """F7: record the return, restore stock, promote the waitlist, push an undo record."""
        if condition not in RETURN_CONDITIONS:
            raise ValidationError(["Return condition must be Good, Damaged or Lost."])
        node = self._loan_nodes.get(loan_id)                         # O(1)
        if node is None:
            raise NotFound("That loan is not active (already returned?).")
        loan: Loan = node.value
        if not self.can_manage(actor, loan):
            raise PermissionDenied("You can only return items you borrowed.")
        item = self._by_id.get(loan.item_id)
        if item is None:
            raise NotFound("The item of this loan no longer exists.")
        lost, restored = condition == "Lost", condition != "Lost"
        old_cond = item.condition
        new_cond = "Damaged" if condition == "Damaged" else item.condition
        avail_after = item.qty_available + (1 if restored else 0)
        today = self.today()
        with self.db.transaction() as c:
            c.execute("UPDATE loans SET returned_at=?, return_condition=? WHERE loan_id=? AND returned_at IS NULL",
                      (today, condition, loan_id))
            c.execute("UPDATE items SET qty_total = qty_total - ?, qty_available = qty_available + ?, condition=? "
                      "WHERE item_id=?", (1 if lost else 0, 1 if restored else 0, new_cond, item.item_id))
            promos = self._plan_promotions(c, item.item_id, avail_after, item.name)
            if promos:
                c.execute("UPDATE items SET qty_available = qty_available - ? WHERE item_id=?",
                          (len(promos), item.item_id))
        # ---- memory (write-through second half)
        self._loan_remove(loan_id)
        loan.returned_at, loan.return_condition = today, condition
        if lost:
            item.qty_total -= 1
        else:
            item.qty_available += 1
        item.condition = new_cond
        self._apply_promotions(item, promos)
        self._undo.push(UndoRecord(actor.username, loan, restored, lost,
                                   old_cond if new_cond != old_cond else None,
                                   new_cond if new_cond != old_cond else None, promos))
        audit(actor.username, "RETURN", f"loan={loan_id} item={item.item_id} condition={condition} promoted={len(promos)}")
        return ReturnResult(loan, promos)

    def can_undo(self, user: User) -> bool:
        return not self._undo.is_empty() and (user.is_admin or self._undo.peek().actor == user.username)

    def undo_last_return(self, actor: User) -> Loan:
        """F9: reverse the most recent return (stack pop). Refuses if later activity makes it impossible."""
        if self._undo.is_empty():
            raise UndoError("There is no return to undo.")
        rec: UndoRecord = self._undo.peek()
        if not (actor.is_admin or rec.actor == actor.username):
            raise PermissionDenied("Only an administrator or the person who made the return can undo it.")
        item = self._by_id.get(rec.loan.item_id)
        if item is None:
            raise UndoError("The item was deleted after the return.")
        for p in rec.promoted:                                      # promoted loans must still be untouched
            if self._loan_nodes.get(p.loan.loan_id) is None:
                raise UndoError("A waitlisted loan created by this return has already been returned.")
        new_avail = item.qty_available + len(rec.promoted) - (1 if rec.unit_restored else 0)
        if new_avail < 0:
            raise UndoError("The returned unit has since been borrowed by someone else.")
        loan = rec.loan
        with self.db.transaction() as c:
            for p in rec.promoted:                                   # undo promotions: loan rows -> waitlist rows
                c.execute("DELETE FROM loans WHERE loan_id=?", (p.loan.loan_id,))
                e = p.entry
                c.execute("INSERT INTO waitlist(wait_id,item_id,borrower_id_no,borrower_name,borrower_role,"
                          "borrower_user,purpose,due_date,queued_at) VALUES (?,?,?,?,?,?,?,?,?)",
                          (e.wait_id, e.item_id, e.borrower_id_no, e.borrower_name, e.borrower_role,
                           e.borrower_user, e.purpose, e.due_date, e.queued_at))
                c.execute("DELETE FROM notifications WHERE note_id=?", (p.note_id,))
            c.execute("UPDATE loans SET returned_at=NULL, return_condition=NULL WHERE loan_id=?", (loan.loan_id,))
            cond = rec.old_condition if (rec.old_condition and item.condition == rec.set_condition) else item.condition
            c.execute("UPDATE items SET qty_total = qty_total + ?, qty_available=?, condition=? WHERE item_id=?",
                      (1 if rec.lost else 0, new_avail, cond, item.item_id))
        # ---- memory
        for p in reversed(rec.promoted):
            self._loan_remove(p.loan.loan_id)
            self._queue_for(item.item_id).enqueue_front(p.entry)    # back to the HEAD: fairness preserved
        item.qty_total += 1 if rec.lost else 0
        item.qty_available = new_avail
        item.condition = cond
        loan.returned_at = loan.return_condition = None
        self._loan_add(loan)
        self._undo.pop()
        audit(actor.username, "UNDO_RETURN", f"loan={loan.loan_id} item={item.item_id}")
        return loan

    # ================================================================== overdue (heap)
    def overdue_loans(self) -> List[Tuple[int, Loan]]:
        """F8: (days_overdue, loan) most overdue first.  heapify O(n) + k * extract_min O(log n)."""
        heap = MinHeap()
        heap.heapify((l.due_date, l) for l in self._loans)           # ISO dates compare correctly as text
        today, today_d, out = self.today(), self._today_fn(), []
        while not heap.is_empty():
            due, loan = heap.peek_min()
            if due >= today:                                          # smallest due date not overdue => none left
                break
            heap.extract_min()
            out.append(((today_d - date.fromisoformat(due)).days, loan))
        return out

    # ================================================================== history / notifications
    def history(self) -> List[Loan]:
        return [Loan(**dict(r)) for r in self.db.conn.execute("SELECT * FROM loans ORDER BY loan_id")]

    def notifications(self, user: User, unseen_only: bool = True) -> List[dict]:
        sql = "SELECT * FROM notifications WHERE username=?" + (" AND seen=0" if unseen_only else "") + " ORDER BY note_id DESC"
        return [dict(r) for r in self.db.conn.execute(sql, (user.username,))]

    def mark_notifications_seen(self, user: User) -> None:
        with self.db.transaction() as c:
            c.execute("UPDATE notifications SET seen=1 WHERE username=?", (user.username,))

    # ================================================================== generated test data
    def generate_test_items(self, actor: User, count: int) -> int:
        """Bulk-insert `count` realistic items in ONE transaction (for the 5,000+ item benchmark)."""
        self._require_admin(actor)
        if not 1 <= count <= 200000:
            raise ValidationError(["Count must be between 1 and 200000."])
        kinds = ["Oscilloscope", "Multimeter", "Soldering Station", "Function Generator", "Power Supply",
                 "Logic Analyzer", "Caliper", "Torque Wrench", "Breadboard Kit", "Arduino Kit", "Thermal Camera",
                 "Spectrum Analyzer", "Hot Air Gun", "Micrometer", "Strain Gauge", "Load Cell", "Drill Set"]
        cats = ["Electronics", "Measurement", "Mechanical", "Power", "Thermal", "Prototyping"]
        base = self._today_fn().isoformat()
        start = self.db.conn.execute("SELECT COALESCE(MAX(item_id),0) FROM items").fetchone()[0]
        rows = [(f"{kinds[(start + i) % len(kinds)]} {start + i + 1:06d}", cats[(start + i) % len(cats)],
                 TEST_MANUFACTURER, f"M-{(start + i) % 977}", f"TG-{start + i + 1:07d}", 1 + (i % 5), 1 + (i % 5),
                 "Good", f"Shelf {chr(65 + i % 8)}{i % 40}", base, "") for i in range(count)]
        t0 = time.perf_counter()
        with self.db.transaction() as c:
            c.executemany("INSERT INTO items(name,category,manufacturer,model,serial_no,qty_total,qty_available,"
                          "condition,location,date_acquired,image_file) VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        for r in self.db.conn.execute("SELECT * FROM items WHERE item_id > ?", (start,)):
            self._index_add(Item(**dict(r)))
        log.info("generated %d test items (SQLite + memory) in %.1f ms", count, (time.perf_counter() - t0) * 1000)
        audit(actor.username, "GENERATE_TEST_DATA", f"count={count}")
        return count

    def purge_test_data(self, actor: User) -> int:
        """Remove generated items that are not on loan."""
        self._require_admin(actor)
        victims = [it for it in self._by_id.values() if it.manufacturer == TEST_MANUFACTURER and it.qty_out == 0]
        with self.db.transaction() as c:
            c.executemany("DELETE FROM items WHERE item_id=?", [(v.item_id,) for v in victims])
        for v in victims:
            self._index_remove(v)
            self._queues.delete(v.item_id)
        audit(actor.username, "PURGE_TEST_DATA", f"count={len(victims)}")
        return len(victims)

    # ================================================================== misc
    @staticmethod
    def _require_admin(user: User) -> None:
        if not user.is_admin:
            raise PermissionDenied("Administrator rights are required for this action.")

    def verify_consistency(self) -> List[str]:
        """Compare memory with SQLite; returns a list of discrepancies (empty = perfectly in sync)."""
        bad: List[str] = []
        c = self.db.conn
        if c.execute("SELECT COUNT(*) FROM items").fetchone()[0] != len(self._by_id):
            bad.append("item count differs")
        for r in c.execute("SELECT item_id,qty_total,qty_available,condition FROM items"):
            it = self._by_id.get(r["item_id"])
            if it is None or (it.qty_total, it.qty_available, it.condition) != (r["qty_total"], r["qty_available"], r["condition"]):
                bad.append(f"item {r['item_id']} differs")
        if c.execute("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL").fetchone()[0] != len(self._loans):
            bad.append("active loan count differs")
        if c.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0] != sum(len(q) for q in self._queues.values()):
            bad.append("waitlist count differs")
        return bad
