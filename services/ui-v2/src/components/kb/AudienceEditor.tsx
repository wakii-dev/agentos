/**
 * Khai QUYỀN XEM (audience) của văn bản — R-03, tách biệt với phạm vi áp dụng (R-17).
 *
 * Mặc định "Tất cả trong tenant" (`[{kind:"all"}]`) theo `routes_kb_admin.DEFAULT_AUDIENCE`:
 * audience rỗng nghĩa là KHÔNG AI đọc được (fail-closed), nên không bao giờ để trống.
 *
 * #2737: chế độ giới hạn chọn nhóm / vai trò từ DANH BẠ định danh (`GET /kb/audience-options`),
 * không gõ tay nữa — server từ chối giá trị ngoài danh bạ. Danh bạ chỉ được tải khi chế độ
 * giới hạn đang hiện; không tải được ⇒ chỉ còn chọn được "Tất cả trong tenant".
 */
import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import type { KbAudienceEntry } from "@/lib/kbTypes";
import {
  AUDIENCE_OPTIONS_KEY, AUDIENCE_OPTIONS_STALE_MS, kbAudienceApi,
} from "@/lib/kbAudienceApi";
import { Button, ErrorNote } from "@/components/ui";
import { AudienceRow } from "@/components/kb/AudienceRow";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  legend: { id: "kb.audience-editor.legend", defaultMessage: "Quyền xem", description: "Tiêu đề nhóm" },
  explain: { id: "kb.audience-editor.explain", defaultMessage: "Quyền xem là ai được đọc văn bản này và nhận câu trả lời từ nó. Khác với Phạm vi áp dụng, vốn cho biết quy định áp dụng cho đơn vị nào.", description: "Giải thích Quyền xem khác Phạm vi áp dụng" },
  all: { id: "kb.audience-editor.all", defaultMessage: "Tất cả trong tenant", description: "Lựa chọn" },
  allHint: { id: "kb.audience-editor.all-hint", defaultMessage: "mọi nhân viên của công ty được đọc", description: "Gợi ý cạnh lựa chọn Tất cả trong tenant" },
  limited: { id: "kb.audience-editor.limited", defaultMessage: "Giới hạn theo nhóm / vai trò", description: "Lựa chọn" },
  add: { id: "kb.audience-editor.add", defaultMessage: "Thêm nhóm / vai trò", description: "Nút" },
  loading: { id: "kb.audience-editor.loading", defaultMessage: "Đang tải danh bạ nhóm / vai trò…", description: "Đang tải danh bạ" },
  error: { id: "kb.audience-editor.error", defaultMessage: "Không tải được danh bạ nhóm / vai trò — tạm thời chỉ chọn được Tất cả trong tenant.", description: "Lỗi tải danh bạ" },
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
  const dir = useQuery({
    queryKey: AUDIENCE_OPTIONS_KEY,
    queryFn: () => kbAudienceApi.audienceOptions(),
    staleTime: AUDIENCE_OPTIONS_STALE_MS,
    retry: false,
    enabled: !all,
  });
  const failed = dir.isError;
  const loaded = !!dir.data && !failed;

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium text-ink">{t(MSG.legend)}</legend>
      <p className="text-xs text-muted">{t(MSG.explain)}</p>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="kb-audience-mode"
          checked={all}
          onChange={() => onChange(AUDIENCE_ALL)}
          className="accent-accent"
        />
        <span>
          {t(MSG.all)}
          <span className="ml-1 text-xs text-muted">— {t(MSG.allHint)}</span>
        </span>
      </label>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="kb-audience-mode"
          checked={!all}
          disabled={failed}
          onChange={() => onChange([{ kind: "group", value: "" }])}
          className="accent-accent"
        />
        {t(MSG.limited)}
      </label>

      {!all && (
        <div className="flex flex-col gap-2 rounded-xl bg-card-2 p-3">
          {failed && <ErrorNote message={t(MSG.error)} />}
          {dir.isLoading && <p className="text-xs text-muted" role="status">{t(MSG.loading)}</p>}
          {rows.map((row, i) => (
            <AudienceRow
              // Khoá theo nội dung dòng: xoá một dòng không để ô lọc của nó dính sang dòng sau.
              key={`${i}:${row.kind}:${row.value ?? ""}`}
              row={row}
              index={i}
              loaded={loaded}
              options={(row.kind === "role" ? dir.data?.roles : dir.data?.groups) ?? []}
              onChange={(next) => onChange(rows.map((r, j) => (j === i ? next : r)))}
              onRemove={() => onChange(rows.filter((_, j) => j !== i))}
            />
          ))}
          {!failed && (
            <Button type="button" variant="ghost" onClick={() => onChange([...rows, { kind: "group", value: "" }])}>
              <Plus className="h-4 w-4" aria-hidden="true" />
              {t(MSG.add)}
            </Button>
          )}
        </div>
      )}
    </fieldset>
  );
}
