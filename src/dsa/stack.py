"""
D5 - Stack (LIFO) implemented from scratch
==========================================
Serves : "Undo last return" (F9).  A Python list is used only as the backing array.

Complexity table
----------------
| Operation        | Time          | Space |
|------------------|---------------|-------|
| push             | O(1) amortised| O(1)  |
| pop              | O(1)          | O(1)  |
| peek / is_empty  | O(1)          | O(1)  |
"""
from typing import Any, List


class Stack:
    def __init__(self) -> None:
        self._data: List[Any] = []

    def push(self, value: Any) -> None:
        self._data.append(value)

    def pop(self) -> Any:
        """Remove and return the newest element. Raises IndexError if empty."""
        if not self._data:
            raise IndexError("pop from an empty stack")
        return self._data.pop()

    def peek(self) -> Any:
        if not self._data:
            raise IndexError("peek at an empty stack")
        return self._data[-1]

    def is_empty(self) -> bool:
        return not self._data

    def clear(self) -> None:
        self._data.clear()

    def __len__(self) -> int:
        return len(self._data)
#package
