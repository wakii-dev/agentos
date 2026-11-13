import { useEffect } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { safeV2DownloadUrl } from "@/lib/v2ResourceUrl";
import { Card, Button, Badge, Spinner } from "@/components/ui";
import type { FullValidateMismatchRow, FullValidateResult, FullValidateStatus } from "@/lib/types";
import { defineMessages, t, tNode, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.full-validate-panel.title", defaultMessage: "🔎 Kiểm chứng trên dữ liệu thật", description: "Tiêu đề thẻ kiểm chứng quy trình trên toàn bộ dữ liệu thật" },
  intro: { id: "teach.full-validate-panel.intro", defaultMessage: "Kết quả ở trên mới đối chiếu trên <strong>dữ liệu mẫu</strong>. Bấm nút dưới để chạy quy trình trên <strong>dữ liệu thật</strong> và so khớp với kết quả mong muốn (số liệu hiển thị là số dòng thật đã đối chiếu).", description: "Giải thích trước khi kiểm chứng; <strong> = chữ đậm" },
  start: { id: "teach.full-validate-panel.start", defaultMessage: "Kiểm chứng trên dữ liệu thật →", description: "Nút bắt đầu kiểm chứng trên dữ liệu thật" },
  starting: { id: "teach.full-validate-panel.starting", defaultMessage: "Đang bắt đầu…", description: "Nút khi đang gửi yêu cầu kiểm chứng" },
  noAi: { id: "teach.full-validate-panel.no-ai", defaultMessage: "Không dùng AI ở bước này — chạy thật rồi đối chiếu.", description: "Ghi chú: bước kiểm chứng không dùng AI" },
  runningPhase: { id: "teach.full-validate-panel.running-phase", defaultMessage: "Đang chạy… ({phase})", description: "Spinner khi đang chạy; {phase} = tên giai đoạn do máy chủ trả về" },
  runningAll: { id: "teach.full-validate-panel.running-all", defaultMessage: "Đang chạy toàn bộ dữ liệu…", description: "Spinner khi đang chạy toàn bộ dữ liệu" },
  badgeRunning: { id: "teach.full-validate-panel.badge-running", defaultMessage: "Đang chạy", description: "Huy hiệu trạng thái: đang chạy" },
  badgePassed: { id: "teach.full-validate-panel.badge-passed", defaultMessage: "✓ Khớp dữ liệu thật", description: "Huy hiệu trạng thái: khớp dữ liệu thật" },
  badgeFailed: { id: "teach.full-validate-panel.badge-failed", defaultMessage: "Còn lệch", description: "Huy hiệu trạng thái: còn dòng lệch" },
  badgeError: { id: "teach.full-validate-panel.badge-error", defaultMessage: "Lỗi", description: "Huy hiệu trạng thái: lỗi" },
  statTotal: { id: "teach.full-validate-panel.stat-total", defaultMessage: "Tổng dòng (thật)", description: "Ô số liệu: tổng số dòng thật" },
  statMatched: { id: "teach.full-validate-panel.stat-matched", defaultMessage: "Khớp", description: "Ô số liệu: số dòng khớp" },
  statMismatched: { id: "teach.full-validate-panel.stat-mismatched", defaultMessage: "Lệch", description: "Ô số liệu: số dòng lệch" },
  statMissingExtra: { id: "teach.full-validate-panel.stat-missing-extra", defaultMessage: "Thiếu / Dư", description: "Ô số liệu: số dòng thiếu / dư" },
  matchLine: { id: "teach.full-validate-panel.match-line", defaultMessage: "Khớp {matched}/{total} dòng ({pct}%).", description: "Tóm tắt tỉ lệ khớp" },
  noKey: { id: "teach.full-validate-panel.no-key", defaultMessage: "Chưa xác định được khóa để đối chiếu — cần chọn cột khóa (mã đơn/mã giao dịch…) để so khớp đáng tin.", description: "Cảnh báo khi chưa có cột khóa để đối chiếu" },
  previewTitle: { id: "teach.full-validate-panel.preview-title", defaultMessage: "Kết quả chạy thử — {n} dòng đầu", description: "Tiêu đề bảng xem trước kết quả; {n} số dòng" },
  download: { id: "teach.full-validate-panel.download", defaultMessage: "⬇ Tải {filename}", description: "Liên kết tải file kết quả; {filename} tên file" },
  rerun: { id: "teach.full-validate-panel.rerun", defaultMessage: "Kiểm chứng lại", description: "Nút chạy lại kiểm chứng" },
  rerunning: { id: "teach.full-validate-panel.rerunning", defaultMessage: "Đang chạy lại…", description: "Nút khi đang chạy lại kiểm chứng" },
  bucketMissing: { id: "teach.full-validate-panel.bucket-missing", defaultMessage: "Thiếu", description: "Loại dòng lệch: thiếu" },
  bucketExtra: { id: "teach.full-validate-panel.bucket-extra", defaultMessage: "Dư", description: "Loại dòng lệch: dư" },
  bucketDiffers: { id: "teach.full-validate-panel.bucket-differs", defaultMessage: "Lệch giá trị", description: "Loại dòng lệch: khác giá trị" },
  mismatchTitle: { id: "teach.full-validate-panel.mismatch-title", defaultMessage: "Các dòng chưa khớp ({n})", description: "Tiêu đề danh sách dòng chưa khớp" },
  expected: { id: "teach.full-validate-panel.expected", defaultMessage: "mong muốn {value}", description: "Giá trị mong muốn của dòng lệch" },
  actual: { id: "teach.full-validate-panel.actual", defaultMessage: "· thực tế {value}", description: "Giá trị thực tế của dòng lệch; giữ dấu chấm giữa ở đầu" },
  more: { id: "teach.full-validate-panel.more", defaultMessage: "… và {n} dòng nữa.", description: "Còn thêm n dòng chưa hiện" },
});

/**
 * §k Full Validation — chạy TOÀN BỘ data (không phải 5 dòng mẫu) → golden diff full →
 * summary + preview 10 dòng OUTPUT THẬT + các dòng lệch. Async: start (POST) rồi poll (GET).
 * LLM KHÔNG tham gia bước này. Badge sample ở bảng trên chỉ là "trên dữ liệu mẫu".
 *
 * Bắt buộc trước khi qua bước 4: query LUÔN bật để hydrate kết quả đã lưu (resume-safe) và
 * báo trạng thái lên cha qua ``onStatusChange`` — cha khóa "Tiếp tục" tới khi ``passed``.
 */
export function FullValidatePanel({
  sessionId,
  onStatusChange,
}: {
  sessionId: string;
  onStatusChange?: (status: FullValidateStatus | undefined) => void;
}) {
  const poll = useQuery({
    queryKey: ["full-validate", sessionId],
    queryFn: () => api.getFullValidate(sessionId),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 2000 : false),
  });
  const start = useMutation({
    mutationFn: () => api.fullValidateStart(sessionId),
    onSuccess: () => void poll.refetch(),
  });

  const result = poll.data;
  const running = start.isPending || result?.status === "running";
  const notRun = !result || result.status === "idle";

  // Báo trạng thái hiệu dụng lên cha (running/passed/failed/…); "idle" ⇒ chưa chạy.
  useEffect(() => {
    onStatusChange?.(running ? "running" : result?.status);
  }, [running, result?.status, onStatusChange]);

  if (notRun && !running) {
    return (
      <Card className="mb-4">
        <h3 className="mb-1 font-semibold text-ink">{t(MSG.title)}</h3>
        <p className="mb-3 text-sm text-muted">
          {tNode(MSG.intro, { strong: (chunks) => <strong>{chunks}</strong> })}
        </p>
        <div className="flex items-center gap-3">
          <Button disabled={start.isPending} onClick={() => start.mutate()}>
            {t(start.isPending ? MSG.starting : MSG.start)}
          </Button>
          <span className="text-xs text-muted">{t(MSG.noAi)}</span>
        </div>
        {start.isError && <p className="mt-2 text-sm text-status-err">{(start.error as Error)?.message}</p>}
      </Card>
    );
  }

  return (
    <Card className="mb-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-ink">{t(MSG.title)}</h3>
        <StatusBadge result={result} running={running} />
      </div>
      {running && <Spinner label={result?.progress?.phase ? t(MSG.runningPhase, { phase: result.progress.phase }) : t(MSG.runningAll)} />}
      {result && !running && <FullResult result={result} onRerun={() => start.mutate()} rerunning={start.isPending} />}
    </Card>
  );
}

function StatusBadge({ result, running }: { result?: FullValidateResult; running: boolean }) {
  if (running) return <Badge className="bg-status-info-bg text-status-info">{t(MSG.badgeRunning)}</Badge>;
  if (result?.status === "passed") return <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.badgePassed)}</Badge>;
  if (result?.status === "failed") return <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.badgeFailed)}</Badge>;
  if (result?.status === "error") return <Badge className="bg-status-err-bg text-status-err">{t(MSG.badgeError)}</Badge>;
  return null;
}

function FullResult({ result, onRerun, rerunning }: { result: FullValidateResult; onRerun: () => void; rerunning: boolean }) {
  const s = result.summary;
  const preview = result.output_preview ?? [];
  const mismatches = result.mismatch_preview ?? [];
  const cols = preview.length > 0 ? Object.keys(preview[0]) : [];
  const downloadUrl = safeV2DownloadUrl(result.output_artifact?.download_url);
  return (
    <div className="flex flex-col gap-4">
      {s && (
        <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          <Stat label={t(MSG.statTotal)} value={s.expected_rows} />
          <Stat label={t(MSG.statMatched)} value={s.matched_rows} tone="ok" />
          <Stat label={t(MSG.statMismatched)} value={s.mismatched_rows} tone={s.mismatched_rows ? "warn" : undefined} />
          <Stat label={t(MSG.statMissingExtra)} value={`${s.missing_rows} / ${s.extra_rows}`} tone={s.missing_rows || s.extra_rows ? "warn" : undefined} />
        </div>
      )}
      {s && (
        <div className="text-sm text-ink">
          {t(MSG.matchLine, { matched: s.matched_rows, total: s.expected_rows, pct: Math.round(s.match_pct * 100) })}
        </div>
      )}
      {result.key_columns === null && (
        <p className="text-sm text-status-warn">{t(MSG.noKey)}</p>
      )}
      {result.issues && result.issues.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-muted">
          {result.issues.map((it, i) => <li key={i}>{it}</li>)}
        </ul>
      )}

      {mismatches.length > 0 && <MismatchTable rows={mismatches} />}

      {preview.length > 0 && (
        <div>
          <h4 className="mb-1 text-sm font-semibold text-ink">{t(MSG.previewTitle, { n: preview.length })}</h4>
          <div className="scrollbar-ui overflow-x-auto">
            <table className="w-full border-collapse text-xs" data-i18n="user-content">
              <thead>
                <tr className="text-left text-muted">
                  {cols.map((c) => <th key={c} className="border-b border-line py-1 pr-3">{c}</th>)}
                </tr>
              </thead>
              <tbody>
                {preview.map((row, i) => (
                  <tr key={i}>
                    {cols.map((c) => <td key={c} className="border-b border-line-soft py-1 pr-3 text-ink">{fmtCell(row[c])}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {downloadUrl && (
          <a className="text-sm text-accent underline" href={downloadUrl}>
            {t(MSG.download, { filename: result.output_artifact?.filename ?? "" })}
          </a>
        )}
        <Button variant="ghost" disabled={rerunning} onClick={onRerun}>
          {t(rerunning ? MSG.rerunning : MSG.rerun)}
        </Button>
      </div>
    </div>
  );
}

function MismatchTable({ rows }: { rows: FullValidateMismatchRow[] }) {
  const label: Record<FullValidateMismatchRow["bucket"], MessageDescriptor> = {
    missing: MSG.bucketMissing, extra: MSG.bucketExtra, value_differs: MSG.bucketDiffers,
  };
  return (
    <div>
      <h4 className="mb-1 text-sm font-semibold text-status-warn">{t(MSG.mismatchTitle, { n: rows.length })}</h4>
      <div className="flex flex-col gap-1 text-xs text-muted">
        {rows.slice(0, 20).map((r, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <Badge className="bg-status-warn-bg text-status-warn">{t(label[r.bucket])}</Badge>
            {r.key && <span data-i18n="user-content">{JSON.stringify(r.key)}</span>}
            {r.col && <code className="rounded bg-card-2 px-1.5 py-0.5 text-ink" data-i18n="user-content">{r.col}</code>}
            {r.expected !== undefined && <span data-i18n="user-content">{t(MSG.expected, { value: fmtCell(r.expected) })}</span>}
            {r.actual !== undefined && <span data-i18n="user-content">{t(MSG.actual, { value: fmtCell(r.actual) })}</span>}
          </div>
        ))}
        {rows.length > 20 && <span>{t(MSG.more, { n: rows.length - 20 })}</span>}
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: unknown; tone?: "ok" | "warn" }) {
  const color = tone === "ok" ? "text-status-ok" : tone === "warn" ? "text-status-warn" : "text-ink";
  return (
    <div className="rounded-xl bg-card-2 px-3 py-2">
      <div className="text-xs text-muted">{label}</div>
      <div className={`text-base font-semibold ${color}`}>{String(value)}</div>
    </div>
  );
}

function fmtCell(v: unknown): string {
  return v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v);
}
