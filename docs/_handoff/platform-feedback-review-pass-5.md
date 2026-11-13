# Feedback intake, pass-4 fixes: exact context cap, well-formed Unicode, shared FE ⇄ BE fixture (#1809)

Pass 5 checks fix pass 4 and the orchestrator's follow-up to `clip()`. The server now measures the 64 KiB `context` cap on compact JSON, the same bytes the browser sends. A lone surrogate is a typed 422 instead of a 500, and one `utf8_bytes` helper serves both server sites. The FE `clip()` cuts on a code-point boundary and replaces any lone surrogate already in the source string with U+FFFD, so the real client cannot send one. A JSON fixture shared by vitest and pytest pins the closed `context` schema. All five pass-4 findings are fixed, and 1–3 have tests that go red on revert. None of the four new risks checked here (lookbehind browser floor, `utf8_bytes`, fixture in the EKS image, contract text) is a problem.

Watch for: two documentation nits, both confirmed. The spec and the fix-pass-4 handoff do not record the U+FFFD change. The handoff still lists `toWellFormed()` as "not added", and §Verification says 153 vitest where 154 now run. In `diagnostics.ts` the `clip()` doc comment has been pushed above the new `LONE_SURROGATE` constant, so the function's own doc no longer describes what it does.

**Verdict**: APPROVED

## High-level view

The client and the server now measure the same thing: the bytes of `JSON.stringify` (compact) for the `context` cap, and well-formed Unicode on both ends. The FE sanitises every string that goes into `context`: the final `clip()` runs after redaction on console messages, and on `url`, `route`, `user_agent`, `locale` and `app_build`. The server's 422 for a lone surrogate is therefore defence in depth against crafted requests. The two remaining items are documentation. The spec, the Reviewer Log and the fix handoff stop at fix pass 4 and do not describe the U+FFFD replacement, and the `clip()` JSDoc is detached from the function.

The new lookbehind regex does not lower the browser floor. Vite 7 targets `safari16` by default, and esbuild emits the literal as `new RegExp(...)`, which would throw at module load on Safari 16.0–16.3. On `origin/ci`, though, the eagerly imported `lib/kbCellCoords.ts` already has a module-scope lookbehind literal, and this feature's `redact.ts` has had one since pass 1, so the portal already requires Safari ≥ 16.4. The pytest fixture loads through a path relative to `__file__`. It is git-visible and is not excluded by `test.Dockerfile.dockerignore`, so `test_eks_sync_context` copies it into the EKS test image.

<details>
<summary>Issues (2)</summary>

1. **[P3] U+FFFD change missing from spec and handoff** (confirmed). R-7's acceptance column, the Changelog row, the Reviewer Log "Fix pass 4" paragraph and §Verification (`153 passed`) describe only the code-point-boundary cut. `platform-feedback-fix-pass-4.md` "Not done / open" still says a source lone surrogate is refused with a 422 and that `toWellFormed()` was not added. Record that `clip()` now replaces lone surrogates with U+FFFD, so a source surrogate reaches the server as U+FFFD and the report is accepted. Update the vitest count to 154 and mark the residual as closed.
2. **[P3] `clip()` JSDoc detached** (confirmed). In `diagnostics.ts`, two doc blocks are stacked above `LONE_SURROGATE`. The first is the old `clip()` doc, which describes only the high-surrogate drop, and `clip` itself has no doc. Merge them into one JSDoc on `clip()` that covers both the U+FFFD replacement and the boundary cut, and keep a one-line comment on the constant.

</details>

<details>
<summary>Details</summary>

### Pass-4 findings: status

Re-run here: pytest `test_feedback_store.py` + `test_feedback_api.py` gives 88 passed, and the only errors are the 84 known `pg_store` ones. Vitest for `components/feedback` + `MyFeedback` + `feedbackApi` gives 154 passed in 10 files (153 from fix pass 4 plus the orchestrator's U+FFFD case). For finding 1, the compact `json.dumps(..., ensure_ascii=False)` is byte-identical to `JSON.stringify` on the strings and integers the client sends: both leave non-ASCII raw and escape only `"`, `\` and C0 controls. That means no measurement gap remains, and nothing at the DB layer (no octet-length CHECK on the JSONB column) puts one back. The contract's `context` text matches the server's behaviour.

### `clip()` after the orchestrator change

```ts
/** …bỏ high surrogate trước điểm cắt… Mọi chỗ cắt trong module đi qua hàm này. */
/** Một nửa cặp surrogate đứng lẻ … thay bằng U+FFFD. */
const LONE_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g;

export function clip(s: string, max: number): string {
  const well = s.replace(LONE_SURROGATE, "\uFFFD");
  ...
```

The two stacked doc blocks above are issue 2. The fix-pass-4 handoff and the spec were written before this change. They still describe a source lone surrogate as an unsendable report (server 422) and leave `toWellFormed()` as an owner option. That residual is now closed by a different mechanism, and the documents should say so.

### Browser floor of the lookbehind

Vite 7.3.6 with no `build.target` uses `chrome107 / edge107 / firefox104 / safari16`. esbuild 0.28.2 turns the literal into `new RegExp("…(?<!…)…", "g")`, verified with `transformSync` and no warning. On Safari 16.0–16.3 that throws `SyntaxError` when the module evaluates, and because `FeedbackButton` is imported statically from `AppShell`, the whole shell would fail to load. This is not new exposure. `origin/ci` already has `/(?<!\S)[.,;:!?]+(?=\s|$)/gm` at module scope in `lib/kbCellCoords.ts`, which the KB components pull into the same eager graph through `App.tsx`'s static page imports. `redact.ts`'s `PHONE_VN_RE` added another in pass 1. The effective floor is Safari 16.4 before and after this change. If the team wants Safari 16.0 support, that is a portal-wide `build.target` decision, not part of this feature.

</details>

<details>
<summary>File map</summary>

Changed by fix pass 4 and the orchestrator follow-up:

- `services/runtime/feedback/__init__.py`: `utf8_bytes(text, field)` ⇒ 422 on unencodable text.
- `services/runtime/feedback/store.py`: `validate_context` measures compact JSON and uses `utf8_bytes`.
- `services/api/_feedback_forms.py`: `parse_context` uses `utf8_bytes`.
- `services/ui-v2/src/components/feedback/diagnostics.ts`: exported `clip()` with a code-point-boundary cut and lone surrogate ⇒ U+FFFD.
- `services/ui-v2/src/components/feedback/diagnostics.test.ts`: 4 clip tests and the fixture key test.
- `services/ui-v2/src/components/feedback/__fixtures__/feedback-context.sample.json` (new): the shared context sample.
- `services/tests/test_feedback_store.py`: fixture load, schema equality, exact-cap and surrogate tests.
- `services/api/permissions.py`, `services/tests/test_rbac_matrix.py`: comments.
- `contracts/openapi/agentos-core.yaml`, `contracts/generated/{ts,python}`: `context` description.
- `docs/specs/platform-feedback.html`: Changelog, R-7, T-13, §Verification, Reviewer Log.

Full diff: `git diff` + untracked files in `tmp/wt-1809` (excluding `.venv`).

</details>
