"""
D3 - Trie (prefix tree) implemented from scratch
================================================
Serves : prefix autocomplete / live "name starts with ..." search.
Each stored word carries a list of payloads (item IDs), because several items
may share the same name.  Children of a node are kept as a SORTED list of
(char, node) pairs and located with our own binary search (D9), so no dict is
used.  Alphabet is therefore unlimited (any Unicode character works).

Complexity table (m = length of word/prefix, s = alphabet size actually used
at a node, k = number of results returned)
-------------------------------------------------------------------------
| Operation              | Time                   | Space              |
|------------------------|------------------------|--------------------|
| insert(word, payload)  | O(m log s)  (+O(s) shift) | O(m) new nodes  |
| search_prefix(p, limit)| O(m log s + k * len)   | O(k)               |
| contains(word)         | O(m log s)             | O(1)               |
| remove(word, payload)  | O(m log s)             | O(1)               |
Independent of how many words (n) are stored -> faster than scanning n names.
"""
from typing import Any, List, Optional, Tuple

from .binary_search import lower_bound


class _TrieNode:
    __slots__ = ("children", "payloads", "word")

    def __init__(self) -> None:
        self.children: List[Tuple[str, "_TrieNode"]] = []   # sorted by char
        self.payloads: List[Any] = []                        # non-empty => a word ends here
        self.word: Optional[str] = None                      # original word stored at terminal node


class Trie:
    """Case-insensitive prefix tree (words are lower-cased internally)."""

    def __init__(self) -> None:
        self._root = _TrieNode()
        self._word_count = 0

    @staticmethod
    def _norm(text: str) -> str:
        if not isinstance(text, str):
            raise TypeError("Trie only stores strings")
        return text.strip().lower()

    @staticmethod
    def _child(node: _TrieNode, ch: str) -> Optional[_TrieNode]:
        """Binary search the sorted child list for `ch`. O(log s)."""
        i = lower_bound(node.children, ch, key=lambda pair: pair[0])
        if i < len(node.children) and node.children[i][0] == ch:
            return node.children[i][1]
        return None

    def insert(self, word: str, payload: Any = None) -> None:
        """Add word -> payload. Empty words are rejected."""
        w = self._norm(word)
        if not w:
            raise ValueError("cannot insert an empty word")
        node = self._root
        for ch in w:
            nxt = self._child(node, ch)
            if nxt is None:
                nxt = _TrieNode()
                i = lower_bound(node.children, ch, key=lambda pair: pair[0])
                node.children.insert(i, (ch, nxt))           # keep children sorted
            node = nxt
        if not node.payloads:
            self._word_count += 1
        if payload not in node.payloads:                     # idempotent
            node.payloads.append(payload)
        node.word = word.strip()

    def contains(self, word: str) -> bool:
        node = self._walk(self._norm(word))
        return node is not None and bool(node.payloads)

    def _walk(self, text: str) -> Optional[_TrieNode]:
        node: Optional[_TrieNode] = self._root
        for ch in text:
            node = self._child(node, ch)
            if node is None:
                return None
        return node

    def search_prefix(self, prefix: str, limit: Optional[int] = None) -> List[Tuple[str, Any]]:
        """Return up to `limit` (word, payload) pairs, alphabetical. Empty prefix = everything."""
        start = self._walk(self._norm(prefix)) if prefix is not None else None
        out: List[Tuple[str, Any]] = []
        if start is None or (limit is not None and limit <= 0):
            return out
        stack = [start]                                      # iterative DFS (no recursion limit)
        while stack:
            node = stack.pop()
            for p in node.payloads:
                out.append((node.word or "", p))
                if limit is not None and len(out) >= limit:
                    return out
            for _, child in reversed(node.children):         # reversed => alphabetical pop order
                stack.append(child)
        return out

    def remove(self, word: str, payload: Any = None) -> bool:
        """Remove one payload (and the word if no payload remains); prune dead branches."""
        w = self._norm(word)
        path: List[Tuple[_TrieNode, str]] = []
        node = self._root
        for ch in w:
            nxt = self._child(node, ch)
            if nxt is None:
                return False
            path.append((node, ch))
            node = nxt
        if payload not in node.payloads:
            return False
        node.payloads.remove(payload)
        if node.payloads:
            return True
        node.word = None
        self._word_count -= 1
        # prune childless, payload-less nodes from the bottom up
        while path and not node.children and not node.payloads:
            parent, ch = path.pop()
            i = lower_bound(parent.children, ch, key=lambda pair: pair[0])
            del parent.children[i]
            node = parent
        return True

    def clear(self) -> None:
        self._root = _TrieNode()
        self._word_count = 0

    def __len__(self) -> int:
        return self._word_count
#package
