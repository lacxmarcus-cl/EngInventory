"""
D1 - Hash Table with separate chaining (implemented from scratch)
=================================================================
Serves : Item lookup by Item ID / serial number, loan_id -> list-node index,
         item_id -> waitlist queue.  A built-in Python list is used ONLY as the
         bucket array (allowed scaffolding); no dict / set is used for the logic.

Complexity table (n = stored keys, load factor kept <= 0.75)
------------------------------------------------------------
| Operation        | Average | Worst (all keys collide) | Space |
|------------------|---------|--------------------------|-------|
| insert / put     | O(1)*   | O(n)                     | O(n)  |
| get              | O(1)    | O(n)                     | O(1)  |
| delete           | O(1)    | O(n)                     | O(1)  |
| contains         | O(1)    | O(n)                     | O(1)  |
| resize (rehash)  | O(n) but amortised O(1) per insert       | O(n)  |
(* amortised, because of occasional resize)

Trade-off: keys are NOT ordered -> sorted listing is delegated to the AVL tree.
Supported key types: int, str, bytes, tuple of those (anything else -> TypeError).
"""
from typing import Any, Iterator, List, Optional, Tuple

_MISSING = object()  # sentinel so that None can be a legitimate stored value


class _Node:
    """One link of a bucket chain."""
    __slots__ = ("key", "value", "next")

    def __init__(self, key: Any, value: Any, nxt: "Optional[_Node]" = None) -> None:
        self.key, self.value, self.next = key, value, nxt


class HashTable:
    """Hash table using separate chaining and a power-of-two bucket array."""

    _INITIAL_CAPACITY = 16
    _MAX_LOAD = 0.75

    def __init__(self, capacity: int = _INITIAL_CAPACITY) -> None:
        if not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        cap = 1
        while cap < capacity:          # round up to a power of two -> cheap masking
            cap <<= 1
        self._buckets: List[Optional[_Node]] = [None] * cap
        self._size = 0

    # ------------------------------------------------------------ hashing
    @staticmethod
    def _hash(key: Any) -> int:
        """Our own hash: FNV-1a for text/bytes, Knuth multiplicative for ints."""
        if isinstance(key, bool):
            raise TypeError("bool is not a supported key type")
        if isinstance(key, int):
            return (key * 2654435761) & 0xFFFFFFFFFFFFFFFF
        if isinstance(key, (str, bytes)):
            data = key.encode("utf-8") if isinstance(key, str) else key
            h = 0xCBF29CE484222325                       # FNV offset basis (64-bit)
            for byte in data:
                h ^= byte
                h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF   # FNV prime
            return h
        if isinstance(key, tuple):
            h = 17
            for part in key:                              # combine element hashes
                h = (h * 31 + HashTable._hash(part)) & 0xFFFFFFFFFFFFFFFF
            return h
        raise TypeError(f"unsupported key type: {type(key).__name__}")

    def _index(self, key: Any) -> int:
        h = self._hash(key)
        h ^= h >> 17                                      # spread high bits into low bits
        return h & (len(self._buckets) - 1)

    # ------------------------------------------------------------ core API
    def insert(self, key: Any, value: Any) -> bool:
        """Insert or overwrite. Returns True if the key is new. Amortised O(1)."""
        idx = self._index(key)
        node = self._buckets[idx]
        while node is not None:
            if node.key == key:
                node.value = value                        # overwrite existing key
                return False
            node = node.next
        self._buckets[idx] = _Node(key, value, self._buckets[idx])   # push on chain head
        self._size += 1
        if self._size / len(self._buckets) > self._MAX_LOAD:
            self._resize(len(self._buckets) * 2)
        return True

    put = insert  # friendly alias

    def get(self, key: Any, default: Any = None) -> Any:
        """Value for key or `default`. O(1) average."""
        node = self._buckets[self._index(key)]
        while node is not None:
            if node.key == key:
                return node.value
            node = node.next
        return default

    def contains(self, key: Any) -> bool:
        """True if key is stored. O(1) average."""
        return self.get(key, _MISSING) is not _MISSING

    def delete(self, key: Any) -> bool:
        """Remove key. Returns True if it existed. O(1) average."""
        idx = self._index(key)
        prev, node = None, self._buckets[idx]
        while node is not None:
            if node.key == key:
                if prev is None:
                    self._buckets[idx] = node.next        # removing the chain head
                else:
                    prev.next = node.next                 # bypass the node
                self._size -= 1
                return True
            prev, node = node, node.next
        return False

    # ------------------------------------------------------------ helpers
    def _resize(self, new_cap: int) -> None:
        """Rehash every node into a bigger array. O(n)."""
        old = self._buckets
        self._buckets = [None] * new_cap
        for head in old:
            node = head
            while node is not None:
                nxt = node.next
                idx = self._index(node.key)
                node.next = self._buckets[idx]
                self._buckets[idx] = node
                node = nxt

    def items(self) -> Iterator[Tuple[Any, Any]]:
        """Iterate (key, value) pairs in arbitrary order. O(capacity + n)."""
        for head in self._buckets:
            node = head
            while node is not None:
                yield node.key, node.value
                node = node.next

    def keys(self) -> Iterator[Any]:
        for k, _ in self.items():
            yield k

    def values(self) -> Iterator[Any]:
        for _, v in self.items():
            yield v

    def clear(self) -> None:
        self._buckets = [None] * self._INITIAL_CAPACITY
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def __contains__(self, key: Any) -> bool:
        return self.contains(key)

    def __getitem__(self, key: Any) -> Any:
        v = self.get(key, _MISSING)
        if v is _MISSING:
            raise KeyError(key)
        return v

    def __setitem__(self, key: Any, value: Any) -> None:
        self.insert(key, value)
#package
