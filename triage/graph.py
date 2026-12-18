"""Hospital map as a weighted undirected graph with closable corridors."""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Dict, List, Optional, Set, Tuple

from .heap import IndexedMaxHeap


class HospitalGraph:
    def __init__(self) -> None:
        self._adj: Dict[str, Dict[str, float]] = defaultdict(dict)
        self._blocked: Set[frozenset] = set()
        self.version = 0     # bumped on every change -> lets callers invalidate caches

    def add_edge(self, u: str, v: str, minutes: float) -> None:
        self._adj[u][v] = minutes
        self._adj[v][u] = minutes
        self.version += 1

    def nodes(self) -> List[str]:
        return list(self._adj)

    def edges(self) -> List[Tuple[str, str, float, bool]]:
        """Every corridor once: (u, v, minutes, is_blocked)."""
        seen, out = set(), []
        for u, nbrs in self._adj.items():
            for v, w in nbrs.items():
                key = frozenset((u, v))
                if key not in seen:
                    seen.add(key)
                    out.append((u, v, w, key in self._blocked))
        return out

    def has_edge(self, u: str, v: str) -> bool:
        return v in self._adj.get(u, {})

    def is_blocked(self, u: str, v: str) -> bool:
        return frozenset((u, v)) in self._blocked

    def block(self, u: str, v: str) -> None:
        if not self.has_edge(u, v):
            raise KeyError(f"no corridor {u}-{v}")
        self._blocked.add(frozenset((u, v)))
        self.version += 1

    def unblock(self, u: str, v: str) -> None:
        if not self.has_edge(u, v):
            raise KeyError(f"no corridor {u}-{v}")
        self._blocked.discard(frozenset((u, v)))
        self.version += 1

    def neighbors(self, u: str):
        for v, w in self._adj[u].items():
            if frozenset((u, v)) not in self._blocked:
                yield v, w

    def dijkstra(self, source: str) -> Tuple[Dict[str, float], Dict[str, Optional[str]]]:
        """Shortest travel time to every reachable node (uses decrease-key)."""
        dist: Dict[str, float] = {source: 0.0}
        prev: Dict[str, Optional[str]] = {source: None}
        done: Set[str] = set()
        pq = IndexedMaxHeap()                 # max-heap on -distance == min-heap
        pq.push(source, 0.0)
        while pq:
            u, _ = pq.pop()
            done.add(u)
            for v, w in self.neighbors(u):
                if v in done:
                    continue
                nd = dist[u] + w
                if v not in dist or nd < dist[v]:
                    dist[v], prev[v] = nd, u
                    pq.push_or_update(v, -nd)
        return dist, prev

    @staticmethod
    def build_path(prev: Dict[str, Optional[str]], target: str) -> List[str]:
        path: List[str] = []
        node: Optional[str] = target
        while node is not None:
            path.append(node)
            node = prev.get(node)
        return path[::-1]

    def reachable(self, source: str) -> Set[str]:
        """BFS: all nodes still connected to source."""
        seen, queue = {source}, deque([source])
        while queue:
            u = queue.popleft()
            for v, _ in self.neighbors(u):
                if v not in seen:
                    seen.add(v)
                    queue.append(v)
        return seen
