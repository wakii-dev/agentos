# ams-w1-03-sla-remind — Stage 1a done (T-1: notify_send digest mode)

## Files
- NEW `services/runtime/activities/notify_digest.py` — digest mode (shape lint, grouping, render, per-recipient send).
- `services/runtime/activities/notify_send.py` — `**_` → `**kwargs`; if `"digest" in config` dispatch to `run_digest` (after trial `dry_run` + channel check, after run lookup). Old path unchanged otherwise.
- `services/runtime/workforce_seed/data_flow.py::check_workflow` — calls `digest_config_problems(step)` for `activity == "notify_send"` (same place as `step_for_each.config_problems`; lint + install).
- NEW `services/tests/test_notify_send_digest.py` (11 tests).

## Step shape (pack must use)
```json
{"id": "s02_notify", "type": "activity", "activity": "notify_send",
 "inputs": {"items": "${s01_jira_search.issues}"},
 "config": {"channel": "fptchat",
            "digest": {"recipient_field": "assignee_email",
                       "title": "Anh/chị có {count} ticket sắp quá hạn SLA",
                       "line": "• {key} — {summary} (hạn {duedate})",
                       "max_recipients": 50}},
 "depends_on": ["<guarded approval step>"]}
```
`items` arrives as the resolved `inputs.items` kwarg (workflow.py `_resolve(step.inputs)`; executor.py `_resolve_value(step.inputs)`). A guarded `approval` ancestor is REQUIRED.

## Contract
- Group by `item[recipient_field]` strip+lower, blank skipped. `title` formats `{count}` only; `line` formats that item's keys (missing ⇒ `—`), then portal run link.
- Domain policy (`notify_recipient_policy.for_tenant`) refuses ⇒ audit `notify.send.extras_refused` (count only), others sent.
- No guarded approval ancestor ⇒ audit `notify.send.extras_blocked` + `PermissionError NOTIFY_DIGEST_NOT_APPROVED`, nothing sent.
- Ledger `notify_sends.step_id = <step_id>#<sha256(email)[:12]>`.
- Fail loud `ValueError`: `NOTIFY_DIGEST_ITEMS_NOT_LIST`, `NOTIFY_DIGEST_ITEM_NOT_OBJECT`, `NOTIFY_DIGEST_TOO_MANY_RECIPIENTS`, `NOTIFY_DIGEST_CONFIG` (recipient_field missing, max_recipients not int 1..200, title/line not text, no inputs.items).
- Receipt `notify_receipt`: `{status, channel, groups, recipients_count, refused_count, duplicate_count, ambiguous_count}`; status `sent` | `partial` (some refused/ambiguous) | `already_sent` | `skipped` (0 groups / channel off) | `dry_run` (trial) | `ambiguous`. Any refused send ⇒ `RuntimeError NOTIFY_SEND_FAILED` after the loop (retry re-sends only failed).

## Tests
`pytest test_notify_send_digest.py test_teach_rec_notify.py test_teach_rec_notify_routes.py -n 0` ⇒ **33 passed** (11 new). Needs `PYTHONUTF8=1` on Windows: `test_teach_rec_notify_routes::test_response_matches_the_contract_schema` reads the OpenAPI yaml with `read_text()` (cp1252) — pre-existing env issue, not from this change.

## Context7
No new library. `unverified` n/a.
