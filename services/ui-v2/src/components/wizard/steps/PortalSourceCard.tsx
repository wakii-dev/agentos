import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Card, Button, Badge, Spinner, ErrorNote, TextInput } from "@/components/ui";
import { RecordingDatePrompt } from "@/components/wizard/RecordingDatePrompt";
import type { RecordingParam, RecordingParamMode, SampleColumnsData, TestRunStatus } from "@/lib/types";
import type { TaughtRecording } from "@/components/wizard/wizardTypes";

const RUNTIME_RE = /\{\{runtime\.([^}]+)\}\}/g;
const RELATIVE_OPTS = ["today", "d-1", "mtd", "wtd", "last_month"] as const;
const POLL_MS = 3000;
const POLL_MAX = 20 * 60 * 1000; // step-2 fetch: chờ tối đa 20 phút
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Trích key tham số động ({{runtime.X}}) từ các bước ghi. */
function extractParamKeys(steps: { value?: string | null; url?: string }[]): string[] {
  const keys = new Set<string>();
  for (const s of steps) {
    for (const t of [s.value, s.url]) {
      if (!t) continue;
      RUNTIME_RE.lastIndex = 0;
      let m: RegExpExecArray | null;
      while ((m = RUNTIME_RE.exec(t))) keys.add(m[1].trim());
    }
  }
  return [...keys];
}

/**
 * Một nguồn portal ở bước 2: chạy thử TẢI VỀ thật (test-run) → đọc cột file tải về (C6) →
 * check tương thích với file mẫu đã up cho nguồn đó → cấu hình tham số động (C7).
 * Gọi onReady(sourceKey, ok) khi đã fetch xong + tương thích (để bước 2 mở nút Tiếp tục).
 */
export function PortalSourceCard({
  sessionId,
  rec,
  sampleColumns,
  onReteach,
  onReady,
}: {
  sessionId: string;
  rec: TaughtRecording;
  /** cột của file mẫu user đã up cho nguồn này (để so tương thích). */
  sampleColumns: string[];
  /**
   * mở lại studio ghi đè bản ghi của nguồn này (khi fetch fail / cổng đổi giao diện).
   * Vắng ⇒ chỗ gọi không có studio để mở (TD-0595) ⇒ không hiện nút/lời mời dạy lại.
   */
  onReteach?: (sourceKey: string) => void;
  onReady: (sourceKey: string, ok: boolean) => void;
}) {
  const detail = useQuery({
    queryKey: ["recording", rec.sourceKey, rec.recordingId],
    queryFn: () => api.recordingGet(rec.sourceKey, rec.recordingId),
  });

  // Config param đã lưu (dùng làm mặc định cho section — tránh ghi đè lựa chọn từ modal ngày).
  const savedParams = useQuery({
    queryKey: ["rec-params", sessionId, rec.recordingId],
    queryFn: () => api.getRecordingParams(sessionId, rec.recordingId),
  });
  const savedMap: Record<string, RecordingParam> = Object.fromEntries(
    (savedParams.data?.data?.params ?? []).map((p) => [p.key, p]),
  );

  const paramKeys = extractParamKeys(detail.data?.recorded_steps ?? []);
  const [modes, setModes] = useState<Record<string, RecordingParam>>({});
  const [testVals, setTestVals] = useState<Record<string, string>>({});
  const [cols, setCols] = useState<string[] | null>(null);

  // Hỏi cấu hình ngày động NGAY khi vào bước 2 (không hỏi ở bước 1 sau khi ghi). Điều kiện:
  // bản ghi còn ô ngày literal (step dynamic, value chưa phải {{runtime.X}}) → mở modal 1 lần.
  const [showDatePrompt, setShowDatePrompt] = useState(false);
  const [datePromptDone, setDatePromptDone] = useState(false);
  const hasUntemplatizedDate = (detail.data?.recorded_steps ?? []).some(
    (s) => s.dynamic && typeof s.value === "string" && s.value.trim() !== "" && !s.value.includes("{{runtime."),
  );
  useEffect(() => {
    if (detail.isSuccess && !datePromptDone && hasUntemplatizedDate) setShowDatePrompt(true);
  }, [detail.isSuccess, hasUntemplatizedDate, datePromptDone]);

  // Ưu tiên chỉnh sửa cục bộ → config đã lưu → mặc định runtime (không clobber lựa chọn modal).
  const paramOf = (k: string): RecordingParam => modes[k] ?? savedMap[k] ?? { key: k, mode: "runtime" };

  const saveParams = useMutation({
    mutationFn: () => api.setRecordingParams(sessionId, rec.recordingId, paramKeys.map(paramOf)),
  });

  const fetchNow = useMutation({
    mutationFn: async (): Promise<string[]> => {
      const dynamic_params = Object.fromEntries(paramKeys.map((k) => [k, testVals[k] ?? ""]));
      const started = await api.recordingTestRun(rec.sourceKey, rec.recordingId, { dynamic_params });
      if (started.status !== "running" || !started.invocation_id) {
        if (started.error) throw new Error(started.error);
      } else {
        const deadline = Date.now() + POLL_MAX;
        for (;;) {
          await sleep(POLL_MS);
          const st: TestRunStatus = await api.recordingTestRunStatus(rec.sourceKey, rec.recordingId, started.invocation_id);
          if (st.status && st.status !== "running") {
            if (st.error) throw new Error(st.error);
            break;
          }
          if (Date.now() > deadline) throw new Error("Hết thời gian chờ tải về.");
        }
      }
      const r = await api.recordingColumns(sessionId, rec.recordingId, rec.sourceKey);
      return (r.data.files ?? []).flatMap((f: SampleColumnsData) => f.columns ?? []);
    },
    onSuccess: (portalCols) => {
      setCols(portalCols);
      onReady(rec.sourceKey, isCompatible(sampleColumns, portalCols));
    },
  });

  const compatible = cols ? isCompatible(sampleColumns, cols) : null;

  return (
    <Card>
      <div className="mb-3 flex items-center gap-2">
        <Badge className="bg-status-info-bg text-status-info">Portal</Badge>
        <span className="font-medium text-ink">{rec.name}</span>
      </div>

      {detail.isLoading && <Spinner label="Đang đọc bản ghi…" />}
      {detail.error && <ErrorNote message="Không đọc được bản ghi." />}

      {/* Tham số động: cấu hình cách nhập (C7) + giá trị để chạy thử */}
      {paramKeys.length > 0 && (
        <div className="mb-4 rounded-xl bg-card-2 p-3">
          <div className="mb-2 text-sm font-semibold text-ink">Tham số động</div>
          <div className="flex flex-col gap-3">
            {paramKeys.map((k) => {
              const p = paramOf(k);
              return (
                <div key={k} className="flex flex-wrap items-end gap-2">
                  <code className="rounded bg-card px-1.5 py-0.5 text-xs text-ink">{k}</code>
                  <select
                    aria-label={`Cách nhập ${k}`}
                    value={p.mode}
                    onChange={(e) => setModes((m) => ({ ...m, [k]: { key: k, mode: e.target.value as RecordingParamMode } }))}
                    className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                  >
                    <option value="runtime">Hỏi lúc chạy</option>
                    <option value="fixed">Cố định</option>
                    <option value="relative">Tự động (tương đối)</option>
                  </select>
                  {p.mode === "fixed" && (
                    <TextInput
                      className="w-40" aria-label={`Giá trị cố định ${k}`}
                      value={p.value ?? ""}
                      onChange={(e) => setModes((m) => ({ ...m, [k]: { key: k, mode: "fixed", value: e.target.value } }))}
                      placeholder="giá trị"
                    />
                  )}
                  {p.mode === "relative" && (
                    <select
                      aria-label={`Mốc tương đối ${k}`}
                      value={p.relative ?? "mtd"}
                      onChange={(e) => setModes((m) => ({ ...m, [k]: { key: k, mode: "relative", relative: e.target.value } }))}
                      className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                    >
                      {RELATIVE_OPTS.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  )}
                  <TextInput
                    className="w-40" aria-label={`Giá trị chạy thử ${k}`}
                    value={testVals[k] ?? ""}
                    onChange={(e) => setTestVals((v) => ({ ...v, [k]: e.target.value }))}
                    placeholder="giá trị chạy thử"
                  />
                </div>
              );
            })}
          </div>
          <div className="mt-3">
            <Button variant="ghost" disabled={saveParams.isPending} onClick={() => saveParams.mutate()}>
              {saveParams.isPending ? "Đang lưu…" : saveParams.isSuccess ? "Đã lưu cấu hình ✓" : "Lưu cấu hình tham số"}
            </Button>
          </div>
        </div>
      )}

      {/* Chạy thử tải về thật */}
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={fetchNow.isPending} onClick={() => fetchNow.mutate()}>
          {fetchNow.isPending ? "Đang tải về…" : cols ? "Tải lại" : "Chạy thử tải dữ liệu về →"}
        </Button>
        {onReteach && (
          <Button variant="ghost" disabled={fetchNow.isPending} onClick={() => onReteach(rec.sourceKey)}>
            Dạy lại thao tác
          </Button>
        )}
        {fetchNow.isPending && <Spinner label="Đang đăng nhập & tải báo cáo…" />}
      </div>
      {fetchNow.isError && (
        <div className="mt-3 rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err">
          <div className="font-medium">
            Không tải được dữ liệu — cổng có thể đã đổi giao diện hoặc phiên đăng nhập đã khác.
            {onReteach ? <> Hãy bấm <b>Dạy lại thao tác</b> rồi thử tải lại.</> : " Hãy thử tải lại."}
          </div>
          <details className="mt-1 text-xs opacity-80">
            <summary className="cursor-pointer">Chi tiết kỹ thuật</summary>
            <div className="mt-1 break-words">{(fetchNow.error as Error).message}</div>
          </details>
        </div>
      )}

      {/* Kết quả cột + tương thích */}
      {cols && (
        <div className="mt-4">
          {compatible ? (
            <div className="rounded-xl bg-status-ok-bg px-4 py-3 text-sm font-medium text-status-ok">
              ✓ Dữ liệu từ portal tương thích với file mẫu bạn đã cung cấp.
            </div>
          ) : (
            <div className="rounded-xl bg-status-err-bg px-4 py-3 text-sm font-medium text-status-err">
              ⚠ Cột từ portal KHÔNG khớp file mẫu. Thiếu: {missingCols(sampleColumns, cols).join(", ") || "—"}. Hãy quay lại bước 1 up lại file mẫu đúng cho cổng này.
            </div>
          )}
          <div className="mt-2 flex flex-wrap gap-2">
            {cols.map((c) => <Badge key={c} className="bg-line-soft text-muted">{c}</Badge>)}
          </div>
        </div>
      )}

      {showDatePrompt && (
        <RecordingDatePrompt
          sessionId={sessionId}
          sourceKey={rec.sourceKey}
          recordingId={rec.recordingId}
          onDone={() => {
            setShowDatePrompt(false);
            setDatePromptDone(true);
            void detail.refetch();
            void savedParams.refetch();
          }}
        />
      )}
    </Card>
  );
}

/** Tương thích = mọi cột của file mẫu đều có trong dữ liệu portal (mẫu ⊆ portal). Không có mẫu → coi như OK. */
function isCompatible(sample: string[], portal: string[]): boolean {
  if (sample.length === 0) return true;
  const set = new Set(portal.map((c) => c.trim().toLowerCase()));
  return sample.every((c) => set.has(c.trim().toLowerCase()));
}
function missingCols(sample: string[], portal: string[]): string[] {
  const set = new Set(portal.map((c) => c.trim().toLowerCase()));
  return sample.filter((c) => !set.has(c.trim().toLowerCase()));
}
