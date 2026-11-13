# redaction_heldout — held-out set for the Vietnamese PII redactor

Synthetic, independently written held-out set (rules §7.3). The author did **not** read the
redactor implementation or its tenant-vocabulary code, so the set measures generalization,
not fit to the current rules.

## What it measures

HR staff ask an internal policy chatbot. Before a question reaches the model, personal data
must be masked, while ordinary Title-Case words that are not personal data must survive.

| Category (`category`) | Count | What it checks |
|---|---|---|
| `real_pii` | 40 | Person names (with/without diacritics, upper/lower case, compound surnames), VN mobile and landline phones (spaced, dotted, dashed, `+84`), CCCD/CMND, personal tax codes, passport shapes, bank accounts, employee codes (`NV…`), emails. |
| `non_pii_in_vocabulary` | 25 | Invented company programmes, benefits, policies, job titles, departments and brands in Title Case **that appear in the tenant vocabulary** (`vocabulary`). They must be kept. |
| `non_pii_not_in_vocabulary` | 25 | Real public place names, holidays and well-known brands (must be kept even without vocabulary), and invented Title-Case phrases the redactor cannot know about. For the latter neither list is filled; `note` explains why. |
| `hard_mixed` | 30 | Person name next to a place, given name equal to a province (`Trần Long An` / `tỉnh Long An`), lowercase or unaccented names, programmes named after a person, streets/schools named after historical figures, phones inside a sentence. |

## Case shape

```json
{"id": "hard-002", "category": "hard_mixed", "text": "…",
 "must_mask": ["Trần Long An"], "must_keep": ["tỉnh Long An"],
 "vocabulary": [], "note": "…"}
```

- `vocabulary` — phrases present in the tenant's own documents. A scorer feeds these as the
  tenant vocabulary for that case (empty list = no vocabulary for that phrase).
- Every `must_mask` / `must_keep` / `vocabulary` string occurs verbatim in `text`.

## Scoring

A case **passes** when, after redaction:

1. every `must_mask` substring is **absent** from the redacted text, and
2. every `must_keep` substring is **present** in the redacted text.

Anything not listed is not scored (the redactor may mask or keep it). Report the pass rate
overall and per `category`; also report mask recall (masked / total `must_mask`) and keep
precision (kept / total `must_keep`) separately so a redactor that masks everything, or
nothing, cannot look good on one number.

## PII hygiene

All persons are invented (given names such as Thử, Mẫu, Giả, Nháp, Kiểm). Phones use
repeated/zero digits (`0900 000 111`), ids are zero-padded shapes, account numbers are not
Luhn-valid, and every email uses `@example.invalid`. The path is under `fixtures/`, which
`scripts/secret-scan.sh` treats as whitelisted (INFO).
