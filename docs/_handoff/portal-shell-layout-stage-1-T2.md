# portal-shell-layout — Stage 1 / T-2 (CSS tokens) — done

## Files changed (by T-2)
- `services/ui-v2/src/styles.css`
- `services/ui-v2/src/styles.contrast.test.ts`

## styles.css
- Removed both `@media (prefers-color-scheme: dark)` blocks.
- Added one `:root[data-theme="dark"] { color-scheme: dark; … }` block. It holds the dark tokens moved unchanged from the old `:root` override, plus the 2 glow tokens (`--glow-ai`, `--glow-ai-strong`) moved from the second block. The brief says 34 dark tokens + 2 glow. I did not recount them (the count command was rejected), and I did not change any value.
- Added `:root[data-theme="light"] { color-scheme: light; }`.
- Added a plain `:root { --shell-topbar-h: 3rem; --shell-page-inset: 4.5rem; }` rule outside `@theme`.
- Header comment: "bằng prefers-color-scheme" reworded to "bằng thuộc tính data-theme của :root". This keeps the literal `[data-theme="dark"]` to exactly one occurrence.
- Token lines inside the dark block keep their old 4-space indent (no reformat).
- Line endings preserved (CRLF on this machine).

## styles.contrast.test.ts
- `CSS` is read with `\r\n` normalised to `\n`. Autonomous decision: this fixes the baseline red on Windows/CRLF, and the test is correct on both CRLF and LF.
- `DARK_BLOCK` is sliced from `:root[data-theme="dark"] {` to the first `\n}`. `LIGHT_BLOCK` is everything before it.
- All existing AA pairs are still asserted at ≥ 4.5:1.
- New `describe` with 4 tests:
  1. no `@media (prefers-color-scheme` left;
  2. exactly one `[data-theme="dark"]`, it contains `color-scheme: dark` and both glow tokens;
  3. `:root[data-theme="light"]` has `color-scheme: light`;
  4. `--shell-topbar-h: 3rem` and `--shell-page-inset: 4.5rem` each declared once, and not inside `@theme`.

## Exit gate (run from `services/ui-v2`)
- `npx vitest run src/styles.contrast.test.ts`: exit 0, 28/28 passed (24 existing + 4 new). One earlier run failed on the duplicate-`[data-theme="dark"]` assertion because of my comment edit; fixed.
- `npm run check:tokens`: exit 0 (`violations=0`, `[fe-tokens] OK`).
- `npm run check:ts`: exit 0.

## Not verified
- I did not run a revert-and-confirm-red pass for each new assertion. Each assertion targets its rule directly, so removing the rule should fail it.
- The `git diff --stat` check for T-2 only was not run in the final form (rejected). `git status` shows other modified/untracked files from T-1 and earlier work (`index.html`, `main.tsx`, `lib/*`). Those are not from T-2.
- No browser or visual check. Dark mode now only applies when `data-theme="dark"` is set on `:root`, which depends on T-1's `lib/theme.ts` and `index.html`.
