"""JSONL trace of every A2A message.

Truncates on open: the deliverable is the most recent run only, never an
accumulation across runs.
"""

from pathlib import Path

from src.a2a.message import Message


class TraceWriter:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self._path.open("w", encoding="utf-8", newline="\n")

    def write(self, message: Message) -> None:
        self._handle.write(message.model_dump_json() + "\n")
        self._handle.flush()

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.close()
