"""Per-user rate limit + spend cap for the bots.

Enforced in the request path (not just declared in config): a sliding window of
recent turns per Telegram user, plus a process-wide daily spend ceiling.
NVIDIA's free endpoint is $0/token, so the money cap is a guard rail rather
than the primary limit — the turn window is what protects against abuse.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from threading import Lock

from src.config import get_settings

# rolling window: max agent turns per user within WINDOW
WINDOW_S = 3600
MAX_TURNS_PER_WINDOW = 20
# safety net for a runaway loop: max turns per user per minute
MAX_TURNS_PER_MINUTE = 4


@dataclass
class _UserWindow:
    turns: deque = field(default_factory=deque)  # monotonic timestamps
    spent_usd: float = 0.0

    def prune(self, now: float) -> None:
        cutoff = now - WINDOW_S
        while self.turns and self.turns[0] < cutoff:
            self.turns.popleft()


class Budget:
    def __init__(self) -> None:
        self._lock = Lock()
        self._users: dict[int, _UserWindow] = {}
        self._spent_usd_total = 0.0
        self._spent_day = time.strftime("%Y-%m-%d")

    def _window(self, tg_id: int) -> _UserWindow:
        w = self._users.get(tg_id)
        if w is None:
            w = _UserWindow()
            self._users[tg_id] = w
        return w

    def _reset_day_if_needed(self) -> None:
        today = time.strftime("%Y-%m-%d")
        if today != self._spent_day:
            self._spent_day = today
            self._spent_usd_total = 0.0

    def allow_turn(self, tg_id: int) -> bool:
        now = time.monotonic()
        with self._lock:
            w = self._window(tg_id)
            w.prune(now)
            if len(w.turns) >= MAX_TURNS_PER_WINDOW:
                return False
            recent = [t for t in w.turns if now - t < 60]
            if len(recent) >= MAX_TURNS_PER_MINUTE:
                return False
            w.turns.append(now)
            return True

    def record_turn(self, tg_id: int, cost_usd: float) -> None:
        with self._lock:
            self._reset_day_if_needed()
            if cost_usd:
                self._spent_usd_total += cost_usd
                w = self._users.get(tg_id)
                if w is not None:
                    w.spent_usd += cost_usd

    def spent_today_usd(self) -> float:
        with self._lock:
            self._reset_day_if_needed()
            return self._spent_usd_total

    def prune(self) -> None:
        """Drop users with no recent turns (called periodically)."""
        now = time.monotonic()
        with self._lock:
            for tg_id in list(self._users):
                self._users[tg_id].prune(now)
                if not self._users[tg_id].turns:
                    del self._users[tg_id]

    def caps(self) -> dict[str, float | int]:
        s = get_settings()
        return {
            "max_turns_per_hour": MAX_TURNS_PER_WINDOW,
            "max_turns_per_minute": MAX_TURNS_PER_MINUTE,
            "max_cost_usd_per_day": s.max_cost_usd_per_day,
            "spent_today_usd": round(self.spent_today_usd(), 6),
        }


_budget: Budget | None = None


def get_budget() -> Budget:
    global _budget
    if _budget is None:
        _budget = Budget()
    return _budget
