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
    onSuccess: (row) => { setSaved(`Đã lưu ngưỡng ${row.metric} (${PERIOD_LABELS[row.period]}).`); setMode(null); },
    onError: (err) => setServerError(configErrorMessage(err, "Không lưu được ngưỡng.")),
    onSettled: invalidate,
  });
  const archive = useMutation({
    mutationFn: (row: KbQualityThreshold) =>
      kbLifecycleApi.patchQualityThreshold(row.id, { status: row.status === "active" ? "archived" : "active" }),
    onMutate: () => setRowError(null),
    onSuccess: (row) => setSaved(`Đã ${row.status === "active" ? "dùng lại" : "lưu trữ"} ngưỡng ${row.metric}.`),
    onError: (err, row) => setRowError({ id: row.id, msg: configErrorMessage(err, "Không cập nhật được ngưỡng.") }),
    onSettled: invalidate,
  });

  const rows = list.data?.thresholds ?? [];
  const keyOf = (r: KbQualityThreshold) => `${r.metric}|${r.period}|${r.department_slug ?? ""}`;
  const ownKeys = new Set(rows.filter((r) => !r.shared).map(keyOf));

  return (
    <ConfigSection
      id={`${ids}-title`} title="Ngưỡng cảnh báo chất lượng AI"
      desc="Vượt ngưỡng khi tỷ lệ lớn hơn ngưỡng VÀ cỡ mẫu đạt tối thiểu (ví dụ: M1 > 25 % với ≥ 50 FAQ đã có quyết định trong tuần). Chỉ số không có ngưỡng đang dùng hiện “Chưa cấu hình” ở tab Dashboard AI."
    >
      {list.isError && <RefusedNote err={list.error} what="ngưỡng cảnh báo" />}
      {list.isLoading && <Spinner />}
      {list.data && locked && <ConfigReadOnlyNote />}
      {list.data && locked && (
        <ThresholdForm
          mode={{ kind: "new" }} departments={departments} pending={false} serverError="" locked
          onSubmit={() => undefined} onCancel={() => undefined}
        />
      )}
      {list.data && canConfigure && !mode && (
        <div><Button variant="ghost" onClick={() => open({ kind: "new" })}>Thêm ngưỡng</Button></div>
      )}
      {mode && canConfigure && (
        <ThresholdForm
          key={mode.kind === "new" ? "new" : mode.kind === "edit" ? `e${mode.row.id}` : `o${mode.from.id}`}
          mode={mode} departments={departments} pending={save.isPending} serverError={serverError}
          onSubmit={(d) => save.mutate({ m: mode, d })} onCancel={() => { setMode(null); setServerError(""); }}
        />
      )}
      <SavedNote message={saved} onDone={clearSaved} />
      {list.data && rows.length === 0 && <p className="text-sm text-muted">Chưa có ngưỡng nào.</p>}
      {rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-left text-sm">
            <caption className="sr-only">Ngưỡng cảnh báo chất lượng AI</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {["Chỉ số", "Kỳ", "Ngưỡng", "Cỡ mẫu tối thiểu", "Phòng ban", "Trạng thái", "Thao tác"].map((h) => (
                  <th key={h} scope="col" className="px-3 py-2">{h}</th>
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
                  <td className="px-3 py-2 text-muted">{r.department_slug ?? "Toàn đơn vị"}</td>
                  <td className="px-3 py-2 text-muted">
                    {r.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
                    {r.shared && <span className="block text-xs">Dùng chung</span>}
                  </td>
                  <td className="px-3 py-2">
                    {r.shared ? (
                      <Button
                        variant="ghost" className="px-2 py-1 text-xs" disabled={locked || ownKeys.has(keyOf(r))}
                        onClick={() => open({ kind: "override", from: r })} aria-label={`Tạo bản riêng của ngưỡng ${r.metric}`}
                      >
                        Tạo bản riêng
                      </Button>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        <Button
                          variant="ghost" className="px-2 py-1 text-xs" disabled={locked}
                          onClick={() => open({ kind: "edit", row: r })} aria-label={`Sửa ngưỡng ${r.metric}`}
                        >
                          Sửa
                        </Button>
                        <Button
                          variant="ghost" className="px-2 py-1 text-xs" disabled={locked || archive.isPending}
                          onClick={() => { if (!locked) archive.mutate(r); }}
                          aria-label={`${r.status === "active" ? "Lưu trữ" : "Dùng lại"} ngưỡng ${r.metric}`}
                        >
                          {r.status === "active" ? "Lưu trữ" : "Dùng lại"}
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
