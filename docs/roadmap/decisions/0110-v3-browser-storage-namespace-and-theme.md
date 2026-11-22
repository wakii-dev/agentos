# ADR-0110 — v3 portal browser storage: the `agentos-v3.*` namespace and the `data-theme` contract

**Status:** Proposed — takes effect only when B signs it
**Date:** 2026-11-19
**Decider:** B (Builder)
**Affected pillars / streams:** Pillar 03 (FE/UX) · `services/ui-v2`
**Related plan(s):** `docs/specs/portal-shell-layout.html` (R-1, R-2, R-4), GitLab #2308, `docs/roadmap/decisions/0003-theming-contract.md` (v2)

> **Numbering.** 0110 is the next free number on `origin/ci` at 2026-11-20 (761257f8; 0108 and 0109 are taken). Re-check the directory when the real file is created.

---

## Context

ADR-0003 (`docs/roadmap/decisions/0003-theming-contract.md`) described the v2 portal (`services/ui`). Two of its rules reach the v3 portal (`services/ui-v2`) and no longer fit it:

- **Namespace rule** (ADR-0003, Consequences / Neutral, line 64): localStorage keys live under `aops.*`, and "Do NOT add new keys outside this namespace without ADR follow-up".
- **Theme resolution order** (ADR-0003, Decision rule 3, line 44): explicit `localStorage['aops.theme']` → `prefers-color-scheme` media query → default `light`.

Facts checked on `origin/ci`:

- The v2 tree that ADR-0003 describes (`services/ui`) is deleted. v3 already stores its browser options under `agentos-v3.*`: `services/ui-v2/src/lib/i18n.ts:45` (`LOCALE_KEY = "agentos-v3.locale"`) and `services/ui-v2/src/lib/roleLabels.ts:192` (`SHOW_CODES_KEY = "agentos-v3.show-role-codes"`). So v3 already departs from ADR-0003 without an ADR.
- The T-20 legacy-name gate (`scripts/lint-guardrails.sh`, section "T-20 legacy-name gate", token list in `contracts/naming-map.json`) rejects v2 identifiers in `services/` and `apps/`. `aops` is one of them, so a new `aops.*` key cannot be committed.
- `docs/conventions/design-system.md` §3.1 (line 87) and `docs/conventions/frontend-architecture.md` §3 "Theme switching" (line 95) still say `aops.theme`. They disagree with the code.
- The spec `docs/specs/portal-shell-layout.html` adds three keys (`agentos-v3.theme`, `agentos-v3.sidebar-collapsed`, `agentos-v3.kb-history-hidden`) and changes how the theme is resolved (JS resolves "follow the system", CSS keeps one dark token block). Rules G4.1.7 require an ADR before code when a canonical convention is departed from.

## Decision

This ADR replaces, **for the v3 tree (`services/ui-v2`) only**, the two ADR-0003 rules above. ADR-0003 stays valid as history for the deleted v2 tree and is not edited by this ADR.

1. **Namespace.** Every localStorage key written by the v3 portal MUST be `agentos-v3.` followed by a kebab-case name. Keys in use or added by `portal-shell-layout`:

   | Key | Values | Meaning |
   |---|---|---|
   | `agentos-v3.locale` | locale code | UI language (exists) |
   | `agentos-v3.show-role-codes` | `"1"` / `"0"` | show role codes (exists) |
   | `agentos-v3.theme` | `light` / `dark`; absent = follow the system | colour theme (new) |
   | `agentos-v3.sidebar-collapsed` | `"1"` / `"0"` | sidebar as icon bar (new) |
   | `agentos-v3.kb-history-hidden` | `"1"` / `"0"` | hide the conversation list in Hỏi đáp (new) |

   A new key MUST use this prefix; a key outside it needs a new ADR.
2. **Content and failure.** A stored value MUST be a display option only, and MUST NOT hold a secret or personal data. Reads and writes MUST tolerate a missing, corrupt or unusable store (private mode, blocked storage) by falling back to the default, and MUST NOT throw.
3. **Theme contract.**
   - `<html data-theme>` MUST always be the resolved value `light` or `dark`, never `system`.
   - "Follow the system" is resolved in JS with `matchMedia('(prefers-color-scheme: dark)')`, and the page MUST listen for changes while in that mode. `agentos-v3.theme` exists only after an explicit choice; absent means follow the system. An unknown stored value is treated as absent.
   - `src/styles.css` MUST hold ONE dark token block selected by `:root[data-theme="dark"]` (with `color-scheme: dark`; the light block sets `color-scheme: light`). It MUST NOT hold a token block inside `@media (prefers-color-scheme: dark)`.
   - A script in `<head>` (`services/ui-v2/public/theme-init.js`, loaded from `index.html` before the bundle) MUST set the attribute before the first paint. `lib/theme.ts` (`initTheme()`, called before `createRoot`) MUST set it again and keep it in sync.
4. **No v2 names.** `aops.*` keys MUST NOT appear in v3 code; the T-20 gate stays as it is.
5. **Scope of the option.** These options are per browser. They are not synced to the account and need no API.

## Consequences

### Positive
- One prefix for all v3 browser options; the existing keys and the new ones follow one written rule, and the T-20 gate and the ADR agree.
- One dark token block (36 tokens: 34 plus 2 glow) instead of two copies; `styles.contrast.test.ts` reads the only copy.
- No flash of the wrong theme on reload: the attribute is set before the first paint.

### Negative
- The "follow the system" logic exists twice: `public/theme-init.js` (plain JS, runs before the bundle) and `lib/theme.ts`. As the spec prescribes, a vitest (`themeInit.test.ts`) loads the real `theme-init.js` file with a fake store and fake `matchMedia`, and checks that the key and the result match `THEME_KEY` / `resolveTheme` for the same inputs.
- If JavaScript is blocked, or only the `<head>` script is blocked, the page is light until the bundle runs (or for good without JS), even when the OS is dark. The portal is a React app and does not work without JS, so this is accepted.
- People sharing one browser profile share these options.
- The Digital Office app (`apps/living-enterprise`) does not read `data-theme`; it is out of scope.

### Neutral
- Moving tokens to CSS `light-dark()` is postponed to a later round; how Tailwind's `lightningcss` lowers that function is **unverified**.
- ADR-0003 remains the historical record of the v2 contract.

## Alternatives Considered

| Option | Verdict | Reason |
|---|---|---|
| Keep `aops.*` for new keys | Rejected | The T-20 gate blocks it, and `aops` is a v2 identifier. |
| Copy the dark token block (one in `@media`, one under `[data-theme]`) | Rejected | Duplicates 36 tokens; the two copies drift, and the contrast test reads one. |
| `light-dark()` per token with `color-scheme: light dark` | Postponed | Needs all 36 tokens rewritten, multi-layer shadows split, and the test changed; lowering by `lightningcss` not checked (unverified). |
| Store options per account on the server | Rejected | Needs an API and nobody asked for it; locale already works per browser. |

## Follow-ups

- Update `docs/conventions/design-system.md` §3.1 and `docs/conventions/frontend-architecture.md` §3 to `agentos-v3.theme` (task T-13 of `portal-shell-layout`).
- When B signs this ADR, add the line "Superseded in part by ADR-0110 (v3 portal)" to the header of ADR-0003 (task T-14 of `portal-shell-layout`). Code that writes the new keys merges only after the signature.
