"""Access journal: who logged in and who opened which document. Never the search queries."""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path


def resolve_access_log_path() -> Path | None:
    value = os.environ.get("ACCESS_LOG_PATH")
    return Path(value) if value else None


class AccessLog:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.Lock()

    def record(self, event: str, user_id: str, role: str | None, file: str | None = None,
               status: int | None = None) -> None:
        if self.path is None:
            return
        line = json.dumps({"time": datetime.now(UTC).isoformat(timespec="seconds"), "user_id": user_id,
                           "role": role, "event": event, "file": file, "status": status}, ensure_ascii=False)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
