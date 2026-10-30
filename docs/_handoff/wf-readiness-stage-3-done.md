# wf-readiness — Stage 3 done (T-7 skill `wf-complete`, 2026-10-30)

> Spec `docs/specs/wf-readiness.html` R-7 · Not committed (skill lives outside the repo).

## Files
| File | What |
|---|---|
| `~/.claude/skills/wf-complete/SKILL.md` | frontmatter `name: wf-complete`; steps: repo root → optional `import_mcp_endpoints.py --export` (only over an existing PG port-forward, G13) → `wf_readiness.py --json` + `--md` → `gen_spec.py` (new spec+handoff, or `--existing-spec` ⇒ MD only, OQ-1) → owner summary + STOP for `approve spec <slug>`; rules (read-only, no commit/code/deploy, kebab slugs, no secrets); exit-code table 0–4 for both tools |
| `~/.claude/skills/wf-complete/scripts/gen_spec.py` | stdlib only, 299 LOC, executable |
| `docs/_handoff/wf-hr-12-readiness-2026-10-30.md` | first real run on `wf_hr_12` (existing-spec mode) |

## CLI contract — `gen_spec.py`
```
python3 -I gen_spec.py --readiness <wf_readiness.json> --repo <root> [--slug <kebab>]
    [--existing-spec <spec.html> [--out-md <path>]]            # MD only, spec untouched
    [--out-spec <path>] [--out-handoff <path>]                 # default docs/specs/<slug>.html, docs/_handoff/<slug>.md
```
- Default slug `<wf_id with _→->-complete`; non-kebab slug ⇒ exit 4. Default `--out-md` = `docs/_handoff/<wf-kebab>-readiness-<generated_at date>.md`. Relative out paths resolve against `--repo`.
- Exit 0 written (prints paths) · 4 = JSON unreadable / bad slug / `--existing-spec` missing / out-spec already exists (never overwrites a spec) / template shape changed.
- Input = `wf_readiness --json` (`workflow`, `pack`, `pack_version`, `generated_at`, `sources`, `gaps[]`, `summary.by_layer/by_owner/by_status/exit`). Open gaps = status ≠ ok, deduped by (layer, subject), sorted by layer order then owner.
- Every JSON string goes through `E()` = `html.escape` + `$`→`&#36;` (so data like `${table.*}` never reads as a template slot). MD tables escape `|`.

## How the 9 sections are filled (template `docs/specs/_template.html`, CSS kept verbatim)
Each `<h2>X</h2><section class="card">…</section>` is replaced by regex; the tool asserts 9 replacements + `.sub` and that the `<h2>` list equals G1 order, else exit 4.
1. **Changelog** — "Sinh tự động từ wf_readiness (exit, counts) · CHỜ approve spec <slug>".
2. **Context** — paragraph + owner table (missing/unknown/ok + total) + `sources` table.
3. **Requirements** — one R-n per layer with any missing/unknown: "lớp X không còn gap missing/unknown"; Must if missing, Should if only unknown.
4. **Design** — `.flow` of 8 layers, `fnode good/act/bad` = ok/unknown/missing + legend; full gap table (all rows incl. ok); Autonomous Decisions placeholder; empty Context7 table.
5. **Tasks** — `ID · Task · Owner · Depends · Status · Exit gate`; Task = fix_hint (+evidence muted); exit gate `python scripts/wf_readiness.py --workflow <id> --json — không còn gap <layer>/<subject>`; final T "chạy lại wf_readiness ⇒ exit 0".
6. **Verification** — the readiness command ⇒ exit 0 + `e2e-local.sh --target eks --quick`.
7. **Open Questions** — one OQ per unknown gap "Nguồn nào xác nhận <layer>/<subject>?".
8. **References** — spec wf-readiness, README §"How far is one workflow…", rules G1/G2/G13.
9. **Reviewer Log** — Pass 1 placeholder.

Handoff (`--out-handoff`): G2 template; one stage per owner with open gaps, AgentOS code first, external owners as "chờ ngoài — <owner>" stages; each row `T-n layer/subject: evidence → fix_hint`; FILES TO WRITE left "điền trước khi chạy (G4.1)"; final stage = readiness exit 0 → E2E → G8 → G9 → commit.

Existing-spec mode: header, owner summary, open-gap table, a paste-ready `<tr>` block whose cells follow the existing spec's §Tasks header (HR-12: `ID · Task · File tạo/sửa · Depends · Exit gate (lệnh) · Status`; owner tagged `[Owner]` in the Task cell when there is no Owner column), numbered after the spec's max T-n / OQ-n.

## Verified by command
| Check | Result |
|---|---|
| dry run (no `--existing-spec`) → `tmp/wf-readiness/wf-hr-12-complete.{html,md}` | `grep -c "<h2>"` = 9; `diff` of h2 list vs template = identical (ORDER == template) |
| leaks | `${` count 0; no raw JSON string with `<`/`&` present in HTML; 0 template placeholders left |
| `html.parser` parse | OK |
| counts (HR-12) | 7 R · 14 T (13 gaps + final) · 14 exit-gate cells · 7 OQ |
| guards | out-spec = existing spec ⇒ exit 4; `--slug Bad_Slug` ⇒ exit 4 |
| `python3 -I -m py_compile gen_spec.py` | OK |
| `uvx ruff check gen_spec.py` | All checks passed |
| real run | `docs/_handoff/wf-hr-12-readiness-2026-10-30.md`: missing 6 · unknown 7 · ok 15; 13 `<tr>` T-13..T-25 + 7 OQ-12..OQ-18 |

## Not done / notes
- HR-12 spec NOT edited (OQ-1): B decides whether to paste the `<tr>` blocks.
- HR-12 run used no registry (`sources.endpoints = none`) ⇒ 7 unknown are "no export"; rerun with `--endpoints` once a PG port-forward to the CI/EKS DB exists.
- Several HR-12 `declared_gaps` have a doc path as `fix_hint` (from the tool), so their Task text is a pointer + evidence; richer hints belong in the pack's `declared_gaps`, not in the skill.
- No unit test for `gen_spec.py` (outside the repo; spec Verification R-7 = run by hand). Dry-run artefacts stay in gitignored `tmp/wf-readiness/`.
- T-7 status cell in the spec §Tasks not flipped (orchestrator owns the spec, T-8).
