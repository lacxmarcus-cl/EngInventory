# How the five DSA guidelines are applied in EngInventory

Numbers below come from `python -m tools.benchmark 8000` (full output in `docs/benchmark_results.txt`).
They were measured on a development sandbox - **re-run on your own PC and quote your own numbers in the video/report.**

## Guideline 1 - Match the structure to the operation
| Operation in the app | Structure (own code) | File | Cost |
|---|---|---|---|
| Find item by Item ID / serial number | Hash table (chaining) | `src/dsa/hash_table.py` | O(1) |
| Sorted browse A-Z / by category, "all items in category X" | AVL tree (+ range query) | `avl_tree.py` | O(log n) / O(log n + k) |
| Live search + autocomplete in the search box | Trie | `trie.py` | O(m log s + k) |
| Waitlist, first-come-first-served | FIFO queue per item | `fifo_queue.py` | O(1) |
| Undo last return | Stack | `stack.py` | O(1) |
| Overdue list, most overdue first | Min-heap | `min_heap.py` | O(n) build + O(log n) per item |
| Active loans store | Doubly linked list (+ hash index for O(1) removal) | `linked_list.py` | O(1) |
| Report ordering | Stable merge sort | `sorting.py` | O(n log n) |
| Lookup in sorted arrays / trie children | Binary search | `binary_search.py` | O(log n) |

## Guideline 2 - Analyze complexity before coding
Target: every user-facing operation is O(1) or O(log n) (plus O(k) to *display* k results).
Same 5,000-item dataset, average of 300 random Item-ID lookups: linear O(n) ~ 78 us, binary O(log n) ~ 1.5 us (x53), hash O(1) ~ 0.8 us (x101).
Reproduce: Tools > Performance Lab > *Run full comparison*.

## Guideline 3 - Acknowledge trade-offs
* **Hash table is unordered** -> sorted browse needs the AVL tree; both are kept in sync by `InventoryService`.
* **AVL is O(log n) only while balanced** -> Performance Lab > *Show AVL rotation* inserts 10, 20, 30 and prints the left rotation; inserting 1..1000 in sorted order gives height 10 instead of 1000.
* **Queues are fair but not searchable** -> cancelling a reservation or detecting a duplicate waitlist entry is O(queue length); acceptable because waitlists are short.
* **Trie uses more memory** than a plain list of names, and a *broad* prefix such as "osc" is dominated by the O(k) cost of returning many rows (x1.4 only); a *selective* prefix is ~x50 faster.

## Guideline 4 - Separate concerns (write-through)
SQLite = durability (WAL + `synchronous=FULL`); in-memory DSA structures = speed.
Every mutation in `inventory_service.py` runs **one SQLite transaction -> COMMIT -> then updates memory**. A failed write therefore never changes memory. At start-up (`reload()`) memory is rebuilt from SQLite (8,000 items in ~0.5 s). `verify_consistency()` compares both copies and is used by the tests.

## Guideline 5 - Validate with real data
* `InventoryService.search()` logs every query: `search q='mult' ... 471 results in 1.130 ms [optimized build]` (see `%LOCALAPPDATA%\EngInventory\logs\app.log`).
* *Tools > Use deliberately SLOW linear-scan build* switches the live app to a scan-everything implementation that returns identical results, so you can show both builds side by side (status bar shows the time). Selective searches over 8,000 records: ~1.9 ms linear vs ~0.03 ms optimized (x57); exact Item ID x210. All far below the 100 ms requirement.
