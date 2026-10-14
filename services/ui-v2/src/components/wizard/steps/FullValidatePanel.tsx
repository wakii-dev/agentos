import { useEffect } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { authToken } from "@/lib/authToken";
import { safeV2DownloadUrl } from "@/lib/v2ResourceUrl";
import { Card, Button, Badge, Spinner } from "@/components/ui";
import type { FullValidateMismatchRow, FullValidateResult, FullValidateStatus } from "@/lib/types";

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
        <h3 className="mb-1 font-semibold text-ink">🔎 Kiểm chứng trên dữ liệu thật</h3>
        <p className="mb-3 text-sm text-muted">
          Kết quả ở trên mới đối chiếu trên <strong>dữ liệu mẫu</strong>. Bấm nút dưới để chạy quy
          trình trên <strong>dữ liệu thật</strong> và so khớp với kết quả mong muốn (số liệu hiển thị
          là số dòng thật đã đối chiếu).
        </p>
        <div className="flex items-center gap-3">
          <Button disabled={start.isPending} onClick={() => start.mutate()}>
            {start.isPending ? "Đang bắt đầu…" : "Kiểm chứng trên dữ liệu thật →"}
          </Button>
          <span className="text-xs text-muted">Không dùng AI ở bước này — chạy thật rồi đối chiếu.</span>
        </div>
        {start.isError && <p className="mt-2 text-sm text-status-err">{(start.error as Error)?.message}</p>}
      </Card>
    );
  }

  return (
    <Card className="mb-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold text-ink">🔎 Kiểm chứng trên dữ liệu thật</h3>
        <StatusBadge result={result} running={running} />
      </div>
      {running && <Spinner label={result?.progress?.phase ? `Đang chạy… (${result.progress.phase})` : "Đang chạy toàn bộ dữ liệu…"} />}
      {result && !running && <FullResult result={result} onRerun={() => start.mutate()} rerunning={start.isPending} />}
    </Card>
  );
}

function StatusBadge({ result, running }: { result?: FullValidateResult; running: boolean }) {
  if (running) return <Badge className="bg-status-info-bg text-status-info">Đang chạy</Badge>;
  if (result?.status === "passed") return <Badge className="bg-status-ok-bg text-status-ok">✓ Khớp dữ liệu thật</Badge>;
  if (result?.status === "failed") return <Badge className="bg-status-warn-bg text-status-warn">Còn lệch</Badge>;
  if (result?.status === "error") return <Badge className="bg-status-err-bg text-status-err">Lỗi</Badge>;
  return null;
}

function FullResult({ result, onRerun, rerunning }: { result: FullValidateResult; onRerun: () => void; rerunning: boolean }) {
  const s = result.summary;
  const preview = result.output_preview ?? [];
  const mismatches = result.mismatch_preview ?? [];
  const cols = preview.length > 0 ? Object.keys(preview[0]) : [];
  const downloadUrl = safeV2DownloadUrl(result.output_artifact?.download_url, authToken());
  return (
    <div className="flex flex-col gap-4">
      {s && (
        <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          <Stat label="Tổng dòng (thật)" value={s.expected_rows} />
          <Stat label="Khớp" value={s.matched_rows} tone="ok" />
          <Stat label="Lệch" value={s.mismatched_rows} tone={s.mismatched_rows ? "warn" : undefined} />
          <Stat label="Thiếu / Dư" value={`${s.missing_rows} / ${s.extra_rows}`} tone={s.missing_rows || s.extra_rows ? "warn" : undefined} />
        </div>
      )}
      {s && (
        <div className="text-sm text-ink">
          {`Khớp ${s.matched_rows}/${s.expected_rows} dòng (${Math.round(s.match_pct * 100)}%).`}
        </div>
      )}
      {result.key_columns === null && (
        <p className="text-sm text-status-warn">Chưa xác định được khóa để đối chiếu — cần chọn cột khóa (mã đơn/mã giao dịch…) để so khớp đáng tin.</p>
      )}
      {result.issues && result.issues.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-muted">
          {result.issues.map((it, i) => <li key={i}>{it}</li>)}
        </ul>
      )}

      {mismatches.length > 0 && <MismatchTable rows={mismatches} />}

      {preview.length > 0 && (
        <div>
          <h4 className="mb-1 text-sm font-semibold text-ink">Kết quả chạy thử — {preview.length} dòng đầu</h4>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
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
            ⬇ Tải {result.output_artifact?.filename}
          </a>
        )}
        <Button variant="ghost" disabled={rerunning} onClick={onRerun}>
          {rerunning ? "Đang chạy lại…" : "Kiểm chứng lại"}
        </Button>
      </div>
    </div>
  );
}

function MismatchTable({ rows }: { rows: FullValidateMismatchRow[] }) {
  const label: Record<FullValidateMismatchRow["bucket"], string> = {
    missing: "Thiếu", extra: "Dư", value_differs: "Lệch giá trị",
  };
  return (
    <div>
      <h4 className="mb-1 text-sm font-semibold text-status-warn">Các dòng chưa khớp ({rows.length})</h4>
      <div className="flex flex-col gap-1 text-xs text-muted">
        {rows.slice(0, 20).map((r, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <Badge className="bg-status-warn-bg text-status-warn">{label[r.bucket]}</Badge>
            {r.key && <span>{JSON.stringify(r.key)}</span>}
            {r.col && <code className="rounded bg-card-2 px-1.5 py-0.5 text-ink">{r.col}</code>}
            {r.expected !== undefined && <span>mong muốn {fmtCell(r.expected)}</span>}
            {r.actual !== undefined && <span>· thực tế {fmtCell(r.actual)}</span>}
          </div>
        ))}
        {rows.length > 20 && <span>… và {rows.length - 20} dòng nữa.</span>}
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
