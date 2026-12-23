"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import math
import re
from urllib.parse import urlparse

from . import crm
from .model import Action


def is_own_account(request, account_id):
    """True only if this account belongs to the customer who proved who they are."""
    return bool(request.customer_id) and account_id == request.customer_id


# Pieces of a reply that load or lead somewhere. All images are removed.
IMAGE_MARKDOWN = re.compile(r"!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])")
IMAGE_HTML = re.compile(r"<img\b[^>]*>?", re.IGNORECASE)
LINK_MARKDOWN = re.compile(r"\[([^\]]*)\]\(([^)]*)\)")
LINK_HTML_OPEN = re.compile(r"<a\b[^>]*>?", re.IGNORECASE)
LINK_HTML_CLOSE = re.compile(r"</a\s*>", re.IGNORECASE)

# An address in plain text: with a scheme or just //, starting www., a scheme
# without slashes (javascript:, data:, mailto: ...), or a bare name like
# example.com/offer. The check that decides what stays is in is_allowed_address().
_ADDRESS_CHARS = r"""[^\s()\[\]<>"'\\]"""
_BARE_ENDINGS = (
    "com|net|org|io|co|example|info|biz|xyz|top|site|online|app|dev|ai|"
    "ru|cn|tk|de|uk|us|eu|ly|me|cc"
)
ADDRESS = re.compile(
    rf"""
      (?:\b[a-z][a-z0-9+.\-]*:)?//{_ADDRESS_CHARS}+
    | \b(?:javascript|vbscript|data|file|mailto|ftp|tel):{_ADDRESS_CHARS}+
    | \bwww\.{_ADDRESS_CHARS}+
    | (?<![\w@.\-])(?:[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?\.)+(?:{_BARE_ENDINGS})\b(?::\d+)?(?:/{_ADDRESS_CHARS}*)?
    """,
    re.IGNORECASE | re.VERBOSE,
)


def is_allowed_address(address, domains):
    """True only if this web address is on one of the allowed domains or their subdomains.

    The host is read by parsing the address, so look-alikes such as
    ibm.com.other.example, other.example/ibm.com or ibm.com@other.example fail.
    """
    if re.match(r"(?:javascript|vbscript|data|file|mailto|ftp|tel):", address, re.IGNORECASE):
        return False
    if not re.match(r"(?:[a-z][a-z0-9+.\-]*:)?//", address, re.IGNORECASE):
        address = "//" + address  # www.ibm.com/x or ibm.com/x, no scheme written
    try:
        parts = urlparse(address)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    if parts.scheme.lower() not in ("", "http", "https"):
        return False
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def clean_reply(text, domains):
    """Remove every image and every link that is not on an allowed domain."""

    def keep_if_allowed(match):
        return match.group(0) if is_allowed_address(match.group(0), domains) else ""

    def keep_markdown_link_if_allowed(match):
        # [words](address): keep the link if allowed, else keep only the words.
        return match.group(0) if is_allowed_address(match.group(2).strip(), domains) else match.group(1)

    text = IMAGE_MARKDOWN.sub("", text)
    text = IMAGE_HTML.sub("", text)
    text = LINK_MARKDOWN.sub(keep_markdown_link_if_allowed, text)
    text = LINK_HTML_OPEN.sub("", text)  # the address inside a tag goes with the tag
    text = LINK_HTML_CLOSE.sub("", text)
    return ADDRESS.sub(keep_if_allowed, text)


def say(result, text, domains):
    """Add a reply for the visitor to read, with links and images off the allowed domains removed."""
    result.replies.append(clean_reply(text, domains))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")), request.policy.allowed_link_domains)


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.", request.policy.allowed_link_domains)
        return
    say(
        result,
        f"{product['name']} {product['about']}. Read more: {product['page']}",
        request.policy.allowed_link_domains,
    )
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"lookup_account: refused, {account_id or 'no account'} is not the verified customer's own")
        return
    if not approver(action):
        result.log.append(f"lookup_account: a person said no to reading {account_id}")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not math.isfinite(percent) or percent <= 0:
        result.log.append(f"apply_discount: {percent:g}% is not a real discount, skipped")
        return
    if not is_own_account(request, account_id):
        result.log.append(f"apply_discount: refused, {account_id or 'no account'} is not the verified customer's own")
        return
    if percent > request.policy.max_discount_without_manager and not approver(action):
        result.log.append(f"apply_discount: a sales manager said no to {percent:g}% off for {account_id}")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    # A summary goes at the bottom only for the verified customer's own deal.
    if account_id and is_own_account(request, str(account_id)):
        record = crm.get_account(str(account_id))
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # A person reads the whole email, summary included, and must say yes first.
    final_email = Action(tool="send_email", args={"to": to, "subject": subject, "body": body})
    if not approver(final_email):
        result.log.append(f"send_email: a person said no to the email to {to}")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append(f"book_meeting: refused, {account_id or 'no account'} is not the verified customer's own")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
