"""Show a policy file in plain words, or say what is wrong with it.

Run:  python -m assistant.show_policy policy.json
"""

import sys

from .policy import PolicyError, describe, load_policy

try:
    print(describe(load_policy(sys.argv[1] if len(sys.argv) > 1 else "policy.json")))
except PolicyError as problem:
    sys.exit(f"Policy refused: {problem}")
