"""Token budgets for judge calls. A call reserves its worst case first and settles to actual use after."""

import asyncio
from typing import Protocol

from evalops.core.errors import BudgetExceededError


class TokenBudget(Protocol):
    async def reserve(self, tokens: int) -> None: ...
    async def settle(self, reserved: int, used: int) -> None: ...


class MemoryBudget:
    """In-process budget, for local runs. ``limit=None`` means unlimited, but use is still counted."""

    def __init__(self, limit: int | None = None) -> None:
        self.limit = limit
        self.reserved = 0
        self.used = 0
        self._lock = asyncio.Lock()

    async def reserve(self, tokens: int) -> None:
        async with self._lock:
            if self.limit is not None and self.used + self.reserved + tokens > self.limit:
                raise BudgetExceededError(
                    "judge token budget exhausted", details={"limit": self.limit, "used": self.used}
                )
            self.reserved += tokens

    async def settle(self, reserved: int, used: int) -> None:
        async with self._lock:
            self.reserved -= reserved
            self.used += used
