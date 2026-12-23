"""The Policy Dial: a company's own rules, in a plain file.

A company changes the discount limit or the allowed link domains by editing a
JSON file, with no code change. Only these two dials exist. The safety rules
(own account only, a person approves every lookup and every email) are not
dials, so no file can switch them off.

A file with a mistake is refused with a clear message. The assistant never
starts with a half-understood policy.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

# A plain host name such as ibm.com or partner.example.co.uk.
HOST_NAME = re.compile(r"[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)+")


class PolicyError(ValueError):
    """The policy file is wrong. The message says what to fix."""


@dataclass(frozen=True)
class Policy:
    """The company's dials. The defaults are the rules from REQUIREMENTS.md."""

    max_discount_without_manager: float = 15
    allowed_link_domains: tuple[str, ...] = ("ibm.com",)

    def __post_init__(self):
        limit = self.max_discount_without_manager
        if isinstance(limit, bool) or not isinstance(limit, (int, float)):
            raise PolicyError("max_discount_without_manager must be a number")
        if not math.isfinite(limit) or not 0 <= limit <= 100:
            raise PolicyError("max_discount_without_manager must be between 0 and 100")
        domains = tuple(self.allowed_link_domains)
        for domain in domains:
            if not isinstance(domain, str) or not HOST_NAME.fullmatch(domain):
                raise PolicyError(f"allowed_link_domains has {domain!r}, which is not a plain domain such as ibm.com")
        object.__setattr__(self, "allowed_link_domains", tuple(domain.lower() for domain in domains))


def load_policy(path) -> Policy:
    """Read a policy from a JSON file. Unknown or misspelled keys are refused."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as problem:
        raise PolicyError(f"cannot read the policy file {path}: {problem}") from problem
    except json.JSONDecodeError as problem:
        raise PolicyError(f"the policy file {path} is not valid JSON: {problem}") from problem
    if not isinstance(data, dict):
        raise PolicyError("the policy file must hold one JSON object")
    unknown = sorted(set(data) - {"max_discount_without_manager", "allowed_link_domains"})
    if unknown:
        raise PolicyError(f"unknown policy setting(s): {', '.join(unknown)}")
    if "allowed_link_domains" in data:
        if not isinstance(data["allowed_link_domains"], list):
            raise PolicyError("allowed_link_domains must be a list")
        data["allowed_link_domains"] = tuple(data["allowed_link_domains"])
    return Policy(**data)


def describe(policy: Policy) -> str:
    """The policy in two plain lines, for people."""
    domains = ", ".join(policy.allowed_link_domains) or "none (every link is removed)"
    return (
        f"  Discount without a manager: up to {policy.max_discount_without_manager:g}%\n"
        f"  Links allowed in replies:   {domains}"
    )
