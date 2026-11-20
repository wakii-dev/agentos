# Review 1 — approval-picker-dropdown (#2347)

Branch `feat/2347-approval-picker-dropdown` vs `origin/ci`. Spec read first: `docs/specs/approval-picker-dropdown.html` (R-1..R-11, OQ decisions A / "— Chọn —" / "+ Thêm ▾" / show code when no name).

Run: `npx vitest run src/components/approvals src/lib/approvalAmendments.test.ts` → 10 files, 129 tests passed. Backend tests, `check:i18n`, `check:fe` were NOT run (no cluster here), so the Python behaviour below comes from reading the code.

**Verdict: NEEDS_CHANGES** (2 × P1, 3 × P2, 5 × P3).

## Findings

### P1-1 Any non-listed exception from one lookup turns `GET /approvals` into a 500 (confirmed)
`_approval_labels._lookup` catches only `_LOOKUP_ERRORS = (HTTPException, McpCallError, OptionsSourceError, TimeoutError, OSError)`. `attach_labels` awaits `asyncio.gather(...)` without `return_exceptions=True`, so the first other exception propagates out of `list_approvals`. `_approval_options.choices` raises `refused(...)` (an `AppException` from `workflow_problem`) when the input is no longer editable, and `parse_source`/`_bound`/`_suggested` can raise `ValueError`/`KeyError`-style errors. R-7/R-11 say the list must stay 200 whatever the lookup does. The route test only raises `OSError`.
Fix: catch `Exception` per lookup (count `outcome="error"`, log only the type) or use `gather(return_exceptions=True)`; add a test raising `AppException` and `ValueError`.

### P1-2 Worst-case latency of `GET /approvals` is ~30 s and failures are never cached (confirmed)
`CONCURRENCY=5`, `LOOKUP_TIMEOUT_S=3`, up to 50 reads: a hung source gives ceil(50/5)×3 = 30 s with no overall deadline (the timeout wraps only `choices`, the semaphore wait is outside it, which is right per read but there is no aggregate bound). Timeout/error results write nothing to `_CACHE`, so the next poll of the list pays the same cost again and keeps hammering the dead source. The test `test_timeout_returns_within_bound` covers one lookup only. R-11 ("không làm chậm danh sách") is not met for the aggregate.
Fix: one overall deadline around the gather (e.g. 3–4 s, `asyncio.wait(timeout=…)`, cancel the rest), plus a short negative cache (30–60 s) for timeout/error keyed like the positive entries.

### P2-1 Cache is shared across approvers although the read is done with the approver's PAT (likely)
Key is `(tenant, run_id, input, value)`; the approver `sub` is not in it. Approver A's lookup (A's PAT, A's source permissions) fills the cache and approver B, who sees the same row and may have a different PAT/permission set, gets A's result without any read as B. Consequences: (a) a name B's own token could not resolve is shown to B (the value is already on B's card, so the exposure is the display name only, but this breaks "read as the approver" in the spec/Design); (b) the reverse is worse in practice: A's token with narrower scope returns "no match", `None` is cached for 5 min, and every approver sees codes only (negative poisoning). Cross-tenant isolation itself is fine: `run_id` is in the key and rows are limited by `_only_assigned`.
Fix: add `sub` to the key (cost: one lookup per approver per 5 min) or cache positives only and key negatives by `sub`. Add a test with two subs.

### P2-2 Clicking the trigger while open can fail to close on browsers that do not focus buttons on click (possible)
Wrapper `onBlur` closes when `relatedTarget` is null. Safari (and Firefox on macOS) do not focus a `<button>` on mouse click, so the search input blurs with `relatedTarget = null` → `setOpen(false)`, then the button `onClick` runs `setOpen(v => !v)` and reopens. The `onMouseDown` `preventDefault` wrapper covers only the panel, not the trigger. Needs a manual check in Safari; the jsdom tests cannot show it.
Fix: `onMouseDown={(e) => open && e.preventDefault()}` on the trigger (or close on `onMouseDown` and ignore the following click).

### P2-3 No test for the exact boundary the spec calls out: `editable_inputs[].labels` as served by the route
`test_route_attaches_labels_for_a_decider` stubs `attach_labels`/`choices`; the real shape `{labels: {code: name}}` is exercised on the FE side only with hand-written fixtures (`editableInputsOf` + `labelsOf`). `labelsOf` also drops non-string values silently and returns `undefined` for an empty map, which is fine, but no test crosses the two sides with one value. (G8 boundary-shape: both sides read, field names match — `labels`, `{[value]: string}` — so this is a coverage gap, not a mismatch.)
Fix: one backend test that asserts the serialized row JSON, and keep the FE fixture literally equal to it.

### P3-1 Lookups past the cap are dropped silently and cached keys still use cap slots
`_plan()` truncates with `plan[:MAX_LOOKUPS]` in row order; no metric/log says rows were skipped, and entries that are already cached still count toward the 50. Later rows lose names without a trace. Add a counter (`outcome="skipped"`) and apply the cap after removing cached items.

### P3-2 Dependent-source inputs never get names; each prefilled lookup does two source reads
`choices(...)` is called with `edits=""`, so a list that depends on another field returns the "Chọn … trước" reason and nothing is cached (silent, codes shown). Also `choices` always runs `_suggested(..., query=query)` first, so a prefilled-value lookup costs a second source read. Acceptable for now; record in Design as a known limit.

### P3-3 Combobox semantics deviate from APG select-only
The `role="combobox"` button keeps `aria-expanded`/`aria-controls`, but focus moves to the inner `role="searchbox"`; screen readers announce the searchbox and lose the expanded/combobox state. `aria-controls` on the closed trigger points to an id that is not in the DOM. `role="option"` `<li>` contains a `<button>` (interactive content inside an option). Group titles are `role="presentation"`, so the "Đề xuất / Tất cả" headings are not announced. Suggest `role="group"` with `aria-labelledby` around each group and dropping `aria-controls` while closed. Keyboard: ↑/↓/Enter/Esc/Tab behave as R-9 describes; Home/End are absent (optional in APG).

### P3-4 Authorization of the label read is the list's, not `_decidable`'s
Labels are attached only when `authorize(p, "approvals.decide")` is true (✅ matches the spec) and rows come from `_visible_rows` → `_only_assigned`. The `options` route additionally runs `_decidable` (role gate, SoD, run-ended). The list path skips those, so an assigned approver who is the run initiator, or whose role gate fails, still triggers reads and sees names. The names are for codes already on the card; low risk, but document the difference in Design.

### P3-5 Spec §Design technology table
The part of the spec I read still shows the freshness table as "Cần tra ở T-1". Confirm it was filled in the final text (G3) before merge.

## Checks that came out clean
- Labels only for callers with `approvals.decide`; PAT taken from `bearer`, passed to `choices`; no value/name logged (only `type(exc).__name__`); metrics added; `/options` route and `decide.amendments` unchanged (diff shows only `list_approvals`).
- Cache is bounded (5000 entries, expired entries pruned first, then cleared).
- `field.setdefault("labels", {})` mutates fresh dicts built per request by `editable_fields`, so no cross-request bleed.
- FE: `labelOf` ignores `""`, name == code and non-strings; `labels["constructor"]` style keys cannot yield a function name. `ApprovalAmendFields` uses `field.labels` (run values) for "Đã sửa (trước: …)" and `names` (labels + just-picked) elsewhere, as R-5 says. The `off && !singlePicker` change avoids a duplicate warning badge.
- Blur/focus: wrapper `onBlur` + `mousedown` `preventDefault` (non-INPUT targets only) keeps focus in the search box for row clicks; Esc stops propagation and returns focus to the trigger.
- File sizes: Picker 192, List 161, AmendFields 188 (tsx ≤ 300); `_approval_labels.py` 155, `routes_approvals.py` 392 (≤ 400), `_approval_options.py` 418 (unchanged, ≤ 500); `approvalAmendments.ts` 202.

## Scope vs R-1..R-11
| R | Status | Note |
|---|---|---|
| R-1 dropdown closed state | ✅ | name bold + code + chevron + "— Chọn —"; tests pass |
| R-2 source tag | ✅ | "Đề xuất" / "Ngoài danh sách đề xuất" / none |
| R-3 list groups, ✓, has_more, typed row | ✅ | |
| R-4 chosen label kept | ✅ | `chosen` map in AmendField |
| R-5 name + code on side lines | ✅ | "trước" uses `field.labels` |
| R-6 multiple chips + "+ Thêm ▾" | ✅ | dedupe via `multiItems` |
| R-7 `labels` from GET /approvals | ⚠️ | works; P1-1 breaks "always 200", P2-1 cache keying, P2-3 coverage |
| R-8 one generic path | ✅ | no input-name branches |
| R-9 APG select-only keyboard/ARIA | ⚠️ | keyboard ok; P2-2, P3-3 |
| R-10 i18n + guides | ✅ (unverified) | `en`/`vi` keys and both guides changed; `check:i18n` not run by me |
| R-11 limits, timeout, cache, metric | ❌ | per-read limits exist; aggregate latency unbounded (P1-2), failures not cached |
