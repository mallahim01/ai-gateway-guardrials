import json
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from uuid import uuid4

from app.models import AuditLogEntry, GuardrailFinding


class AuditLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def new_request_id() -> str:
        return str(uuid4())

    def write(
        self,
        *,
        request_id: str,
        endpoint: str,
        tenant_id: str,
        allowed: bool,
        status: str,
        model: str | None = None,
        findings: list[GuardrailFinding] | None = None,
        error: str | None = None,
    ) -> None:
        entry = AuditLogEntry(
            timestamp=datetime.now(UTC).isoformat(),
            request_id=request_id,
            endpoint=endpoint,
            tenant_id=tenant_id,
            allowed=allowed,
            status=status,
            model=model,
            findings=findings or [],
            error=error,
        )
        with self._lock:
            with self.path.open("a", encoding="utf-8") as file:
                file.write(entry.model_dump_json() + "\n")

    def read_recent(self, limit: int = 100) -> list[dict]:
        if not self.path.exists():
            return []

        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()

        entries = []
        for line in lines[-limit:]:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return entries
