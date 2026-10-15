import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { authToken } from "@/lib/authToken";
import { v2DownloadUrl } from "@/lib/v2ResourceUrl";
import type { RecordingStep, TestRunStatus } from "@/lib/types";
import { Button, Card, PageHeader, Spinner, ErrorNote, Badge, Field, TextInput } from "@/components/ui";
import { cn, fmtBytes } from "@/lib/format";

/** Bước ghi tham số hoá input runtime dạng `{{runtime.date_from}}`. Test Run phải cấp
 * giá trị cho từng placeholder nếu không preflight fail. Trích key để hỏi trước khi chạy. */
const RUNTIME_PARAM_RE = /\{\{runtime\.([^}]+)\}\}/g;

function extractDynamicParams(steps: RecordingStep[]): string[] {
  const keys = new Set<string>();
  for (const s of steps) {
    for (const text of [s.value, s.url]) {
      if (!text) continue;
      RUNTIME_PARAM_RE.lastIndex = 0;
      let m: RegExpExecArray | null;
      while ((m = RUNTIME_PARAM_RE.exec(text))) keys.add(m[1].trim());
    }
  }
  return [...keys];
}

function isDateParam(key: string): boolean {
  const k = key.toLowerCase();
  return k.includes("date") || k.includes("ngay");
}

/** Giá trị mặc định hợp lý (dd/mm/yyyy — format cổng tài chính VN) để ca phổ biến
 * (khoảng ngày) chạy được ngay, vẫn cho sửa. */
function defaultParamValue(key: string): string {
  if (!isDateParam(key)) return "";
  const d = new Date();
  const k = key.toLowerCase();
  if (k.includes("from") || k.includes("start")) d.setDate(1);
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  return `${dd}/${mm}/${d.getFullYear()}`;
}

/** Link tải: download_url đã là path /v2 (BFF reshape) → thêm api-base + ?t= để <a> click
 * xác thực được (endpoint file nhận current_principal_or_token qua ?t=). */
function fileHref(downloadUrl: string): string {
  return v2DownloadUrl(downloadUrl, authToken());
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));
const POLL_INTERVAL_MS = 3000;
const POLL_DEADLINE_MS = 60 * 60 * 1000; // export BI có thể ~40 phút — chờ tối đa 60 phút.

export interface RecordingReviewProps {
  skillId: string;
  recordingId: string;
  onBack: () => void;
}

/**
 * Review "Dạy portal" — v2. recordingGet → liệt kê bước; Test Run → nếu 'running' thì
 * poll status mỗi ~3s tới terminal; hiển thị số bước / kết quả / lỗi / link tải.
 * Fail-loud: mọi lỗi hiện rõ (ErrorNote), không nuốt im lặng.
 */
export function RecordingReview({ skillId, recordingId, onBack }: RecordingReviewProps) {
  const aliveRef = useRef(true);
  useEffect(() => () => { aliveRef.current = false; }, []);

  const { data, isLoading, error } = useQuery({
    queryKey: ["recording", skillId, recordingId],
    queryFn: () => api.recordingGet(skillId, recordingId),
  });

  const [paramValues, setParamValues] = useState<Record<string, string>>({});
  const [testResult, setTestResult] = useState<TestRunStatus | null>(null);

  const steps = data?.recorded_steps ?? [];
  const dynParams = extractDynamicParams(steps);
  const paramFor = (k: string) => paramValues[k] ?? defaultParamValue(k);

  const setResultIfAlive = (r: TestRunStatus | null) => { if (aliveRef.current) setTestResult(r); };

  const testRun = useMutation<TestRunStatus>({
    mutationFn: async () => {
      const dynamic_params = Object.fromEntries(dynParams.map((k) => [k, paramFor(k)]));
      const started = await api.recordingTestRun(skillId, recordingId, { dynamic_params });
      if (started.status !== "running" || !started.invocation_id) {
        // Fast-fail đồng bộ (vd. phiên hết hạn) — chuẩn hoá về shape status.
        return {
          status: started.status,
          downloads: [],
          error: started.error ?? null,
          failed_step_seq: null,
        };
      }
      const invId = started.invocation_id;
      // Seed 'running' ngay để UI phản hồi trước lần poll đầu.
      setResultIfAlive({ status: "running", total_steps: steps.length, downloads: [], error: null, failed_step_seq: null });
      const deadline = Date.now() + POLL_DEADLINE_MS;
      for (;;) {
        await sleep(POLL_INTERVAL_MS);
        if (!aliveRef.current) throw new Error("cancelled");
        const st = await api.recordingTestRunStatus(skillId, recordingId, invId);
        setResultIfAlive(st);
        if (st.status && st.status !== "running") return st;
        if (Date.now() > deadline) {
          return { ...st, status: "failed", error: "Hết thời gian chờ (60 phút) — báo cáo có thể vẫn đang được tạo trên cổng." };
        }
      }
    },
    onSuccess: (r) => setResultIfAlive(r),
  });

  if (isLoading) return <Spinner />;
  if (error || !data) {
    return (
      <div>
        <PageHeader title="Xem lại bản ghi" actions={<Button variant="ghost" onClick={onBack}>← Quay lại</Button>} />
        <ErrorNote message="Không mở được bản ghi." />
      </div>
    );
  }

  const running = testResult?.status === "running" || testRun.isPending;
  const succeeded = testResult != null && (testResult.status === "success" || testResult.status === "succeeded");

  return (
    <div>
      <PageHeader
        title="Xem lại bản ghi"
        desc="Kiểm tra các bước đã ghi và chạy thử để xác nhận nhân viên số lấy đúng dữ liệu."
        actions={<Button variant="ghost" onClick={onBack}>← Quay lại</Button>}
      />

      <div className="mb-4 flex items-center gap-2">
        <Badge className="bg-line-soft text-muted">Phiên bản v{data.version}</Badge>
        <Badge className="bg-line-soft text-muted">{data.status}</Badge>
        <Badge className="bg-line-soft text-muted">{steps.length} bước</Badge>
      </div>

      {/* Danh sách bước */}
      <Card className="mb-4">
        <h2 className="mb-3 text-sm font-semibold text-ink">Các bước đã ghi</h2>
        {steps.length === 0 ? (
          <p className="text-sm text-muted">Bản ghi chưa có bước nào.</p>
        ) : (
          <ul role="list" className="divide-y divide-line-soft">
            {steps.map((step) => (
              <li key={step.seq} className="flex items-center gap-3 py-2">
                <span className="w-6 shrink-0 font-mono text-xs text-muted">{step.seq}</span>
                <Badge className="bg-line-soft text-muted">{step.action}</Badge>
                <span className="flex-1 text-sm text-ink">{step.description_auto}</span>
                {step.sensitive && <Badge className="bg-status-warn-bg text-status-warn">Nhạy cảm</Badge>}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Tham số chạy thử */}
      {dynParams.length > 0 && (
        <Card className="mb-4">
          <h2 className="mb-1 text-sm font-semibold text-ink">Tham số chạy thử</h2>
          <p className="mb-3 text-xs text-muted">Bản ghi có tham số động (vd. khoảng ngày). Điền giá trị trước khi chạy thử.</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {dynParams.map((k) => (
              <Field key={k} id={`param-${k}`} label={k}>
                <TextInput
                  id={`param-${k}`}
                  value={paramFor(k)}
                  placeholder={k}
                  onChange={(e) => setParamValues((p) => ({ ...p, [k]: e.target.value }))}
                />
              </Field>
            ))}
          </div>
        </Card>
      )}

      {/* Kết quả chạy thử */}
      {testResult && (
        <Card className="mb-4">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <Badge className={cn(
              running ? "bg-status-info-bg text-status-info"
                : succeeded ? "bg-status-ok-bg text-status-ok"
                : "bg-status-err-bg text-status-err",
            )}>
              {running ? "Đang chạy…" : succeeded ? "Chạy thử thành công" : "Chạy thử thất bại"}
            </Badge>
            {testResult.total_steps != null && (
              <span className="text-xs text-muted">{testResult.total_steps} bước</span>
            )}
            {testResult.failed_step_seq != null && (
              <span className="text-xs text-status-err">Lỗi tại bước {testResult.failed_step_seq}</span>
            )}
          </div>

          {testResult.error && (
            <div className="mb-3"><ErrorNote message={testResult.error} /></div>
          )}

          {(testResult.downloads?.length ?? 0) > 0 && (
            <div className="flex flex-col items-start gap-1.5">
              <span className="text-xs text-muted">Tệp đã tải về</span>
              {testResult.downloads.map((dl, i) => {
                const url = dl.download_url as string | undefined;
                const filename = (dl.filename as string | undefined) ?? "tệp";
                const size = dl.size_bytes as number | undefined;
                return url ? (
                  <a
                    key={i}
                    href={fileHref(url)}
                    download={filename}
                    className="inline-flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink hover:bg-line-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    <Download className="h-4 w-4" aria-hidden="true" />
                    <span>{filename}</span>
                    {size != null && <span className="text-muted">{fmtBytes(size)}</span>}
                  </a>
                ) : (
                  <span key={i} className="inline-flex items-center gap-2 text-xs text-muted">
                    <Download className="h-3.5 w-3.5" aria-hidden="true" /> {filename} (không lưu được)
                  </span>
                );
              })}
            </div>
          )}
        </Card>
      )}

      {/* Fail-loud cho lỗi mutation (mạng / cấp phát) ngoài terminal status */}
      {testRun.isError && !testResult?.error && (
        <div className="mb-4">
          <ErrorNote message={`Không chạy thử được: ${(testRun.error as Error).message}`} />
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 border-t border-line-soft pt-3">
        <Button disabled={testRun.isPending || running} onClick={() => testRun.mutate()}>
          {running ? "Đang chạy thử…" : "Chạy thử"}
        </Button>
        {testRun.isPending && <Spinner label="Đang chạy thử trên cổng…" />}
      </div>
    </div>
  );
}
