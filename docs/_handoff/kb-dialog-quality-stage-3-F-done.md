# kb-dialog-quality — Stage 3, agent F (cache frame + thread memory) — DONE

> Scope: the **two remaining root causes of repeated canned openers**, found by replaying B's real
> 12-turn dialog (`kbc_0403855f64a1`) after the stage-1/2 fixes.
> Nhánh `feat/khoipd-kb-policy-chatbot` · **KHÔNG commit** (theo lệnh stage) · 2026-10-12.
> Both fixed at the **generic tier** (one storage contract, one read width) — no `if` for a case,
> no new mechanism, `kb_persona` untouched (§0, §13).

---

## 1. Root cause per issue (file:line)

### RC-1 — the cache stored the FRAME (so every `T2_cache` turn replayed someone else's greeting)

| | |
|---|---|
| **Symptom** | A thread already greeted opens again with a canned line it never produced — incl. pre-fix copy such as *"Câu này Tím trả lời liền được:"*, which no longer exists on the live path but survived inside cached entries. |
| **Gốc (before)** | `kb_answer_progressive._emit_verified` returned `ComposeOutcome.reply` = `kb_persona.wrap_reply(...)`, i.e. the persona-WRAPPED display (`opener + body + closer`). `kb_answer_cache.cache_write` stored exactly that string as `CachedAnswer.reply`, and `kb_answer_cache.emit_hit` replayed it **verbatim** (`yield {"event":"delta","data":{"text": hit.reply}}` + the same string into `emit_done`). |
| **Vì sao thiết kế cho phép** | The cache key is `(tenant, normalised question, scope)` — deliberately **no `conversation_id`** (that is what makes it a cross-user win). So a stored entry is by definition replayed into OTHER threads, while the frame is a function of **the conversation** (G1: greet once, never repeat a line). Storing the two together made a per-conversation decision a per-question artifact. |
| **Vì sao lần trước không bắt được** | Stage 1-B fixed the frame POLICY and plumbed `prior_replies` into T1-FAQ + T2 — the two paths that *compose*. `T2_cache` does not compose, so it never saw the policy. The wiring test even **pinned the defect**: `test_repeat_question_served_from_cache` asserted `second["reply"] == first["reply"]` byte-for-byte. Stage 1-B flagged it as **TD-0324** instead of fixing it (out of its file scope). |

**Fix (one place, generic):** the cache stores the **body only**; the frame is applied at emit time from the asking thread's own replies.

| Site | Now |
|---|---|
| `kb_answer_progressive.py:285` | `body = to_display_text(answer)` → `display = kb_persona.wrap_reply(body, …)` — one value, computed once (not re-split from the wrapped text), so the two can never drift |
| `kb_answer_progressive.py:296` | `ComposeOutcome(ANSWERED, reply=display, body=body, …)` |
| `kb_answer_cache.py:256` | `cache_write`: answered + empty `body` ⇒ **not cached** + `logger.error` (the answer already shipped; failing here would retract a correct turn) |
| `kb_answer_cache.py:263` | `cache_write`: `ac.CachedAnswer(body=outcome.body, …)` — never `outcome.reply` |
| `kb_answer_cache.py:161,181` | `emit_hit(turn, hit, *, scope_id, prior_replies)` → `reply = kb_persona.wrap_reply(hit.body, turn_id=turn.turn_id, question=turn.search_question, prior_replies=prior_replies)`; ONE string for both frames ⇒ `done.reply == streamed delta`, shape unchanged (`["delta","done"]`) |
| `kb_answer.py:304` | the only call site passes `prior_replies=stages.prior_assistant_replies(turn)` |

`prior_replies` has **no default** (fail-loud, §0 inv. 4): a new call site cannot silently skip the plumbing. It is passed **in from the caller** because `kb_answer_stages` imports `kb_answer_cache` — importing back would be a cycle (`kb_answer_progressive` works around the same cycle with a lazy import; `kb_answer.py` already imports `stages`, so the explicit argument is the cheaper door). `kb_answer_cache` → `kb_persona` is safe: `kb_persona` imports only `kb_scope` + `kb_persona_guard`.

**Singleflight followers — read, not assumed.** `kb_answer_stages.compose` (`kb_answer_stages.py:377`, call at `:404`) calls `kb_answer_progressive.stream_compose` **directly**; it does *not* wrap the compute in `compose_singleflight` (a generator cannot be shared through a value-returning `compute` — documented in the `compose` docstring since T-14, and `grep compose_singleflight` finds **no production caller**, only `test_kb_answer_cache_wiring`). So on today's T2 path **every `ComposeOutcome` is produced by the turn that emits it** — `outcome.reply` is already per-caller and no follower can receive it. I therefore did **not** add a second wrap in `compose` (that would be a second site deciding the frame — exactly the drift stage 1-B avoided). Instead the trap is documented on the class (`kb_answer_cache.py:57`): `reply` is per-caller, `body` is the shareable one, and whoever restores singleflight on that path must re-wrap `body` per follower.

### RC-2 — thread memory truncated at the MODEL window (so turn 4+ greeted again)

| | |
|---|---|
| **Symptom** | Turn 1 *"Tím vừa tra xong…"*, then turn 4 *"Cái này Tím có sẵn trong văn bản nha:"* — a second greeting mid-thread. |
| **Gốc (before)** | `kb_answer_stages.history_rows` read `store.history_for_model(...)` → `kb_answer_store.history_for_model` keeps only the last **`HISTORY_WINDOW` = 6** messages and then pops leading assistant rows. From turn 4 on, the thread has ≥7 rows, so the FIRST answer — the one carrying the greeting — is outside the window (and would be popped anyway). `prior_assistant_replies` therefore returned only the 2 most recent replies, `kb_persona.frames_used(...)` was **empty**, and `_frame` concluded "first answered reply of this conversation" ⇒ greeted. |
| **Vì sao thiết kế cho phép** | The model's bounded context window (R-09) was used as the source for a **conversation-wide fact**. Those are different questions: "what should the model see?" (recent, bounded for cost) vs "has Tím greeted in this thread?" (the whole thread). Verified by reading the code, then reproduced by mutation (§5). |
| **Vì sao lần trước không bắt được** | Stage 1-B's wiring tests were 2-turn threads (`test_t1_faq_greets_once_then_answers_body_first`, `test_second_answer_in_a_thread_streams_no_opener`) — 4 messages, inside the window. The bug only appears from the 4th turn, so no test ever crossed the boundary. |

**Fix (one read, two derivations — no extra query):**

| Site | Now |
|---|---|
| `kb_answer_store.py:37` | `FRAME_LOOKBACK = 50` (documented constant, owned by the module that owns the transcript reads, next to `HISTORY_WINDOW`) |
| `kb_answer_store.py:331` | **new pure** `trim_history_window(rows, *, window=HISTORY_WINDOW)` — the three steps factored out of `history_for_model` verbatim (drop blank rows → keep last `window` → pop until the first row is `user`) |
| `kb_answer_store.py:354` | `history_for_model` **unchanged in signature and behaviour** — it now calls the factored helper. Its other caller (`kb_answer._guard_context`, `kb_answer.py:138`) is untouched; `grep` found exactly these callers + 2 test doubles |
| `kb_answer_stages.py:292` | `history_rows(turn)` → `store.list_messages(..., limit=store.FRAME_LOOKBACK)`, still memoized once per turn on `_kb_history_rows` ⇒ **still ONE `kb_message` read per turn** |
| `kb_answer_stages.py:319` | **new** `_model_window(turn)` = `store.trim_history_window(history_rows(turn))` |
| `kb_answer_stages.py:358` / `:84` | `model_history` and `_local_unit_switch` now derive from `_model_window(turn)` — so neither sees the wider rows (zero behaviour drift for the model prompt and for the deterministic unit-switch resolver) |
| `kb_answer_stages.py:327` | `prior_assistant_replies(turn)` reads the **full** rows ⇒ B's rule ("never re-use a frame line already used anywhere in the lookback") is now actually true for a long chat, closers included (`_pick_unused` sees every used line) |

---

## 2. New shapes (exact field names)

```python
# services/runtime/ai/answer_cache.py:103   — the STORED artifact
@dataclass(frozen=True)
class CachedAnswer:
    body: str                                   # ← RENAMED from `reply`; frame-LESS display body
    verdict: str
    tier: str
    scope: dict[str, Any] | None = None
    citations: tuple[dict[str, Any], ...] = ()
    contact: str = ""
    cited_chunk_ids: tuple[int, ...] = ()
    chunk_versions: tuple[CitedChunk, ...] = ()
    created_at: float = 0.0
# JSON key renamed too: {"reply": …} → {"body": …}

# services/runtime/ai/kb_answer_cache.py:57  — the T2 compute result
@dataclass(frozen=True)
class ComposeOutcome:
    kind: str
    reply: str = ""        # per-caller display: persona-WRAPPED (this turn's frame)
    body: str = ""         # ← NEW: same text, NO frame. The only cacheable/re-framable one
    citations: tuple[dict[str, Any], ...] = ()
    contact: str = ""
    cited_chunk_ids: tuple[int, ...] = ()
    reason: str = ""
# to_json/from_json carry "body" alongside "reply"

# services/runtime/ai/kb_answer_cache.py:161 — signature change (required kwarg)
def emit_hit(turn, hit, *, scope_id: int | None, prior_replies: Sequence[str]) -> Iterator[dict]
```

**Why RENAME `reply` → `body` instead of reusing the name:** the name has to tell the truth at the
boundary. A reader that still expects a ready-to-ship display string now fails loud with
`AttributeError` instead of silently serving another conversation's opener. The schema bump retires
every stored v2 payload, so no entry with the old key is ever decoded.

---

## 3. Schema versions (before → after)

| Constant | Before | After | Why |
|---|---|---|---|
| `redis_keys.ANSWER_SCHEMA_VERSION` (`:44`) | **2** | **3** | Every v2 entry stores the persona-wrapped `reply`. Bumping rotates the keyspace (old keys are never read again and die by TTL — `ANSWER_TTL_S` 7 days) **and** makes `CachedAnswer.from_json` treat a v2 payload as absent (`CACHE_SCHEMA_VERSION` mirrors it, `answer_cache.py:54`). |
| `redis_keys.SEMANTIC_SCHEMA_VERSION` (`:51`) | **2** | **3** | `answer_cache_semantic` stores **no reply** — it stores an embedding plus a SET of **pointers** (lookup keys) to answer entries. A v2 pointer would outlive its retired v2 entry and could still win the cosine race, shadowing a fresh v3 entry (a pointless miss, never a wrong answer). Bumped together so pointers retire with what they point at. |
| `GUARD_` / `REWRITE_` / `SINGLEFLIGHT_` | 2 / 2 / 1 | unchanged | Untouched by this change. |

`services/runtime/ai/answer_cache_semantic.py` was **not modified** (it stores no replies — the
task's condition for touching it), so it stayed out of the diff.

**FRAME_LOOKBACK = 50 — why that number.** 50 messages ≈ 25 turns, which covers a long HR chat
(B's dialog was 12 turns = 24 messages) while keeping the per-turn read small and bounded
(`list_messages` clamps at `MAX_LIST_LIMIT` = 500). It replaces a window of 24 (`HISTORY_WINDOW*4`),
so the read grew by ~26 rows once per turn and the query count did not change at all.

---

## 4. Tests (counts + what each proves)

| File | Before → after | Change |
|---|---|---|
| `services/tests/test_kb_frame_policy.py` | **6 → 9** | +`test_a_long_thread_greets_exactly_once` (c: 6 answers / 12 rows E2E through `run_kb_turn`), +`test_model_history_window_is_unchanged_by_the_wider_read` (d), +`test_the_frame_policy_sees_a_greeting_that_left_the_model_window`; doubles re-pointed at `store.list_messages` via a new `_patch_thread` helper that patches **both** seams |
| `services/tests/test_kb_answer_cache_wiring.py` | **11 → 12** | +`test_cache_hit_wears_the_asking_threads_own_frame` (a: X caches → Y already-greeted gets no opener and reuses no frame line → fresh Z does get one → stored entry has no `PERSONA_FRAME_LINES` line); `test_repeat_question_served_from_cache` now compares the **body** (`kb_tone.split_frame(...)[1]`) and additionally pins `delta == done.reply` |
| `services/tests/test_answer_cache.py` | **19 → 20** | +`test_a_v2_shaped_entry_is_not_read` (b); `reply=`/`hit.reply` → `body=`/`hit.body` in 5 places |
| `services/tests/test_cache.py` | **29** (1 modified) | `test_schema_versions_bumped_to_age_out_old_keys`: ANSWER + SEMANTIC now `>= 3`, with the reason in-comment |
| `services/tests/test_kb_progressive.py` | **9** (untouched) | green unchanged — proves `done.reply == streamed` and the 2-turn frame rule still hold with `body` added |

**Runs** (PG-only, `AGENTOPS_TEST_PG_URL=postgresql://agentops:agentops@127.0.0.1:5433/agentops`):

```
pytest services/tests -k 'cache or frame or progressive or persona or kb_answer or history' -q
→ 909 passed, 2 skipped, 6 failed  (0:02:33)

pytest services/tests/test_kb_*.py services/tests/test_answer_cache*.py services/tests/test_cache.py \
       services/tests/test_singleflight.py services/tests/test_guard_engine.py -q
→ 1513 passed, 0 failed  (0:03:29)        ← every KB + cache + singleflight + guard suite
```

The **6 failures are pre-existing and unrelated** — swept in by the `frame`/`persona` keywords
(`test_marketing_personas` ×4, `test_dataset_persist::test_persist_empty_frame_noop`,
`test_recording_fetch::…downloaded_frame`). Proven on a clean baseline, not inherited from a
previous handoff: `git worktree add --detach tmp/wt-head-f HEAD` → same 6 red there
(`6 failed, 16 passed`). Already ledgered (TD-0193, TD-0302, TD-0202/TD-0260). Worktree removed.
⇒ **this stage adds no net-new failure.**

---

## 5. Red-when-removed evidence (mutation → run → restore)

The repo HEAD predates stages 1-B/2-C (they were left uncommitted per the stage rule), so a
worktree baseline cannot isolate *this* change. Each fix was therefore reverted in place, measured,
and restored from a snapshot (`tmp/f-snapshot`, deleted afterwards).

| Mutation | Result |
|---|---|
| **A** — `history_rows` reads `store.history_for_model` again (RC-2 reverted) | `test_kb_frame_policy.py` → **3 failed / 6 passed**. `test_a_long_thread_greets_exactly_once`: `assert 2 == 1`, openers = `['Tím tra được rồi nè:', …, 'Cái này Tím có sẵn trong văn bản nha:', …]` — **B's exact symptom, same line, at turn 4**. `test_the_frame_policy_sees_a_greeting_that_left_the_model_window`: `assert 2 == 3` (`['a2','a3']` — the greeting had scrolled out). `test_history_window_is_read_once_per_turn` red on the lookback assertion. Restored → **9 passed**. |
| **A (side-evidence for (d))** | `test_model_history_window_is_unchanged_by_the_wider_read` **PASSED under mutation A as well** — i.e. the pinned model window is byte-identical on the pre-change `history_for_model` implementation and on the new `trim_history_window`-over-wider-rows one. That is the no-regression proof for what the model sees. |
| **B** — `cache_write` stores `outcome.reply` + `emit_hit` replays `hit.body` unwrapped (RC-1 reverted) | `test_kb_answer_cache_wiring.py` → **1 failed / 11 passed**: `assert ['Tím thấy văn bản ghi rõ luôn:', '…Tím tiếp nha 💜'] == []` — the stored entry carries frame lines again. Restored → **12 passed**. |
| **C** — `ANSWER_SCHEMA_VERSION` back to 2 | **2 failed**: `test_a_v2_shaped_entry_is_not_read` + `test_cache.py::test_schema_versions_bumped_to_age_out_old_keys` (`assert 2 >= 3`). Restored → **49 passed**. *Honest detail:* under mutation C the v2 payload is still rejected — by the **field rename** (`from_json` raises `KeyError("body")` → `None`), not only by the version. Two independent guards; the version is what retires the keyspace, the rename is what makes a stale shape undecodable. |

---

## 6. Gates

| Gate | Result |
|---|---|
| `scripts/lint-guardrails.sh --staged` (11 files staged, then `git reset <paths>`) | **ALL CLEAN** |
| `scripts/secret-scan.sh --staged` | **CLEAN — BLOCK=0 WARN=0 INFO=0** |
| `ruff check` (all changed modules) | **All checks passed** |
| §6.2 file size (budget 500 prod / 800 test) | `kb_answer.py` **499** · `kb_answer_store.py` **497** · `kb_answer_stages.py` **452** · `answer_cache.py` **472** · `kb_answer_cache.py` **342** · `kb_answer_progressive.py` **306** · `redis_keys.py` **239** · tests 616 / 434 / 408 / 383 — **nothing baselined, nothing split** |
| §13.4 drift | `git diff --stat` touches exactly the 11 whitelisted files (`answer_cache_semantic.py` deliberately not among them). The index was empty before and after staging (`git reset <paths>`, never bare `git reset`), so no other agent's staging was disturbed. |

Files changed: `services/runtime/redis_keys.py` · `services/runtime/ai/{answer_cache,kb_answer_cache,kb_answer_progressive,kb_answer_stages,kb_answer_store,kb_answer}.py` · `services/tests/{test_answer_cache,test_cache,test_kb_answer_cache_wiring,test_kb_frame_policy}.py` + this handoff.

---

## 7. Autonomous decisions (for B to review)

1. **`CachedAnswer.reply` renamed to `body`** rather than kept as a same-named field with new
   semantics — a lying field name is how a silent-wrong boundary survives a review. Cost: 5
   assertions in `test_answer_cache.py`.
2. **`emit_hit(..., prior_replies=…)` is a required kwarg**, same posture stage 1-B chose for
   `_emit_verified`: missing plumbing must fail loudly, not degrade to "greet again".
3. **No second wrap added in `kb_answer_stages.compose`** for hypothetical singleflight followers —
   the live path has none (§1, read + grepped). Documented as a contract on `ComposeOutcome`
   instead of speculative code (§13.1.6).
4. **`cache_write` on an answered-but-bodyless outcome logs ERROR and skips the write** instead of
   raising: the answer has already streamed to the user, so raising would retract a correct turn.
   Unreachable in practice (an answer with no display text fails the verifier first).
5. **`SEMANTIC_SCHEMA_VERSION` bumped too**, although the semantic index stores no reply — it
   stores pointers to the retired entries (reason in §3).
6. **`_local_unit_switch` and `model_history` kept on the narrow window** via `_model_window`, so
   the wider read changes nothing except the frame policy's input.

## 8. Known edge + ledger (ACTION REQUIRED — `docs/techdebt/TECHDEBT.md` is outside this stage's file scope)

`list_messages` orders **oldest-first** with a `LIMIT`, so for a thread longer than
`FRAME_LOOKBACK` (50 messages ≈ 25 turns) the rows read are the OLDEST 50. Consequences, both
pre-existing and both *narrowed* by this change (the old bound was 24):

* the greeting invariant stays **correct at any length** (the first answer is always in the oldest rows — the one row the frame policy must not miss);
* a closer used in the newest rows beyond 50 could repeat, and the model window would be trimmed from the oldest 50 rather than the true tail (previously: beyond 24).

Please append (B/orchestrator), and flip **TD-0331** (was TD-0324 — renumbered: ID collided with stage-1-E) (stage 1-B's "cache stores the framed reply")
to `Done`:

```
| TD-0324 | 2026-10-12 | P1 | runtime/ai | kb-dialog-quality Stage 1 agent B | … | … | Done (stage 3-F: cache stores CachedAnswer.body, frame re-applied in emit_hit; ANSWER/SEMANTIC schema v2→v3; test_kb_answer_cache_wiring::test_cache_hit_wears_the_asking_threads_own_frame) |
| TD-0329 | 2026-10-12 | P3 | runtime/ai | kb-dialog-quality Stage 3 agent F | `kb_answer_store.list_messages` là ASC + LIMIT, nên thread dài hơn `FRAME_LOOKBACK` (50 tin ≈ 25 lượt) chỉ đọc 50 tin CŨ NHẤT: lời chào đầu luôn còn (bất biến G1 an toàn) nhưng closer ở phần đuôi có thể lặp và `model_history` bị trim từ 50 tin cũ thay vì đuôi thật. Pre-existing (trước đây ngưỡng là 24 tin), stage này nới ra 50. | Thêm một đường đọc DESC-rồi-đảo (hoặc `list_messages(..., newest_first=True)`) cho `history_rows`; giữ `history_for_model` nguyên. | Open |
```

Also still open from stage 1-B, untouched here: **TD-0332** (`kb_answer._guard_context` still does
its own `history_for_model` read — `kb_answer.py:138`; this stage was limited to the cache-hit call
site, and the memo on the turn is not populated that early in the cascade) and **TD-0326**
(`_kb_history_rows` should become a declared `KbTurn` field in `kb_answer_frames.py`).

## 9. Not verified by this stage

* **No deploy / no golden run.** Both fixes are measured by the unit + PG-lane suites above; the
  dialog-level re-measurement (replaying B's transcript through the ingress, and the multi-turn
  checks agent A added to `kb_golden_score`) belongs to the orchestrator's E2E stage. The cache path
  in particular is worth re-probing live, because a pre-fix **v2 entry still sitting in the CI/dev
  Redis** is exactly what the schema bump is there to retire — after deploy the first repeat of a
  cached question is a cold miss (one composer call), by design.
* **Redis is doubled** (in-proc `FakeRedis` at the `answer_cache._redis` seam) in every test here, as
  in the existing cache suites; no real Redis was exercised.
