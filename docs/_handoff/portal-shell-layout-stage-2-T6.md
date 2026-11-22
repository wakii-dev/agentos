# portal-shell-layout — stage 2, T-6 (page height)

Files changed:
- `services/ui-v2/src/pages/TeachWorkflow.tsx`, `src/pages/TeamCreate.tsx`: `lg:h-[calc(100dvh-4.5rem)]` → `${SHELL_PAGE_HEIGHT_CLASS}` (className is now a template string; other classes kept; import from `@/lib/shellLayout`).
- `services/ui-v2/src/lib/shellLayout.test.ts` (new): 5 tests (2 pages, formula vars, styles.css vars, ShellTopbar).

Results:
- `npx vitest run src/lib/shellLayout.test.ts`: 5 passed, exit 0.
- ShellTopbar assertion: `src/components/shell/ShellTopbar.tsx` did not exist at the time, so that test was SKIPPED via `it.skipIf(!exists)` (the run shows 5 tests including it; it activates once the file exists). Rerun after the parallel agent lands it. It was not executed against real content.
- `npx eslint --quiet` on the 3 files: exit 0.
- `npx vitest run src/pages/TeachWorkflow src/pages/TeamCreate`: 6 files, 20 tests passed.
- `npm run check:ts`: exit 2, FAILING, NOT from my files. Errors are `ConversationList.test.tsx(33)` and `KbChat.tsx(99)` (`onHide` prop required in `ConversationListProps`), from another agent's in-progress work. No errors in TeachWorkflow/TeamCreate/shellLayout.test.ts.
