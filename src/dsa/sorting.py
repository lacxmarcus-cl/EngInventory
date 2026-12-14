"""
D8 - Merge Sort (stable) implemented from scratch
=================================================
Serves : sorting the CSV/PDF report exports (history by date, inventory by
         name/category).  Stability matters: sorting by category AFTER name keeps
         names alphabetical inside each category.

Complexity table
----------------
| Case              | Time       | Space |
|-------------------|------------|-------|
| best/avg/worst    | O(n log n) | O(n)  |
Stable: equal keys keep their original relative order (also when reverse=True).
"""
from typing import Any, Callable, List, Optional, Sequence


def merge_sort(data: Sequence[Any], key: Optional[Callable[[Any], Any]] = None,
               reverse: bool = False) -> List[Any]:
    """Return a NEW sorted list; the input is not modified."""
    items = list(data)
    if len(items) < 2:
        return items
    keys = [key(x) if key else x for x in items]
    order = list(range(len(items)))               # sort indices, then map back (computes key once)
    buf = order[:]
    _sort(order, buf, keys, 0, len(order), reverse)
    return [items[i] for i in order]


def _sort(a: List[int], buf: List[int], keys: List[Any], lo: int, hi: int, rev: bool) -> None:
    if hi - lo < 2:
        return
    mid = (lo + hi) // 2
    _sort(a, buf, keys, lo, mid, rev)
    _sort(a, buf, keys, mid, hi, rev)
    i, j, k = lo, mid, lo
    while i < mid and j < hi:
        left, right = keys[a[i]], keys[a[j]]
        # take from the left run on ties -> stability
        take_left = (left >= right) if rev else (left <= right)
        if take_left:
            buf[k] = a[i]
            i += 1
        else:
            buf[k] = a[j]
            j += 1
        k += 1
    while i < mid:
        buf[k] = a[i]; i += 1; k += 1
    while j < hi:
        buf[k] = a[j]; j += 1; k += 1
    a[lo:hi] = buf[lo:hi]
#package
