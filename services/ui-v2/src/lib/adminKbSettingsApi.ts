/**
 * Typed client cho panel "Kho văn bản" trên `/admin/settings` (spec kb-v2-port
 * T-16 / R-23). Biên: `services/api/routes_admin_kb_settings.py` +
 * `services/runtime/kb_settings_store.py::describe`.
 *
 * Quyền `admin_flags.manage`. Server là cổng validate duy nhất (kiểu, khoảng, lựa
 * chọn, quan hệ giữa các trường) — FE chỉ chặn sớm để đỡ một vòng 422.
 * Tên file KHÔNG bắt đầu bằng `kb` để không rơi vào vùng file của T-17 (`lib/kb*.ts`).
 */
import { call } from "@/lib/http";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  needNumber: { id: "admin.kb-settings.input-need-number", defaultMessage: "Cần một số.", description: "Lỗi nhập: ô cần số" },
  needInteger: { id: "admin.kb-settings.input-need-integer", defaultMessage: "Cần một số nguyên.", description: "Lỗi nhập: ô cần số nguyên" },
  min: { id: "admin.kb-settings.input-min", defaultMessage: "Phải {op} {min}.", description: "Lỗi nhập dưới ngưỡng; {op} = > hoặc ≥, {min} = số" },
  max: { id: "admin.kb-settings.input-max", defaultMessage: "Phải ≤ {max}.", description: "Lỗi nhập vượt ngưỡng; {max} = số" },
  notInList: { id: "admin.kb-settings.input-not-in-list", defaultMessage: "Giá trị không có trong danh sách.", description: "Lỗi nhập: giá trị không thuộc danh sách lựa chọn" },
  maxLen: { id: "admin.kb-settings.input-max-len", defaultMessage: "Tối đa {n} ký tự.", description: "Lỗi nhập quá dài; {n} = số ký tự" },
});

export type KbSettingKind = "int" | "float" | "bool" | "enum" | "str";
export type KbSettingValue = number | boolean | string;
/** `db` đã lưu trên Portal · `env` seed môi trường · `default` mặc định code · `invalid` dòng DB hỏng. */
export type KbSettingSource = "db" | "env" | "default" | "invalid";

export interface KbSetting {
  key: string;
  env_key: string;
  group: string;
  kind: KbSettingKind;
  value: KbSettingValue;
  source: KbSettingSource;
  seed_value: KbSettingValue;
  seed_source: "env" | "default";
  read_only: boolean;
  minimum: number | null;
  maximum: number | null;
  min_exclusive: boolean;
  choices: string[];
  max_len: number | null;
  unit: string;
  /** Chỉ có khi `source="invalid"`: chữ đang nằm trong DB. */
  stored_raw: string | null;
  error: string | null;
}

/** Kiểm sớm phía client — cùng luật với `admin_settings.coerce_setting`. Trả `""` khi hợp lệ. */
export function settingInputError(s: KbSetting, value: KbSettingValue): string {
  if (s.kind === "int" || s.kind === "float") {
    if (typeof value !== "number" || !Number.isFinite(value)) return t(MSG.needNumber);
    if (s.kind === "int" && !Number.isInteger(value)) return t(MSG.needInteger);
    if (s.minimum !== null && (s.min_exclusive ? value <= s.minimum : value < s.minimum)) {
      return t(MSG.min, { op: s.min_exclusive ? ">" : "≥", min: String(s.minimum) });
    }
    if (s.maximum !== null && value > s.maximum) return t(MSG.max, { max: String(s.maximum) });
    return "";
  }
  if (s.kind === "enum") return s.choices.includes(String(value)) ? "" : t(MSG.notInList);
  if (s.kind === "str" && s.max_len !== null && String(value).length > s.max_len) {
    return t(MSG.maxLen, { n: String(s.max_len) });
  }
  return "";
}

export const kbSettingsApi = {
  async list(): Promise<KbSetting[]> {
    const r = await call<{ settings?: KbSetting[] }>(`/admin/kb-settings`);
    return r.settings ?? [];
  },
  set(key: string, value: KbSettingValue): Promise<KbSetting> {
    return call(`/admin/kb-settings/${encodeURIComponent(key)}`, { method: "PUT", body: { value } });
  },
};
