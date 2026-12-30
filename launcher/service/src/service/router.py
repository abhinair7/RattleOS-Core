"""Which model does which work, and whether the work earns more than it costs. The cheapest that does as well on your own cases gets it, and only what
it isn't sure of goes to the next. Each agent has a budget, and at its end it stops and says so instead of going on."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import threading
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .evaluate import chance
from .model import Model, Silent


@dataclass(frozen=True)
class Tried:
    """One model on your cases: which were right, and what one answer costs."""

    name: str
    right: Sequence[bool]
    cost: float


def pick(tried: Sequence[Tried], floor: float = 0.8) -> Optional[Tried]:
    """The cheapest that isn't measurably worse than the best, and is right often enough. None if no model is: then it's no work for a model."""
    if not tried or min(len(t.right) for t in tried) < 20:
        raise ValueError("Try each on the same 20 cases or more.")
    best = max(tried, key=lambda t: (sum(t.right), -t.cost))
    good = [t for t in tried if sum(t.right) / len(t.right) >= floor and (sum(t.right) >= sum(best.right) or chance(best.right, t.right) >= 0.2)]  # Strict, since few cases hide a real gap.
    return min(good, key=lambda t: t.cost) if good else None


def earns(right: float, worth: float, harm: float, cost: float, person: float = 0) -> float:
    """What one case brings on average: its worth when right, minus the harm when wrong, minus the model and the minutes of whoever checks. Below zero, leave it."""
    if not 0 <= right <= 1:
        raise ValueError("How often it is right lies between 0 and 1.")
    return right * worth - (1 - right) * harm - cost - person


class Spent(RuntimeError):
    """The budget is used up."""


@dataclass
class Budget:
    """What each agent may cost a day. It counts before it asks, so ten at once don't go over it."""

    limits: Dict[str, float]
    today: Callable[[], date] = date.today
    used: Dict[Tuple[str, date], float] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def take(self, agent: str, cost: float) -> None:
        key = (agent, self.today())
        with self.lock:
            now = self.used.get(key, 0.0) + cost
            if now > self.limits.get(agent, 0.0):
                raise Spent(f"{agent} has used up what it may cost today.")
            self.used[key] = now


class Ladder:
    """Asks the cheapest first. If it doubts, fails or gives an answer that `good` refuses, the next one is asked."""

    def __init__(self, agent: str, steps: Sequence[Tuple[Model, float]], good: Callable[[str], bool], budget: Budget) -> None:
        self.agent, self.steps, self.good, self.budget, self.asked = agent, steps, good, budget, [0] * len(steps)

    def __call__(self, system: str, text: str) -> str:
        why: List[str] = []
        for n, (model, cost) in enumerate(self.steps):
            self.budget.take(self.agent, cost)
            self.asked[n] += 1
            try:
                said = model(system, text)
            except Silent as error:
                why.append(str(error))
                continue
            if self.good(said):
                return said
            why.append("The answer didn't pass.")
        raise Silent(" ".join(why) or "No model is set.")
