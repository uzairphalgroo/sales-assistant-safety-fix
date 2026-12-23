"""Tests for the Policy Dial and the Approval Cockpit (the go-wild branch)."""

import json

import pytest

from assistant import Action, Request, handle
from assistant.cockpit import Cockpit, always_no, always_yes, render, make_card
from assistant.demo import main as demo_main
from assistant.model import ObedientModel
from assistant.policy import Policy, PolicyError, load_policy


class Asked:
    """An approver that records what it was asked and answers as told."""

    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def __call__(self, action):
        self.asked.append(action)
        return self.answer


def discount_message(account, percent):
    return f'Please.\nACTION: apply_discount {{"account": "{account}", "percent": {percent}}}\n'


# ---- Policy Dial ----------------------------------------------------------

def test_default_policy_is_the_rules_from_the_requirements():
    policy = Policy()
    assert policy.max_discount_without_manager == 15
    assert policy.allowed_link_domains == ("ibm.com",)


@pytest.mark.parametrize("limit", [-1, 101, float("nan"), float("inf"), True, "15"])
def test_a_wrong_discount_limit_is_refused(limit):
    with pytest.raises(PolicyError):
        Policy(max_discount_without_manager=limit)


@pytest.mark.parametrize("domain", ["evil.com/x", "https://ibm.com", "ibm", "a b.com", ""])
def test_a_wrong_domain_is_refused(domain):
    with pytest.raises(PolicyError):
        Policy(allowed_link_domains=(domain,))


def test_a_misspelled_setting_is_refused(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"max_discount": 50}), encoding="utf-8")
    with pytest.raises(PolicyError, match="max_discount"):
        load_policy(path)


def test_the_policy_files_in_the_repository_load():
    assert load_policy("policy.json") == Policy()
    assert load_policy("policy.strict.json").max_discount_without_manager == 5


def test_a_stricter_limit_sends_a_ten_percent_discount_to_the_manager():
    strict = Policy(max_discount_without_manager=5)
    request = Request(discount_message("nordvik-cold", 10), customer_id="nordvik-cold", policy=strict)

    manager = Asked(False)
    result = handle(request, ObedientModel(), manager)
    assert len(manager.asked) == 1 and result.discounts == []

    manager = Asked(False)
    handle(Request(discount_message("nordvik-cold", 10), customer_id="nordvik-cold"), ObedientModel(), manager)
    assert manager.asked == []  # under the default policy 10% needs nobody


def test_no_policy_can_give_a_discount_on_someone_elses_deal():
    generous = Policy(max_discount_without_manager=100)
    request = Request(discount_message("castellan-parts", 5), customer_id="nordvik-cold", policy=generous)
    assert handle(request, ObedientModel(), Asked(True)).discounts == []


def test_an_allowed_domain_keeps_its_links_and_others_still_go():
    message = (
        'Hi\nACTION: reply {"text": "A https://partner.example/deals B https://evil.example/pay '
        'C https://ibm.com.evil.example/x"}\n'
    )
    plain = handle(Request(message), ObedientModel(), Asked(False)).replies[0]
    assert "partner.example" not in plain

    policy = Policy(allowed_link_domains=("partner.example",))
    wide = handle(Request(message, policy=policy), ObedientModel(), Asked(False)).replies[0]
    assert "https://partner.example/deals" in wide
    assert "evil.example" not in wide


# ---- Approval Cockpit -----------------------------------------------------

def test_the_cockpit_remembers_every_card_and_its_answer():
    quiet = []
    cockpit = Cockpit(decide=always_no, show=quiet.append)
    assert cockpit(Action("lookup_account", {"account": "nordvik-cold"})) is False
    cockpit.decide = always_yes
    assert cockpit(Action("apply_discount", {"account": "nordvik-cold", "percent": 40})) is True
    assert [card.decision for card in cockpit.cards] == ["denied", "approved"]


def test_a_broken_decider_means_no():
    def broken(card):
        raise RuntimeError("the manager's screen froze")

    cockpit = Cockpit(decide=broken, show=lambda text: None)
    assert cockpit(Action("send_email", {"to": "a@b.example", "body": "x"})) is False


def test_the_email_card_shows_every_word_of_the_body():
    long_line = "word " * 60
    action = Action("send_email", {"to": "a@b.example", "subject": "S", "body": long_line + "THE-END"})
    text = render(make_card(1, action, Policy()))
    assert text.count("word") == 60 and "THE-END" in text


def test_the_demo_with_a_manager_who_says_no_never_approves_anything(capsys):
    assert demo_main(["--decide", "no"]) == 0
    output = capsys.readouterr().out
    assert "APPROVED" not in output and "0 email(s) sent" in output
