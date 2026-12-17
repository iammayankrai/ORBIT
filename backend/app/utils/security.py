import threading
import time
from collections import deque

from fastapi import Request

from app.config import settings


def client_ip(forwarded_for: str | None, peer: str | None, trusted_hops: int, platform_header: str | None = None) -> str:
    """The address a request came from, for rate limiting.

    `platform_header` is the value of a header the hosting platform itself
    sets to the client address, replacing anything the caller sent (for
    example True-Client-IP behind Cloudflare). When there is one it is used
    as is; it is only ever read when CLIENT_IP_HEADER names it.

    Each proxy *appends* the address it received the request from to
    X-Forwarded-For, so only the last `trusted_hops` entries were written by
    infrastructure we run behind; everything to their left is whatever the
    caller chose to send. The client is therefore the entry `trusted_hops`
    from the right - never the first one, which anyone can forge to get a
    fresh rate-limit allowance on every request.

    With `trusted_hops` 0 (nothing in front of the server) the header is
    ignored and the socket's peer address is used.
    """
    if platform_header and platform_header.strip():
        return platform_header.strip()
    if trusted_hops > 0 and forwarded_for:
        hops = [h.strip() for h in forwarded_for.split(",") if h.strip()]
        if hops:
            # Fewer entries than expected: take the leftmost there is.
            return hops[max(len(hops) - trusted_hops, 0)]
    return peer or "unknown"


def client_identifier(request: Request) -> str:
    """Best-effort anonymous client identity for rate limiting. See
    `client_ip` and the CLIENT_IP_HEADER / TRUSTED_PROXY_HOPS settings."""
    return client_ip(
        request.headers.get("x-forwarded-for"),
        request.client.host if request.client else None,
        settings.TRUSTED_PROXY_HOPS,
        request.headers.get(settings.CLIENT_IP_HEADER) if settings.CLIENT_IP_HEADER else None,
    )


class SlidingWindowLimiter:
    """A minimal in-process request-rate limiter — enough to blunt casual
    scripted abuse on a single-instance free-tier deployment. Swap for a
    Redis-backed limiter (e.g. slowapi + redis) if this ever runs as more
    than one process."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > self.window_seconds:
                hits.popleft()
            if len(hits) >= self.max_requests:
                return False
            hits.append(now)
            return True

    def sweep(self) -> int:
        """Forgets clients with no request inside the window, so the table
        holds only recently active clients instead of growing for ever.
        Returns how many were dropped."""
        now = time.monotonic()
        with self._lock:
            idle = [k for k, hits in self._hits.items() if not hits or now - hits[-1] > self.window_seconds]
            for key in idle:
                del self._hits[key]
        return len(idle)


general_limiter = SlidingWindowLimiter(max_requests=60, window_seconds=60)
