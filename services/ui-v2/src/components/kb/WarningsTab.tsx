/**
 * Tab "Cảnh báo" (spec kb-doc-faq-lifecycle R-15, BR-06, BR-15): số đếm theo loại +
 * danh sách văn bản cần xử lý — 0 FAQ khi đang tra cứu, thiếu FAQ, cutover hoãn quá
 * hạn, OCR quá hạn duyệt, sắp hết hiệu lực. R-15 đạt bằng chính màn này, không phụ
 * thuộc kênh gửi thông báo.
 *
 * Lọc phòng ban đi ở SERVER (`?department=`); lọc loại là chip trên danh sách đã tải
 * (số đếm là `counts` của server, không đếm lại ở FE). Danh sách phòng ban của bộ lọc
 * lấy từ danh sách không lọc (chính những phòng người xem thấy được).
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import { warningKindLabel, WARNING_KIND_LABELS } from "@/lib/kbLabels";
import type { KbWarningKind } from "@/lib/kbLifecycleTypes";
import { cn } from "@/lib/format";
import { ErrorNote, Spinner } from "@/components/ui";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { WarningsList } from "@/components/kb/WarningsList";

const KINDS = Object.keys(WARNING_KIND_LABELS) as KbWarningKind[];

const listKey = (department: string) => ["kb", "warnings", "list", department] as const;

export function WarningsTab() {
  const [department, setDepartment] = useState("");
  const [kind, setKind] = useState<KbWarningKind | null>(null);

  const all = useQuery({ queryKey: listKey(""), queryFn: () => kbLifecycleApi.listWarnings({}) });
  const filtered = useQuery({
    queryKey: listKey(department),
    queryFn: () => kbLifecycleApi.listWarnings({ department }),
    enabled: department !== "",
  });
  const data = department ? filtered : all;

  const departments = useMemo(() => {
    const set = new Set<string>();
    for (const it of all.data?.items ?? []) if (it.department_slug) set.add(it.department_slug);
    return [...set].sort();
  }, [all.data]);

  const counts = data.data?.counts ?? {};
  const items = (data.data?.items ?? []).filter((it) => !kind || it.kind === kind);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="kb-warnings-department" className="text-sm font-medium text-ink">Phòng ban</label>
          <select
            id="kb-warnings-department"
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
          >
            <option value="">Tất cả phòng ban của tôi</option>
            {departments.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </div>
        {data.data && <p className="text-xs text-muted">Tính đến ngày {data.data.day}</p>}
      </div>

      <div role="group" aria-label="Lọc theo loại cảnh báo" className="flex flex-wrap gap-2">
        <Chip active={kind === null} onClick={() => setKind(null)} label="Tất cả"
          count={KINDS.reduce((n, k) => n + (counts[k] ?? 0), 0)} />
        {KINDS.map((k) => (
          <Chip key={k} active={kind === k} onClick={() => setKind(kind === k ? null : k)}
            label={warningKindLabel(k).text} count={counts[k] ?? 0} />
        ))}
      </div>

      {data.isLoading && <Spinner label="Đang tải cảnh báo…" />}
      {data.isError && (
        <ErrorNote message={faqErrorMessage(data.error, "Không tải được danh sách cảnh báo — vui lòng thử lại.")} />
      )}
      {data.data && <WarningsList items={items} />}
    </div>
  );
}

function Chip({
  active, onClick, label, count,
}: { active: boolean; onClick: () => void; label: string; count: number }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-2 rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
        active ? "bg-gradient-ai text-on-ai" : "bg-card-2 text-muted hover:text-ink",
      )}
    >
      {label}
      <span
        className={cn(
          "inline-flex min-w-[1.25rem] justify-center rounded-full px-1.5 py-0.5",
          count > 0 ? "bg-status-warn-bg text-status-warn" : "bg-line-soft text-muted",
        )}
      >
        {count}
      </span>
    </button>
  );
}
