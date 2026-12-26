"""Prefix Trie for O(L) jargon detection and STT domain glossary correction."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

_WORD_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")


@dataclass(slots=True)
class _TrieNode:
    children: dict[str, "_TrieNode"] = field(default_factory=dict)
    canonical_term: str | None = None
    definition: str = ""


class GlossaryTrie:
    """Case-insensitive word/phrase Trie for jargon detection and STT cleanup."""

    def __init__(self) -> None:
        self._root = _TrieNode()
        self._terms: dict[str, str] = {}

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return _WORD_RE.findall(text.lower())

    def insert(self, term: str, definition: str = "") -> None:
        """Index a single or multi-word technical term in O(L) time."""
        tokens = self._tokenize(term)
        if not tokens:
            return
        joined = " ".join(tokens)
        node = self._root
        for token in tokens:
            node = node.children.setdefault(token, _TrieNode())
        node.canonical_term = term.strip()
        node.definition = definition.strip()
        self._terms[joined] = node.canonical_term

    def insert_many(self, terms: Iterable[str]) -> None:
        for term in terms:
            self.insert(term)

    def contains(self, term: str) -> bool:
        """Check exact term presence in O(L) token hops."""
        tokens = self._tokenize(term)
        if not tokens:
            return False
        node = self._root
        for token in tokens:
            nxt = node.children.get(token)
            if nxt is None:
                return False
            node = nxt
        return node.canonical_term is not None

    def find_terms_in_text(self, text: str) -> list[str]:
        """Scan text once and return unique matched canonical glossary terms in order."""
        tokens = self._tokenize(text)
        found: list[str] = []
        seen: set[str] = set()

        for i in range(len(tokens)):
            node = self._root
            j = i
            while j < len(tokens) and tokens[j] in node.children:
                node = node.children[tokens[j]]
                if node.canonical_term is not None and node.canonical_term not in seen:
                    seen.add(node.canonical_term)
                    found.append(node.canonical_term)
                j += 1
        return found

    def detect_unexplained_jargon(self, text: str, explained_terms: set[str]) -> list[str]:
        """Return glossary terms appearing in text that have not yet been explained."""
        explained_norm = {" ".join(self._tokenize(t)) for t in explained_terms}
        return [
            term
            for term in self.find_terms_in_text(text)
            if " ".join(self._tokenize(term)) not in explained_norm
        ]

    def suggest_near_match(self, word: str) -> str | None:
        """Suggest a single-word glossary term within edit distance <= 2 for STT verification."""
        clean = word.lower().strip()
        if len(clean) < 4:
            return None
        if clean in self._terms:
            return self._terms[clean]

        best_term: str | None = None
        best_dist = 3
        for indexed, canonical in sorted(self._terms.items()):
            if " " in indexed or abs(len(indexed) - len(clean)) > 2:
                continue
            dist = _bounded_levenshtein(clean, indexed, max_dist=2)
            if dist < best_dist:
                best_dist = dist
                best_term = canonical
        return best_term


def _bounded_levenshtein(a: str, b: str, max_dist: int) -> int:
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        row_min = i
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            val = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]
