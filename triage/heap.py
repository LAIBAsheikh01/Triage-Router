"""Indexed binary max-heap (priority queue with update / remove by key).

Why "indexed"?  A normal heap cannot change the priority of an item that is
already inside it.  We keep a dict  key -> position  so that update(), remove()
and membership tests are O(log n) / O(1).

Ties are broken FIFO (the item inserted first wins).
"""
from __future__ import annotations

from typing import Dict, Hashable, List, Tuple


class IndexedMaxHeap:
    def __init__(self) -> None:
        self._items: List[list] = []          # each item: [priority, order, key]
        self._pos: Dict[Hashable, int] = {}   # key -> index in _items
        self._counter = 0

    # ---- basic protocol -------------------------------------------------
    def __len__(self) -> int:
        return len(self._items)

    def __bool__(self) -> bool:
        return bool(self._items)

    def __contains__(self, key: Hashable) -> bool:
        return key in self._pos

    def keys(self) -> List[Hashable]:
        return [item[2] for item in self._items]

    def priority_of(self, key: Hashable) -> float:
        return self._items[self._pos[key]][0]

    # ---- operations -----------------------------------------------------
    def push(self, key: Hashable, priority: float) -> None:
        if key in self._pos:
            raise KeyError(f"{key!r} already in heap")
        self._counter += 1
        self._items.append([priority, self._counter, key])
        index = len(self._items) - 1
        self._pos[key] = index
        self._sift_up(index)

    def peek(self) -> Tuple[Hashable, float]:
        if not self._items:
            raise IndexError("peek from empty heap")
        top = self._items[0]
        return top[2], top[0]

    def pop(self) -> Tuple[Hashable, float]:
        key, priority = self.peek()
        self._remove_at(0)
        return key, priority

    def update(self, key: Hashable, priority: float) -> None:
        index = self._pos[key]
        old = self._items[index][0]
        self._items[index][0] = priority
        if priority > old:
            self._sift_up(index)
        elif priority < old:
            self._sift_down(index)

    def push_or_update(self, key: Hashable, priority: float) -> None:
        if key in self._pos:
            self.update(key, priority)
        else:
            self.push(key, priority)

    def remove(self, key: Hashable) -> None:
        self._remove_at(self._pos[key])

    def ordered(self) -> List[Tuple[Hashable, float]]:
        """Non-destructive list of (key, priority), best first. O(n log n)."""
        ranked = sorted(self._items, key=lambda it: (-it[0], it[1]))
        return [(it[2], it[0]) for it in ranked]

    # ---- internals ------------------------------------------------------
    def _better(self, i: int, j: int) -> bool:
        a, b = self._items[i], self._items[j]
        return a[0] > b[0] or (a[0] == b[0] and a[1] < b[1])

    def _swap(self, i: int, j: int) -> None:
        items = self._items
        items[i], items[j] = items[j], items[i]
        self._pos[items[i][2]] = i
        self._pos[items[j][2]] = j

    def _sift_up(self, i: int) -> None:
        while i > 0:
            parent = (i - 1) // 2
            if not self._better(i, parent):
                break
            self._swap(i, parent)
            i = parent

    def _sift_down(self, i: int) -> None:
        n = len(self._items)
        while True:
            best, left, right = i, 2 * i + 1, 2 * i + 2
            if left < n and self._better(left, best):
                best = left
            if right < n and self._better(right, best):
                best = right
            if best == i:
                return
            self._swap(i, best)
            i = best

    def _remove_at(self, i: int) -> None:
        last = len(self._items) - 1
        removed_key = self._items[i][2]
        self._swap(i, last)
        self._items.pop()
        del self._pos[removed_key]
        if i < last:
            self._sift_up(i)
            self._sift_down(i)
