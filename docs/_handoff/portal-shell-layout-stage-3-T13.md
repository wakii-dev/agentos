# portal-shell-layout — stage 3 · T-13 done

Files changed: `docs/conventions/design-system.md` (§3.1), `docs/conventions/frontend-architecture.md` (§3 Theme switching). Nothing else touched. Not committed.

## design-system.md §3.1
Before:
- `| \`[data-theme]\` on \`<html>\` | "light" | "dark" | \`localStorage('aops.theme')\` |`
- `Fallback: OS preference via \`prefers-color-scheme\`.`

After: Storage cell = `localStorage('agentos-v3.theme')` ∈ light | dark, absent = match system; value cell notes always resolved, never "system". Paragraph: JS resolves system and listens, one `:root[data-theme="dark"]` block, `public/theme-init.js` in `<head>`, `src/lib/theme.ts` syncs, ADR-0110.

## frontend-architecture.md §3
Before:
- `Stored: localStorage.getItem('aops.theme')`
- `Fallback: OS preference via prefers-color-scheme`

After (Vietnamese): attribute always `light`/`dark`; stored `agentos-v3.theme` ∈ {light, dark}, absent = system; JS resolves via `matchMedia`, one dark block; `public/theme-init.js` + `src/lib/theme.ts`; ADR-0110.

## Exit gate
- `aops.theme` in the two files: no result.
- `agentos-v3.theme`: design-system.md:87, frontend-architecture.md:95.
- `git diff --stat -- docs/conventions`: design-system.md 4 (+2/-2), frontend-architecture.md 7 (+4/-3); 6 insertions, 5 deletions.

Note: I did not re-open the spec HTML; wording was aligned to ADR-0110 and `lib/theme.ts`.
