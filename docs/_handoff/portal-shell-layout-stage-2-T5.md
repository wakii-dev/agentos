# portal-shell-layout — Stage 2 · T-5 (Settings theme)

## Files changed
- NEW `services/ui-v2/src/components/settings/ThemeSetting.tsx` — `Field` + `SelectInput`, `id="settings-theme"`, value `useThemeMode()`, onChange `setThemeMode`; options light/dark/system (Sáng/Tối/Theo hệ thống).
- NEW `services/ui-v2/src/components/settings/ThemeSetting.test.tsx` — 3 tests.
- `services/ui-v2/src/pages/Settings.tsx` — renders `<ThemeSetting />` in the "Ngôn ngữ & giao diện" card; removed `MSG.theme` + its `<p>`; header comment updated; 262 lines.
- `services/ui-v2/src/pages/Settings.test.tsx` — +1 test (Giao diện select inside the card next to Ngôn ngữ; the "chưa có công tắc chủ đề riêng" text is gone); header comment adjusted. Existing cases kept.

## i18n ids (vi defaultMessage; en NOT added — T-8)
- `settings.theme.label` — "Giao diện"
- `settings.theme.option-light` — "Sáng"
- `settings.theme.option-dark` — "Tối"
- `settings.theme.option-system` — "Theo hệ thống"
- Removed: `settings.locale.theme-note`

## Results
- `npx vitest run src/components/settings src/pages/Settings.test.tsx`: 2 files, 16 tests passed (ThemeSetting 3, Settings 13), exit 0. Console prints `[i18n] missing en message "settings.theme.*"` until T-8 adds en strings.
- `npm run check:tokens`: OK, 0 violations, exit 0.
- `npx eslint --quiet` on the 4 files: exit 0.
- `npm run check:ts`: **exit 2, not caused by T-5.** The only errors are in `src/components/kb/ConversationList.test.tsx(33,6)` and `src/pages/KbChat.tsx(99,10)` (`onHide` required prop on `ConversationListProps`), i.e. another task's in-progress work. No errors in settings files.

## Not verified
- `check:ts` clean state (blocked by the KB errors above; re-run once that task lands).
- `npm run check:i18n` not run (en strings are T-8).
- Mutation check (revert a rule and see the test fail) was not run; the assertions target the specific outputs (3 options, dataset.theme, key write/remove, no radio, card containment).
