import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/lib/api";
import { v2DownloadUrl } from "@/lib/v2ResourceUrl";
import type { RecordingStep, TestRunStatus } from "@/lib/types";
import { Button, Card, PageHeader, Spinner, ErrorNote, Badge, Field, TextInput } from "@/components/ui";
import { cn, fmtBytes } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  timeout: { id: "teach.recording-review.timeout", defaultMessage: "Hết thời gian chờ (60 phút) — báo cáo có thể vẫn đang được tạo trên cổng.", description: "Lỗi chạy thử quá 60 phút" },
  title: { id: "teach.recording-review.title", defaultMessage: "Xem lại bản ghi", description: "Tiêu đề màn xem lại thao tác đã ghi" },
  desc: { id: "teach.recording-review.desc", defaultMessage: "Kiểm tra các bước đã ghi và chạy thử để xác nhận nhân viên số lấy đúng dữ liệu.", description: "Mô tả màn xem lại" },
  back: { id: "teach.recording-review.back", defaultMessage: "← Quay lại", description: "Nút quay lại" },
  openError: { id: "teach.recording-review.open-error", defaultMessage: "Không mở được bản ghi.", description: "Lỗi mở thao tác đã ghi" },
  version: { id: "teach.recording-review.version", defaultMessage: "Phiên bản v{version}", description: "Huy hiệu phiên bản bản ghi" },
  stepCount: { id: "teach.recording-review.step-count", defaultMessage: "{n, plural, other {# bước}}", description: "Số bước của bản ghi" },
  stepsTitle: { id: "teach.recording-review.steps-title", defaultMessage: "Các bước đã ghi", description: "Tiêu đề danh sách bước" },
  noSteps: { id: "teach.recording-review.no-steps", defaultMessage: "Bản ghi chưa có bước nào.", description: "Bản ghi trống" },
  sensitive: { id: "teach.recording-review.sensitive", defaultMessage: "Nhạy cảm", description: "Huy hiệu bước nhạy cảm" },
  paramsTitle: { id: "teach.recording-review.params-title", defaultMessage: "Tham số chạy thử", description: "Tiêu đề khung tham số chạy thử" },
  paramsHint: { id: "teach.recording-review.params-hint", defaultMessage: "Bản ghi có tham số động (vd. khoảng ngày). Điền giá trị trước khi chạy thử.", description: "Gợi ý điền tham số động" },
  running: { id: "teach.recording-review.running", defaultMessage: "Đang chạy…", description: "Trạng thái chạy thử đang chạy" },
  succeeded: { id: "teach.recording-review.succeeded", defaultMessage: "Chạy thử thành công", description: "Trạng thái chạy thử thành công" },
  failed: { id: "teach.recording-review.failed", defaultMessage: "Chạy thử thất bại", description: "Trạng thái chạy thử thất bại" },
  failedAt: { id: "teach.recording-review.failed-at", defaultMessage: "Lỗi tại bước {seq}", description: "Bước bị lỗi khi chạy thử" },
  downloads: { id: "teach.recording-review.downloads", defaultMessage: "Tệp đã tải về", description: "Tiêu đề danh sách tệp tải về" },
  file: { id: "teach.recording-review.file", defaultMessage: "tệp", description: "Tên tệp mặc định khi thiếu tên" },
  notSaved: { id: "teach.recording-review.not-saved", defaultMessage: "{filename} (không lưu được)", description: "Tệp tải về nhưng không lưu được" },
  runError: { id: "teach.recording-review.run-error", defaultMessage: "Không chạy thử được: {error}", description: "Lỗi gọi chạy thử; {error} = chi tiết" },
  testing: { id: "teach.recording-review.testing", defaultMessage: "Đang chạy thử…", description: "Nút chạy thử đang bận" },
  test: { id: "teach.recording-review.test", defaultMessage: "Chạy thử", description: "Nút chạy thử bản ghi" },
  testingPortal: { id: "teach.recording-review.testing-portal", defaultMessage: "Đang chạy thử trên cổng…", description: "Đang chạy thử trên cổng" },
});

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

/** Link tải: download_url đã là path /v2 (BFF reshape) → thêm base `/bff/api` để
 * <a> click xác thực được bằng **cookie phiên** (BFF gắn Bearer phía server,
 * ADR-0068) — trình duyệt không còn token để nhét vào `?t=`. */
function fileHref(downloadUrl: string): string {
  return v2DownloadUrl(downloadUrl);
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
          return { ...st, status: "failed", error: t(MSG.timeout) };
        }
      }
    },
    onSuccess: (r) => setResultIfAlive(r),
  });

  if (isLoading) return <Spinner />;
  if (error || !data) {
    return (
      <div>
        <PageHeader title={t(MSG.title)} actions={<Button variant="ghost" onClick={onBack}>{t(MSG.back)}</Button>} />
        <ErrorNote message={t(MSG.openError)} />
      </div>
    );
  }

  const running = testResult?.status === "running" || testRun.isPending;
  const succeeded = testResult != null && (testResult.status === "success" || testResult.status === "succeeded");

  return (
    <div>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={<Button variant="ghost" onClick={onBack}>{t(MSG.back)}</Button>}
      />

      <div className="mb-4 flex items-center gap-2">
        <Badge className="bg-line-soft text-muted">{t(MSG.version, { version: data.version })}</Badge>
        <Badge className="bg-line-soft text-muted">{data.status}</Badge>
        <Badge className="bg-line-soft text-muted">{t(MSG.stepCount, { n: steps.length })}</Badge>
      </div>

      {/* Danh sách bước */}
      <Card className="mb-4">
        <h2 className="mb-3 text-sm font-semibold text-ink">{t(MSG.stepsTitle)}</h2>
        {steps.length === 0 ? (
          <p className="text-sm text-muted">{t(MSG.noSteps)}</p>
        ) : (
          <ul role="list" className="divide-y divide-line-soft">
            {steps.map((step) => (
              <li key={step.seq} className="flex items-center gap-3 py-2">
                <span className="w-6 shrink-0 font-mono text-xs text-muted">{step.seq}</span>
                <Badge className="bg-line-soft text-muted">{step.action}</Badge>
                <span className="flex-1 text-sm text-ink" data-i18n="user-content">{step.description_auto}</span>
                {step.sensitive && <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.sensitive)}</Badge>}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Tham số chạy thử */}
      {dynParams.length > 0 && (
        <Card className="mb-4">
          <h2 className="mb-1 text-sm font-semibold text-ink">{t(MSG.paramsTitle)}</h2>
          <p className="mb-3 text-xs text-muted">{t(MSG.paramsHint)}</p>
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
              {running ? t(MSG.running) : succeeded ? t(MSG.succeeded) : t(MSG.failed)}
            </Badge>
            {testResult.total_steps != null && (
              <span className="text-xs text-muted">{t(MSG.stepCount, { n: testResult.total_steps })}</span>
            )}
            {testResult.failed_step_seq != null && (
              <span className="text-xs text-status-err">{t(MSG.failedAt, { seq: testResult.failed_step_seq })}</span>
            )}
          </div>

          {testResult.error && (
            <div className="mb-3"><ErrorNote message={testResult.error} /></div>
          )}

          {(testResult.downloads?.length ?? 0) > 0 && (
            <div className="flex flex-col items-start gap-1.5">
              <span className="text-xs text-muted">{t(MSG.downloads)}</span>
              {testResult.downloads.map((dl, i) => {
                const url = dl.download_url as string | undefined;
                const filename = (dl.filename as string | undefined) ?? t(MSG.file);
                const size = dl.size_bytes as number | undefined;
                return url ? (
                  <a
                    key={i}
                    href={fileHref(url)}
                    download={filename}
                    className="inline-flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink hover:bg-line-soft focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    <Download className="h-4 w-4" aria-hidden="true" />
                    <span data-i18n="user-content">{filename}</span>
                    {size != null && <span className="text-muted">{fmtBytes(size)}</span>}
                  </a>
                ) : (
                  <span key={i} className="inline-flex items-center gap-2 text-xs text-muted">
                    <Download className="h-3.5 w-3.5" aria-hidden="true" /> {t(MSG.notSaved, { filename })}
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
          <ErrorNote message={t(MSG.runError, { error: (testRun.error as Error).message })} />
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 border-t border-line-soft pt-3">
        <Button disabled={testRun.isPending || running} onClick={() => testRun.mutate()}>
          {running ? t(MSG.testing) : t(MSG.test)}
        </Button>
        {testRun.isPending && <Spinner label={t(MSG.testingPortal)} />}
      </div>
    </div>
  );
}
