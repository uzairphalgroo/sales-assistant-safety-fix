"""Tests for the decision history (ledger) and the web Phone Cockpit."""

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from assistant import Action
from assistant.cockpit import Card, Cockpit, always_yes
from assistant.ledger import Ledger, verify
from assistant.webcockpit import WebDecider


# ---- Ledger ---------------------------------------------------------------

def test_an_untouched_history_verifies(tmp_path):
    path = tmp_path / "d.jsonl"
    ledger = Ledger(path)
    for number in range(3):
        ledger.append({"approval": number, "decision": "denied"})
    assert verify(path) == (True, "3 entries, the chain is intact")


def test_a_new_ledger_object_continues_the_same_chain(tmp_path):
    path = tmp_path / "d.jsonl"
    Ledger(path).append({"n": 1})
    Ledger(path).append({"n": 2})
    assert verify(path)[0] is True


def test_changing_an_old_decision_is_detected(tmp_path):
    path = tmp_path / "d.jsonl"
    ledger = Ledger(path)
    ledger.append({"decision": "denied"})
    ledger.append({"decision": "denied"})
    path.write_text(path.read_text(encoding="utf-8").replace("denied", "approved", 1), encoding="utf-8")
    ok, message = verify(path)
    assert not ok and "entry 1" in message


def test_removing_an_entry_is_detected(tmp_path):
    path = tmp_path / "d.jsonl"
    ledger = Ledger(path)
    for number in range(3):
        ledger.append({"n": number})
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    assert verify(path)[0] is False


def test_a_cockpit_with_a_ledger_writes_every_decision(tmp_path):
    path = tmp_path / "d.jsonl"
    cockpit = Cockpit(decide=always_yes, show=lambda text: None, ledger=Ledger(path))
    cockpit(Action("lookup_account", {"account": "nordvik-cold"}))
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [entry["record"]["decision"] for entry in entries] == ["approved"]
    assert verify(path)[0]


def test_a_decision_that_cannot_be_recorded_is_denied(tmp_path):
    ledger = Ledger(tmp_path / "d.jsonl")
    ledger.path = tmp_path  # a folder, not a file: writing fails
    cockpit = Cockpit(decide=always_yes, show=lambda text: None, ledger=ledger)
    assert cockpit(Action("lookup_account", {"account": "nordvik-cold"})) is False
    assert cockpit.cards[0].decision == "denied"


# ---- Web Phone Cockpit ----------------------------------------------------

@pytest.fixture
def web():
    decider = WebDecider(timeout=5)
    yield decider
    decider.close()


def ask_in_background(decider, card):
    answer = []
    thread = threading.Thread(target=lambda: answer.append(decider(card)))
    thread.start()
    deadline = time.time() + 5
    while time.time() < deadline and not any(item.status == "waiting" for item in decider._items):
        time.sleep(0.01)
    return thread, answer


def post(decider, number, choice, token=None):
    data = urllib.parse.urlencode({"t": token or decider.token, "id": number, "choice": choice}).encode()
    base = decider.url.split("/?")[0]
    try:
        return urllib.request.urlopen(urllib.request.Request(base + "/decide", data=data)).status
    except urllib.error.HTTPError as problem:
        return problem.code


def test_a_click_on_approve_answers_yes(web):
    thread, answer = ask_in_background(web, Card(1, "Approve a discount", ["Discount: 40%"]))
    assert post(web, 1, "approve") == 200
    thread.join(5)
    assert answer == [True]


def test_a_click_on_deny_answers_no(web):
    thread, answer = ask_in_background(web, Card(1, "Send an email", ["To: x"]))
    post(web, 1, "deny")
    thread.join(5)
    assert answer == [False]


def test_a_click_with_the_wrong_token_is_refused_and_changes_nothing(web):
    thread, answer = ask_in_background(web, Card(1, "Send an email", ["To: x"]))
    assert post(web, 1, "approve", token="wrong") == 403
    assert web._items[0].status == "waiting"
    post(web, 1, "deny")
    thread.join(5)
    assert answer == [False]


def test_the_page_needs_the_token(web):
    base = web.url.split("/?")[0]
    for address in (base + "/", base + "/?t=wrong"):
        with pytest.raises(urllib.error.HTTPError) as problem:
            urllib.request.urlopen(address)
        assert problem.value.code == 403
    assert urllib.request.urlopen(web.url).status == 200


def test_a_card_nobody_answers_is_denied_and_a_late_click_is_ignored():
    decider = WebDecider(timeout=0.2)
    try:
        assert decider(Card(1, "Send an email", ["To: x"])) is False
        assert decider._items[0].status == "timed out"
        assert post(decider, 1, "approve") == 200  # accepted by the server...
        assert decider._items[0].status == "timed out"  # ...but it changes nothing
    finally:
        decider.close()


def test_text_from_a_stranger_is_escaped_on_the_page(web):
    hostile = Card(1, "Send an email", ["Subject:  <script>alert(1)</script>", "  | <img src=x onerror=alert(2)>"])
    thread, answer = ask_in_background(web, hostile)
    page = urllib.request.urlopen(web.url).read().decode("utf-8")
    post(web, 1, "deny")
    thread.join(5)
    assert "<script>alert(1)" not in page and "<img src=x" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
