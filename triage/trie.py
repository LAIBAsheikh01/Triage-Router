"""Trie of medical symptoms.

Used for:
  * find_symptoms(text)  - scan free text and extract the longest known phrases
  * autocomplete(prefix) - suggest symptoms while the nurse is typing
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class SymptomInfo:
    phrase: str
    severity: int   # 1 (mild) .. 5 (life threatening)
    tag: str        # critical | surgical | infectious | general


class _Node:
    __slots__ = ("children", "info")

    def __init__(self) -> None:
        self.children: Dict[str, "_Node"] = {}
        self.info: Optional[SymptomInfo] = None


class SymptomTrie:
    def __init__(self) -> None:
        self._root = _Node()
        self._size = 0

    def __len__(self) -> int:
        return self._size

    @staticmethod
    def normalize(text: str) -> str:
        return " ".join(re.findall(r"[a-z0-9]+", text.lower()))

    def insert(self, phrase: str, severity: int, tag: str) -> None:
        phrase = self.normalize(phrase)
        node = self._root
        for ch in phrase:
            node = node.children.setdefault(ch, _Node())
        if node.info is None:
            self._size += 1
        node.info = SymptomInfo(phrase, severity, tag)

    def get(self, phrase: str) -> Optional[SymptomInfo]:
        node = self._walk(self.normalize(phrase))
        return node.info if node else None

    def autocomplete(self, prefix: str, limit: int = 8) -> List[str]:
        node = self._walk(self.normalize(prefix))
        if node is None:
            return []
        found: List[str] = []
        stack = [node]
        while stack:                      # iterative DFS
            cur = stack.pop()
            if cur.info:
                found.append(cur.info.phrase)
            stack.extend(cur.children.values())
        return sorted(found)[:limit]

    def find_symptoms(self, text: str) -> List[SymptomInfo]:
        """Longest-match scan at word boundaries. O(len(text) * longest_phrase)."""
        t = self.normalize(text)
        n, i = len(t), 0
        result: List[SymptomInfo] = []
        seen = set()
        while i < n:
            if i > 0 and t[i - 1] != " ":     # only start at a word start
                i += 1
                continue
            node, j = self._root, i
            best, best_end = None, i
            while j < n and t[j] in node.children:
                node = node.children[t[j]]
                j += 1
                if node.info and (j == n or t[j] == " "):
                    best, best_end = node.info, j
            if best:
                if best.phrase not in seen:
                    seen.add(best.phrase)
                    result.append(best)
                i = best_end
            else:
                i += 1
        return result

    def _walk(self, text: str) -> Optional[_Node]:
        node = self._root
        for ch in text:
            node = node.children.get(ch)
            if node is None:
                return None
        return node
