"""Keeps a burst of uploads from taking the server down.

Parsing and analysing a spreadsheet is CPU- and memory-heavy, so it must
not run on the event loop (that would freeze every other visitor) and only
a few may run at once (each can hold hundreds of MB). `AnalysisGate`:

* runs the work in a worker thread,
* lets `max_concurrent` analyses run and `max_queued` more wait their turn,
* caps how many one client may have in flight, so a single visitor can't
  occupy every slot,
* turns overload into a clean "busy, retry shortly" instead of a timeout or
  an out-of-memory crash.
"""

from __future__ import annotations

import asyncio
import ctypes
import gc
from collections import defaultdict
from typing import Any, Callable

from starlette.concurrency import run_in_threadpool

from app.config import settings


def _release_freed_memory() -> None:
    """Hand freed memory back to the operating system.

    Parsing a spreadsheet allocates far more than the result that is kept,
    and glibc holds on to the difference indefinitely. On a small instance
    that leftover is what turns the next upload into an out-of-memory kill.
    """
    try:
        _LIBC.malloc_trim(0)
    except Exception:  # noqa: BLE001 - not glibc (macOS, Windows, musl): nothing to do
        pass


try:
    _LIBC = ctypes.CDLL("libc.so.6")
except OSError:
    _LIBC = None


def _run_and_tidy(fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return fn(*args)
    finally:
        gc.collect()
        _release_freed_memory()


class Busy(Exception):
    def __init__(self, status_code: int, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.retry_after = retry_after


class AnalysisGate:
    def __init__(self, max_concurrent: int, max_queued: int, per_client: int, queue_timeout: float) -> None:
        self.max_concurrent = max(1, max_concurrent)
        self.max_queued = max(0, max_queued)
        self.per_client = max(1, per_client)
        self.queue_timeout = queue_timeout
        self._running = 0
        self._waiting = 0
        self._by_client: dict[str, int] = defaultdict(int)
        self._freed: asyncio.Condition | None = None

    def _condition(self) -> asyncio.Condition:
        # Created lazily so it binds to the running event loop.
        if self._freed is None:
            self._freed = asyncio.Condition()
        return self._freed

    async def run(self, client_key: str, fn: Callable[..., Any], *args: Any) -> Any:
        if self._by_client[client_key] >= self.per_client:
            raise Busy(429, "You already have analyses running. Please wait for them to finish.", 5)
        if self._running >= self.max_concurrent and self._waiting >= self.max_queued:
            raise Busy(503, "The analysis server is busy right now. Please try again in a few seconds.", 10)

        cond = self._condition()
        self._by_client[client_key] += 1
        try:
            async with cond:
                self._waiting += 1
                try:
                    await asyncio.wait_for(cond.wait_for(lambda: self._running < self.max_concurrent), self.queue_timeout)
                except asyncio.TimeoutError:
                    raise Busy(503, "The analysis server is busy right now. Please try again in a few seconds.", 10) from None
                finally:
                    self._waiting -= 1
                self._running += 1
            try:
                return await run_in_threadpool(_run_and_tidy, fn, *args)
            finally:
                async with cond:
                    self._running -= 1
                    # notify_all: a waiter picked by notify() may be timing
                    # out at that moment, and the wake-up would be lost.
                    cond.notify_all()
        finally:
            self._by_client[client_key] -= 1
            if self._by_client[client_key] <= 0:
                self._by_client.pop(client_key, None)

    def stats(self) -> dict[str, int]:
        return {"running": self._running, "waiting": self._waiting, "max_concurrent": self.max_concurrent}


gate = AnalysisGate(
    settings.MAX_CONCURRENT_ANALYSES,
    settings.MAX_QUEUED_ANALYSES,
    settings.MAX_ANALYSES_PER_CLIENT,
    settings.ANALYSIS_QUEUE_TIMEOUT_SECONDS,
)
