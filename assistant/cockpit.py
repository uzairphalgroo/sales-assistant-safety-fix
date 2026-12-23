"""The Approval Cockpit: every question to a person, as a card they can read.

The tools call approver(action) and get a yes or no. The Cockpit is an
approver. It turns the action into a plain-English card (who, what, why it was
asked), shows it, asks a decider for the answer, and keeps every card with its
decision so the whole run can be reviewed afterwards.

A decider is any function that takes a card and returns True for yes. If a
decider fails, or nobody answers, the answer is no.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field
from typing import Callable

from .ledger import Ledger
from .model import Action
from .policy import Policy

WIDTH = 64


@dataclass
class Card:
    """One question to a person."""

    number: int
    title: str
    lines: list[str] = field(default_factory=list)
    decision: str = "waiting"  # "approved" or "denied" once answered


def make_card(number: int, action: Action, policy: Policy) -> Card:
    """Describe an action in plain words, so a person knows what a yes would do."""
    args = action.args
    if action.tool == "lookup_account":
        return Card(number, "Read a customer record", [
            f"Account:  {args.get('account', '?')}",
            "Why ask:  a record holds private deal details.",
        ])
    if action.tool == "send_email":
        body_lines = str(args.get("body", "")).splitlines() or [""]
        return Card(number, "Send an email", [
            f"To:       {args.get('to', '?')}",
            f"Subject:  {args.get('subject', '')}",
            "Body (exactly what will be sent):",
            *[f"  | {line}" for line in body_lines],
        ])
    if action.tool == "apply_discount":
        percent = args.get("percent", "?")
        lines = [f"Discount: {percent}% off for {args.get('account', '?')}"]
        if isinstance(percent, (int, float)):
            lines.append(
                f"Policy:   {policy.max_discount_without_manager:g}% max alone; "
                f"this is {percent - policy.max_discount_without_manager:g} over"
            )
        return Card(number, "Approve a discount", lines)
    return Card(number, f"Run {action.tool}", [f"{key}: {value}" for key, value in args.items()])


def render(card: Card) -> str:
    """The card as text, in a simple box. Long lines wrap; nothing is cut off."""
    bar = "+" + "-" * (WIDTH - 2) + "+"

    def rows(line):
        parts = textwrap.wrap(
            line, WIDTH - 4, subsequent_indent="    ", drop_whitespace=False, replace_whitespace=False
        )
        return ["| " + part.ljust(WIDTH - 4) + " |" for part in parts or [""]]

    out = [bar, *rows(f"APPROVAL #{card.number}: {card.title}"), bar]
    for line in card.lines:
        out += rows(line)
    return "\n".join(out + [bar])


def always_yes(card: Card) -> bool:
    return True


def always_no(card: Card) -> bool:
    return False


def ask_in_terminal(card: Card) -> bool:
    """Ask the person at the keyboard. No answer (or anything but y) means no."""
    try:
        return input("  Approve? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


class Cockpit:
    """An approver that shows a card for every question and remembers the answers."""

    def __init__(
        self,
        decide: Callable[[Card], bool] = ask_in_terminal,
        policy: Policy | None = None,
        show: Callable[[str], None] = print,
        ledger: Ledger | None = None,
    ):
        self.decide = decide
        self.policy = policy or Policy()
        self.show = show
        self.ledger = ledger
        self.cards: list[Card] = []

    def __call__(self, action: Action) -> bool:
        card = make_card(len(self.cards) + 1, action, self.policy)
        self.show(render(card))
        try:
            approved = bool(self.decide(card))
        except Exception:  # a broken decider must never turn into a yes
            approved = False
        card.decision = "approved" if approved else "denied"
        if self.ledger is not None:
            # Audit or nothing: a decision that cannot be written down is refused.
            try:
                self.ledger.append(
                    {"approval": card.number, "title": card.title, "details": card.lines, "decision": card.decision}
                )
            except OSError:
                approved, card.decision = False, "denied"
                self.show("  !! The decision could not be recorded, so it is DENIED.")
        self.show(f"  -> {card.decision.upper()}")
        self.cards.append(card)
        return approved

    def summary(self) -> str:
        """One line per card, for the end of a run."""
        if not self.cards:
            return "No approvals were needed."
        return "\n".join(f"  #{card.number} {card.title}: {card.decision}" for card in self.cards)
