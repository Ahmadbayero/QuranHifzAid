from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True)
class TimedWord:
    word: str
    start: float
    end: float
    probability: float = 1.0


class HypothesisStabilizer:
    def __init__(self, confirmations: int = 2, max_history: int = 64):
        self.confirmations = confirmations
        self.max_history = max_history
        self._committed: list[str] = []
        self._previous_tail: list[str] = []
        self._candidate: list[str] = []
        self._candidate_count = 0

    @property
    def committed(self) -> tuple[str, ...]:
        return tuple(self._committed)

    def reset(self) -> None:
        self._committed.clear()
        self._previous_tail.clear()
        self._candidate.clear()
        self._candidate_count = 0

    def update(self, words: list[str], final: bool = False) -> list[str]:
        tail = self._uncommitted_tail(words)
        if final:
            delta = tail
        else:
            stable = self._common_prefix(self._previous_tail, tail)
            if stable == self._candidate and stable:
                self._candidate_count += 1
            elif stable:
                self._candidate = stable
                self._candidate_count = 1
            else:
                self._candidate = []
                self._candidate_count = 0
            delta = stable if self._candidate_count >= self.confirmations - 1 else []
        if delta:
            self._committed.extend(delta)
            self._committed = self._committed[-self.max_history :]
            tail = tail[len(delta) :]
            self._candidate = []
            self._candidate_count = 0
        self._previous_tail = tail
        return delta

    def _uncommitted_tail(self, words: list[str]) -> list[str]:
        if not self._committed:
            return list(words)
        maximum = min(len(self._committed), len(words))
        overlap = 0
        for size in range(maximum, 0, -1):
            left = self._committed[-size:]
            right = words[:size]
            if all(self._similar(a, b) for a, b in zip(left, right)):
                overlap = size
                break
        if overlap:
            return list(words[overlap:])
        matcher = SequenceMatcher(None, self._committed, words, autojunk=False)
        match = matcher.find_longest_match(0, len(self._committed), 0, len(words))
        if match.size and match.a + match.size == len(self._committed):
            return list(words[match.b + match.size :])
        return list(words)

    @staticmethod
    def _common_prefix(left: list[str], right: list[str]) -> list[str]:
        result: list[str] = []
        for a, b in zip(left, right):
            if not HypothesisStabilizer._similar(a, b):
                break
            result.append(b)
        return result

    @staticmethod
    def _similar(left: str, right: str) -> bool:
        return left == right or SequenceMatcher(None, left, right).ratio() >= 0.82
