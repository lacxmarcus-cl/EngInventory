"""
D9 - Binary Search (implemented from scratch)
=============================================
Serves : fast lookup inside any sorted array (also used by the Trie to find a
         child node among its sorted children, and by the benchmark module).

Complexity table
----------------
| Operation                       | Time     | Space |
|---------------------------------|----------|-------|
| binary_search(arr, target)      | O(log n) | O(1)  |
| lower_bound(arr, target)        | O(log n) | O(1)  |
| upper_bound(arr, target)        | O(log n) | O(1)  |

Precondition: the sequence MUST already be sorted ascending by `key`.
Iterative (not recursive) so there is no recursion-depth risk on large input.
"""
from typing import Any, Callable, Optional, Sequence


def lower_bound(arr: Sequence[Any], target: Any, key: Optional[Callable[[Any], Any]] = None) -> int:
    """Index of the first element >= target (len(arr) if none). O(log n)."""
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = (lo + hi) // 2
        probe = key(arr[mid]) if key else arr[mid]
        if probe < target:
            lo = mid + 1          # answer is strictly to the right of mid
        else:
            hi = mid              # mid itself may still be the answer
    return lo


def upper_bound(arr: Sequence[Any], target: Any, key: Optional[Callable[[Any], Any]] = None) -> int:
    """Index of the first element > target (len(arr) if none). O(log n)."""
    lo, hi = 0, len(arr)
    while lo < hi:
        mid = (lo + hi) // 2
        probe = key(arr[mid]) if key else arr[mid]
        if probe <= target:
            lo = mid + 1
        else:
            hi = mid
    return lo


def binary_search(arr: Sequence[Any], target: Any, key: Optional[Callable[[Any], Any]] = None) -> int:
    """Return an index of `target` in the sorted `arr`, or -1 if absent. O(log n)."""
    idx = lower_bound(arr, target, key)          # leftmost candidate
    if idx < len(arr):
        probe = key(arr[idx]) if key else arr[idx]
        if probe == target:
            return idx
    return -1
#package
