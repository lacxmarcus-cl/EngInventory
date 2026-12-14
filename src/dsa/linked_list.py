"""
D7 - Doubly Linked List implemented from scratch
================================================
Serves : record store of ACTIVE LOANS.  Loans are constantly added (borrow) and
removed from the middle (return); a linked list does both without shifting
elements.  insert returns the node so the caller can keep a hash index
(loan_id -> node) and later call remove_node() in O(1).

Complexity table
----------------
| Operation                | Time | Space |
|--------------------------|------|-------|
| insert_back / insert_front | O(1) | O(1) |
| remove_node(node)        | O(1) | O(1)  |
| remove(predicate)        | O(n) | O(1)  |
| traverse                 | O(n) | O(1)  |
"""
from typing import Any, Callable, Iterator, Optional


class ListNode:
    __slots__ = ("value", "prev", "next")

    def __init__(self, value: Any) -> None:
        self.value = value
        self.prev: Optional["ListNode"] = None
        self.next: Optional["ListNode"] = None


class DoublyLinkedList:
    def __init__(self) -> None:
        self._head: Optional[ListNode] = None
        self._tail: Optional[ListNode] = None
        self._size = 0

    def insert_back(self, value: Any) -> ListNode:
        node = ListNode(value)
        if self._tail is None:
            self._head = self._tail = node
        else:
            node.prev = self._tail
            self._tail.next = node
            self._tail = node
        self._size += 1
        return node

    def insert_front(self, value: Any) -> ListNode:
        node = ListNode(value)
        if self._head is None:
            self._head = self._tail = node
        else:
            node.next = self._head
            self._head.prev = node
            self._head = node
        self._size += 1
        return node

    insert = insert_back

    def remove_node(self, node: ListNode) -> None:
        """Unlink a node we already hold a reference to. O(1)."""
        if node.prev is None and node.next is None and node is not self._head:
            raise ValueError("node does not belong to this list")
        if node.prev is not None:
            node.prev.next = node.next
        else:
            self._head = node.next
        if node.next is not None:
            node.next.prev = node.prev
        else:
            self._tail = node.prev
        node.prev = node.next = None
        self._size -= 1

    def remove(self, predicate: Callable[[Any], bool]) -> bool:
        """Remove the first value matching predicate. O(n)."""
        node = self._head
        while node is not None:
            if predicate(node.value):
                self.remove_node(node)
                return True
            node = node.next
        return False

    def traverse(self) -> Iterator[Any]:
        node = self._head
        while node is not None:
            nxt = node.next          # read first so the caller may remove while iterating
            yield node.value
            node = nxt

    __iter__ = traverse

    def clear(self) -> None:
        self._head = self._tail = None
        self._size = 0

    def __len__(self) -> int:
        return self._size
#package
