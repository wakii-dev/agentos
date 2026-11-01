/**
 * Ngưỡng cảnh báo chất lượng AI (§11.3, D-7, R-19). Ngưỡng là DỮ LIỆU: đổi ở đây, job
 * ngày/tuần đọc lại — không cần release. Ngưỡng dùng chung chỉ đọc ⇒ "Tạo bản riêng".
 *
 * R-48: không có `kb.config` ⇒ ghi chú "chỉ đọc" + biểu mẫu "Thêm ngưỡng" và nút trên từng hàng
 * vẫn hiện nhưng bị khoá — không có đường gửi (server vẫn 403).
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbQualityThreshold } from "@/lib/kbLifecycleTypes";
import { formatShare, metricLabel, PERIOD_LABELS } from "@/lib/kbQualityLabels";
import { Button, Spinner } from "@/components/ui";
import {
  ConfigReadOnlyNote, ConfigSection, configErrorMessage, RefusedNote, SavedNote, useCanConfigure,
  useDepartmentOptions, useSavedNote,
} from "@/components/kb/LifecycleConfigShared";
import { ThresholdForm, type ThresholdDraft, type ThresholdMode } from "@/components/kb/ThresholdForm";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  saved: { id: "kb.threshold-section.saved", defaultMessage: "Đã lưu ngưỡng {metric} ({period}).", description: "Thông báo lưu" },
  saveError: { id: "kb.threshold-section.save-error", defaultMessage: "Không lưu được ngưỡng.", description: "Lỗi" },
  reactivated: { id: "kb.threshold-section.reactivated", defaultMessage: "Đã dùng lại ngưỡng {metric}.", description: "Thông báo" },
  archived: { id: "kb.threshold-section.archived", defaultMessage: "Đã lưu trữ ngưỡng {metric}.", description: "Thông báo" },
  updateError: { id: "kb.threshold-section.update-error", defaultMessage: "Không cập nhật được ngưỡng.", description: "Lỗi" },
  title: { id: "kb.threshold-section.title", defaultMessage: "Ngưỡng cảnh báo chất lượng AI", description: "Tiêu đề mục" },
  desc: { id: "kb.threshold-section.desc", defaultMessage: "Vượt ngưỡng khi tỷ lệ lớn hơn ngưỡng VÀ cỡ mẫu đạt tối thiểu (ví dụ: M1 > 25 % với ≥ 50 FAQ đã có quyết định trong tuần). Chỉ số không có ngưỡng đang dùng hiện “Chưa cấu hình” ở tab Dashboard AI.", description: "Mô tả" },
  what: { id: "kb.threshold-section.what", defaultMessage: "ngưỡng cảnh báo", description: "Tên dữ liệu trong câu từ chối" },
  add: { id: "kb.threshold-section.add", defaultMessage: "Thêm ngưỡng", description: "Nút" },
  empty: { id: "kb.threshold-section.empty", defaultMessage: "Chưa có ngưỡng nào.", description: "Rỗng" },
  caption: { id: "kb.threshold-section.caption", defaultMessage: "Ngưỡng cảnh báo chất lượng AI", description: "Caption" },
  colMetric: { id: "kb.threshold-section.col-metric", defaultMessage: "Chỉ số", description: "Tiêu đề cột" },
  colPeriod: { id: "kb.threshold-section.col-period", defaultMessage: "Kỳ", description: "Tiêu đề cột" },
  colThreshold: { id: "kb.threshold-section.col-threshold", defaultMessage: "Ngưỡng", description: "Tiêu đề cột" },
  colMin: { id: "kb.threshold-section.col-min", defaultMessage: "Cỡ mẫu tối thiểu", description: "Tiêu đề cột" },
  colDept: { id: "kb.threshold-section.col-dept", defaultMessage: "Phòng ban", description: "Tiêu đề cột" },
  colStatus: { id: "kb.threshold-section.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  colActions: { id: "kb.threshold-section.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột" },
  unit: { id: "kb.threshold-section.unit", defaultMessage: "Cả pháp nhân", description: "Không gắn phòng ban" },
  active: { id: "kb.threshold-section.active", defaultMessage: "Đang dùng", description: "Trạng thái" },
  archivedState: { id: "kb.threshold-section.archived-state", defaultMessage: "Đã lưu trữ", description: "Trạng thái" },
  shared: { id: "kb.threshold-section.shared", defaultMessage: "Dùng chung", description: "Nhãn" },
  overrideAria: { id: "kb.threshold-section.override-aria", defaultMessage: "Tạo bản riêng của ngưỡng {metric}", description: "aria-label" },
  override: { id: "kb.threshold-section.override", defaultMessage: "Tạo bản riêng", description: "Nút" },
  editAria: { id: "kb.threshold-section.edit-aria", defaultMessage: "Sửa ngưỡng {metric}", description: "aria-label" },
  edit: { id: "kb.threshold-section.edit", defaultMessage: "Sửa", description: "Nút" },
  archiveAria: { id: "kb.threshold-section.archive-aria", defaultMessage: "Lưu trữ ngưỡng {metric}", description: "aria-label" },
  reuseAria: { id: "kb.threshold-section.reuse-aria", defaultMessage: "Dùng lại ngưỡng {metric}", description: "aria-label" },
  archive: { id: "kb.threshold-section.archive", defaultMessage: "Lưu trữ", description: "Nút" },
  reuse: { id: "kb.threshold-section.reuse", defaultMessage: "Dùng lại", description: "Nút" },
});

const QK = ["kb", "lifecycle-config", "thresholds"] as const;

const ratioOf = (d: ThresholdDraft) => Number(d.percent.replace(",", ".")) / 100;

export function ThresholdSection() {
  const ids = useId();
  const qc = useQueryClient();
  const departments = useDepartmentOptions();
  const [mode, setMode] = useState<ThresholdMode | null>(null);
  const [serverError, setServerError] = useState("");
  const [rowError, setRowError] = useState<{ id: number; msg: string } | null>(null);
  const [saved, setSaved, clearSaved] = useSavedNote();
  const canConfigure = useCanConfigure();
  const locked = !canConfigure;
  const open = (m: ThresholdMode) => { if (!locked) setMode(m); };

  const list = useQuery({ queryKey: QK, queryFn: () => kbLifecycleApi.listQualityThresholds(true), retry: false });
  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: QK });
    void qc.invalidateQueries({ queryKey: ["kb", "quality", "breaches"] });
  };

  const save = useMutation({
    mutationFn: ({ m, d }: { m: ThresholdMode; d: ThresholdDraft }) => (m.kind === "edit"
      ? kbLifecycleApi.patchQualityThreshold(m.row.id, { max_ratio: ratioOf(d), min_count: Number(d.min_count) })
      : kbLifecycleApi.upsertQualityThreshold({
        metric: d.metric, period: d.period, max_ratio: ratioOf(d), min_count: Number(d.min_count),
        department_slug: d.department.trim() || null,
      })),
    onMutate: () => setServerError(""),
    onSuccess: (row) => { setSaved(t(MSG.saved, { metric: row.metric, period: PERIOD_LABELS[row.period] })); setMode(null); },
    onError: (err) => setServerError(configErrorMessage(err, t(MSG.saveError))),
    onSettled: invalidate,
  });
  const archive = useMutation({
    mutationFn: (row: KbQualityThreshold) =>
      kbLifecycleApi.patchQualityThreshold(row.id, { status: row.status === "active" ? "archived" : "active" }),
    onMutate: () => setRowError(null),
    onSuccess: (row) => setSaved(t(row.status === "active" ? MSG.reactivated : MSG.archived, { metric: row.metric })),
    onError: (err, row) => setRowError({ id: row.id, msg: configErrorMessage(err, t(MSG.updateError)) }),
    onSettled: invalidate,
  });

  const rows = list.data?.thresholds ?? [];
  const keyOf = (r: KbQualityThreshold) => `${r.metric}|${r.period}|${r.department_slug ?? ""}`;
  const ownKeys = new Set(rows.filter((r) => !r.shared).map(keyOf));

  return (
    <ConfigSection
      id={`${ids}-title`} title={t(MSG.title)}
      desc={t(MSG.desc)}
    >
      {list.isError && <RefusedNote err={list.error} what={t(MSG.what)} />}
      {list.isLoading && <Spinner />}
      {list.data && locked && <ConfigReadOnlyNote />}
      {list.data && locked && (
        <ThresholdForm
          mode={{ kind: "new" }} departments={departments} pending={false} serverError="" locked
          onSubmit={() => undefined} onCancel={() => undefined}
        />
      )}
      {list.data && canConfigure && !mode && (
        <div><Button variant="ghost" onClick={() => open({ kind: "new" })}>{t(MSG.add)}</Button></div>
      )}
      {mode && canConfigure && (
        <ThresholdForm
          key={mode.kind === "new" ? "new" : mode.kind === "edit" ? `e${mode.row.id}` : `o${mode.from.id}`}
          mode={mode} departments={departments} pending={save.isPending} serverError={serverError}
          onSubmit={(d) => save.mutate({ m: mode, d })} onCancel={() => { setMode(null); setServerError(""); }}
        />
      )}
      <SavedNote message={saved} onDone={clearSaved} />
      {list.data && rows.length === 0 && <p className="text-sm text-muted">{t(MSG.empty)}</p>}
      {rows.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {[MSG.colMetric, MSG.colPeriod, MSG.colThreshold, MSG.colMin, MSG.colDept, MSG.colStatus, MSG.colActions].map((h) => (
                  <th key={h.id} scope="col" className="px-3 py-2">{t(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-line align-top">
                  <td className="px-3 py-2 text-ink">{metricLabel(r.metric)}</td>
                  <td className="px-3 py-2">{PERIOD_LABELS[r.period] ?? r.period}</td>
                  <td className="px-3 py-2">&gt; {formatShare(r.max_ratio)}</td>
                  <td className="px-3 py-2">≥ {r.min_count}</td>
                  <td className="px-3 py-2 text-muted">{r.department_slug ?? t(MSG.unit)}</td>
                  <td className="px-3 py-2 text-muted">
                    {r.status === "active" ? t(MSG.active) : t(MSG.archivedState)}
                    {r.shared && <span className="block text-xs">{t(MSG.shared)}</span>}
                  </td>
                  <td className="px-3 py-2">
                    {r.shared ? (
                      <Button
                        variant="ghost" className="px-2 py-1 text-xs" disabled={locked || ownKeys.has(keyOf(r))}
                        onClick={() => open({ kind: "override", from: r })} aria-label={t(MSG.overrideAria, { metric: r.metric })}
                      >
                        {t(MSG.override)}
                      </Button>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        <Button
                          variant="ghost" className="px-2 py-1 text-xs" disabled={locked}
                          onClick={() => open({ kind: "edit", row: r })} aria-label={t(MSG.editAria, { metric: r.metric })}
                        >
                          {t(MSG.edit)}
                        </Button>
                        <Button
                          variant="ghost" className="px-2 py-1 text-xs" disabled={locked || archive.isPending}
                          onClick={() => { if (!locked) archive.mutate(r); }}
                          aria-label={t(r.status === "active" ? MSG.archiveAria : MSG.reuseAria, { metric: r.metric })}
                        >
                          {r.status === "active" ? t(MSG.archive) : t(MSG.reuse)}
                        </Button>
                      </div>
                    )}
                    {rowError?.id === r.id && <p className="mt-1 text-xs text-status-err" role="alert">{rowError.msg}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ConfigSection>
  );
}
