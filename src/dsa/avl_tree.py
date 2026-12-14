"""
D2 - AVL Tree (self-balancing BST) implemented from scratch
===========================================================
Serves : sorted browse listing (A-Z / by category) and range queries
         (e.g. "all items of category X").

Complexity table (h = height <= 1.44 * log2(n+2) because the tree stays balanced)
-----------------------------------------------------------------------------
| Operation            | Time     | Space |
|----------------------|----------|-------|
| insert               | O(log n) | O(log n) recursion |
| delete               | O(log n) | O(log n) recursion |
| search               | O(log n) | O(1)  |
| in_order_traversal   | O(n)     | O(log n) explicit stack |
| range_query(lo, hi)  | O(log n + k)  (k = results)  | O(log n) |
| rotation (L or R)    | O(1)     | O(1)  |

Trade-off: stays O(log n) ONLY because every insert/delete re-checks balance
factors and rotates.  Without rotations, sorted input would degrade it to a
linked list (O(n)).  `rotation_log` records each rotation so the app can SHOW one.
"""
from typing import Any, Iterator, List, Optional, Tuple


class _AVLNode:
    __slots__ = ("key", "value", "left", "right", "height")

    def __init__(self, key: Any, value: Any) -> None:
        self.key, self.value = key, value
        self.left: Optional["_AVLNode"] = None
        self.right: Optional["_AVLNode"] = None
        self.height = 1


def _h(n: Optional[_AVLNode]) -> int:
    return n.height if n else 0


def _update(n: _AVLNode) -> None:
    n.height = 1 + max(_h(n.left), _h(n.right))


def _balance(n: Optional[_AVLNode]) -> int:
    """Balance factor = height(left) - height(right); legal range is -1..+1."""
    return _h(n.left) - _h(n.right) if n else 0


class AVLTree:
    """Ordered map. Keys must be mutually comparable (e.g. tuples)."""

    def __init__(self, log_rotations: bool = False) -> None:
        self._root: Optional[_AVLNode] = None
        self._size = 0
        self.rotation_count = 0
        self._log_rotations = log_rotations          # keep text log only when asked (saves time)
        self.rotation_log: List[str] = []

    # ------------------------------------------------------------ rotations
    def _note(self, text: str) -> None:
        self.rotation_count += 1
        if self._log_rotations:
            self.rotation_log.append(text)

    def _rotate_right(self, y: _AVLNode) -> _AVLNode:
        """      y              x
                / \\            / \\
               x   C   ->     A   y
              / \\                / \\
             A   B              B   C        """
        x = y.left
        assert x is not None
        self._note(f"right-rotate at {y.key!r} (new subtree root {x.key!r})")
        y.left, x.right = x.right, y
        _update(y)
        _update(x)
        return x

    def _rotate_left(self, x: _AVLNode) -> _AVLNode:
        """Mirror image of _rotate_right."""
        y = x.right
        assert y is not None
        self._note(f"left-rotate at {x.key!r} (new subtree root {y.key!r})")
        x.right, y.left = y.left, x
        _update(x)
        _update(y)
        return y

    def _rebalance(self, n: _AVLNode) -> _AVLNode:
        """Restore |balance| <= 1 at n using one of the four classic cases."""
        _update(n)
        b = _balance(n)
        if b > 1:                                     # left-heavy
            if _balance(n.left) < 0:                  # Left-Right case
                n.left = self._rotate_left(n.left)
            return self._rotate_right(n)              # Left-Left case
        if b < -1:                                    # right-heavy
            if _balance(n.right) > 0:                 # Right-Left case
                n.right = self._rotate_right(n.right)
            return self._rotate_left(n)               # Right-Right case
        return n

    # ------------------------------------------------------------ insert
    def insert(self, key: Any, value: Any = None) -> bool:
        """Insert (or replace value of) key. True if new. O(log n)."""
        added = [False]
        self._root = self._insert(self._root, key, value, added)
        if added[0]:
            self._size += 1
        return added[0]

    def _insert(self, n: Optional[_AVLNode], key: Any, value: Any, added: list) -> _AVLNode:
        if n is None:
            added[0] = True
            return _AVLNode(key, value)
        if key < n.key:
            n.left = self._insert(n.left, key, value, added)
        elif key > n.key:
            n.right = self._insert(n.right, key, value, added)
        else:
            n.value = value                           # duplicate key -> overwrite
            return n
        return self._rebalance(n)

    # ------------------------------------------------------------ delete
    def delete(self, key: Any) -> bool:
        """Remove key; True if it was present. O(log n)."""
        removed = [False]
        self._root = self._delete(self._root, key, removed)
        if removed[0]:
            self._size -= 1
        return removed[0]

    def _delete(self, n: Optional[_AVLNode], key: Any, removed: list) -> Optional[_AVLNode]:
        if n is None:
            return None
        if key < n.key:
            n.left = self._delete(n.left, key, removed)
        elif key > n.key:
            n.right = self._delete(n.right, key, removed)
        else:
            removed[0] = True
            if n.left is None:
                return n.right                        # 0 or 1 child -> splice out
            if n.right is None:
                return n.left
            succ = n.right                            # 2 children -> in-order successor
            while succ.left is not None:
                succ = succ.left
            n.key, n.value = succ.key, succ.value
            dummy = [False]
            n.right = self._delete(n.right, succ.key, dummy)
        return self._rebalance(n)

    # ------------------------------------------------------------ queries
    def search(self, key: Any, default: Any = None) -> Any:
        """Value for key or default. O(log n)."""
        n = self._root
        while n is not None:
            if key < n.key:
                n = n.left
            elif key > n.key:
                n = n.right
            else:
                return n.value
        return default

    def contains(self, key: Any) -> bool:
        n = self._root
        while n is not None:
            if key < n.key:
                n = n.left
            elif key > n.key:
                n = n.right
            else:
                return True
        return False

    def in_order_traversal(self) -> Iterator[Tuple[Any, Any]]:
        """Yield (key, value) ascending. Iterative -> no recursion limit. O(n)."""
        stack: List[_AVLNode] = []
        n = self._root
        while stack or n is not None:
            while n is not None:
                stack.append(n)
                n = n.left
            n = stack.pop()
            yield n.key, n.value
            n = n.right

    def range_query(self, lo: Any, hi: Any) -> Iterator[Tuple[Any, Any]]:
        """Yield items with lo <= key <= hi ascending, pruning whole subtrees. O(log n + k)."""
        stack: List[_AVLNode] = []
        n = self._root
        while stack or n is not None:
            while n is not None:
                if n.key < lo:                        # whole left subtree is < lo -> skip it
                    n = n.right
                else:
                    stack.append(n)
                    n = n.left
            if not stack:
                break
            n = stack.pop()
            if n.key > hi:
                return                                # everything after is larger -> stop early
            yield n.key, n.value
            n = n.right

    def min_key(self) -> Any:
        n = self._root
        if n is None:
            raise ValueError("tree is empty")
        while n.left is not None:
            n = n.left
        return n.key

    def height(self) -> int:
        return _h(self._root)

    def is_balanced(self) -> bool:
        """Verify AVL invariant everywhere (used by tests). O(n)."""
        def ok(n: Optional[_AVLNode]) -> bool:
            return n is None or (abs(_balance(n)) <= 1 and ok(n.left) and ok(n.right))
        return ok(self._root)

    def clear(self) -> None:
        self._root, self._size = None, 0

    def __len__(self) -> int:
        return self._size

    def __contains__(self, key: Any) -> bool:
        return self.contains(key)

    def to_text(self) -> str:
        """Sideways ASCII picture of the tree (root at left) - used in the Performance Lab."""
        lines: List[str] = []

        def walk(n: Optional[_AVLNode], depth: int) -> None:
            if n is None:
                return
            walk(n.right, depth + 1)
            lines.append("    " * depth + f"{n.key!r} (h={n.height})")
            walk(n.left, depth + 1)
        walk(self._root, 0)
        return "\n".join(lines)
#package
