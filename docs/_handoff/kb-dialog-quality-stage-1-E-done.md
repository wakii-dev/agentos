# kb-dialog-quality — stage 1, agent E (core/G6) — DONE

> Scope: G6 only — (1) `chế độ nghỉ thai sản?` → `verify_failed`; (2) `chế độ nghỉ sinh` → `G_input` abstain.
> Branch `feat/khoipd-kb-policy-chatbot`. **No commit** (as instructed). Index untouched (siblings A/B/D are editing other files concurrently).

## Files changed (only these)

| File | What |
|---|---|
| `services/runtime/ai/kb_answer_verify.py` | 2 generic false-reject fixes (multi-id marker, list lead-in figure). 482 → **500 LOC (budget 500, PASS)** |
| `services/tests/test_kb_answer_verify_formats.py` | **new**, 12 tests, red-when-removed per group |
| `infra/helm/agentops-api/values-local.yaml` | `keep_alive:-1` on LIGHT/STANDARD/GUARD `LLM_EXTRA_BODY_*` |
| `infra/helm/agentops-worker/values-local.yaml` | same (kept in sync) |
| `docs/techdebt/TECHDEBT.md` | appended TD-0324, TD-0325, TD-0326 |

Not touched: `kb_persona`, `kb_answer_progressive` (read-only), `kb_answer_router`, `ai/eval/*`, `faq_*`.

---

## STEP 1 — reproduction

Ran `run_kb_turn` **inside the api pod** (`agentops-api-548ccbc99c-bq7dh`, tenant `fptshop`, groups `finance.tax_lead`, roles `finance.operator`), a fresh conversation per question, with `kb_answer_progressive.verify_answer` wrapped to capture `(text, hits, result)` so every failure could be root-caused from the RAW composed answer + the cited chunk text. Guard + composer tiers pre-warmed first so a cold-load timeout could not masquerade as a verifier result. Raw data: `tmp/repro_batch1.json` (delete after reading; `tmp/repro_verify.py` is the harness).

### `chế độ nghỉ thai sản?` — does NOT reproduce

| run | verdict | tier | elapsed |
|---|---|---|---|
| 1 | `answered` | T2 | 47.4 s |
| 2 | `answered` | T2_cache | 0.74 s |
| 3 | `answered` | T2_cache | 0.47 s |

3 citations, verifier passed. **It is non-deterministic (model sampling), not a standing defect** — and after the first success the verified-answer cache pins the good answer, so a retry cannot re-expose it. The 3 paraphrases behaved differently again (`nghỉ thai sản được bao lâu` → `abstained`, `chế độ thai sản cho nữ` → `answered`, `nghỉ sinh con mấy tháng` → `abstained`), i.e. this question sits near the evidence-gate boundary. Signal for the reason groups therefore came from the golden set, not this one question.

### 10 golden questions whose previous verdict was `verify_failed`

Source: latest run `data/knowledge-base/golden/runs/20261012-ent-fix-full/results.jsonl` (`done.verdict == verify_failed` → 13 turns; the earlier `20261012-013843-ent-full` had 188, so most were already fixed before this stage).

Live re-run: **6 of 14 turns reproduced `verify_failed`**, 2 answered, 6 abstained (evidence gate, not the verifier).

| reason | n | verdict |
|---|---|---|
| `uncited_content_sentence` | 4 | 3 = verifier false reject, 1 = composer defect |
| `claim_not_in_cited_chunk` | 2 | verifier false reject |

---

## STEP 1 — root cause per group (§13.3)

### Group A — `claim_not_in_cited_chunk` (2/6) — VERIFIER, fixed

`kb_answer_verify.py:32` `CITATION_RE = r"\[\s*c\s*:\s*(\d+)\s*\]"` requires `]` immediately after the digits. The composer writes a **multi-id marker** for a multi-source sentence:

```
- Kiểm tra tại màn hình thông tin cá nhân trên Inside … [c:1481, 1480]
… tại tất cả các cơ sở y tế hợp pháp trên toàn quốc … [c:1469, 1473]
```

Consequence chain: the marker matches nothing ⇒ `parse_markers` never sees `1480`/`1469`/`1473` ⇒ `strip_markers` (`:98`) does not remove the bracket ⇒ the surviving text reaches `_claim_set` ⇒ the **chunk ids are extracted as policy figures** ⇒ `claim_not_in_cited_chunk` with `detail=['1480','1481']` and `['1469','1473','1486']`. The digits the verifier rejected are its own citation ids, never a claim the model made.

Evidence of the mechanism: `cited_ids` held only the single well-formed marker (`[1481]`, `[1486]`) while `detail` listed exactly the ids locked inside the comma brackets.

### Group B — `uncited_content_sentence`, lead-in shape (3/6) — VERIFIER, fixed

`_is_list_lead_in` (`:216` pre-change) exempts a list lead-in from carrying its own marker only when its figures are **exactly the item count**: `allowed = {str(items), f"{items:02d}"}`. Three real answers broke that on language, not on grounding:

| lead-in | figures | items | why rejected |
|---|---|---|---|
| `Anh chị có thể lựa chọn 1 trong 2 hình thức sau cho FPT Care ạ:` | {1,2} | 2 | `1` of the "one of N" idiom ∉ {2,02} |
| `… 1 trong 2 hình thức sau để nhận tiền bồi thường FPT Care:` | {1,2} | 2 | same |
| `… để lao động nam được hưởng trợ cấp 1 lần khi vợ sinh con nè:` | {1} | 2 | `1` is part of the benefit NAME, not a count |

Decisive point: in all three the **grounded-claim check (check 3) had already passed on the same text**, and check 3 runs first and unconditionally in `verify_answer`. That check proves every figure in the whole answer appears in the cited chunks — so these figures were already verified when check 4 rejected them. Confirmed directly against the chunk text: `1` present = True, `2` present = True in every case. Count-only was rejecting figures the verifier itself had just proven.

### Group C — `uncited_content_sentence`, invented sentence (1/6) — COMPOSER, NOT fixed

`muon thay doi noi kham chua benh BHYT`: two sentences correctly cite `[c:1421]`; the third is model-invented with no support anywhere in the evidence —

> `Phòng Nhân sự sẽ gửi thông báo định kỳ khi đến đợt thay đổi này nhé ✨.`

R-6 is doing exactly its job (fail-loud on unverifiable prose). **Not a verifier bug — not touched.** Loosening R-6 here would ship unverified prose to an employee. Logged as **TD-0324** with the measurement-first proposal; note `kb_answer_prompt.py` is owned by stage-1-B this stage, so the prompt-contract tightening must be sequenced after.

---

## STEP 2 — what was fixed

Both fixes are format/normalisation corrections. **The core rule — every number/date must appear in its cited chunk — was not touched**: check 3 (`REASON_UNGROUNDED_CLAIM`) is byte-for-byte unchanged.

1. **`CITATION_RE` accepts a comma-separated id list** (`[c:1481, 1480]`); `parse_markers` splits on the comma; `_FORMING_MARKER_RE` holds a part-streamed id list so the streaming cut never splits a sentence from its marker. This is **stricter**, not looser: ids previously invisible are now validated against the turn's retrieved set (an unretrieved id in a multi-id marker now fails `citation_not_retrieved` — pinned by test).
2. **A list lead-in may state a figure proven present in the chunks its own block cites**, in addition to the item count. Stricter attribution than check 3's union-of-all-cited-chunks. `by_id` is threaded `verify_answer → _first_uncited_sentence → _is_list_lead_in`; callers without a retrieved set keep count-only, so an unproven figure can never be laundered. Markers are stripped from the lead-in before figure extraction (same class as fix 1).

Call-graph check before editing: `_is_list_lead_in` and `_first_uncited_sentence` are called only from `verify_answer` (`_retreat_before_open_list` uses `_LIST_ITEM_RE`/`_TRAILING_DECOR_RE`, not the lead-in predicate), so no other caller is affected.

### Verification

- `pytest services/tests -k verify` → **89 passed, 1 skipped**
- wider `-k 'kb_answer or progressive or kb_turn'` → **106 passed, 1 skipped**
- **red-when-removed:** revert the regex → 5 of 12 new tests fail; revert the lead-in grounded arm → 2 fail; restored → 12 pass
- **real answers replayed through the fixed verifier: 5 of 6 now verify; the 1 that stays refused is Group C** (the composer defect), which is the intended outcome
- `ruff check` clean; `kb_answer_verify.py` 500/500 LOC; no new `os.getenv`/bare `except` in the diff

Note: the fix is in the repo only — **not deployed**. `deploy-fast.sh --helm api worker` + the golden re-run belong to the orchestrator's stage 3; the overlay changes require `--helm` (plain `deploy-fast.sh` will not pick up `values-local.yaml`).

---

## STEP 3 — guard idle (failure 2)

### The 47 ms premise is wrong — it was a 10 s timeout

`ai_invocations` (authoritative audit) for the exact event in the api log (`14:22:53,035 guard: input model call failed (LLMUnavailableError) — fail-closed`):

```
07:22:53Z  guard.input  failure  ReadTimeout  10023 ms
```

Not 47 ms. The guard model call ran the **full `guard_timeout_s` = 10 s budget** and timed out. (`AGENTOPS_GUARD_TIMEOUT_S` is unset in the pod, so the 10 s comes from the Settings default; it is clearly being applied.) Whatever produced the 47 ms figure, it was not the guard model call.

### Confirmed cause: ollama unloads the model after idle

Full invocation timeline around the failure:

```
07:09:03Z  kb_answer    success      6779 ms     ← last turn
    … 13 min 50 s idle (ollama default keep_alive = 5 min) …
07:22:53Z  guard.input  failure  ReadTimeout  10023 ms   ← "Em đang bận xíu"
```

and the same shape earlier, with the giveaway:

```
07:03:12Z  guard.input  failure  ReadTimeout  10019 ms
07:03:20Z  guard.input  success       416 ms   ← 8 s later, model now resident
07:07:40Z  guard.input  success      9236 ms   ← near-miss cold load
```

Corroborating measurements taken this session: `/api/ps` returned `{"models": []}` (nothing resident after idle); a cold guard completion from inside the pod took **6362 ms** model-time / 8078 ms wall; all-time guard failures are **46 ConnectTimeout (5.0–10.0 s) + 22 ReadTimeout (10.0–11.2 s)** and nothing else, against **24 347 successes** — i.e. 100 % of guard failures are the cold-load/connect timeout class, never a parse or policy error. This confirms **TD-0317** with hard evidence.

### `keep_alive` on the OpenAI-compatible endpoint: honoured, but undocumented

- **Context7** (`/ollama/ollama`, `docs/api/openai-compatibility.mdx`, "Supported request fields" for `POST /v1/chat/completions`): lists `model, messages, frequency_penalty, presence_penalty, response_format, seed, stop, stream, stream_options, temperature, top_p, max_tokens, tools, reasoning_effort, reasoning` — **`keep_alive` is NOT among them**; it appears only under the native `/api/*` docs ("If an empty prompt is provided and the `keep_alive` parameter is set to `0`, a model will be unloaded").
- **Empirical test on the running server (ollama 0.40.2)** — docs and behaviour disagree, so I measured it:

```
before:  gemma4:e4b     expires_at 2026-10-12T22:52:20+07:00   (5-min window)
POST /v1/chat/completions {"model":"gemma4:e4b", …, "keep_alive":-1}  → 200
after:   gemma4:e4b     expires_at 2319-01-22T20:50:54+07:00   ← pinned
         gemma4:26b-a4b expires_at 2026-10-12T22:52:23+07:00   ← untouched, still 5 min
```

**Verdict: honoured** (undocumented pass-through). Applied to `values-local.yaml` for api **and** worker on `LIGHT`, `STANDARD`, `GUARD`.

Two deviations from the brief, both deliberate:
- **numeric `-1`, not the string `"-1"`** — ollama parses a number as seconds (`-1` = forever); a bare `"-1"` string is not a valid duration. The number is what I verified end-to-end.
- `VISION` left alone (no `LLM_EXTRA_BODY_VISION` exists today and the KB path does not use it) — minimal scope.

`keep_alive` is **not** in `_EXTRA_BODY_RESERVED` (`{model, messages, stream, stream_options, max_tokens, tools, tool_choice, response_format}`) — verified by reading `config_llm.py:161` and by running `get_llm_extra_body` on both overlay values: both parse to `{'reasoning_effort': 'none', 'keep_alive': -1}`. Forwarding is real on the blocking guard path (`llm_service.py:242` → `llm_openai_compat.py:114`).

Residual risks logged as **TD-0325**: undocumented field may break on ollama upgrade (fallback = host-level `OLLAMA_KEEP_ALIVE=-1`, an operator setting on the ollama machine, no code change); ~26 GB stays resident on the dev Mac (drop to `"30m"` if that hurts).

### Fail-closed copy — correct, keep

`GUARD_BUSY_REPLY` ("Em đang bận xíu") after a guard **error** is right per §4.5/R-11: an endpoint fault or unparseable verdict must fail closed for an end-user surface, and the neutral busy line (rather than a policy refusal) correctly avoids implying the user asked something disallowed. `kb_answer.py:_guard_input` already separates `verdict.source == "error"` from a real category block. **Not changed.**

### OQ for B — bounded retry at the guard client (proposed only, not implemented)

`guard/engine.py::_call_model` has no retry: one cold load = one refusal on the user's first question back. The gateway's own retry does not help because `_is_retryable` only covers HTTP `{429,500,502,503,504}` — a `ReadTimeout`/`ConnectTimeout` carries no `status_code`, so it is classified non-retryable and the loop breaks on the first attempt (`llm_service.py:324-327`). Proposal: **one** bounded retry restricted to the infrastructure error class (connect/read timeout), never when a verdict parsed or the model returned `block`, total budget ≤ 2×`guard_timeout_s`, plus `agentops_guard_retry_total{outcome}`. This is §4.5 territory and changes the worst-case latency of every conversational surface, so it needs B's decision. Full write-up in **TD-0326**.

---

## For the orchestrator

- **Deploy needs `--helm`** for api + worker (overlay env changed), otherwise the `keep_alive` change is inert.
- **Golden re-run should show `verify_failed` drop** on the FPT Care / GTNT / BHXH procedural cluster (5 of the 6 reproduced failures). Expect a residual tail of Group-C (composer-invented sentence) failures — TD-0324, not a regression.
- `tmp/repro_verify.py` + `tmp/repro_batch1.{log,json}` are scratch; delete when the handoff is read.
- Sequencing note: TD-0324's fix touches `kb_answer_prompt.py`, owned by stage-1-B this stage — do not run both at once.
