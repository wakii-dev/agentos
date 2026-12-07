/**
 * Một dòng của Quyền xem giới hạn (#2737 R-2): loại (Nhóm / Vai trò) + ô lọc + danh sách
 * chọn từ danh bạ. Không còn gõ tay: giá trị lưu luôn là `value` của một mục trong danh bạ.
 *
 * Dòng của văn bản cũ có giá trị KHÔNG còn trong danh bạ (hoặc danh bạ không tải được)
 * hiện giá trị đó dạng chữ, kèm dấu "không còn trong danh bạ" khi đã biết chắc, để xoá được.
 */
import { useState } from "react";
import { Trash2 } from "lucide-react";
import type { KbAudienceEntry } from "@/lib/kbTypes";
import type { KbAudienceOption } from "@/lib/kbAudienceApi";
import { TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  kind: { id: "kb.audience-editor.kind", defaultMessage: "Loại đối tượng {n}", description: "Nhãn ẩn" },
  group: { id: "kb.audience-editor.group", defaultMessage: "Nhóm", description: "Lựa chọn" },
  role: { id: "kb.audience-editor.role", defaultMessage: "Vai trò", description: "Lựa chọn" },
  value: { id: "kb.audience-editor.value", defaultMessage: "Tên nhóm / vai trò {n}", description: "Nhãn ẩn của danh sách chọn" },
  filter: { id: "kb.audience-editor.filter", defaultMessage: "Lọc danh bạ cho dòng {n}", description: "Nhãn ẩn của ô lọc" },
  filterPh: { id: "kb.audience-editor.filter-ph", defaultMessage: "Gõ để lọc…", description: "Placeholder ô lọc danh bạ" },
  choose: { id: "kb.audience-editor.choose", defaultMessage: "— Chọn trong danh bạ —", description: "Lựa chọn rỗng của danh sách" },
  noMatch: { id: "kb.audience-editor.no-match", defaultMessage: "Không có mục nào khớp", description: "Danh sách lọc rỗng" },
  unknown: { id: "kb.audience-editor.unknown", defaultMessage: "không còn trong danh bạ", description: "Dấu cạnh giá trị cũ không có trong danh bạ" },
  removeAria: { id: "kb.audience-editor.remove-aria", defaultMessage: "Xóa dòng quyền xem {n}", description: "aria-label" },
});

const SELECT_CLS =
  "rounded-xl border border-line bg-card px-2.5 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

export function AudienceRow({
  row, index, options, loaded, onChange, onRemove,
}: {
  row: KbAudienceEntry;
  index: number;
  /** Mục danh bạ của loại đang chọn (rỗng khi chưa tải được). */
  options: KbAudienceOption[];
  /** `true` khi đã có danh bạ để đối chiếu (tải xong, không lỗi). */
  loaded: boolean;
  onChange: (next: KbAudienceEntry) => void;
  onRemove: () => void;
}) {
  const n = index + 1;
  const [query, setQuery] = useState("");
  const current = row.value ?? "";
  const known = options.some((o) => o.value === current);
  const unknown = !!current && (!loaded || !known);
  const q = query.trim().toLowerCase();
  const shown = options.filter((o) => !q || o.label.toLowerCase().includes(q) || o.value.toLowerCase().includes(q));

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="audience-row">
      <label className="sr-only" htmlFor={`kb-audience-kind-${index}`}>{t(MSG.kind, { n })}</label>
      <select
        id={`kb-audience-kind-${index}`}
        value={row.kind}
        onChange={(e) => {
          setQuery("");
          onChange({ kind: e.target.value as KbAudienceEntry["kind"], value: "" });
        }}
        className={SELECT_CLS}
      >
        <option value="group">{t(MSG.group)}</option>
        <option value="role">{t(MSG.role)}</option>
      </select>
      {unknown ? (
        <span className="flex-1 text-sm text-ink" data-i18n="user-content">
          «{current}»
          {loaded && <span className="ml-2 text-xs text-status-warn">{t(MSG.unknown)}</span>}
        </span>
      ) : (
        <>
          <label className="sr-only" htmlFor={`kb-audience-filter-${index}`}>{t(MSG.filter, { n })}</label>
          <TextInput
            id={`kb-audience-filter-${index}`}
            type="search"
            className="w-40"
            value={query}
            placeholder={t(MSG.filterPh)}
            onChange={(e) => setQuery(e.target.value)}
          />
          <label className="sr-only" htmlFor={`kb-audience-value-${index}`}>{t(MSG.value, { n })}</label>
          <select
            id={`kb-audience-value-${index}`}
            value={current}
            onChange={(e) => onChange({ ...row, value: e.target.value })}
            className={`${SELECT_CLS} min-w-0 flex-1`}
          >
            <option value="">{shown.length === 0 && q ? t(MSG.noMatch) : t(MSG.choose)}</option>
            {known && !shown.some((o) => o.value === current) && (
              <option value={current}>{current}</option>
            )}
            {shown.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </>
      )}
      <button
        type="button"
        aria-label={t(MSG.removeAria, { n })}
        onClick={onRemove}
        className="rounded-lg p-2 text-muted transition hover:bg-status-err-bg hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <Trash2 className="h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}
