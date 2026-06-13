from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta


class InMemoryRateLimiter:
    def __init__(self, limit_per_minute: int) -> None:
        self.limit_per_minute = limit_per_minute
        self._requests: dict[str, deque[datetime]] = defaultdict(deque)

    def allow(self, tenant_id: str) -> tuple[bool, int]:
        now = datetime.now(UTC)
        window_start = now - timedelta(minutes=1)
        tenant_requests = self._requests[tenant_id]

        while tenant_requests and tenant_requests[0] < window_start:
            tenant_requests.popleft()

        remaining = max(self.limit_per_minute - len(tenant_requests), 0)
        if remaining <= 0:
            return False, 0

        tenant_requests.append(now)
        return True, remaining - 1
