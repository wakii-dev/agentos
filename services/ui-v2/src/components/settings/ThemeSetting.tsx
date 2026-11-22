/**
 * Ô chọn giao diện sáng/tối (spec portal-shell-layout R-1, OQ-8 phương án A): một `<select>`
 * cùng khuôn ô Ngôn ngữ ở trang Cài đặt, không dựng nhóm radio. Đổi ⇒ `setThemeMode`
 * (lib/theme ghi khoá, đặt `<html data-theme>`).
 */
import { Field } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { defineMessages, t } from "@/lib/i18n";
import { setThemeMode, useThemeMode, type ThemeMode } from "@/lib/theme";

const MSG = defineMessages({
  label: { id: "settings.theme.label", defaultMessage: "Giao diện", description: "Nhãn ô chọn giao diện sáng/tối" },
  light: { id: "settings.theme.option-light", defaultMessage: "Sáng", description: "Lựa chọn giao diện sáng" },
  dark: { id: "settings.theme.option-dark", defaultMessage: "Tối", description: "Lựa chọn giao diện tối" },
  system: { id: "settings.theme.option-system", defaultMessage: "Theo hệ thống", description: "Lựa chọn giao diện theo cài đặt hệ điều hành" },
});

const MODES: readonly ThemeMode[] = ["light", "dark", "system"];

export function ThemeSetting() {
  const mode = useThemeMode();
  const label: Record<ThemeMode, string> = {
    light: t(MSG.light),
    dark: t(MSG.dark),
    system: t(MSG.system),
  };
  return (
    <Field label={t(MSG.label)} id="settings-theme">
      <SelectInput id="settings-theme" value={mode} onChange={(e) => setThemeMode(e.target.value as ThemeMode)}>
        {MODES.map((m) => (
          <option key={m} value={m}>{label[m]}</option>
        ))}
      </SelectInput>
    </Field>
  );
}
