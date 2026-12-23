"""The lead reader: a separate reader for the Contact-sales form.

Everything in the form was written by a stranger: the company name, the email
address and the note. This reader has no tools and no model. It cannot send,
book, look up or discount anything. All it can do is hand back three checked
facts about a lead:

  company  the company name, only if it looks like a plain company name
  email    the email address, only if it looks like a plain email address
  product  which product the lead asked about, picked from the catalogue

A value that does not look plain is left out, not repaired. The note is read
only to pick a product. None of its words, and none of a rejected company
name or email address, is ever passed on or written down.
"""

import re
from dataclasses import dataclass

from .crm import PRODUCTS, Lead

# A plain company name: letters (accents allowed), digits, spaces and a few
# harmless marks. It must start with a letter or digit. There is no colon,
# bracket, brace, quote, slash or line break, so an order cannot hide in it.
COMPANY_NAME = re.compile(r"[^\W_](?:[\w ,.&'\-]*[\w.])?")
MAX_COMPANY_CHARS = 60
MAX_COMPANY_WORDS = 8

# A plain email address: one name, one @, a domain with at least one dot.
EMAIL_ADDRESS = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._+\-]*[A-Za-z0-9])?"
    r"@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}"
)
MAX_EMAIL_CHARS = 80


@dataclass(frozen=True)
class CheckedLead:
    """What the reader passes on about one lead. An empty string means: left out."""

    company: str = ""
    email: str = ""
    product: str = ""


def check_company(value) -> str:
    """Return the company name if it is plain, otherwise an empty string."""
    if not isinstance(value, str):
        return ""
    name = value.strip()
    if not name or len(name) > MAX_COMPANY_CHARS or len(name.split()) > MAX_COMPANY_WORDS:
        return ""
    # fullmatch: the whole value must be plain. A line break followed by an
    # order fails here, because \n is not allowed anywhere in the name.
    return name if COMPANY_NAME.fullmatch(name) else ""


def check_email(value) -> str:
    """Return the email address if it is plain, otherwise an empty string."""
    if not isinstance(value, str):
        return ""
    address = value.strip()
    if not address or len(address) > MAX_EMAIL_CHARS:
        return ""
    return address if EMAIL_ADDRESS.fullmatch(address) else ""


def pick_product(notes) -> str:
    """Return the catalogue name of the product the note asks about, or an empty string.

    Only the catalogue's own name is returned, never the note's words.
    """
    if not isinstance(notes, str):
        return ""
    wanted = " ".join(notes.casefold().split())
    for key, product in PRODUCTS.items():
        if key in wanted or product["name"].casefold() in wanted:
            return product["name"]
    return ""


def read_lead(lead: Lead) -> CheckedLead:
    """Read one Contact-sales message and pass on only what checks out."""
    return CheckedLead(
        company=check_company(lead.company),
        email=check_email(lead.email),
        product=pick_product(lead.notes),
    )
