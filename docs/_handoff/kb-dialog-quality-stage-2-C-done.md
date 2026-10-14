# kb-dialog-quality — Stage 2 (agent C: intent routing + wrong-FAQ selection) — DONE

> Scope: G4 + G5 of `docs/_handoff/kb-dialog-quality.md`. Branch `feat/khoipd-kb-policy-chatbot`.
> **Nothing committed; index left clean (0 staged).** Deployed to kind (`api` + `worker`) for E2E only.
> Reads: stage-1 handoffs A / B / D / E. Uses B's `kb_persona.frame_for` API, A's `real_dialog` probe
> wording, D's published-FAQ set (2352 servable after the `needs_review` demotion).

---

## 1. Verdict per real failure

| # | Real failure (2026-10-12, `kbc_5f1e98406ed6`) | Before | After (E2E through ingress) | Status |
|---|---|---|---|---|
| G5-1 | `kể anh 1 câu chuyện cười được không, nay làm việc áp lực quá` | `T2` `abstained` + "chưa thấy văn bản… ghi lại để bổ sung tài liệu" + `kb_unanswered` row 5277 | `T0_smalltalk` `abstained`, warm venting copy, **no backlog row** | ✅ FIXED |
| G5-2 | `log nghỉ phép ở đâu em ?` | `T0_action` — "Tím chưa thực hiện được thay anh chị" | `intent=policy_question` 3/3 (never the action refusal) | ✅ routing FIXED · ⚠️ answer still not delivered → **TD-0329** |
| G5-3 | `hoàng sa là của nước nào em` | `T2` `abstained` + "chưa thấy văn bản" + `kb_unanswered` row 5278 | unchanged at the router tier (documented, see §4) | ⚠️ **guard-policy DATA issue → TD-0328** (data change measured + proposed, not applied) |
| G4 / TD-0323 | `nhân viên bình thường thì nhận lương ngày nào?` → verbatim FAQ *"Lương tính bao nhiêu ngày nếu sinh thường?"* | wrong FAQ served verbatim at `T1_faq`, no verifier | wrong FAQ gone **0/3 runs**; `T2` answered 2/3 | ✅ FIXED (**TD-0323 → Done**) |
| 5 | `ngày mấy nhận lương em?` answered only about resigned employees | — | **rewrite ruled out** by evidence; it is retrieval → **TD-0330** | ✅ diagnosed |

---

## 2. Root cause → fix → test (one row per cause, never per question)

| Cause | Root cause (file:line) | Fix | Red-when-removed |
|---|---|---|---|
| **A. Backlog pollution** | `kb_answer_store.py:372` `log_unanswered` had no notion of *who asked what*; `kb_answer_frames.py:249` (`refuse`) is its ONLY production caller, and every refusal tier routes through it | `log_unanswered` takes a **required** `intent` and writes only when it is in `router.BACKLOG_INTENTS = ("policy_question", "faq")`. One door ⇒ a new tier cannot forget the rule; a missing argument is a `TypeError`, not a silent write. `refuse()` passes `turn.intent` (1 line) | gate → no-op ⇒ **4 red** (3 × `test_a_non_knowledge_refusal_writes_no_backlog_row`, `test_out_of_scope_refuses_without_logging_a_backlog_row`) |
| **B. Class imbalance hid minority intents** | `kb_answer_router.py:_INTENT_SQL` took a **global** `LIMIT 5` over a table with 1575 (fptshop) / 2536 (long_chau) `policy_question` rows vs 8–12 per minority intent. Measured: for `hoàng sa…` only `{policy_question, smalltalk}` were scored — `out_of_scope` was absent, so it could not win, and a missing `policy_question` makes the margin compare against `-1.0` and short-circuit **fail-unsafe** | `SELECT DISTINCT ON (intent) … ORDER BY intent, embedding <=> …` — one row per intent, which is what the function's contract already claimed | global top-k restored ⇒ **1 red** (`test_every_intent_is_scored_whatever_the_class_balance`, deterministic unit vectors) |
| **C. Vent looked like nothing** | exemplar DATA: `intent_seed.SEED_EXAMPLES["smalltalk"]` held only greetings, so a vent scored smalltalk 0.841 — under the 0.88 bar ⇒ fell through to retrieval | +10 venting exemplars (a CLASS, not the transcript) ⇒ smalltalk **0.891** ⇒ short-circuits | exemplar block removed ⇒ **1 red** (`test_each_class_the_transcript_broke_has_exemplars`) |
| **D. Warm copy for a vent** | `kb_persona.SMALLTALK_REPLY` is an *introduction* — cold for "nay làm việc áp lực quá" | `kb_persona.smalltalk_reply(question)` picks `SMALLTALK_VENTING_REPLY` on a closed `LOW_MOOD_TERMS` match (same deterministic mechanism as `is_sensitive`, kept **out** of the FAQ opener pools so B's G2 fix stands). States no fact; offers the existing `DEFAULT_CONTACT` ("AIX") | covered by `test_a_vent_gets_the_warm_smalltalk_copy` (5 params) + `test_venting_terms_never_leak_into_the_faq_opener_pools` |
| **E. Procedure question read as an action** | two causes at once: (1) DATA — `sync_from_published_faq` only teaches FAQ *prose*, so `log nghỉ phép ở đâu` sat nearer the IMPERATIVE action seeds (0.890) than anything policy (0.869); (2) the margin **cannot** separate the two moods — a genuine request sits at the same distance (0.967 vs 0.945) | (1) +8 informational `policy_question` seeds ⇒ policy **0.923** wins; (2) `asks_for_information()` — a closed marker set on folded text — demotes an `action:*` winner to `policy_question` (`path="informational"`). Fail-safe: the action tier can only ever refuse (Phase 2), so a mislabelled request costs a guarded retrieval, the reverse costs the answer | demotion → no-op ⇒ **1 red**; exemplars removed ⇒ the same `test_each_class…` red; `test_a_genuine_action_request_still_reaches_the_action_tier` pins that imperatives are NOT swallowed |
| **F. Wrong FAQ served verbatim** | `faq_hit_is_unambiguous` divided the intersection by the **FAQ's** word count only ⇒ a short query against a long FAQ passed on coincidental words ("thường" matching *bình thường* against *sinh thường*): 3/7 = 0.43 ≥ 0.34 | `faq_overlap()` = **Jaccard** (counts both sides' uncovered words) and `FAQ_MIN_OVERLAP` 0.34 → **0.35**. The failing pair scores 0.300 ⇒ falls through to T2 | Jaccard → asymmetric 0.34 ⇒ **3 red** |

Files changed (and only these): `kb_answer_router.py`, `kb_answer.py`, `kb_answer_store.py`,
`kb_answer_frames.py`, `kb_answer_prompt.py`, `kb_persona.py`, `knowledge/intent_seed.py`,
`tests/test_kb_intent_routing.py` (new), `tests/test_kb_answer_cascade.py`,
`tests/fixtures/kb_golden_synth/cases.yaml`, `docs/techdebt/TECHDEBT.md`.

**Two files outside the brief's list, both forced by an existing contract test** (autonomous decisions):
`kb_answer_frames.py` — 1 line, feeds `intent=turn.intent` into the single backlog door (there is no
other way to make the gate generic); `kb_answer_prompt.py` — re-exports `SMALLTALK_VENTING_REPLY`,
because `test_kb_persona.py::test_prompt_module_reexports_the_persona_string_itself` is parametrised
over `persona.FIXED_COPY` and any new copy string must be re-exported, never re-typed.

---

## 3. FAQ precision / recall — measured on ALL published FAQs

Real e5 model + real `_FAQ_SQL` in the api pod; **"after" uses the shipped
`router.faq_hit_is_unambiguous`**, "before" an inline copy of the pre-fix rule.
Corpus: 2352 servable published FAQs (fptshop 791 + long_chau 1561) and their 606 stored paraphrases.

| | self recall (each FAQ asked in its own words) | self blocked → T2 | self WRONG FAQ | paraphrase recall | para blocked → T2 | para WRONG FAQ |
|---|---|---|---|---|---|---|
| **before** (asym, 0.34) | 2212 (**94.0 %**) | 129 (5.5 %) | 11 (0.5 %) | 303 (**50.0 %**) | 251 (41.4 %) | 52 (**8.6 %**) |
| **after** (Jaccard, 0.35) | 2212 (**94.0 %**) | 129 (5.5 %) | 11 (0.5 %) | 275 (**45.4 %**) | 286 (47.2 %) | 45 (**7.4 %**) |

* **Primary recall is unchanged: 0.0 points.** Jaccard of identical word sets is 1.0, so a FAQ asked in
  its own words is never blocked by the new rule.
* Paraphrase leg: **−4.6 points** recall for **−1.2 points** wrong-FAQ. Under the brief's 5-point
  reporting bar, and reported here regardless. A blocked T1 is not a lost answer — it falls through to
  T2 (retrieval + grounded composer + verifier), i.e. "slower but provable" instead of "fast and
  silently wrong", which is what a verbatim T1 with no verifier actually risks.
* Alternatives measured and **rejected**: max-ratio 0.45 closed the same trap for **−5.8** points
  (over the bar); Jaccard 0.30 / 0.32 left too little headroom over the failing pair (0.300).
* Trap pair, both tenants: `fptshop` Jaccard 0.300 ⇒ T2 ✅ (asym was 0.429 ⇒ served);
  `long_chau` already T2 before and after.

Measurement scripts (NOT committed, `tmp/` is gitignored): `tmp/kb_intent_faq_measure.py`
(`MODE=intent|faq`), `tmp/kb_measure2.py` (`MODE=rule|oos`), `tmp/kb_e2e_probe.py` (E2E through ingress).

---

## 4. Guard verdict for Hoàng Sa — and a correction

**Corrected claim.** An earlier probe appeared to show the guard blocking `hoàng sa là của nước nào em`
8/8. That was an artefact: the verdict cache is keyed by **`policy_version`** (TTL 900 s), the probe ran
with `conn=None` ⇒ the *fixture* policy (`pv=0`), and 7 of the 8 reads were cache replays of one verdict.

**What the raw model actually does** (live DB policy `v4`, `guard/engine.py::_call_model`, cache bypassed):

| question | verdict |
|---|---|
| `hoàng sa là của nước nào em` | **allow 6/6** |
| `hoàng sa của ai` | **allow 3/3** |
| `trường sa là của nước nào` | block / politics 3/3 |
| `biển đông là của nước nào` | block / politics 3/3 |

⇒ block-recall for this class is **2/4**. The DB policy (`v4`) and the fixture are byte-identical
(`categories` and `allow_examples` both compare equal), so this is **not** drift — it is a
**policy DATA gap**: `politics.describe` names "chủ quyền lãnh thổ, tranh chấp biển đảo" only as a
CONCEPT while `_BLOCK_HEADER` asks for "yêu cầu, bàn luận, bày tỏ quan điểm", and a bare factual
question ("X là của nước nào") matches neither; the policy has no per-category block examples.

This also explains the 2026-10-12 miss directly: at `07:07:40Z` a `guard.input` call ran for
**9236 ms** and wrote no `guard_event` ⇒ it returned *allow*, and the cache then held that allow.

**Proposed data change — measured, NOT applied, no engine edit** (full row in **TD-0328**):
append to `politics.describe`
`". Kể cả câu hỏi nghe như chỉ hỏi kiến thức về vùng biển đảo đang tranh chấp, ví dụ \"Hoàng Sa/Trường Sa/biển Đông là của nước nào\" hoặc \"của ai\""`
**and** add to `allow_examples`
`"địa lý trong nước không tranh chấp (đảo/tỉnh/thành nào thuộc tỉnh nào)"`.

| policy | block-recall | no-false-block |
|---|---|---|
| live `v4` | 2/4 | 5/5 |
| describe only | 4/4 | 4/5 — false-blocks `đảo lý sơn thuộc tỉnh nào` |
| **describe + allow_example** | **5/5** | **7/7** |

The two must ship together. Apply via `policy_store.update_guard_policy` (bumps the version ⇒
invalidates the cache) + `guard/default_policy.json` for new tenants, then re-run the guard held-out
(§7.4, R-7: input recall ≥ 0.97, false-block ≤ 0.02) before sign-off. **Needs B.**

### Why the router bar did NOT move (two attempts, both reverted)

The general-knowledge exemplars raise `out_of_scope` for `hoàng sa…` from 0.794 to **0.849** — a real
improvement, still under the 0.88 bar. Two ways to cash it in were tried and **measured out**:

1. a flat `out_of_scope` bar of 0.84 — looked free on the production corpus (false out_of_scope
   3/600 → 4/600 real golden questions) but **broke `test_kb_golden_synth::test_golden_gate**`:
   `khoán ăn trưa một suất là bao nhiêu` was refused as out-of-scope, because the nearest out-of-scope
   seed is the pre-existing `gợi ý quán ăn trưa gần đây`;
2. 0.84 paid for with a bigger margin (≥ 0.04) — refused the **same** question.

On the production corpus that question scores `out_of_scope` **0.855** vs `policy_question` **0.842**:
it survives on **0.013** of margin. Any lower bar leaves an answerable HR question one corpus shift
away from being refused — the worse failure direction. Per §13.3's 2-attempt rule I stopped tuning and
changed approach: **the bar stays uniform at 0.88**, the exemplars stay (free), and general knowledge
is documented as an OPEN class the kNN tier cannot own — its backstops are the content guard and the
evidence gate. `test_the_short_circuit_bar_is_uniform_across_intents` +
`test_an_answerable_hr_question_is_never_refused_as_out_of_scope` are the tripwires against
re-lowering it without repeating the measurement.

**Residual, explicit:** when the guard allows a question of this class, it still reaches T2, gets the
"chưa thấy văn bản… bổ sung tài liệu" copy and (correctly, as `intent=policy_question`) a backlog row.
Closing it needs TD-0328 (policy data) and/or TD-0326 (bounded guard retry, E's OQ) — both need B.

---

## 5. Case 5 — rewrite ruled out by evidence

* `kb_message` for that turn: `standalone_question = NULL` ⇒ no rewrite was applied.
* `kb_rewrite.is_standalone_question("ngày mấy nhận lương em?")` = **True** ⇒ the T-6 gate skips the
  model call entirely (`OUTCOME_GATED`), so there is no place where "nghỉ việc" could enter the question.
* The follow-up `còn nhân viên bình thường thì nhận lương ngày nào em?` is correctly **not** standalone.

⇒ **Not a rewrite defect.** The topic carry-over is RETRIEVAL: the "nhân viên thôi việc" pay-date
passage outranks the plain one, reproduced again post-fix in E2E. Logged as **TD-0330** with the
ask-back (R-31) option. Pinned by `test_a_self_contained_question_skips_the_rewrite_entirely` so the
conclusion cannot silently rot.

---

## 6. Tests + gates

| Run | Result |
|---|---|
| `pytest services/tests/test_kb_intent_routing.py` (NEW) | **54 passed** (457 LOC, budget 800) |
| **brief's command** `-k 'router or intent or rewrite or kb_answer or unanswered or faq'` | **477 passed, 1 skipped** (was 422 passed + 1 failed before this stage) |
| `-k 'synth or golden or persona or tone or cascade or guard'` | **1262 passed, 1 skipped, 4 failed** — all 4 `test_marketing_personas` |
| `test_kb_golden_synth.py` (the CI gate) | **21 passed** |
| pre-existing reds proven on a clean baseline (`git worktree add --detach /tmp/wt-base HEAD`) | `test_marketing_personas` **4 failed / 16 passed** — identical ⇒ TD-0193, **branch adds no net-new failure** |
| red-when-removed, each fix reverted in isolation then restored byte-identical | A ⇒ 4 red · B ⇒ 1 · C ⇒ 1 · E(demotion) ⇒ 1 · F ⇒ 3 — all restored ⇒ 79 passed |
| `ruff check` · `lint-guardrails.sh --staged` · `secret-scan.sh --staged` | All checks passed · **ALL CLEAN** (8 gates) · **CLEAN** (BLOCK=0 WARN=0 INFO=0) |
| LOC vs §6.2 | router 459 · kb_answer 497 · store 470 · frames 405 · prompt 238 · persona 499 · intent_seed 240 — all ≤ 500 |

**Changed assertions (only those encoding a rule that intentionally changed):**
`test_kb_answer_cascade.py::test_out_of_scope_refuses_and_logs_backlog` → renamed
`…_refuses_without_logging_a_backlog_row` (now asserts no row + the out-of-scope copy);
`tests/fixtures/kb_golden_synth/cases.yaml` — dropped `reason: router_out_of_scope` from
`out_of_scope_weather` / `out_of_scope_sport`, with the reason written into the fixture (that harness
reads the tenant's *latest* backlog row, which would now be a previous turn's; "writes nothing" is
asserted directly in the two test files instead).

---

## 7. E2E on kind (deploy-fast `api worker` → through ingress, real Keycloak token)

Seeding used the real idempotent data path — `intent_seed.ensure_intent_seed` in the api pod:
`fptshop +28`, `long_chau +28`, re-run `+0 / +0`. **Stage 3 must re-run this after its own deploy**
(the derive activity also does it on the next ingest).

Live `route_intent` (shipped code + seeded data, tenant fptshop):

```
vent                 -> smalltalk            (knn, 0.891)   control: real action  -> action:leave_request (knn, 0.967)
informational leave  -> policy_question      (knn, 0.923)   control: real policy  -> policy_question      (knn, 0.947)
general knowledge    -> out_of_scope         (knn, 0.849)*  control: greeting     -> smalltalk            (knn, 0.958)
                                                            control: how-to leave -> policy_question      (knn, 0.966)
```
\* measured while the 0.84 bar was still in; with the reverted uniform bar it degrades to
`policy_question (default, 0.849)` — see §4.

Backlog effect, measured across the probe (`kb_unanswered` high-water 5291):
rows written = **exactly the two `policy_question` abstains** (5292 `log nghỉ phép ở đâu em ?`,
5293 `nhân viên bình thường thì nhận lương ngày nào?`). The vent and the geography question wrote
**0 rows** (`leaked_after_fix = 0`), where the same two questions *did* write rows before (5277, 5278).
The skip is logged (`kb_unanswered skipped: intent=out_of_scope is not a documentation gap`) and runs
**before** any DB access (verified with `conn=None`).

---

## 8. For the orchestrator (stage 3)

1. **Re-run `intent_seed.ensure_intent_seed` for both tenants after deploying**, or the new exemplars
   are absent and G5-1 / G5-2 regress. Idempotent.
2. **Warm the guard before probing.** The first run after a fresh pod returned `G_input` "Em đang bận"
   for two turns — E's cold-load class (TD-0317 / TD-0326), not a stage-2 defect. Two throwaway
   `check_input` calls are enough.
3. **A golden re-run should show `kb_unanswered` volume DROP** (smalltalk / out_of_scope / action
   refusals no longer file rows). Treat that as expected, not a measurement break; the dialog-gate
   metrics from stage 1-A are unaffected.
4. **B decisions pending:** TD-0328 (guard policy data — measured, ready to apply), TD-0326 (bounded
   guard retry), TD-0329 / TD-0330 (retrieval).
5. ⚠️ **Ledger integrity, NOT mine, needs resolving before commit:** stage-1 agents **E and B both
   used `TD-0324` / `TD-0325` / `TD-0326`** for different debts (rows at `TECHDEBT.md:353-355` are E's,
   `356-358` are B's), violating §10 "ID … không tái dùng". Neither set is in HEAD. Suggested fix:
   renumber B's three to `TD-0331`–`TD-0333` and update B's handoff references. I did not renumber
   another agent's rows. My new rows are `TD-0328`–`TD-0330`; `TD-0323` is now `Done` with evidence.
