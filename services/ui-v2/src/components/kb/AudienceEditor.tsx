/**
 * Khai QUYỀN XEM (audience) của văn bản — R-03, tách biệt với phạm vi áp dụng (R-17).
 *
 * Mặc định "Tất cả trong tenant" (`[{kind:"all"}]`) theo `routes_kb_admin.DEFAULT_AUDIENCE`:
 * audience rỗng nghĩa là KHÔNG AI đọc được (fail-closed), nên không bao giờ để trống.
 */
import { Plus, Trash2 } from "lucide-react";
import type { KbAudienceEntry } from "@/lib/kbTypes";
import { Button, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  legend: { id: "kb.audience-editor.legend", defaultMessage: "Quyền xem", description: "Tiêu đề nhóm" },
  all: { id: "kb.audience-editor.all", defaultMessage: "Tất cả trong tenant", description: "Lựa chọn" },
  limited: { id: "kb.audience-editor.limited", defaultMessage: "Giới hạn theo nhóm / vai trò", description: "Lựa chọn" },
  kind: { id: "kb.audience-editor.kind", defaultMessage: "Loại đối tượng {n}", description: "Nhãn ẩn" },
  group: { id: "kb.audience-editor.group", defaultMessage: "Nhóm", description: "Lựa chọn" },
  role: { id: "kb.audience-editor.role", defaultMessage: "Vai trò", description: "Lựa chọn" },
  value: { id: "kb.audience-editor.value", defaultMessage: "Tên nhóm / vai trò {n}", description: "Nhãn ẩn" },
  ph: { id: "kb.audience-editor.ph", defaultMessage: "ví dụ: finance.tax_lead", description: "Placeholder" },
  removeAria: { id: "kb.audience-editor.remove-aria", defaultMessage: "Xóa dòng quyền xem {n}", description: "aria-label" },
  add: { id: "kb.audience-editor.add", defaultMessage: "Thêm nhóm / vai trò", description: "Nút" },
});

export const AUDIENCE_ALL: KbAudienceEntry[] = [{ kind: "all" }];

function isAll(rows: KbAudienceEntry[]): boolean {
  return rows.length === 0 || rows.some((r) => r.kind === "all");
}

export function AudienceEditor({
  value, onChange,
}: { value: KbAudienceEntry[]; onChange: (rows: KbAudienceEntry[]) => void }) {
  const all = isAll(value);
  const rows = all ? [] : value;

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium text-ink">{t(MSG.legend)}</legend>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="kb-audience-mode"
          checked={all}
          onChange={() => onChange(AUDIENCE_ALL)}
          className="accent-accent"
        />
        {t(MSG.all)}
      </label>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="kb-audience-mode"
          checked={!all}
          onChange={() => onChange([{ kind: "group", value: "" }])}
          className="accent-accent"
        />
        {t(MSG.limited)}
      </label>

      {!all && (
        <div className="flex flex-col gap-2 rounded-xl bg-card-2 p-3">
          {rows.map((row, i) => (
            <div key={i} className="flex items-center gap-2">
              <label className="sr-only" htmlFor={`kb-audience-kind-${i}`}>{t(MSG.kind, { n: i + 1 })}</label>
              <select
                id={`kb-audience-kind-${i}`}
                value={row.kind}
                onChange={(e) => {
                  const next = [...rows];
                  next[i] = { ...row, kind: e.target.value as KbAudienceEntry["kind"] };
                  onChange(next);
                }}
                className="rounded-xl border border-line bg-card px-2.5 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <option value="group">{t(MSG.group)}</option>
                <option value="role">{t(MSG.role)}</option>
              </select>
              <label className="sr-only" htmlFor={`kb-audience-value-${i}`}>{t(MSG.value, { n: i + 1 })}</label>
              <TextInput
                id={`kb-audience-value-${i}`}
                className="flex-1"
                value={row.value ?? ""}
                placeholder={t(MSG.ph)}
                onChange={(e) => {
                  const next = [...rows];
                  next[i] = { ...row, value: e.target.value };
                  onChange(next);
                }}
              />
              <button
                type="button"
                aria-label={t(MSG.removeAria, { n: i + 1 })}
                onClick={() => onChange(rows.filter((_, j) => j !== i))}
                className="rounded-lg p-2 text-muted transition hover:bg-status-err-bg hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          ))}
          <Button type="button" variant="ghost" onClick={() => onChange([...rows, { kind: "group", value: "" }])}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t(MSG.add)}
          </Button>
        </div>
      )}
    </fieldset>
  );
}
