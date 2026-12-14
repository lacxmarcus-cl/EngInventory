"""Hand-written data structures & algorithms (D1-D9). No dict/heapq/deque/bisect used for core logic."""
from .avl_tree import AVLTree
from .binary_search import binary_search, lower_bound, upper_bound
from .fifo_queue import FIFOQueue
from .hash_table import HashTable
from .linked_list import DoublyLinkedList, ListNode
from .min_heap import MinHeap
from .sorting import merge_sort
from .stack import Stack
from .trie import Trie

__all__ = ["AVLTree", "binary_search", "lower_bound", "upper_bound", "FIFOQueue", "HashTable",
           "DoublyLinkedList", "ListNode", "MinHeap", "merge_sort", "Stack", "Trie"]
#package
