"""
D4 - FIFO Queue (singly linked list with head & tail) implemented from scratch
==============================================================================
Serves : first-come-first-served waitlist for each item that has no stock.

Complexity table
----------------
| Operation                  | Time | Space |
|----------------------------|------|-------|
| enqueue (add at tail)      | O(1) | O(1)  |
| dequeue (remove at head)   | O(1) | O(1)  |
| front / is_empty / len     | O(1) | O(1)  |
| enqueue_front (undo only)  | O(1) | O(1)  |
| remove_where / to_list     | O(n) | O(n)  |
Trade-off: perfectly fair, but NOT searchable - finding a given borrower is O(n).
"""
from typing import Any, Callable, List, Optional


class _QNode:
    __slots__ = ("value", "next")

    def __init__(self, value: Any) -> None:
        self.value, self.next = value, None


class FIFOQueue:
    def __init__(self) -> None:
        self._head: Optional[_QNode] = None
        self._tail: Optional[_QNode] = None
        self._size = 0

    def enqueue(self, value: Any) -> None:
        node = _QNode(value)
        if self._tail is None:
            self._head = self._tail = node
        else:
            self._tail.next = node
            self._tail = node
        self._size += 1

    def dequeue(self) -> Any:
        """Remove and return the oldest element. Raises IndexError if empty."""
        if self._head is None:
            raise IndexError("dequeue from an empty queue")
        node = self._head
        self._head = node.next
        if self._head is None:
            self._tail = None
        self._size -= 1
        return node.value

    def front(self) -> Any:
        if self._head is None:
            raise IndexError("front of an empty queue")
        return self._head.value

    def enqueue_front(self, value: Any) -> None:
        """Put a value back at the HEAD. Only used to undo a dequeue (keeps fairness)."""
        node = _QNode(value)
        node.next = self._head
        self._head = node
        if self._tail is None:
            self._tail = node
        self._size += 1

    def is_empty(self) -> bool:
        return self._size == 0

    def remove_where(self, predicate: Callable[[Any], bool]) -> int:
        """Remove every element matching predicate (e.g. cancel a reservation). O(n)."""
        removed, prev, node = 0, None, self._head
        while node is not None:
            nxt = node.next
            if predicate(node.value):
                if prev is None:
                    self._head = nxt
                else:
                    prev.next = nxt
                if node is self._tail:
                    self._tail = prev
                self._size -= 1
                removed += 1
            else:
                prev = node
            node = nxt
        return removed

    def to_list(self) -> List[Any]:
        out, node = [], self._head
        while node is not None:
            out.append(node.value)
            node = node.next
        return out

    def __len__(self) -> int:
        return self._size

    def __iter__(self):
        node = self._head
        while node is not None:
            yield node.value
            node = node.next
#package
