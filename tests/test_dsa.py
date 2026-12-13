"""Unit tests for D1-D9 (>= 5 assertions each: normal, boundary and error cases). Run: python -m unittest -v"""
import random
import unittest

from src.dsa import (AVLTree, DoublyLinkedList, FIFOQueue, HashTable, MinHeap, Stack, Trie,
                     binary_search, lower_bound, merge_sort, upper_bound)


class TestHashTable(unittest.TestCase):
    def test_insert_get_contains_delete(self):
        h = HashTable()
        self.assertTrue(h.insert(1, "a"))
        self.assertFalse(h.insert(1, "b"))              # overwrite -> not new
        self.assertEqual(h.get(1), "b")
        self.assertTrue(h.contains(1))
        self.assertTrue(h.delete(1))
        self.assertFalse(h.delete(1))                   # second delete -> False
        self.assertIsNone(h.get(1))

    def test_resize_keeps_everything(self):
        h = HashTable(1)
        for i in range(5000):
            h.insert(i, i * 2)
        self.assertEqual(len(h), 5000)
        self.assertTrue(all(h.get(i) == i * 2 for i in range(5000)))

    def test_string_keys_and_collisions(self):
        h = HashTable(1)                                # tiny table -> forced collisions
        for w in ["a", "b", "c", "d", "e"]:
            h.insert(w, w.upper())
        self.assertEqual([h.get(w) for w in "abcde"], list("ABCDE"))

    def test_errors(self):
        h = HashTable()
        with self.assertRaises(TypeError):
            h.insert([1], 1)                            # unhashable/unsupported
        with self.assertRaises(KeyError):
            h[99]
        with self.assertRaises(ValueError):
            HashTable(0)
        h.insert("x", None)                             # None is a legal value
        self.assertTrue(h.contains("x"))


class TestAVL(unittest.TestCase):
    def test_sorted_input_stays_balanced(self):
        t = AVLTree()
        for i in range(1, 1025):
            t.insert(i, i)                              # worst case for a plain BST
        self.assertTrue(t.is_balanced())
        self.assertLessEqual(t.height(), 11)            # ~log2(1024)+1
        self.assertEqual([k for k, _ in t.in_order_traversal()], list(range(1, 1025)))

    def test_rotations_logged(self):
        t = AVLTree(log_rotations=True)
        for k in (10, 20, 30):
            t.insert(k)
        self.assertEqual(t.rotation_count, 1)
        self.assertIn("left-rotate", t.rotation_log[0])

    def test_delete_and_range(self):
        t = AVLTree()
        for k in range(100):
            t.insert(k, k)
        for k in range(0, 100, 2):
            self.assertTrue(t.delete(k))
        self.assertFalse(t.delete(0))
        self.assertTrue(t.is_balanced())
        self.assertEqual([k for k, _ in t.range_query(10, 20)], [11, 13, 15, 17, 19])
        self.assertEqual(len(t), 50)

    def test_duplicate_and_empty(self):
        t = AVLTree()
        self.assertEqual(list(t.in_order_traversal()), [])
        self.assertTrue(t.insert("a", 1))
        self.assertFalse(t.insert("a", 2))              # replace, size unchanged
        self.assertEqual(t.search("a"), 2)
        with self.assertRaises(ValueError):
            AVLTree().min_key()

    def test_random_against_sorted(self):
        rnd = random.Random(1)
        keys = rnd.sample(range(10000), 2000)
        t = AVLTree()
        for k in keys:
            t.insert(k)
        for k in keys[:700]:
            t.delete(k)
        self.assertEqual([k for k, _ in t.in_order_traversal()], sorted(keys[700:]))
        self.assertTrue(t.is_balanced())


class TestTrie(unittest.TestCase):
    def setUp(self):
        self.t = Trie()
        for i, w in enumerate(["Oscilloscope", "Oscillator", "Multimeter", "Oscilloscope"]):
            self.t.insert(w, i)

    def test_prefix_search(self):
        res = self.t.search_prefix("osc")
        self.assertEqual([p for _, p in res], [1, 0, 3])        # alphabetical, shared name keeps both ids
        self.assertEqual(self.t.search_prefix("zzz"), [])

    def test_limit_and_empty_prefix(self):
        self.assertEqual(len(self.t.search_prefix("", limit=2)), 2)
        self.assertEqual(len(self.t.search_prefix("")), 4)
        self.assertEqual(self.t.search_prefix("osc", limit=0), [])

    def test_remove_and_prune(self):
        self.assertTrue(self.t.remove("Multimeter", 2))
        self.assertFalse(self.t.remove("Multimeter", 2))
        self.assertEqual(self.t.search_prefix("mul"), [])
        self.assertTrue(self.t.remove("Oscilloscope", 0))
        self.assertTrue(self.t.contains("oscilloscope"))        # id 3 still there

    def test_errors_and_case(self):
        with self.assertRaises(ValueError):
            self.t.insert("   ", 9)
        with self.assertRaises(TypeError):
            self.t.insert(5, 9)
        self.assertTrue(self.t.contains("MULTIMETER"))

    def test_unicode(self):
        self.t.insert("Ωmeter", 7)
        self.assertEqual(self.t.search_prefix("ωm")[0][1], 7)


class TestQueue(unittest.TestCase):
    def test_fifo(self):
        q = FIFOQueue()
        for x in "abc":
            q.enqueue(x)
        self.assertEqual(q.front(), "a")
        self.assertEqual([q.dequeue() for _ in range(3)], list("abc"))
        self.assertTrue(q.is_empty())

    def test_empty_errors(self):
        q = FIFOQueue()
        with self.assertRaises(IndexError):
            q.dequeue()
        with self.assertRaises(IndexError):
            q.front()

    def test_reuse_after_empty_and_front_insert(self):
        q = FIFOQueue()
        q.enqueue(1); q.dequeue(); q.enqueue(2)
        q.enqueue_front(1)
        self.assertEqual(q.to_list(), [1, 2])
        self.assertEqual(len(q), 2)

    def test_remove_where(self):
        q = FIFOQueue()
        for i in range(6):
            q.enqueue(i)
        self.assertEqual(q.remove_where(lambda v: v % 2 == 0), 3)
        self.assertEqual(q.to_list(), [1, 3, 5])
        q.enqueue(7)                                    # tail pointer must still be valid
        self.assertEqual(q.to_list(), [1, 3, 5, 7])


class TestStack(unittest.TestCase):
    def test_lifo(self):
        s = Stack()
        s.push(1); s.push(2)
        self.assertEqual(s.peek(), 2)
        self.assertEqual(s.pop(), 2)
        self.assertEqual(s.pop(), 1)
        self.assertTrue(s.is_empty())

    def test_errors_and_clear(self):
        s = Stack()
        with self.assertRaises(IndexError):
            s.pop()
        with self.assertRaises(IndexError):
            s.peek()
        s.push(1); s.clear()
        self.assertEqual(len(s), 0)


class TestHeap(unittest.TestCase):
    def test_sorted_extraction(self):
        h = MinHeap()
        data = random.Random(2).sample(range(1000), 300)
        for d in data:
            h.insert(d, d)
        self.assertEqual([h.extract_min()[0] for _ in range(300)], sorted(data))

    def test_heapify_and_ties_fifo(self):
        h = MinHeap()
        h.heapify([(5, "x"), (1, "first"), (1, "second"), (3, "y")])
        self.assertEqual(h.peek_min(), (1, "first"))
        self.assertEqual([h.extract_min()[1] for _ in range(4)], ["first", "second", "y", "x"])

    def test_empty_errors(self):
        h = MinHeap()
        with self.assertRaises(IndexError):
            h.extract_min()
        with self.assertRaises(IndexError):
            h.peek_min()
        h.heapify([])
        self.assertTrue(h.is_empty())

    def test_string_dates(self):
        h = MinHeap()
        for d in ["2026-05-01", "2026-01-15", "2026-03-09"]:
            h.insert(d, d)
        self.assertEqual(h.extract_min()[0], "2026-01-15")


class TestLinkedList(unittest.TestCase):
    def test_insert_traverse(self):
        l = DoublyLinkedList()
        l.insert_back(2); l.insert_back(3); l.insert_front(1)
        self.assertEqual(list(l), [1, 2, 3])
        self.assertEqual(len(l), 3)

    def test_remove_node_everywhere(self):
        l = DoublyLinkedList()
        a, b, c = l.insert_back("a"), l.insert_back("b"), l.insert_back("c")
        l.remove_node(b)
        self.assertEqual(list(l), ["a", "c"])
        l.remove_node(a)
        self.assertEqual(list(l), ["c"])
        l.remove_node(c)
        self.assertEqual(len(l), 0)
        self.assertEqual(list(l), [])

    def test_remove_predicate(self):
        l = DoublyLinkedList()
        for i in range(5):
            l.insert_back(i)
        self.assertTrue(l.remove(lambda v: v == 3))
        self.assertFalse(l.remove(lambda v: v == 99))
        self.assertEqual(list(l), [0, 1, 2, 4])

    def test_remove_while_iterating(self):
        l = DoublyLinkedList()
        nodes = [l.insert_back(i) for i in range(4)]
        for n in nodes:
            l.remove_node(n)
        self.assertEqual(len(l), 0)

    def test_foreign_node_rejected(self):
        a, b = DoublyLinkedList(), DoublyLinkedList()
        a.insert_back(1)
        n = b.insert_back(2); b.remove_node(n)
        with self.assertRaises(ValueError):
            a.remove_node(n)


class TestSortAndSearch(unittest.TestCase):
    def test_matches_builtin(self):
        data = random.Random(3).sample(range(5000), 1000)
        self.assertEqual(merge_sort(data), sorted(data))
        self.assertEqual(merge_sort(data, reverse=True), sorted(data, reverse=True))

    def test_stable(self):
        recs = [("b", 1), ("a", 1), ("c", 0), ("d", 1), ("e", 0)]
        # ascending: key 0 -> c, e (original order); key 1 -> b, a, d (original order)
        self.assertEqual([r[0] for r in merge_sort(recs, key=lambda r: r[1])], list("cebad"))
        # descending must ALSO keep equal keys in original order
        self.assertEqual([r[0] for r in merge_sort(recs, key=lambda r: r[1], reverse=True)], list("badce"))

    def test_edges_and_input_untouched(self):
        self.assertEqual(merge_sort([]), [])
        self.assertEqual(merge_sort([1]), [1])
        src = [3, 1, 2]
        merge_sort(src)
        self.assertEqual(src, [3, 1, 2])

    def test_binary_search(self):
        a = list(range(0, 1000, 3))
        self.assertEqual(binary_search(a, 300), 100)
        self.assertEqual(binary_search(a, 301), -1)
        self.assertEqual(binary_search([], 1), -1)
        self.assertEqual(binary_search(a, a[0]), 0)
        self.assertEqual(binary_search(a, a[-1]), len(a) - 1)

    def test_bounds_and_key(self):
        a = [1, 2, 2, 2, 5]
        self.assertEqual((lower_bound(a, 2), upper_bound(a, 2)), (1, 4))
        self.assertEqual(lower_bound(a, 9), 5)
        pairs = [("a", 1), ("b", 3), ("c", 5)]
        self.assertEqual(binary_search(pairs, 3, key=lambda p: p[1]), 1)


if __name__ == "__main__":
    unittest.main()
