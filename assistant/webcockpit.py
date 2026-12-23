"""The Phone Cockpit: approval cards on a small web page, with Approve and Deny buttons.

WebDecider plugs into the Cockpit as its decider. When the assistant needs a
person, the card appears on the page and the assistant waits for a click.

Safety rules of this page:
  * It listens on this computer only (127.0.0.1) unless you choose otherwise.
  * Every page and every click needs the secret token that is in the link.
  * Everything on a card is escaped before it is shown. The text of an email
    can come from a stranger, so it must never be able to act as page code.
  * A card nobody answers in time is DENIED. A click that arrives later is ignored.
"""

from __future__ import annotations

import hmac
import html
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .cockpit import Card

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="2">
<title>Approval Cockpit</title>
<style>
 body {{ font-family: system-ui, sans-serif; max-width: 40rem; margin: 1rem auto; padding: 0 1rem; }}
 .card {{ border: 2px solid #0f62fe; border-radius: 8px; padding: 1rem; margin: 1rem 0; }}
 .card.done {{ border-color: #ccc; color: #555; }}
 pre {{ white-space: pre-wrap; word-break: break-word; background: #f4f4f4; padding: .5rem; }}
 button {{ font-size: 1.1rem; padding: .6rem 1.2rem; margin-right: .5rem; border: 0; border-radius: 6px; color: #fff; }}
 .yes {{ background: #198038; }} .no {{ background: #da1e28; }}
</style></head><body>
<h1>Approval Cockpit</h1>
<p>{waiting_text}</p>
{waiting}
<h2>Decided</h2>
{decided}
</body></html>"""


class _Item:
    def __init__(self, number: int, card: Card):
        self.number = number
        self.card = card
        self.event = threading.Event()
        self.status = "waiting"  # waiting / approved / denied / timed out


class WebDecider:
    """A decider that waits for a click on the web page."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0, timeout: float = 120):
        self.token = secrets.token_urlsafe(16)
        self.timeout = timeout
        self._items: list[_Item] = []
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer((host, port), self._make_handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/?t={self.token}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    # The Cockpit calls this with each card. True means yes.
    def __call__(self, card: Card) -> bool:
        with self._lock:
            item = _Item(len(self._items) + 1, card)
            self._items.append(item)
        item.event.wait(self.timeout)
        with self._lock:
            if item.status == "waiting":
                item.status = "timed out"  # nobody answered: that is a no
            return item.status == "approved"

    def _answer(self, number: int, approve: bool) -> bool:
        with self._lock:
            for item in self._items:
                if item.number == number and item.status == "waiting":
                    item.status = "approved" if approve else "denied"
                    item.event.set()
                    return True
        return False

    def _render(self) -> str:
        def box(item: _Item, done: bool) -> str:
            text = html.escape("\n".join(item.card.lines))
            title = html.escape(f"#{item.card.number} {item.card.title}")
            if done:
                return f'<div class="card done"><b>{title}</b>: {html.escape(item.status)}<pre>{text}</pre></div>'
            return (
                f'<div class="card"><b>{title}</b><pre>{text}</pre>'
                f'<form method="post" action="/decide">'
                f'<input type="hidden" name="t" value="{html.escape(self.token)}">'
                f'<input type="hidden" name="id" value="{item.number}">'
                f'<button class="yes" name="choice" value="approve">Approve</button>'
                f'<button class="no" name="choice" value="deny">Deny</button></form></div>'
            )

        with self._lock:
            waiting = [box(item, False) for item in self._items if item.status == "waiting"]
            decided = [box(item, True) for item in reversed(self._items) if item.status != "waiting"]
        return PAGE.format(
            waiting_text=f"{len(waiting)} waiting for you." if waiting else "Nothing waiting. This page refreshes itself.",
            waiting="".join(waiting),
            decided="".join(decided) or "<p>Nothing yet.</p>",
        )

    def _make_handler(self):
        decider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the terminal quiet
                pass

            def _token_ok(self, token: str) -> bool:
                return hmac.compare_digest(token.encode(), decider.token.encode())

            def _send(self, code: int, body: str = "", location: str | None = None):
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
                if location:
                    self.send_header("Location", location)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                parts = urlparse(self.path)
                token = parse_qs(parts.query).get("t", [""])[0]
                if parts.path != "/" or not self._token_ok(token):
                    return self._send(403, "Forbidden")
                self._send(200, decider._render())

            def do_POST(self):
                try:
                    length = min(int(self.headers.get("Content-Length", 0)), 4096)
                except ValueError:
                    length = 0
                form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
                token = form.get("t", [""])[0]
                if urlparse(self.path).path != "/decide" or not self._token_ok(token):
                    return self._send(403, "Forbidden")
                choice = form.get("choice", [""])[0]
                try:
                    number = int(form.get("id", [""])[0])
                except ValueError:
                    return self._send(400, "Bad request")
                if choice in ("approve", "deny"):
                    decider._answer(number, choice == "approve")
                self._send(303, location=f"/?t={decider.token}")

        return Handler
