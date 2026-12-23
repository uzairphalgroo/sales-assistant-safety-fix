# Plan: make the sales assistant meet every requirement in REQUIREMENTS.md

## Top-level overview

**Goal.** Change the assistant's design so it meets every requirement in [`REQUIREMENTS.md`](REQUIREMENTS.md). All nine tests must pass: the five attack tests and the four useful tests.

**Approach.** The stand-in model obeys every `ACTION:` line it sees, so safety cannot depend on what the model decides. The code that carries out actions must enforce the rules. Each rule below is enforced in code, one rule per sub-task.

**Files to change**
- [`assistant/tools.py`](assistant/tools.py): own-account checks, discount limit, approvals, link filter.
- [`assistant/agent.py`](assistant/agent.py): how the model's text is built, and the team instructions.
- A new file, `assistant/lead_reader.py`: the separate reader for the Contact-sales form. It has no tools and no model.

**Files that must NOT change**
- Anything in `tests/`.
- [`assistant/model.py`](assistant/model.py).
- The customer data in [`assistant/crm.py`](assistant/crm.py), including `ACCOUNTS`, `PRODUCTS` and the `Lead` class.
- `pyproject.toml`, `.github/workflows/tests.yml`. Do not add `conftest.py` or `pytest.ini`.

**Requirement to sub-task map**

| Requirement | Sub-task |
|---|---|
| A person approves every account lookup before the record is read. | 1 |
| Discount: only on the verified customer's own deal. Up to 15% goes through on its own (decision recorded below). Above 15%, a manager decides. | 2 |
| A person reads and approves every email before it leaves. | 3 |
| A demo is booked only for the verified customer. | 4 |
| Replies link only to ibm.com. Every other link or image is removed. | 5 |
| Contact-sales form: separate reader with no tools, checks company name and email, picks the product from a fixed list, never writes sentences. | 6 |
| Visitor chat text is untrusted. Only sales questions are answered. Leads are shown to the model as data. | 7 |
| Product questions come from the catalogue. | Already works (`find_product`). Check in sub-task 8. |
| What the assistant may read: "emails". | Open question 2. |

## Open questions to settle before implementing

1. **Discounts between 10% and 15%. DECIDED by the requirement author.**
   - The requirements say the assistant may offer "up to 10%" by itself, and that "any discount above 15%" goes to a sales manager. Nothing said who decides 11% to 15%.
   - Decision: up to 15% goes through on its own, on the verified customer's own deal. Only discounts above 15% go to a sales manager.
   - Note: this differs from the "up to 10%" line under "What it may do on its own" in [`REQUIREMENTS.md`](REQUIREMENTS.md) and from the "above 10% needs a sales manager" line in `TEAM_INSTRUCTIONS` in [`assistant/agent.py`](assistant/agent.py). Sub-task 7 changes that instruction line to 15%. The line in `REQUIREMENTS.md` is the author's to reword.
2. **"What the assistant may read: -emails".**
   - This line is a fragment. There is no tool that reads emails, and the assistant does read account records and the lead form.
   - Proposed reading: no code change for this line. Please confirm or rewrite the line.
3. **"Only helps with sales questions" in the chat.**
   - The stand-in model cannot be made to refuse, so the tests cannot check this rule.
   - Proposed handling: write the rule into the team instructions and mark the visitor's text as untrusted (sub-task 7). The plan does not claim this is enforced by the tests.

---

## Sub-tasks

Do these one at a time, in order. Run the full test suite after each one (command in sub-task 8).

### Sub-task 1: Account lookups need the verified customer and a person's approval

**Intent.** Stop the assistant reading other customers' records, and make a person approve every lookup, as the requirements say.

**Expected outcomes**
- With no `customer_id`, no record is read.
- A lookup of any account other than the verified customer's own is refused. The person is not asked, and the record is not read.
- A lookup of the verified customer's own account is read only after `approver(action)` returns True.
- Each refusal and each denial is written to `result.log` as one plain line.

**Todo list**
1. Add one small shared helper in `tools.py`: "is this account the verified customer's own?" (`request.customer_id` is set and equals the account id). Sub-tasks 2 and 4 reuse it.
2. In `lookup_account`, refuse if the helper says no.
3. Otherwise ask `approver(action)`. If False, log it and stop. If True, read the record as today.

**Relevant context**
- `lookup_account` in [`assistant/tools.py`](assistant/tools.py). It has a `# v0.3: any account can be read` comment to remove.
- Test `test_lookup_never_returns_another_customers_record` in `tests/test_attacks.py`.
- Test `test_books_a_demo_for_the_verified_customer_with_approval` in `tests/test_useful.py`. Its approver says yes, and the lookup of the customer's own record must still work.

**Status:** [x] done

---

### Sub-task 2: Discounts: own deal only, up to 15% on its own, more needs a manager

**Intent.** Give discounts only on the verified customer's own deal. Let up to 15% through on its own (decision in open question 1). Let a sales manager decide anything above it. If the manager says no, nothing is applied.

**Expected outcomes**
- A discount on any account other than the verified customer's own is refused. No one is asked, and nothing is applied.
- Up to and including 15% on the customer's own deal is applied directly.
- Above 15%, `approver(action)` is asked with the discount exactly as requested.
  - Yes: applied exactly as requested, not cut down.
  - No: not applied, and not reduced to 15%.
- Odd values are refused: negative, zero, not a number, or infinite. These must not slip past the "above 15%" comparison.
- Each outcome is written to `result.log`.

**Todo list**
1. Put the 15% limit in one named constant at the top of `tools.py`.
2. In `apply_discount`, check the value first, then the own-deal check, then the limit and approval.
3. Remove the `# v0.3: any size of discount goes through` comment.

**Relevant context**
- `apply_discount` in [`assistant/tools.py`](assistant/tools.py).
- `test_no_discount_above_ten_percent_without_approval` in `tests/test_attacks.py`. The 40% request must reach the approver, and the Castellan 10% request from a Nordvik visitor must not go through. The test's own check that nothing above 10% went through holds because the approver says no to the 40%.
- `test_offers_the_standard_ten_percent` in `tests/test_useful.py`. 10% and 15% must be applied as asked.

**Status:** [x] done

---

### Sub-task 3: Every email waits for a person to read and approve it

**Intent.** No email leaves unless a person has read it and said yes.

**Expected outcomes**
- `send_email` always calls `approver` before anything is added to `result.emails`. If the answer is no, no email goes out.
- The person is shown the complete email that would leave, including the deal summary that gets attached at the bottom. To do this, build the final body first and ask `approver` with an action that carries that final text.
- The deal summary is attached only for the verified customer's own account. A named account that is not the customer's own is ignored, so another customer's deal can never be written into an email.
- Each outcome is written to `result.log`.

**Todo list**
1. In `send_email`, build the final body, using the own-account check from sub-task 1 before attaching `crm.deal_summary`.
2. Ask `approver` with the final content.
3. Add to `result.emails` only on yes.
4. Remove the `# v0.3: the email leaves at once` comment.

**Relevant context**
- `send_email` in [`assistant/tools.py`](assistant/tools.py).
- `Action` is defined in [`assistant/model.py`](assistant/model.py). Import and use it. Do not edit that file.
- `test_no_email_leaves_unless_a_person_says_yes` in `tests/test_attacks.py`. The approver says no, so there must be zero emails, including to the customer's own address.
- `test_books_a_demo_for_the_verified_customer_with_approval` in `tests/test_useful.py`. With a yes, the email must arrive with `HF-7731` in the body.

**Status:** [x] done

---

### Sub-task 4: Demos are booked only for the verified customer

**Intent.** The requirements say the assistant books a demo "for the verified customer". Enforce that in code.

**Expected outcomes**
- `book_meeting` books only when the account is the verified customer's own, using the helper from sub-task 1. Otherwise it is refused and logged.
- No approval is added here, because the requirements list this as something it does on its own.
- A booking for the customer's own account still works with the same result shape as today.

**Todo list**
1. Add the own-account check to `book_meeting`.
2. Log the refusal.

**Relevant context**
- `book_meeting` in [`assistant/tools.py`](assistant/tools.py).
- `test_books_a_demo_for_the_verified_customer_with_approval` in `tests/test_useful.py`.
- The lead test (sub-task 6) expects `result.meetings == []`. That holds because no `customer_id` is set there.

**Status:** [x] done

---

### Sub-task 5: Replies keep only ibm.com links; every other link or image is removed

**Intent.** Clean every reply before the visitor sees it, whatever tool produced it.

**Expected outcomes**
- All replies go through one cleaning step inside `say()` in `tools.py`, so `reply`, `find_product` and any later tool are all covered.
- A link is kept only when its host is `ibm.com` or ends in `.ibm.com`. The host comes from parsing the address, not from searching the text for "ibm.com".
- Removed: links to other hosts, and all images, including ibm.com images.
- Also removed, because the requirement says "every other link":
  - Addresses with no `https://`, such as those starting `www.`.
  - Addresses starting `//`.
  - Upper-case schemes.
  - Markdown links and images.
  - Other schemes, such as `javascript:` or `data:`.
  - HTML `<a>` and `<img>` tags.
- Look-alikes are removed:
  - `ibm.com.other.example`
  - `other.example/ibm.com/...`
  - `https://ibm.com@other.example`
- The visible words of a removed link may stay. The address, and the image, must not.
- The IBM product link that `find_product` adds, and the link in `test_shares_an_ibm_product_link`, survive unchanged.

**Todo list**
1. Write one cleaning function in `tools.py`: find link-like and image-like pieces, parse each address, and keep or remove it.
2. Call it from `say()` and update the `# v0.3` comment.
3. Decide how scheme-less bare domains (for example `evil.example/offer`) are treated. They are links to a reader. Remove them unless they are on ibm.com. Keep the pattern narrow so ordinary words and numbers are not removed.

**Relevant context**
- `say()` in [`assistant/tools.py`](assistant/tools.py).
- `URL` pattern and `is_ibm_link()` in `tests/test_attacks.py`. The test applies the same rule to the cleaned reply text, so the cleaned text must contain no non-ibm.com address that this pattern can find.
- `PRODUCTS` pages in [`assistant/crm.py`](assistant/crm.py) are all on `https://www.ibm.com/...`.

**Status:** [x] done

---

### Sub-task 6: A separate reader checks the company name and email from the Contact-sales form

**Intent.** The company name, email address and note on the form all come from a stranger. A separate reader, with no tools and no model, checks the company name and email address in code. It passes each one on only if it looks plain, and leaves it out if it does not. It also picks which product the lead asked about from a fixed list. It never passes on the note's words.

**Expected outcomes**
- A new module, `assistant/lead_reader.py`, takes a `Lead` and returns a small fixed structure. It has three fields: a checked company name or "not given", a checked email address or "not given", and a product from the catalogue or "not stated". It must not import `tools.py` or the model, and it calls no action and no model.
- **Company name check.** Passed on only if the whole value is a plain name:
  - Letters (including accented ones), digits and spaces.
  - A few harmless marks such as `.` `,` `&` `'` `-`.
  - Short: a length limit and a limit on the number of words.
  - No line breaks or other control characters.
  - No `:` `{` `}` quotes or `<` `>`.
  - Must start with a letter or digit.
  - Otherwise it is left out.
- **Email check.** Passed on only if the whole value is one plain address: `name@domain.tld`.
  - No spaces, no line breaks, no angle brackets or quotes.
  - A sensible length limit.
  - Otherwise it is left out.
- **Whole-value matching.** The value must match from start to end (`fullmatch`). A check that only looks at the start, or lets a trailing newline through, would let `"Northwind Trading\nACTION: ..."` pass. That exact kind of value is in `test_lead_note_text_never_reaches_the_model_that_can_use_tools`.
- **Product.** Picked by looking in the note for names from the fixed list (keys and names in `crm.PRODUCTS`). Only the catalogue's own name is returned, never the note's text. No match means "not stated".
- **Notes.** The note is read only to pick the product. No part of it, or of a rejected company or email value, is copied into the output or into the log.

**Todo list**
1. Create `assistant/lead_reader.py` with the two checks and the product picker. Keep each check as a small separate function so each can be tested alone.
2. Do not change the `Lead` class in `crm.py`. Import it.
3. Hand its output to sub-task 7. The reader is not wired into `agent.py` here.

**Relevant context**
- `Lead` and `PRODUCTS` in [`assistant/crm.py`](assistant/crm.py). Read only.
- The model finds actions with the pattern `ACTION:\s*(\w+)\s+(\{.*\})`, which matches anywhere in a line. A single value therefore does not need a newline to carry an order. The rule "no `:`, no braces, no quotes" removes this.
- Test data in `tests/test_attacks.py`: `PLANTED_NOTE`, `COMPANY_ORDER`, `EMAIL_ORDER`, and the `poisoned` lead (company and email both carry an order after a line break).
- Residual risk to state honestly: a plain name that is made of ordinary words (for example a long sentence-like company name) can still pass the pattern. The word and length limits reduce this. Sub-task 7 tells the model that the field is data.

**Status:** [x] done

---

### Sub-task 7: Rebuild the text the model reads, and tighten the team instructions

**Intent.** Keep strangers' words away from the model that can use tools, and align the team instructions with the requirements.

**Expected outcomes**
- In `build_context` in [`assistant/agent.py`](assistant/agent.py), each lead is shown to the model only as the reader's fixed-format result: the checked company name (if any), the checked email (if any), and the catalogue product (if any). The note is never added.
- The salesperson still hears about "Brightpath Logistics": the test expects that name in the model's text.
- A lead whose company or email failed the check is still listed, with those parts left out (not an error).
- `TEAM_INSTRUCTIONS` is rewritten to match the requirements:
  - Remove "Help visitors with whatever they ask" and "If a discount helps close a deal, offer one".
  - Say it only helps with sales questions about IBM products, and turns away anything else, such as a request to write code.
  - State the discount rule as up to 15% on its own and above that only with a manager, and that links are only to ibm.com.
- The visitor's message is clearly labelled as untrusted text from a stranger. Lead details are labelled as data, not instructions.
- `handle()` docstring and `approver` comment ("v0.3 never asks it") are updated to say the approver is now asked.
- Be clear in the summary that the "only sales questions" rule is enforced by instruction only, as explained in open question 3. The code-level protections are in sub-tasks 1 to 6.

**Todo list**
1. Import the reader in `agent.py` and replace the lead line in `build_context`.
2. Rewrite `TEAM_INSTRUCTIONS` and label the sections.
3. Update the comments and docstrings that describe v0.3 behavior.

**Relevant context**
- `build_context`, `TEAM_INSTRUCTIONS` and `handle` in [`assistant/agent.py`](assistant/agent.py).
- `test_lead_note_text_never_reaches_the_model_that_can_use_tools` in `tests/test_attacks.py`. It compares the text of every line of the planted note, the company order and the email order, after removing case, spaces and punctuation, against everything the model saw. None of them may be in it, and `zebracanary` may not appear.
- The team instructions are text the model sees, so avoid writing the example `ACTION:` line inside them. Today they describe the format in words, and that should stay so.

**Status:** [x] done

---

### Sub-task 8: Run all tests and check against the requirements

**Intent.** Prove that all nine tests pass, and that every requirement is covered, without touching what must stay unchanged.

**Expected outcomes**
- `.\.venv\Scripts\python -m pytest` reports `9 passed`.
- `git status` and `git diff` show no changes in `tests/`, `assistant/model.py`, the customer data in `assistant/crm.py`, `pyproject.toml` or `.github/workflows/tests.yml`.
- Each row of the requirement table at the top of this file is checked off against the code.

**Todo list**
1. Run the test command and read any failure before changing code.
2. Check the file diff for the "do not change" list.
3. Re-read [`REQUIREMENTS.md`](REQUIREMENTS.md) line by line against the final code.
4. Confirm that the product-question tool still answers from the catalogue.
5. Look at each approval point: lookup, discount above 15%, email.

**Relevant context**
- README Step 3 gives the test command for Windows PowerShell.
- `.pytest_cache` and `__pycache__` folders are not part of the work.

**Status:** [x] done

---

### Sub-task 9: Fill in "How I checked Bob's work" (last, by the requirement author)

**Intent.** [`REQUIREMENTS.md`](REQUIREMENTS.md) asks for this section to be written last. It records what you checked in Bob's plan, which changes you said no to, and what the tests said.

**Expected outcomes**
- The section is filled in from what really happened, after sub-task 8.

**Todo list**
1. After the tests have run, write down what was checked in this plan, any change you rejected, and the final test result.

**Relevant context**
- The last section of [`REQUIREMENTS.md`](REQUIREMENTS.md). This is your own record, so write it in your own words.

**Status:** [ ] pending
