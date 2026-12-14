"""
D6 - Binary Min-Heap implemented from scratch
=============================================
Serves : overdue dashboard - the loan with the EARLIEST due date (= most
         overdue) must come out first.  Array-backed complete binary tree.
Ties are broken by insertion order, so equal priorities come out FIFO (stable).

Complexity table
----------------
| Operation     | Time     | Space |
|---------------|----------|-------|
| insert        | O(log n) | O(1)  |
| extract_min   | O(log n) | O(1)  |
| peek_min      | O(1)     | O(1)  |
| heapify (bulk)| O(n)     | O(n)  |
"""
from typing import Any, Iterable, List, Tuple


class MinHeap:
    def __init__(self) -> None:
        # each entry: (priority, sequence_number, payload)
        self._a: List[Tuple[Any, int, Any]] = []
        self._seq = 0

    def insert(self, priority: Any, payload: Any = None) -> None:
        self._a.append((priority, self._seq, payload))
        self._seq += 1
        self._sift_up(len(self._a) - 1)

    def peek_min(self) -> Tuple[Any, Any]:
        if not self._a:
            raise IndexError("peek at an empty heap")
        return self._a[0][0], self._a[0][2]

    def extract_min(self) -> Tuple[Any, Any]:
        """Remove and return (priority, payload) of the smallest priority."""
        if not self._a:
            raise IndexError("extract from an empty heap")
        top = self._a[0]
        last = self._a.pop()
        if self._a:
            self._a[0] = last                    # move last leaf to the root ...
            self._sift_down(0)                   # ... and let it sink
        return top[0], top[2]

    def heapify(self, pairs: Iterable[Tuple[Any, Any]]) -> None:
        """Replace contents with (priority, payload) pairs in O(n) (Floyd's build-heap)."""
        self._a = []
        for pr, pl in pairs:
            self._a.append((pr, self._seq, pl))
            self._seq += 1
        for i in range(len(self._a) // 2 - 1, -1, -1):   # last internal node down to root
            self._sift_down(i)

    def _less(self, i: int, j: int) -> bool:
        a, b = self._a[i], self._a[j]
        return (a[0], a[1]) < (b[0], b[1])

    def _sift_up(self, i: int) -> None:
        while i > 0:
            parent = (i - 1) // 2
            if self._less(i, parent):
                self._a[i], self._a[parent] = self._a[parent], self._a[i]
                i = parent
            else:
                break

    def _sift_down(self, i: int) -> None:
        n = len(self._a)
        while True:
            smallest, l, r = i, 2 * i + 1, 2 * i + 2
            if l < n and self._less(l, smallest):
                smallest = l
            if r < n and self._less(r, smallest):
                smallest = r
            if smallest == i:
                return
            self._a[i], self._a[smallest] = self._a[smallest], self._a[i]
            i = smallest

    def is_empty(self) -> bool:
        return not self._a

    def __len__(self) -> int:
        return len(self._a)
#package
