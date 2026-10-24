import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Database, FileCheck2, UploadCloud } from "lucide-react";
import { api } from "@/lib/api";
import { Card, Spinner, ErrorNote, Badge } from "@/components/ui";
import { WizardNav } from "@/components/wizard/WizardShell";
import { PortalSourceCard } from "@/components/wizard/steps/PortalSourceCard";
import { EXPECTED_SLOT, ExpectedResultUpload } from "@/components/wizard/steps/ExpectedResultUpload";
import type { SampleColumnsData } from "@/lib/types";
import type { TaughtRecording } from "@/components/wizard/wizardTypes";

/**
 * Bước 2 — Trợ lý đọc dữ liệu. Hai khối tách biệt (không khóa nhau):
 *  • Portal: mỗi cổng đã dạy → chạy thử TẢI VỀ thật + đọc cột + check tương thích + param.
 *  • Upload: các file user cung cấp → bảng cột + công thức (read-only).
 * Chặn "Tiếp tục" tới khi MỌI nguồn portal đã fetch xong + tương thích.
 */
interface SampleSlot {
  __slot__?: string;
  files?: SampleColumnsData[];
  columns?: string[];
}

export function Step2ReadData({
  sessionId,
  recordings,
  showMeEnabled = false,
  onReteach,
  onBack,
  onNext,
}: {
  sessionId: string;
  recordings: TaughtRecording[];
  /** Cờ `intake.from_example` của tenant (bản nháp v2) — bật thì cho nạp file kết quả mong đợi. */
  showMeEnabled?: boolean;
  /** Mở studio dạy lại một nguồn portal. Vắng ⇒ thẻ portal không hiện nút dạy lại. */
  onReteach?: (sourceKey: string) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["intake", sessionId],
    queryFn: () => api.getIntake(sessionId),
  });

  const [ready, setReady] = useState<Record<string, boolean>>({});

  const sampleColumns = (((data?.data as Record<string, unknown>) ?? {}).sample_columns ??
    {}) as Record<string, SampleSlot>;

  // Đầu vào = mọi slot trừ `expected` và trừ nguồn portal — CÙNG luật bước 3 dùng để gọi
  // describe/build (`sampleSlotSelection`). Trước đây chỉ lấy slot `upload_*`, nên file
  // nạp ở trang Dạy việc (slot = tên file) không hiện dù bước 3 vẫn dùng nó.
  const portalKeys = new Set(recordings.map((r) => r.sourceKey));
  const inputFiles = Object.entries(sampleColumns)
    .filter(([key, slot]) => key !== EXPECTED_SLOT && !portalKeys.has(key) && Array.isArray(slot.files))
    .flatMap(([, slot]) => slot.files ?? []);
  const expectedFiles = Object.entries(sampleColumns)
    .filter(([key, slot]) => key === EXPECTED_SLOT && Array.isArray(slot.files))
    .flatMap(([, slot]) => slot.files ?? []);

  const portalsReady = recordings.every((r) => ready[r.sourceKey] === true);

  return (
    <div>
      <div className="mb-5">
        <h2 className="text-xl font-semibold tracking-tight text-ink">Kiểm tra các nguồn dữ liệu</h2>
        <p className="mt-1 text-sm text-muted">Xác nhận dữ liệu nào được tự lấy và dữ liệu nào bạn cần cung cấp khi chạy.</p>
      </div>

      {/* Khối Portal */}
      <section className="mb-5 rounded-2xl border border-line bg-card-2/55 p-4 sm:p-5">
        <div className="mb-4 flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-status-info-bg text-status-info"><Database className="h-5 w-5" aria-hidden="true" /></div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold text-ink">Dữ liệu từ portal</h3>
              <Badge className="bg-status-info-bg text-status-info">Tự động lấy khi chạy</Badge>
            </div>
            <p className="mt-1 text-sm text-muted">Mỗi portal đã dạy là một nguồn dữ liệu riêng.</p>
          </div>
        </div>
        {recordings.length > 0 ? (
          <div className="flex flex-col gap-3">
            {recordings.map((r) => (
              <PortalSourceCard
                key={`${r.sourceKey}-${r.recordingId}`}
                sessionId={sessionId}
                rec={r}
                sampleColumns={sampleColumns[r.sourceKey]?.columns ?? []}
                onReteach={onReteach}
                onReady={(sk, ok) => setReady((m) => ({ ...m, [sk]: ok }))}
              />
            ))}
          </div>
        ) : <EmptySource text="Quy trình này không lấy dữ liệu từ portal." />}
      </section>

      {/* File đầu vào runtime */}
      <section className="mb-5 rounded-2xl border border-line bg-card-2/55 p-4 sm:p-5">
        <div className="mb-4 flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-status-warn-bg text-status-warn"><UploadCloud className="h-5 w-5" aria-hidden="true" /></div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold text-ink">Dữ liệu đầu vào</h3>
              <Badge className="bg-status-warn-bg text-status-warn">Tải lại mỗi ca làm</Badge>
            </div>
            <p className="mt-1 text-sm text-muted">Các file nghiệp vụ thay đổi theo từng ca làm của quy trình.</p>
          </div>
        </div>
        {isLoading && <Spinner label="Đang đọc dữ liệu…" />}
        {error && <ErrorNote message="Không đọc được dữ liệu mẫu." />}
        {!isLoading && !error && inputFiles.length === 0 && <EmptySource text="Không có file đầu vào cần tải lại." />}
        <div className="flex flex-col gap-4">
          {inputFiles.map((f, i) => (
            <FileColumns key={`${f.filename}-${i}`} file={f} />
          ))}
        </div>
      </section>

      {/* File kết quả mẫu */}
      <section className="rounded-2xl border border-line bg-card-2/55 p-4 sm:p-5">
        <div className="mb-4 flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-status-ok-bg text-status-ok"><FileCheck2 className="h-5 w-5" aria-hidden="true" /></div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold text-ink">Kết quả mong đợi</h3>
              <Badge className="bg-status-ok-bg text-status-ok">Mẫu đối chiếu</Badge>
            </div>
            <p className="mt-1 text-sm text-muted">Dùng để kiểm tra kết quả quy trình tạo ra, không phải file đầu vào.</p>
          </div>
        </div>
        {showMeEnabled && <ExpectedResultUpload sessionId={sessionId} hasFile={expectedFiles.length > 0} />}
        {isLoading && <Spinner label="Đang đọc kết quả mẫu…" />}
        {!isLoading && !error && expectedFiles.length === 0 && <EmptySource text="Chưa cung cấp file kết quả mong đợi." />}
        <div className="flex flex-col gap-4">
          {expectedFiles.map((f, i) => <FileColumns key={`${f.filename}-${i}`} file={f} />)}
        </div>
      </section>

      {recordings.length > 0 && !portalsReady && (
        <p className="mt-4 text-sm text-status-warn">
          Hãy chạy thử tải về cho mọi nguồn portal (và đảm bảo tương thích) trước khi tiếp tục.
        </p>
      )}

      <WizardNav onBack={onBack} onNext={onNext} nextDisabled={recordings.length > 0 && !portalsReady} />
    </div>
  );
}

function EmptySource({ text }: { text: string }) {
  return <div className="rounded-xl border border-dashed border-line bg-card px-4 py-3 text-sm text-muted">{text}</div>;
}

function FileColumns({ file }: { file: SampleColumnsData }) {
  const cols = file.columns ?? [];
  const row0 = file.row_sample?.[0] ?? {};
  const formulas = file.column_formulas ?? {};
  const meta = file.column_meta ?? {};

  return (
    <Card>
      <div className="mb-3 flex items-center gap-2">
        <Badge className="bg-line-soft text-muted">File</Badge>
        <span className="font-mono text-sm font-semibold text-ink">{file.filename}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-muted">
              <th className="border-b border-line py-2 pr-3">Cột</th>
              <th className="border-b border-line py-2 pr-3">Kiểu</th>
              <th className="border-b border-line py-2 pr-3">Dữ liệu mẫu</th>
              <th className="border-b border-line py-2">Công thức (Excel)</th>
            </tr>
          </thead>
          <tbody>
            {cols.map((c) => (
              <tr key={c}>
                <td className="border-b border-line-soft py-2 pr-3">
                  <code className="rounded bg-card-2 px-1.5 py-0.5 text-xs text-ink">{c}</code>
                </td>
                <td className="border-b border-line-soft py-2 pr-3 text-muted">
                  {inferType(row0[c], meta[c]?.is_datetime)}
                </td>
                <td className="border-b border-line-soft py-2 pr-3 tabular-nums text-ink">{fmtSample(row0[c])}</td>
                <td className="border-b border-line-soft py-2">
                  {formulas[c] ? (
                    <code className="rounded bg-card-2 px-1.5 py-0.5 text-xs text-accent">{formulas[c]}</code>
                  ) : (
                    <span className="text-muted">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {cols.length === 0 && <p className="mt-2 text-sm text-muted">Không đọc được cột nào từ file này.</p>}
    </Card>
  );
}

function inferType(sample: unknown, isDatetime?: boolean): string {
  if (isDatetime) return "Ngày giờ";
  if (typeof sample === "number") return "Số";
  if (typeof sample === "boolean") return "Đúng/Sai";
  if (typeof sample === "string" && sample.trim() !== "" && !Number.isNaN(Number(sample.replace(/[.,\s]/g, ""))))
    return "Số";
  return "Văn bản";
}

function fmtSample(v: unknown): string {
  if (v === null || v === undefined) return "—";
  return String(v);
}
