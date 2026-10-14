/**
 * Khai QUYỀN XEM (audience) của văn bản — R-03, tách biệt với phạm vi áp dụng (R-17).
 *
 * Mặc định "Tất cả trong tenant" (`[{kind:"all"}]`) theo `routes_kb_admin.DEFAULT_AUDIENCE`:
 * audience rỗng nghĩa là KHÔNG AI đọc được (fail-closed), nên không bao giờ để trống.
 */
import { Plus, Trash2 } from "lucide-react";
import type { KbAudienceEntry } from "@/lib/kbTypes";
import { Button, TextInput } from "@/components/ui";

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
      <legend className="text-sm font-medium text-ink">Quyền xem</legend>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="kb-audience-mode"
          checked={all}
          onChange={() => onChange(AUDIENCE_ALL)}
          className="accent-accent"
        />
        Tất cả trong tenant
      </label>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="kb-audience-mode"
          checked={!all}
          onChange={() => onChange([{ kind: "group", value: "" }])}
          className="accent-accent"
        />
        Giới hạn theo nhóm / vai trò
      </label>

      {!all && (
        <div className="flex flex-col gap-2 rounded-xl bg-card-2 p-3">
          {rows.map((row, i) => (
            <div key={i} className="flex items-center gap-2">
              <label className="sr-only" htmlFor={`kb-audience-kind-${i}`}>Loại đối tượng {i + 1}</label>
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
                <option value="group">Nhóm</option>
                <option value="role">Vai trò</option>
              </select>
              <label className="sr-only" htmlFor={`kb-audience-value-${i}`}>Tên nhóm / vai trò {i + 1}</label>
              <TextInput
                id={`kb-audience-value-${i}`}
                className="flex-1"
                value={row.value ?? ""}
                placeholder="ví dụ: finance.tax_lead"
                onChange={(e) => {
                  const next = [...rows];
                  next[i] = { ...row, value: e.target.value };
                  onChange(next);
                }}
              />
              <button
                type="button"
                aria-label={`Xóa dòng quyền xem ${i + 1}`}
                onClick={() => onChange(rows.filter((_, j) => j !== i))}
                className="rounded-lg p-2 text-muted transition hover:bg-status-err-bg hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          ))}
          <Button type="button" variant="ghost" onClick={() => onChange([...rows, { kind: "group", value: "" }])}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            Thêm nhóm / vai trò
          </Button>
        </div>
      )}
    </fieldset>
  );
}
