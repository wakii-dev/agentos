/**
 * Tab "Dashboard AI" (đổi tên từ "Chỉ số AI", v2 R-52) — chất lượng AI sinh FAQ M1–M9 +
 * ngưỡng §11.3 (spec kb-doc-faq-lifecycle R-19, R-20, D-11; tài liệu nghiệp vụ §11).
 *
 * v2 R-38: Cấp 1 / Cấp 2 xem số liệu phòng mình (server chốt theo token); chỉ Quản trị
 * (`kb.config`) có ô lọc Phòng ban. OQ-16: tổng mặc định không tính phòng `eval` — server
 * báo trong `excluded_departments`, màn nói rõ. Ô "Vượt cổng" đếm riêng (R-10b, R-52).
 *
 * Màn CHỈ HIỂN THỊ số server tính (`/kb/quality/*`) — không tính lại ở FE. Phạm vi phòng
 * ban do server chốt: chọn phòng ban ngoài phạm vi ⇒ 403 `FORBIDDEN_DEPARTMENT` ⇒ câu
 * giải thích, KHÔNG phải "0 %". Tên lý do huỷ (M7) lấy từ danh mục mã lý do; không đọc
 * được (thiếu quyền) thì hiện mã. kb-learning-loop R-6: thẻ sức khoẻ thành phần ở đầu tab.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbQualityPeriod } from "@/lib/kbLifecycleTypes";
import { faqErrorCode } from "@/lib/kbFaqApi";
import { EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { configErrorMessage, useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { excludedDepartmentsNote } from "@/lib/kbQualityLabels";
import {
  EMPTY_FILTER, QualityFilters, toApiFilters, type QualityFilterDraft,
} from "@/components/kb/QualityFilters";
import { QualityMetricTiles } from "@/components/kb/QualityMetricTiles";
import { QualityReasonBars } from "@/components/kb/QualityReasonBars";
import { QualityDocumentList } from "@/components/kb/QualityDocumentList";
import { QualityBreachList } from "@/components/kb/QualityBreachList";
import { ComponentHealthCard } from "@/components/kb/ComponentHealthCard";

/** Câu lỗi riêng của màn chỉ số (403 phòng ban ⇒ giải thích phạm vi). */
export function qualityErrorMessage(err: unknown): string {
  if (faqErrorCode(err) === "FORBIDDEN_DEPARTMENT") {
    return "Anh chị chỉ xem được số liệu của phòng ban mình.";
  }
  return configErrorMessage(err, "Không tải được chỉ số AI.");
}

export function QualityTab() {
  const [draft, setDraft] = useState<QualityFilterDraft>(EMPTY_FILTER);
  const [applied, setApplied] = useState<QualityFilterDraft>(EMPTY_FILTER);
  const [period, setPeriod] = useState<KbQualityPeriod>("week");
  const isAdmin = useCanConfigure();
  const filters = useMemo(() => toApiFilters(applied), [applied]);

  const metrics = useQuery({
    queryKey: ["kb", "quality", "metrics", filters],
    queryFn: () => kbLifecycleApi.qualityMetrics(filters),
    retry: false,
  });
  const breaches = useQuery({
    queryKey: ["kb", "quality", "breaches", period],
    queryFn: () => kbLifecycleApi.qualityBreaches(period),
    retry: false,
  });
  const weekBreaches = useQuery({
    queryKey: ["kb", "quality", "breaches", "week"],
    queryFn: () => kbLifecycleApi.qualityBreaches("week"),
    retry: false,
  });
  const reasons = useQuery({
    queryKey: ["kb", "lifecycle-config", "cancel-reasons"],
    queryFn: () => kbLifecycleApi.listCancelReasons(true),
    retry: false,
  });

  const reasonLabels = useMemo(() => {
    const map: Record<string, string> = {};
    for (const r of reasons.data?.reasons ?? []) {
      // Bản riêng của đơn vị thắng bản dùng chung cùng mã.
      if (!map[r.code] || !r.shared) map[r.code] = r.label;
    }
    return map;
  }, [reasons.data]);

  // Ô chỉ số được tô đỏ khi tuần gần nhất vượt ngưỡng ở phạm vi đang xem.
  const breachedMetrics = useMemo(() => {
    const set = new Set<string>();
    for (const b of weekBreaches.data?.items ?? []) {
      if (b.kind !== "breach") continue;
      if (applied.department && b.department && b.department !== applied.department) continue;
      set.add(b.metric);
    }
    return set;
  }, [weekBreaches.data, applied.department]);

  const m = metrics.data;
  return (
    <div className="flex flex-col gap-5">
      {/* kb-learning-loop R-6: reranker / embedding không được "chết âm thầm". */}
      <ComponentHealthCard />
      <QualityFilters value={draft} onChange={setDraft} onApply={() => setApplied(draft)} showDepartment={isAdmin} />

      {metrics.isLoading && <Spinner label="Đang tính chỉ số…" />}
      {metrics.isError && <ErrorNote message={qualityErrorMessage(metrics.error)} />}
      {m && (
        <p className="text-xs text-muted">
          Khoảng xem: {m.filters.since.slice(0, 10)} → {m.filters.until.slice(0, 10)}
          {` · phòng ban: ${m.filters.department ?? (isAdmin ? "tất cả" : "theo phòng ban của anh chị")}`}
          {m.filters.model_version ? ` · model ${m.filters.model_version}` : ""}
          {m.filters.prompt_version ? ` · prompt ${m.filters.prompt_version}` : ""}
          {m.filters.source_kind ? ` · nguồn ${m.filters.source_kind}` : ""}
        </p>
      )}
      {m && excludedDepartmentsNote(m.excluded_departments, isAdmin) && (
        <p className="text-xs text-muted" role="note">{excludedDepartmentsNote(m.excluded_departments, isAdmin)}</p>
      )}
      {m && m.decided === 0 && m.M9.denominator === 0 && (
        <EmptyState
          title="Chưa có FAQ nào có quyết định trong khoảng này"
          hint="Chỉ số chỉ tính FAQ đã Đã duyệt hoặc Huỷ lần đầu. Thử nới khoảng thời gian hoặc bỏ bớt bộ lọc."
        />
      )}
      {m && <QualityMetricTiles metrics={m} breachedMetrics={breachedMetrics} />}
      {m && <QualityReasonBars m7={m.M7} reasonLabels={reasonLabels} />}
      {m && <QualityDocumentList filters={filters} />}

      <QualityBreachList
        period={period} onPeriod={setPeriod} data={breaches.data} isLoading={breaches.isLoading}
        error={breaches.isError ? qualityErrorMessage(breaches.error) : ""}
      />
    </div>
  );
}
