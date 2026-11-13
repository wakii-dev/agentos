# overnight-debt-burndown — S1-b: onboarding intent at the routing tier — handoff

> Spec `docs/specs/overnight-debt-burndown.html` · T-3 (R-3) · branch `feat/v3-tax-recon-onboarding` · **NOT committed**.
> api + worker were redeployed to `kind-agentos` (`deploy-fast.sh api worker`, exit 143 the first time) and checked: pods Running, `/api/healthz` 200, deployed source checked with `kubectl exec … grep`.
> Owner: KhoiPD@fpt.com · 2026-10-20

## Verdict

| Item | State |
|---|---|
| TD-0614: near-duplicate names ⇒ clarify | ✅ `gateway._confusable` + `grounding.confusable_with`. Red-when-reverted was checked: 2 tests fail with the check disabled. |
| 4 known misses (G-A status granularity · G-B unaccented command · G-C work-verb class) | ✅ All 4 pass on the golden (1.000 on both doors). |
| TD-0613: lanes retire what they publish; intent golden on a clean, dedicated fixture | ✅ for the Python lanes (`device_recon`, `intent_chat`), run on kind. ⚠️ The Playwright `teach` lane `afterAll` retire was written and type-checked but **not run** (8-minute real-model lane, outside this slice's verify list). |
| kb Playwright lane 15/15 | ✅ |
| Blind held-out ≥ 0.95 | ❌ **0.927 on both doors, false_run 0.** I stopped here under the two-attempt rule (§13.3.6); details below. |

## Files changed

**New**
- `services/runtime/intent/grounding.py`: name grounding on folded tokens and word pairs, the interrogative class, the work-verb class, near-duplicates.
- `services/tests/test_intent_grounding.py`: 29 tests.
- `scripts/e2e/e2e_teardown.py`: shared teardown. `Published` records workflows and runs; `retire_all` cancels live runs and deprecates workflows; `retire_leftovers` sweeps what crashed runs left behind. All of it goes through the API as the lane's own user.
- `services/ui-v2/e2e/helpers/api.ts`: `apiCall` (in-page fetch through the BFF, cookie + CSRF), `retireWorkflows`, `laneMarkerAgeMs`.
- `scripts/e2e/fixtures/intent_heldout/chat_routes_heldout.json` (62 items) and `chat_routes_heldout_2.json` (55 items). Two independent agents wrote these blind.

**Edited**
- `services/runtime/intent/router.py`:
  - `decide(names=…)`;
  - `_mood_label` grounds status, and teach uses `asks_beyond_topic`;
  - `_command_target` grounds commands, but only among workflows the kNN offered.
- `services/runtime/intent/mood.py`:
  - `strip_leads`;
  - `CREATE_VERBS` / `AUTOMATION_NOUNS` (teach class);
  - run-progress frames: "lần chạy" + a question, and "đang (ở) bước";
  - `asks_beyond_topic`.
- `services/runtime/intent/gateway.py`:
  - passes `names` to `decide`;
  - `_status_of` (status granularity whichever stage chose the label);
  - `_confusable` (TD-0614);
  - a question with no info marker also goes through the mood readout.
- `services/runtime/intent/context.py`: `AllowedLabels.names` (workflow id → name).
- `services/tests/test_intent_chat_kinds.py`: one assertion updated. A command naming one workflow is now grounded, so T1 is not called (`choose: 0`). This change is intended.
- `scripts/e2e/intent_chat_e2e.py`:
  - dedicated user `E2E_INTENT_USER` (default `e2e-api-peer`);
  - before measuring, sweeps leftovers, then fails loud if any foreign published workflow remains;
  - creates the golden workflows fresh and retires them in `finally`;
  - new `--golden FILE` flag.
- `scripts/e2e/device_recon_e2e.py`: shared teardown, plus a startup sweep and run cancellation. A new check, "teardown …", brings the lane to 25 checks.
- `services/ui-v2/e2e/helpers/kb.ts`: `waitForFaqPublished` now uses `apiCall`. The `localStorage` token read is removed (I-3).
- `services/ui-v2/e2e/teach.spec.ts`: shared `apiCall`; O-1 `afterAll` retires this run's workflow and any `e2e-ui-*` older than 1 hour.
- `services/ui-v2/e2e/auth.setup.ts`: comments only.

**Not touched:** `Makefile`.

## Golden numbers (over the ingress)

All runs used the clean, dedicated fixture (`e2e-api-peer`):
- the startup sweep found 0 leftovers;
- the golden workflows were created fresh and retired afterwards (3/3).

| Set | Door | strict | router_t0 | t1_strict | lenient | false_run |
|---|---|---|---|---|---|---|
| Golden (70) | portal / cowork | **1.000 / 1.000** | 0.629 | 1.000 | 1.000 | **0 / 0** |
| Held-out 1 (62), first pass, blind | portal / cowork | 0.887 / 0.903 | 0.710 | 0.789 / 0.842 | 0.919 / 0.935 | **4 / 3** |
| Held-out 1, after fix round 2 (**no longer blind**) | portal / cowork | 0.984 / 0.984 | 0.710 | 1.000 | 0.984 | 0 / 0 |
| **Held-out 2 (55), blind, after round 2** | portal / cowork | **0.927 / 0.927** | 0.727 | 0.850 | 0.927 | **0 / 0** |

Caveat: the golden's 1.000 was measured on the set that exposed the misses. The blind held-out 2 is the honest number.

Results are in:
- `tmp/intent-chat/20261020-233117` (golden);
- `tmp/intent-chat/heldout-1`, `heldout-2` (held-out 1);
- `tmp/intent-chat/heldout2-1` (held-out 2).

### Held-out 1, first pass: root causes, fixed in round 2 (each with a red-when-reverted test)
1. **Creation requests were read as run commands** (false runs: ho-010, ho-048). The cause was that `tạo` sat in the imperative heads. Fix: a creation-verb + automation-noun class means teach, and creation verbs never ground a run.
2. **Shared single syllables named a workflow** (ho-048: "doanh SỐ … cửa HÀNG" ≈ "SỔ phụ ngân HÀNG"). Fix: a word pair must match.
3. **Grounding to a workflow with no examples** (ho-042 → seed `usecase4`). Fix: only workflows the kNN offered can be grounded.
4. **Status granularity after T1, and run-progress questions** (ho-008 false run, ho-028, ho-039). Fixes:
   - `_status_of` applies at every stage;
   - "lần chạy …?" and "đang ở bước" count as status;
   - a question with no marker goes through the mood readout.

### Held-out 2: remaining misses (STOPPED, rule §13.3.6, needs B)
The intent mood/grounding region has now been fixed twice in this session.

| Item | Got | Root (layer) |
|---|---|---|
| hb-014 "kiem quy tien mat di em", and also ho-020 (unaccented teach) | `blocked` | **Security/guard (S0).** The guard blocks some unaccented turns. This is outside S1-b ownership (`services/runtime/ai/guard/`). |
| hb-005 "… xong hết chưa?" | smalltalk | Context: the status frame does not allow words in between ("xong … chưa"). |
| hb-019 "Sao đối soát phí ship hôm qua bị lỗi vậy em?" | kb | Context: an error/failure question about a named workflow is not a status frame. T1 picked the run, and the mood readout correctly vetoed it. |
| hb-028 "dựng thêm một luồng kiểm quỹ …" | kb | Context: "dựng" / "luồng" are missing from the creation-verb and automation-noun classes. |

These are marker-class coverage gaps, all failing toward a safe outcome: false_run is 0.

**Decision for B:** do we keep growing closed classes (more items for a third held-out to find), or move the status/teach mood to a structured readout at the decision tier?

## Lane output lines

- `device_recon PASS 25/25 checks, 32s` — `tmp/e2e-local/20261020-225653-34175/device_recon.log`.
  - Two earlier attempts failed on infrastructure, not on an assertion:
    - the ingress-nginx controller was OOMKilled (256Mi limit, 12 restarts);
    - after the kindnet heal, the worker lost its Temporal pollers. `rollout restart` fixed it.
  - Then 9 stale `e2e-recon-*` runs held all 4 activity slots. I cancelled them through the API as `e2e-api-peer`. The lane now cancels its own live runs at teardown.
- `intent_chat` — `GATE PASS (strict ≥ 0.95, false_run = 0)` · `teardown: retired 3/3 workflow(s) this run published` — `tmp/e2e-local/20261020-233116-27318/intent_chat.log`.
- `kb PASS 15/15 checks, 53s` — `tmp/e2e-local/20261020-235042-99408/kb.log`.

## Cleanup done through the API
- Retired 23 `e2e-*` and old golden-named workflows owned by `finance.lead`. Still published: "AD5 probe doi soat", "E2E stage D doi soat", "E2E stage D clone". Their names carry no lane prefix, so I left them for B to decide.
- Cancelled 9 stale `e2e-api-peer` runs.

## Tests
- `pytest services/tests -k "intent or kb_chat" -n 0` on 5434: **401 passed, 2 skipped**.
- ruff is clean on the changed Python. The one remaining F401, in the untouched `comprehensive_reconciliation_e2e.py`, was there before.
- `npm run check:e2e` and `npm run lint` (ui-v2): clean.

## Suggested ledger rows (orchestrator owns TECHDEBT)
- TD-0613, TD-0614, I-3: Done (evidence above).
- **New P2:** the guard blocks unaccented work commands (hb-014, ho-020).
- **New P2:** the ingress-nginx memory limit of 256Mi is too low. It was OOMKilled during the lanes.
- **New P2:** a worker loses its Temporal pollers after a kindnet heal. The heal in `e2e-local.sh` should also restart the worker.
- **New P3:** intent status/teach marker coverage (hb-005, hb-019, hb-028), pending B's decision.
