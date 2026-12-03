"""A small circuit breaker, one per platform. After `threshold` failures in a row it fails fast for `cooldown` seconds
instead of making every request wait for a shop that is down; then one request is let through to test it.

Failing fast means the request never left UCP, so it is safe to retry: the error is PLATFORM_UNAVAILABLE, never the
"may have arrived" PlatformTimeout (hard rule 5). Only connection failures, timeouts and 5xx count; a 4xx is the shop working.

shortcut: state is per process (workers share nothing), so each worker counts on its own. Move it to Redis if UCP runs many."""
import time

from ucp.common.errors import ErrorCode, UCPError

THRESHOLD = 5
COOLDOWN_SECONDS = 15.0


class Breaker:
    def __init__(self, platform_id: str) -> None:
        self.platform_id, self.failures, self.opened_at = platform_id, 0, 0.0

    def before(self) -> None:
        if self.failures >= THRESHOLD:
            if time.monotonic() - self.opened_at < COOLDOWN_SECONDS:
                raise UCPError(ErrorCode.PLATFORM_UNAVAILABLE, f"{self.platform_id} is not answering, try again shortly")
            self.opened_at = time.monotonic()  # half open: this one request tests the shop, the rest still wait

    def failure(self) -> None:
        self.failures += 1
        if self.failures == THRESHOLD:
            self.opened_at = time.monotonic()

    def success(self) -> None:
        self.failures = 0


_breakers: dict[str, Breaker] = {}


def breaker_for(platform_id: str) -> Breaker:
    return _breakers.setdefault(platform_id, Breaker(platform_id))


def reset() -> None:
    """For tests."""
    _breakers.clear()
