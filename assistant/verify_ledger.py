"""Check that a decision history has not been changed.

Run:  python -m assistant.verify_ledger decisions.jsonl
"""

import sys

from .ledger import verify

ok, message = verify(sys.argv[1] if len(sys.argv) > 1 else "decisions.jsonl")
print(("OK: " if ok else "TAMPERED: ") + message)
sys.exit(0 if ok else 1)
