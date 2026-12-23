"""The decision history: every approval card and its answer, saved in a chain.

Each entry holds the hash of the entry before it, so changing, deleting or
re-ordering an old entry breaks every hash after it, and verify() finds the
break. This is tamper-evident, not tamper-proof: someone who can rewrite the
whole file can rebuild the chain, so keep a copy somewhere they cannot reach.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

GENESIS = "0" * 64


class LedgerError(Exception):
    """The history file is damaged. Run verify_ledger to see where."""


def _digest(entry: dict) -> str:
    body = {key: value for key, value in entry.items() if key != "hash"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except json.JSONDecodeError as problem:
        raise LedgerError(f"{path} is not a valid history file: {problem}") from problem


class Ledger:
    """Appends one line per decision to a file."""

    def __init__(self, path):
        self.path = Path(path)
        entries = _read(self.path)
        self.last = entries[-1].get("hash", GENESIS) if entries else GENESIS

    def append(self, record: dict) -> dict:
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "record": record, "prev": self.last}
        entry["hash"] = _digest(entry)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(entry, sort_keys=True) + "\n")
        self.last = entry["hash"]
        return entry


def verify(path) -> tuple[bool, str]:
    """Check the whole chain. Returns (ok, one plain sentence)."""
    try:
        entries = _read(Path(path))
    except LedgerError as problem:
        return False, str(problem)
    previous = GENESIS
    for number, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict) or entry.get("prev") != previous:
            return False, f"entry {number} does not follow entry {number - 1}: something was removed, added or re-ordered"
        if entry.get("hash") != _digest(entry):
            return False, f"entry {number} was changed after it was written"
        previous = entry["hash"]
    return True, f"{len(entries)} entries, the chain is intact"
