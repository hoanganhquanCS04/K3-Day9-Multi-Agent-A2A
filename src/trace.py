"""A2A trace writer — one JSONL line per message between agents.

README §8 requires `trace.jsonl` to hold the latest run only, so the file is
truncated once when the writer is created, never appended across runs.
Writes are lock-guarded because `run_all.py` fans out over a thread pool.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.util import to_jsonable


class TraceWriter:
    def __init__(self, path: Path, truncate: bool = True) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._tokens = 0
        self._messages = 0
        if truncate:
            self.path.write_text("", encoding="utf-8")

    def emit(
        self,
        case_id: str,
        from_agent: str,
        to_agent: str,
        msg_type: str,
        payload: Any,
        latency_ms: float | None = None,
        tokens: int | None = None,
    ) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "case_id": case_id,
            "from_agent": from_agent,
            "to_agent": to_agent,
            "msg_type": msg_type,
            "payload": to_jsonable(payload),
        }
        if latency_ms is not None:
            record["latency_ms"] = round(latency_ms, 1)
        if tokens is not None:
            record["tokens"] = tokens

        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            self._messages += 1
            self._tokens += tokens or 0
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    @property
    def total_tokens(self) -> int:
        return self._tokens

    @property
    def total_messages(self) -> int:
        return self._messages


class _NullTrace(TraceWriter):
    """Used by unit-ish scripts that should not clobber the real trace."""

    def __init__(self) -> None:  # noqa: D107 - deliberately skips super().__init__
        self._lock = threading.Lock()
        self._tokens = 0
        self._messages = 0

    def emit(self, *args: Any, **kwargs: Any) -> None:
        with self._lock:
            self._messages += 1


NULL_TRACE = _NullTrace()


class Stopwatch:
    """Context manager returning elapsed milliseconds."""

    def __enter__(self) -> "Stopwatch":
        self._start = time.perf_counter()
        self.ms = 0.0
        return self

    def __exit__(self, *exc: Any) -> None:
        self.ms = (time.perf_counter() - self._start) * 1000.0
