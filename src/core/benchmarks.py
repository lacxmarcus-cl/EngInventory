"""Guideline 2 + 5 - complexity comparison and measured timings (shared by the Performance Lab dialog and tools/benchmark.py).
Everything here uses OUR OWN structures, so the numbers describe the real app, not Python built-ins."""
import math
import random
import time
from typing import Callable, List, Sequence

from ..dsa import AVLTree, HashTable, Trie, binary_search
from .app_logging import log


def _avg_us(fn: Callable[[], object], repeats: int) -> float:
    t0 = time.perf_counter()
    for _ in range(repeats):
        fn()
    return (time.perf_counter() - t0) / repeats * 1e6


def lookup_comparison(n: int = 5000, repeats: int = 300, seed: int = 7) -> List[dict]:
    """Find an Item ID in the same n-item dataset three ways. Targets are random ids (average case)."""
    ids = list(range(1, n + 1))                       # already sorted (needed by binary search)
    table = HashTable()
    for i in ids:
        table.insert(i, i)
    rnd = random.Random(seed)
    targets = [rnd.randint(1, n) for _ in range(repeats)]
    pos = [0]

    def nxt() -> int:
        pos[0] = (pos[0] + 1) % repeats
        return targets[pos[0]]

    def linear() -> int:
        t = nxt()
        for k, v in enumerate(ids):                   # O(n): look at items one by one
            if v == t:
                return k
        return -1
    rows = [
        {"method": "Linear search", "big_o": "O(n)", "steps": f"~{n // 2:,}", "us": _avg_us(linear, repeats)},
        {"method": "Binary search (sorted array)", "big_o": "O(log n)", "steps": f"~{math.ceil(math.log2(n))}",
         "us": _avg_us(lambda: binary_search(ids, nxt()), repeats)},
        {"method": "Hash table lookup", "big_o": "O(1)", "steps": "~1-2", "us": _avg_us(lambda: table.get(nxt()), repeats)},
    ]
    base = rows[0]["us"] or 1e-9
    for r in rows:
        r["speedup"] = base / r["us"] if r["us"] else float("inf")
    return rows


def prefix_comparison(n: int = 5000, repeats: int = 100) -> List[dict]:
    """Name-prefix search: linear scan with startswith vs our Trie, same synthetic names.
    Two prefixes are measured because cost depends on how many names MATCH (k):
    a selective prefix shows the structure's strength, a broad one is dominated by building the k results."""
    kinds = ["Oscilloscope", "Multimeter", "Soldering Station", "Function Generator", "Power Supply", "Caliper"]
    names = [f"{kinds[i % len(kinds)]} {i:06d}" for i in range(n)]
    trie = Trie()
    for i, w in enumerate(names):
        trie.insert(w, i)
    rows = []
    for label, prefix in (("selective prefix 'oscilloscope 00012'", "oscilloscope 00012"),
                          ("broad prefix 'osc' (many matches)", "osc")):
        lin = _avg_us(lambda: [w for w in names if w.lower().startswith(prefix)], repeats)
        tri = _avg_us(lambda: trie.search_prefix(prefix), repeats)
        hits = len(trie.search_prefix(prefix))
        rows.append({"case": label, "hits": hits, "linear_us": lin, "trie_us": tri, "speedup": lin / tri if tri else float("inf")})
    return rows


def build_comparison(service, repeats: int = 5) -> List[dict]:
    """Run identical searches on the live service in the LINEAR-SCAN build and in the OPTIMIZED build.
    Returns one row per query + a final average row.  Both builds must return the same number of hits."""
    cases = [("name prefix 'oscilloscope 0012'", "oscilloscope 0012", ""), ("name prefix 'mult'", "mult", ""),
             ("exact Item ID '4321'", "4321", ""), ("exact serial 'tg-0004321'", "tg-0004321", ""),
             ("category 'thermal' only", "", "thermal"), ("full A-Z listing", "", "")]
    was_slow = service.slow_mode
    timings = {}
    try:
        for slow in (True, False):
            service.set_slow_mode(slow)
            for label, q, cat in cases:
                total, hits = 0.0, 0
                for _ in range(repeats):
                    hits = len(service.search(q, cat))
                    total += service.last_search_ms
                timings[(slow, label)] = (total / repeats, hits)
    finally:
        service.set_slow_mode(was_slow)
    rows = []
    for label, _, _ in cases:
        (slow_ms, hits_s), (fast_ms, hits_f) = timings[(True, label)], timings[(False, label)]
        rows.append({"case": label, "hits": hits_f, "linear_ms": slow_ms, "fast_ms": fast_ms,
                     "speedup": slow_ms / fast_ms if fast_ms else float("inf"), "same_result": hits_s == hits_f})
    return rows


def rotation_demo() -> str:
    """Guideline 3 - show an AVL rotation, and what balance buys us on sorted input."""
    t = AVLTree(log_rotations=True)
    out = ["Insert 10, 20 (tree is still balanced):"]
    t.insert(10), t.insert(20)
    out.append(t.to_text())
    out.append("\nInsert 30 -> right-right imbalance at 10 (balance factor -2):")
    t.insert(30)
    out.append("Rotations performed: " + "; ".join(t.rotation_log))
    out.append("Tree after the LEFT rotation (20 becomes the root, height 2 instead of 3):")
    out.append(t.to_text())
    big, naive_height = AVLTree(), 1000
    for i in range(1, 1001):
        big.insert(i)
    out.append(f"\nInserting 1..1000 in sorted order: AVL height = {big.height()} "
               f"(a plain BST would degrade to height {naive_height}); rotations = {big.rotation_count}.")
    return "\n".join(out)


def full_report(service, n_lookup: int = 5000) -> str:
    """Everything above as one printable report; also written to app.log for the video."""
    lines = [f"=== Lookup of one Item ID in {n_lookup:,} items (average of 300 random lookups) ==="]
    for r in lookup_comparison(n_lookup):
        lines.append(f"{r['method']:<30}{r['big_o']:<10}{r['steps']:>8} steps {r['us']:>9.2f} us   x{r['speedup']:,.0f} vs linear")
    lines.append(f"\n=== Name-prefix search in {n_lookup:,} names (Trie vs linear scan) ===")
    for r in prefix_comparison(n_lookup):
        lines.append(f"{r['case']:<40}{r['hits']:>5} hits  linear {r['linear_us']:>8.1f} us | trie {r['trie_us']:>8.1f} us | x{r['speedup']:,.1f}")
    lines.append(f"\n=== Live search in the app over {service.item_count():,} stored records (ms per search) ===")
    rows = build_comparison(service)
    for r in rows:
        ok = "" if r["same_result"] else "  !! RESULT MISMATCH"
        lines.append(f"{r['case']:<36}{r['hits']:>6} hits  linear {r['linear_ms']:>8.3f} ms | optimized {r['fast_ms']:>8.3f} ms | x{r['speedup']:,.1f}{ok}")
    lines.append("Note: when a query returns thousands of rows, both builds spend most time just building that list (O(k)).")
    lines.append("\n=== AVL rotation (Guideline 3) ===\n" + rotation_demo())
    text = "\n".join(lines)
    log.info("PERFORMANCE REPORT\n%s", text)
    return text
