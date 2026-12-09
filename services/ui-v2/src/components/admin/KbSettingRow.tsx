/**
 * Một dòng cấu hình kho văn bản (panel "Kho văn bản", spec kb-v2-port T-16).
 *
 * Ô nhập theo kiểu của định nghĩa (số · bật/tắt · danh sách · chữ), nhãn nguồn
 * giá trị, nút Lưu chỉ sáng khi có thay đổi hợp lệ. Mục `read_only` (đổi khi deploy)
 * chỉ hiện giá trị, không có ô nhập.
 */
import { useEffect, useState } from "react";
import { settingInputError, type KbSetting, type KbSettingValue } from "@/lib/adminKbSettingsApi";
import { Badge, Button, TextInput } from "@/components/ui";
import { CheckboxField, SelectInput } from "@/components/admin/adminUi";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  srcDb: { id: "admin.kb-settings.source-db", defaultMessage: "Đã lưu trên Portal", description: "Nhãn nguồn giá trị: đã lưu trong DB qua Portal" },
  srcEnv: { id: "admin.kb-settings.source-env", defaultMessage: "Theo môi trường", description: "Nhãn nguồn giá trị: biến môi trường" },
  srcDefault: { id: "admin.kb-settings.source-default", defaultMessage: "Mặc định", description: "Nhãn nguồn giá trị: mặc định của code" },
  srcInvalid: { id: "admin.kb-settings.source-invalid", defaultMessage: "Giá trị lưu bị hỏng", description: "Nhãn nguồn giá trị: dòng DB hỏng" },
  on: { id: "admin.kb-settings.on", defaultMessage: "Bật", description: "Giá trị bật (bool) / nhãn ô bật" },
  off: { id: "admin.kb-settings.off", defaultMessage: "Tắt", description: "Giá trị tắt (bool)" },
  range: { id: "admin.kb-settings.range", defaultMessage: " Khoảng cho phép: {range}.", description: "Hậu tố gợi ý khoảng giá trị; giữ dấu cách đầu; {range} ví dụ ≥ 1, ≤ 500" },
  invalidStored: { id: "admin.kb-settings.invalid-stored", defaultMessage: "DB đang lưu “{raw}” ({error}) — hệ thống dùng giá trị môi trường. Lưu lại để sửa.", description: "Cảnh báo dòng DB hỏng; {raw} = chữ trong DB, {error} = lỗi server (tiếng Anh)" },
  deployOnly: { id: "admin.kb-settings.deploy-only", defaultMessage: "Đổi khi triển khai", description: "Nhãn tham số chỉ đổi khi triển khai" },
  envValue: { id: "admin.kb-settings.env-value", defaultMessage: "Môi trường: {value}", description: "Giá trị seed từ môi trường; {value} = giá trị" },
  saveAria: { id: "admin.kb-settings.save-aria", defaultMessage: "Lưu {label}", description: "aria-label nút lưu một tham số; {label} = tên tham số" },
  save: { id: "admin.kb-settings.save", defaultMessage: "Lưu", description: "Nút lưu một tham số" },
});

export interface KbSettingCopy {
  label: string;
  hint: string;
}

const SOURCE_BADGE: Record<string, { text: MessageDescriptor; cls: string }> = {
  db: { text: MSG.srcDb, cls: "bg-status-ok-bg text-status-ok" },
  env: { text: MSG.srcEnv, cls: "bg-card-2 text-muted" },
  default: { text: MSG.srcDefault, cls: "bg-card-2 text-muted" },
  invalid: { text: MSG.srcInvalid, cls: "bg-status-warn-bg text-status-warn" },
};

function show(v: KbSettingValue, unit: string): string {
  if (typeof v === "boolean") return t(v ? MSG.on : MSG.off);
  const text = String(v);
  if (!text) return "—";
  return unit ? `${text} ${unit}` : text;
}

function rangeHint(s: KbSetting): string {
  if (s.minimum === null && s.maximum === null) return "";
  const lo = s.minimum === null ? "" : `${s.min_exclusive ? ">" : "≥"} ${s.minimum}`;
  const hi = s.maximum === null ? "" : `≤ ${s.maximum}`;
  return [lo, hi].filter(Boolean).join(", ");
}

export function KbSettingRow({
  setting, copy, busy, onSave, invalidStoredMessage = MSG.invalidStored,
}: {
  setting: KbSetting; copy: KbSettingCopy; busy: boolean; onSave: (v: KbSettingValue) => void;
  invalidStoredMessage?: MessageDescriptor;
}) {
  const [draft, setDraft] = useState(String(setting.value));
  useEffect(() => { setDraft(String(setting.value)); }, [setting.value]);

  const id = `kb-setting-${setting.key.replace(/\./g, "-")}`;
  const numeric = setting.kind === "int" || setting.kind === "float";
  const parsed: KbSettingValue = numeric ? (draft.trim() === "" ? Number.NaN : Number(draft)) : draft.trim();
  const inputError = setting.kind === "bool" ? "" : settingInputError(setting, parsed);
  const dirty = setting.kind !== "bool" && (setting.source === "invalid" || parsed !== setting.value);
  const badge = SOURCE_BADGE[setting.source] ?? SOURCE_BADGE.default;
  const range = rangeHint(setting);
  const hintId = `${id}-hint`;

  return (
    <tr className="border-t border-line align-top">
      <td className="px-4 py-3">
        <label htmlFor={setting.read_only || setting.kind === "bool" ? undefined : id} className="font-medium text-ink">
          {copy.label}
        </label>
        <p id={hintId} className="text-xs text-muted">
          {copy.hint}{range ? t(MSG.range, { range }) : ""}
        </p>
        <p className="font-mono text-xs text-muted">{setting.env_key}</p>
      </td>
      <td className="px-4 py-3">
        {setting.read_only ? (
          <span className="font-mono text-xs text-ink">{show(setting.value, setting.unit)}</span>
        ) : setting.kind === "bool" ? (
          <CheckboxField
            id={id} label={t(MSG.on)} checked={setting.value === true} disabled={busy}
            aria-describedby={hintId} onChange={(e) => onSave(e.target.checked)}
          />
        ) : setting.kind === "enum" ? (
          <SelectInput id={id} value={draft} aria-describedby={hintId} onChange={(e) => setDraft(e.target.value)}>
            {!setting.choices.includes(String(setting.value)) && (
              <option value={String(setting.value)} disabled>{String(setting.value)}</option>
            )}
            {setting.choices.map((c) => <option key={c} value={c}>{c}</option>)}
          </SelectInput>
        ) : (
          <TextInput
            id={id} aria-describedby={hintId} aria-invalid={inputError ? true : undefined}
            type={numeric ? "number" : "text"}
            step={setting.kind === "int" ? 1 : "any"}
            min={setting.minimum ?? undefined} max={setting.maximum ?? undefined}
            maxLength={setting.max_len ?? undefined}
            value={draft} className={numeric ? "w-28" : "w-full"} onChange={(e) => setDraft(e.target.value)}
          />
        )}
        {inputError && dirty && <p className="mt-1 text-xs text-status-warn" role="alert">{inputError}</p>}
        {setting.source === "invalid" && (
          <p className="mt-1 text-xs text-status-warn">
            {t(invalidStoredMessage, { raw: setting.stored_raw, error: setting.error })}
          </p>
        )}
      </td>
      <td className="px-4 py-3">
        <Badge className={badge.cls}>{t(setting.read_only ? MSG.deployOnly : badge.text)}</Badge>
        {setting.source === "db" && (
          <p className="mt-1 text-xs text-muted">{t(MSG.envValue, { value: show(setting.seed_value, setting.unit) })}</p>
        )}
      </td>
      <td className="px-4 py-3 text-right">
        {!setting.read_only && setting.kind !== "bool" && (
          <Button
            type="button" variant="ghost" disabled={busy || !dirty || inputError !== ""}
            onClick={() => onSave(parsed)} aria-label={t(MSG.saveAria, { label: copy.label })}
          >
            {t(MSG.save)}
          </Button>
        )}
      </td>
    </tr>
  );
}
