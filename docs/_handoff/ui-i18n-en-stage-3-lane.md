# ui-i18n-en — Stage 3: Playwright lane `i18n-en` (R-6, part of T-11)

> Spec `docs/specs/ui-i18n-en.html` · issue #1485 · branch `feat/1485-ui-i18n-en` · 2026-10-31
> Written + statically verified on the Mac. **Not run against EKS** (needs the branch merged into `ci`,
> which auto-deploys). Not committed.

## Files

| File | Change |
|---|---|
| `services/ui-v2/e2e/i18n-en.spec.ts` | new — the lane (2 tests: `finance.lead`, `admin.platform`) |
| `services/ui-v2/e2e/i18n-en.selftest.ts` | new — offline self-test of the scanner (5 tests, `page.setContent`) |
| `services/ui-v2/e2e/helpers/i18nScan.ts` | new — `VI_CHAR_RE`, `EN_ALLOWLIST`, `collectUiText` (in-page), `vietnameseOffenders`, `allowlistHits`, catalog readers `enShell`/`viMessages`/`msg` |
| `services/ui-v2/playwright.config.ts` | + projects `i18n-en-selftest` (no deps) and `i18n-en` (deps `kb-auth`, `i18n-en-selftest`) |
| `scripts/e2e-local.sh` | + lane `i18n_en` (header doc, `LANES_ALL`, `LANES_QUICK`, `lane_i18n_en() { pw_run i18n-en; }`, label, `need_playwright`) |

No other test lists lanes (grepped `services/tests`, `services/ui-v2/src/test`).

## Run on EKS (after merge into `ci` + auto-deploy)

```bash
# runner image must contain the new spec: rebuild it once from the merged ci
./scripts/deploy-fast.sh e2e
E2E_PASSWORD_FILE=tmp/dev-eks/secrets/e2e-users.json bash scripts/e2e-local.sh --target eks --in-cluster --only i18n_en
# or through the Mac tunnel (slower):
E2E_PASSWORD_FILE=tmp/dev-eks/secrets/e2e-users.json bash scripts/e2e-local.sh --target eks --only i18n_en
```
Also part of `--quick` and the full run.

## What it asserts (per persona, storage state from `kb-auth`)

1. Open `/overview` (Vietnamese nav). Sidebar → Settings → select labelled "Ngôn ngữ" → `en`.
   Without reload: nav `aria-label` = "Main navigation", link "Settings", `<h1>` "Settings",
   `document.documentElement.lang === "en"`, navigation type ≠ `reload`. Then `page.reload()` →
   still EN, select value `en`, `lang="en"`.
2. Read the hrefs of the RENDERED sidebar links (no capability logic in the test). For each: click the link,
   URL = href (or a sub-path), settle (networkidle ≤15 s, spinners in `main` gone ≤20 s — both bounded,
   SSE pages never go idle), scan; then click each visible enabled `main [role=tab]` (≤15) and scan again.
   Scan = visible text nodes + `aria-label`/`title`/`placeholder`/`alt` under `aside`, `main` and portalled
   `[role=dialog|alertdialog|menu|listbox]`, excluding `[data-i18n="user-content"]` subtrees, hidden and
   `aria-hidden` nodes, scripts. Any chunk still holding a Vietnamese letter after the allowlist fails.
   Failure message: `<route> [› tab "<name>"]: N Vietnamese chunk(s)` + up to 10 `[region element[attr]] snippet` lines.
3. `finally`: if still EN, Settings → "Language" → `vi`; then assert nav "Điều hướng chính" with "Cài đặt"
   and "Giới thiệu chung", `lang="vi"`. The R-6 assertion (empty report) comes last, so cleanup always runs.

Expected labels are read from `src/i18n/en/shell.json` and `src/i18n/vi.json` (`msg()` fails loud on a
missing id), not retyped. Annotations: `routes` (pages covered), `allowed data names` (when seen).

## Diacritic set

`VI_CHAR_RE` is a copy of `scripts/check-fe-i18n.mjs` `VI_CHAR_RE` (comment points at it; not imported —
that file is a CLI outside the e2e tsconfig). Keep the two identical.

## Allowlist (exact substrings, `helpers/i18nScan.ts::EN_ALLOWLIST`)

| Token | Reason |
|---|---|
| `Tím` | assistant persona name (`kb_persona.PERSONA_NAME`), kept in EN copy ("Asking Tím…") |
| `Long Châu` | company brand, proper noun |
| signed-in user's `name` / `username` from `GET /auth/me` (per run) | identity data shown in the sidebar footer outside user-content (`AppShell.tsx`, not tagged; I did not edit `src/`). Allowed but REPORTED as an annotation |

Tenant / legal-entity names are NOT allowlisted: if they show outside user-content they fail with the snippet,
and the fix is tagging them `data-i18n="user-content"` in the component (src owner). Likely first-run hits to
watch: the sidebar footer user name (covered above), tenant names in admin tables/selects, data-backed
`<option>` labels.

## Verification (Mac, no infra)

| Check | Result |
|---|---|
| `cd services/ui-v2 && npm run check:e2e` | exit 0 |
| `npx playwright test --project=i18n-en-selftest` | **5 passed** (0.6 s); red check: breaking the user-content skip → 1 failed, restored → 5 passed |
| `E2E_PASSWORD_FILE=<fake 0600 file> npx playwright test --list --project=i18n-en` | lists 5 selftest + 3 kb-auth + 2 `i18n-en` tests (`--list` needs a password file because `helpers/kb.ts` resolves accounts at import, same as every lane) |
| `bash -n scripts/e2e-local.sh` | OK |
| `bash scripts/e2e-local.sh --list` / `--help` | shows `i18n_en` (in quick set) |
| `scripts/secret-scan.sh` on new files | CLEAN |
| Lane on EKS | **not run** (by design — after merge) |

## Notes for the orchestrator

- Optional dialogs (beyond tabs) are not opened: no generic read-only way to open them without risking a
  write; tabs cover KB admin / admin areas. Add targeted dialog opens if the first EKS run is green.
- The locale lives in `localStorage` of the test's browser context, so the "shared account" cleanup is a
  courtesy; nothing server-side changes.
