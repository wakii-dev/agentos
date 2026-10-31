import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Card, Button, Badge, Spinner, ErrorNote, TextInput } from "@/components/ui";
import { RecordingDatePrompt } from "@/components/wizard/RecordingDatePrompt";
import type { RecordingParam, RecordingParamMode, SampleColumnsData, TestRunStatus } from "@/lib/types";
import type { TaughtRecording } from "@/components/wizard/wizardTypes";
import { t, tNode } from "@/lib/i18n";
import { PORTAL_SOURCE_MSG as MSG } from "@/components/wizard/steps/PortalSourceCard.messages";

const RUNTIME_RE = /\{\{runtime\.([^}]+)\}\}/g;
const RELATIVE_OPTS = ["today", "d-1", "mtd", "wtd", "last_month"] as const;
const POLL_MS = 3000;
const POLL_MAX = 20 * 60 * 1000; // step-2 fetch: chờ tối đa 20 phút
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/** Trích key tham số động ({{runtime.X}}) từ các bước ghi. */
function extractParamKeys(steps: { value?: string | null; url?: string }[]): string[] {
  const keys = new Set<string>();
  for (const s of steps) {
    for (const text of [s.value, s.url]) {
      if (!text) continue;
      RUNTIME_RE.lastIndex = 0;
      let m: RegExpExecArray | null;
      while ((m = RUNTIME_RE.exec(text))) keys.add(m[1].trim());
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
          if (Date.now() > deadline) throw new Error(t(MSG.timeout));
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
        <Badge className="bg-status-info-bg text-status-info">{t(MSG.portalBadge)}</Badge>
        <span className="font-medium text-ink" data-i18n="user-content">{rec.name}</span>
      </div>

      {detail.isLoading && <Spinner label={t(MSG.reading)} />}
      {detail.error && <ErrorNote message={t(MSG.readError)} />}

      {/* Tham số động: cấu hình cách nhập (C7) + giá trị để chạy thử */}
      {paramKeys.length > 0 && (
        <div className="mb-4 rounded-xl bg-card-2 p-3">
          <div className="mb-2 text-sm font-semibold text-ink">{t(MSG.params)}</div>
          <div className="flex flex-col gap-3">
            {paramKeys.map((k) => {
              const p = paramOf(k);
              return (
                <div key={k} className="flex flex-wrap items-end gap-2">
                  <code className="rounded bg-card px-1.5 py-0.5 text-xs text-ink">{k}</code>
                  <select
                    aria-label={t(MSG.modeFor, { key: k })}
                    value={p.mode}
                    onChange={(e) => setModes((m) => ({ ...m, [k]: { key: k, mode: e.target.value as RecordingParamMode } }))}
                    className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                  >
                    <option value="runtime">{t(MSG.modeRuntime)}</option>
                    <option value="fixed">{t(MSG.modeFixed)}</option>
                    <option value="relative">{t(MSG.modeRelative)}</option>
                  </select>
                  {p.mode === "fixed" && (
                    <TextInput
                      className="w-40" aria-label={t(MSG.fixedFor, { key: k })}
                      value={p.value ?? ""}
                      onChange={(e) => setModes((m) => ({ ...m, [k]: { key: k, mode: "fixed", value: e.target.value } }))}
                      placeholder={t(MSG.fixedPlaceholder)}
                    />
                  )}
                  {p.mode === "relative" && (
                    <select
                      aria-label={t(MSG.relativeFor, { key: k })}
                      value={p.relative ?? "mtd"}
                      onChange={(e) => setModes((m) => ({ ...m, [k]: { key: k, mode: "relative", relative: e.target.value } }))}
                      className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                    >
                      {RELATIVE_OPTS.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  )}
                  <TextInput
                    className="w-40" aria-label={t(MSG.testFor, { key: k })}
                    value={testVals[k] ?? ""}
                    onChange={(e) => setTestVals((v) => ({ ...v, [k]: e.target.value }))}
                    placeholder={t(MSG.testPlaceholder)}
                  />
                </div>
              );
            })}
          </div>
          <div className="mt-3">
            <Button variant="ghost" disabled={saveParams.isPending} onClick={() => saveParams.mutate()}>
              {t(saveParams.isPending ? MSG.saving : saveParams.isSuccess ? MSG.saved : MSG.save)}
            </Button>
          </div>
        </div>
      )}

      {/* Chạy thử tải về thật */}
      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={fetchNow.isPending} onClick={() => fetchNow.mutate()}>
          {t(fetchNow.isPending ? MSG.fetching : cols ? MSG.refetch : MSG.fetch)}
        </Button>
        {onReteach && (
          <Button variant="ghost" disabled={fetchNow.isPending} onClick={() => onReteach(rec.sourceKey)}>
            {t(MSG.reteach)}
          </Button>
        )}
        {fetchNow.isPending && <Spinner label={t(MSG.loggingIn)} />}
      </div>
      {fetchNow.isError && (
        <div className="mt-3 rounded-xl bg-status-err-bg px-4 py-3 text-sm text-status-err">
          <div className="font-medium">
            {onReteach ? tNode(MSG.failReteach, { b: (chunks) => <b>{chunks}</b> }) : t(MSG.failRetry)}
          </div>
          <details className="mt-1 text-xs opacity-80">
            <summary className="cursor-pointer">{t(MSG.techDetail)}</summary>
            <div className="mt-1 break-words">{(fetchNow.error as Error).message}</div>
          </details>
        </div>
      )}

      {/* Kết quả cột + tương thích */}
      {cols && (
        <div className="mt-4">
          {compatible ? (
            <div className="rounded-xl bg-status-ok-bg px-4 py-3 text-sm font-medium text-status-ok">
              {t(MSG.compatible)}
            </div>
          ) : (
            <div className="rounded-xl bg-status-err-bg px-4 py-3 text-sm font-medium text-status-err">
              {t(MSG.incompatible, { missing: missingCols(sampleColumns, cols).join(", ") || "—" })}
            </div>
          )}
          <div className="mt-2 flex flex-wrap gap-2" data-i18n="user-content">
            {cols.map((c) => <Badge wrap key={c} className="bg-line-soft text-muted">{c}</Badge>)}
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
