# kb-faq-admin-restore — Stage 5 · agent `faq` (T-17 / R-16: aspect-driven FAQ generation)

> B 2026-10-23: "Thử đi, làm nhiều vào để sinh sẵn nhiều FAQ đi" — more FAQ through the HARNESS, not the model.
> Harness components: **Context** (each FAQ call grounded on one verified span) · **Validation** (pass-1 output checked
> deterministically) · **AgentOps** (calls/aspects metered). HEAD 3fda28b + this slice, uncommitted. Kind not touched.

## 1. Design

```
section ──pass 1 (1 call, tool list_section_aspects)──► aspects[{kind, label, evidence_span}]
          │ verify_aspects: kind ∈ taxonomy (fixture) · span verbatim (faq_gate.verify_spans) · dedupe · first K
          │ dropped → agentos_kb_faq_aspects_total{outcome=unverified|invalid|over_k}
          ├─ 0 kept ─► fallback: the single-pass call (faq_gen._llm_section)
          └─ per kept aspect ─pass 2 (1 call each, SELECTED variant prompt + ASPECT_FOCUS_RULE,
                               SAME proposal tool + _coerce_faqs parser, R-2 context + aspect span, max_faqs=N)
                               ≤ N FAQ / aspect, ≤ kb.faq.max_per_section_aspect / section, dedupe by question_key
          ──► DerivedProposals (unchanged shape) ──► faq_publish.publish_derived (ALL gates unchanged)
```

- **Per-aspect calls**, not batched. Reasons:
  - each call answers one anchored question;
  - N is enforceable per call;
  - each output stays small, which matters for the 4096-token cap under thinking (V8 raises the cap, but truncation was the R-7 failure mode).
  - Cost per section: 1 + K′ calls, K′ = number of kept aspects ≤ K. Calls per section are metered.
- **One generator, not a fork.** `faq_gen._derive_call` is new and is THE single derive call. Every pass goes through it: single, aspect pass 1 and aspect pass 2. It provides:
  - gateway `call_tool` (redaction, injection defence, `ai_invocations` audit);
  - per-call `reasoning_effort` / `max_tokens`;
  - the max-tokens-hit counter;
  - the leftover-sentinel fail-closed check.
  `_llm_section` now calls it, with the same arguments as before.
- **Mode switch** in `faq_gen.propose_for_sections`, read once per document. `single` keeps `_llm_section`.
- **Structured output.** Pass 1 uses the existing forced tool + lenient recovery (`llm_service.complete_with_tool` → `llm_structured_fallback.recover_tool_input`). `ASPECT_LIST_TOOL.input_schema` is a plain JSON-schema object, so it can be handed to the gateway `json_schema` capability (MR !25) unchanged.
- **Taxonomy is data:** `knowledge/faq_aspect_taxonomy.fixture.json` holds `doi_tuong`, `dieu_kien`, `muc_tien_so_lieu`, `thoi_han`, `thu_tuc_ho_so`, `ngoai_le`, `che_tai`, `dinh_nghia`, `trach_nhiem`, `other` (+ free `label`). Kept separate from `faq_aspects.ASPECTS` (the R-12 checklist inside the single-pass prompt), so single mode stays byte-identical.
- **Cap.** v2 parity: `MAX_FAQ_PER_SECTION = 5` at 6cf1bc79 and a51e47ba = `kb.faq.max_per_section` (unchanged; still applies inside every parse). Aspect mode adds its own knob, `kb.faq.max_per_section_aspect`, default 16 = K×N (8×2). Rationale: each aspect FAQ is anchored on its own verified span, so a section's natural bound is K×N. Raising it never changes single mode.

## 2. Files

| File | Change | LOC |
|---|---|---|
| `knowledge/faq_aspect_gen.py` | **new**: `taxonomy`, `aspect_list_prompt`, `verify_aspects`, `propose_section_by_aspect`, `SectionAspect` | 155 |
| `knowledge/faq_aspect_taxonomy.fixture.json` | **new**: taxonomy (data) | — |
| `knowledge/faq_gen.py` | `_derive_call` extracted (shared), mode switch, calls/section metric | 456 (≤ 500) |
| `knowledge/faq_gen_prompts.py` | `ASPECT_LIST_PROMPT`, `ASPECT_LIST_TOOL`, `ASPECT_FOCUS_RULE` | 247 |
| `knowledge/faq_gen_context.py` | `DeriveOptions` + `generation_mode`, `aspect_k`, `faqs_per_aspect`, `aspect_section_cap` (with defaults) | 222 |
| `knowledge/metrics_extra.py` | `agentos_kb_faq_aspects_total{outcome}`, `agentos_kb_derive_calls_per_section{mode}` (histogram) | 201 |
| `kb_settings_store.py` | 4 keys (below) | 305 |
| `ui-v2/.../admin/KbSettingsPanel.tsx` | VN label + hint for the 4 keys | 112 (≤ 300) |
| `services/tests/test_kb_faq_aspect_gen.py` | **new**: 9 tests | 228 |
| `services/tests/test_kb_settings_admin.py` | `_EDITABLE` += 4 keys | — |

The metrics are declared in `metrics_extra`, are only imported lazily from knowledge modules, and no activity/workflow module imports them (TD-1325 respected).

## 3. Settings (group `ingest`, panel "Kho văn bản" → "Nạp tài liệu và FAQ"; audited via `admin.kb_setting.set`)

| Key | Kind | Default | Bounds |
|---|---|---|---|
| `kb.faq.generation_mode` | enum | `single` | `single`, `aspect` |
| `kb.faq.aspect_k` | int | 8 | 1–20 |
| `kb.faq.faqs_per_aspect` | int | 2 | 1–5 |
| `kb.faq.max_per_section_aspect` | int | 16 | 1–100 |

All four are admin/DB-only, with no env seed. Code defaults keep today's behaviour (single).

### Settings for the measurement (T-18), on the kind admin panel or `PUT /admin/kb-settings/<key>`

**V7 — aspect, thinking off:**
- `kb.faq.generation_mode = aspect`
- `kb.faq.aspect_k = 8`
- `kb.faq.faqs_per_aspect = 2`
- `kb.faq.max_per_section_aspect = 16`
- `kb.faq.reasoning_effort = none`
- `kb.faq.max_tokens = 4096`
- unchanged: `kb.faq.prompt_variant = A`, `kb.faq.context = true`

**V8 — aspect + low thinking, larger budget (only if V7 < 0.90):**
- same as V7, but `kb.faq.reasoning_effort = low` and `kb.faq.max_tokens = 16000`
- note: `kb.faq.max_tokens` maximum is 16384, so 16000 is valid

Watch `agentos_kb_derive_max_tokens_hit_total` (target 0), `agentos_kb_derive_calls_per_section{mode="aspect"}` and `agentos_kb_faq_aspects_total{outcome}` alongside the golden.

## 4. Tests (real output, PG 5434, `-n 0`)

```
pytest services/tests/test_kb_faq_aspect_gen.py → 9 passed
  span check removed (verify_spans → always kept) → 3 failed
  mode switch removed (aspect never selected)     → 3 failed
test_kb_faq*.py + test_kb_settings*.py (26 files, 2 chunks) → 288 passed · 257 passed
cd services/ui-v2 && npm run check:fe → rc 0
ruff (changed .py) → All checks passed · lint-guardrails → PASSED WITH WARNINGS (none on these files) · secret-scan → CLEAN
```

Tests in `test_kb_faq_aspect_gen.py`:
1. An unverifiable span, an unknown kind and an empty span are dropped and counted.
2. The taxonomy is data and is rendered into the pass-1 prompt.
3. K and N are respected.
4. The section cap is respected.
5. Single mode: no pass 1, one call per section, payload == `derive_payload(...)`, variant-A prompt and tool.
6. Single is the code default.
7. Pass 2 carries the span, the title and the heading chain, the variant prompt + `ASPECT_FOCUS_RULE`, the SAME tool, and `reasoning_effort` / `max_tokens` on every call.
8. A section with no verified aspect falls back to the single call.
9. An aspect-mode heading-only answer is rejected by `publish_derived` (`answer_heading_only`), so gates are unchanged.

## 5. Autonomous Decisions

- **AD-asp-1:** per-aspect pass-2 calls (not batched), for anchoring, N enforcement and the token budget. Cost is metered.
- **AD-asp-2:** zero verified aspects ⇒ the single-pass call for that section (degrade-to-v2), so aspect mode never produces less for a section the model could not itemise.
- **AD-asp-3:** pass-2 facts are kept, deduped by `(attribute, value, evidence_span)` and capped at `MAX_FACTS_PER_SECTION` (5, unchanged).
- **AD-asp-4:** the R-16 taxonomy is its own fixture, separate from `faq_aspects` (R-12, single-pass prompt), so single mode stays byte-identical.
- **AD-asp-5:** the new cap knob is `kb.faq.max_per_section_aspect` (default K×N = 16). The existing `kb.faq.max_per_section` (= v2 cap 5) is untouched and still bounds each parsed list.

## 6. Guide paragraphs

- **VN** (`docs/guide/user-guide.html`, Cài đặt → Kho văn bản): "Nhóm *Nạp tài liệu và FAQ* có thêm *Cách sinh FAQ*.
  - *single* (mặc định): mỗi mục một lượt, như trước.
  - *aspect*: hai lượt. Lượt đầu liệt kê các khía cạnh mục nói tới (đối tượng, điều kiện, mức tiền, thời hạn, thủ tục, ngoại lệ, chế tài, định nghĩa, trách nhiệm), mỗi khía cạnh kèm một đoạn trích nguyên văn. Khía cạnh nào không tìm thấy đoạn trích trong mục thì bị bỏ. Lượt sau sinh FAQ cho từng khía cạnh.

  *Số khía cạnh tối đa mỗi mục*, *Số FAQ mỗi khía cạnh* và *Số FAQ tối đa mỗi mục (cách aspect)* giới hạn số câu sinh ra. Mọi FAQ vẫn qua đủ các bước kiểm như cách single và vẫn vào chuỗi duyệt. Đổi có hiệu lực ở lần sinh kế tiếp và được ghi kiểm toán."
- **EN** (`docs/guide/agentops-user-guide.html`, Settings → Knowledge base): "The *Ingest and FAQ* group has a new *FAQ generation mode*.
  - *single* (default): one pass per section, as before.
  - *aspect*: two passes. The first lists the aspects a section states (who it applies to, conditions, amounts, deadlines, procedure, exceptions, penalties, definitions, responsibilities), each with a verbatim quote; an aspect whose quote is not in the section is dropped. The second generates FAQ per aspect.

  *Max aspects per section*, *FAQ per aspect* and *Max FAQ per section (aspect mode)* bound the output. Every FAQ still passes all the same checks and enters the approval chain. Changes apply to the next generation run and are audited."

## 7. Open / proposed TD
- P3 worker: aspect mode costs 1 + K′ calls per section. If V7/V8 win, consider batching pass 2 for sections with K′ > 4 after measuring `calls_per_section` and latency on H100.
- Not done here (by design): the T-18 measurement on kind (kind is held by another session) and the spec edits (owned by the orchestrator).

## 8. Preflight — idle the worker before a timed FAQ golden run

Run `scripts/kind-drain-temporal.sh` right before every timed measurement on the local kind cluster (FAQ golden, T-18 latency/cost), so a leftover `KbIngestWorkflow` or a scheduled run does not share the worker or the H100 tiers with the run being measured. It only runs against kube context `kind-agentos`, refuses anything containing `agentops` (exit 2), and never touches CI.

1. `./scripts/kind-drain-temporal.sh` — dry-run (default): lists Running workflows and unpaused schedules in Temporal namespace `default`. Changes nothing.
2. `./scripts/kind-drain-temporal.sh --pause-schedules tmp/paused-schedules.txt --terminate --reason "faq golden preflight"` — pauses unpaused schedules (ids written to the file), then terminates Running workflows. Each terminated id is printed and saved under `tmp/kind-drain-terminated-<UTC>.txt`. Use `--keep-prefix a-,b-` to spare workflows, for example an ingest you still need.
3. After the run: `./scripts/kind-drain-temporal.sh --unpause-schedules tmp/paused-schedules.txt`. This unpauses only the schedules the script paused, so schedules that were already paused stay paused.

Record the dry-run output, or the terminated-id file, next to the run's results so the idle baseline can be audited.
