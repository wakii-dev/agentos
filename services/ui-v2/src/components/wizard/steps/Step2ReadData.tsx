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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  fileBadge: { id: "teach.step2-read-data.file-badge", defaultMessage: "File", description: "Nhãn nguồn dữ liệu là tệp tải lên" },
  title: { id: "teach.step2-read-data.title", defaultMessage: "Kiểm tra các nguồn dữ liệu", description: "Tiêu đề bước 2 của trình dạy việc" },
  intro: { id: "teach.step2-read-data.intro", defaultMessage: "Xác nhận dữ liệu nào được tự lấy và dữ liệu nào bạn cần cung cấp khi chạy.", description: "Mô tả bước 2" },
  portalTitle: { id: "teach.step2-read-data.portal-title", defaultMessage: "Dữ liệu từ portal", description: "Tiêu đề khối nguồn dữ liệu từ cổng web" },
  portalBadge: { id: "teach.step2-read-data.portal-badge", defaultMessage: "Tự động lấy khi chạy", description: "Huy hiệu: dữ liệu cổng lấy tự động mỗi ca làm" },
  portalHint: { id: "teach.step2-read-data.portal-hint", defaultMessage: "Mỗi portal đã dạy là một nguồn dữ liệu riêng.", description: "Giải thích khối nguồn cổng" },
  portalEmpty: { id: "teach.step2-read-data.portal-empty", defaultMessage: "Quy trình này không lấy dữ liệu từ portal.", description: "Khi quy trình không có nguồn cổng" },
  inputTitle: { id: "teach.step2-read-data.input-title", defaultMessage: "Dữ liệu đầu vào", description: "Tiêu đề khối file đầu vào" },
  inputBadge: { id: "teach.step2-read-data.input-badge", defaultMessage: "Tải lại mỗi ca làm", description: "Huy hiệu: file đầu vào cần tải lại mỗi ca làm" },
  inputHint: { id: "teach.step2-read-data.input-hint", defaultMessage: "Các file nghiệp vụ thay đổi theo từng ca làm của quy trình.", description: "Giải thích khối file đầu vào" },
  readingData: { id: "teach.step2-read-data.reading-data", defaultMessage: "Đang đọc dữ liệu…", description: "Spinner khi đọc dữ liệu mẫu" },
  readError: { id: "teach.step2-read-data.read-error", defaultMessage: "Không đọc được dữ liệu mẫu.", description: "Lỗi đọc dữ liệu mẫu" },
  inputEmpty: { id: "teach.step2-read-data.input-empty", defaultMessage: "Không có file đầu vào cần tải lại.", description: "Khi không có file đầu vào" },
  expectedTitle: { id: "teach.step2-read-data.expected-title", defaultMessage: "Kết quả mong đợi", description: "Tiêu đề khối file kết quả mong đợi" },
  expectedBadge: { id: "teach.step2-read-data.expected-badge", defaultMessage: "Mẫu đối chiếu", description: "Huy hiệu: file dùng để đối chiếu" },
  expectedHint: { id: "teach.step2-read-data.expected-hint", defaultMessage: "Dùng để kiểm tra kết quả quy trình tạo ra, không phải file đầu vào.", description: "Giải thích khối kết quả mong đợi" },
  readingExpected: { id: "teach.step2-read-data.reading-expected", defaultMessage: "Đang đọc kết quả mẫu…", description: "Spinner khi đọc file kết quả mẫu" },
  expectedEmpty: { id: "teach.step2-read-data.expected-empty", defaultMessage: "Chưa cung cấp file kết quả mong đợi.", description: "Khi chưa có file kết quả mong đợi" },
  portalsPending: { id: "teach.step2-read-data.portals-pending", defaultMessage: "Hãy chạy thử tải về cho mọi nguồn portal (và đảm bảo tương thích) trước khi tiếp tục.", description: "Lý do khoá nút Tiếp tục: nguồn cổng chưa chạy thử" },
  colName: { id: "teach.step2-read-data.col-name", defaultMessage: "Cột", description: "Tiêu đề cột bảng: tên cột" },
  colType: { id: "teach.step2-read-data.col-type", defaultMessage: "Kiểu", description: "Tiêu đề cột bảng: kiểu dữ liệu" },
  colSample: { id: "teach.step2-read-data.col-sample", defaultMessage: "Dữ liệu mẫu", description: "Tiêu đề cột bảng: giá trị mẫu" },
  colFormula: { id: "teach.step2-read-data.col-formula", defaultMessage: "Công thức (Excel)", description: "Tiêu đề cột bảng: công thức Excel" },
  noColumns: { id: "teach.step2-read-data.no-columns", defaultMessage: "Không đọc được cột nào từ file này.", description: "Khi file không có cột đọc được" },
  typeDatetime: { id: "teach.step2-read-data.type-datetime", defaultMessage: "Ngày giờ", description: "Kiểu dữ liệu: ngày giờ" },
  typeNumber: { id: "teach.step2-read-data.type-number", defaultMessage: "Số", description: "Kiểu dữ liệu: số" },
  typeBoolean: { id: "teach.step2-read-data.type-boolean", defaultMessage: "Đúng/Sai", description: "Kiểu dữ liệu: đúng/sai" },
  typeText: { id: "teach.step2-read-data.type-text", defaultMessage: "Văn bản", description: "Kiểu dữ liệu: văn bản" },
});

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
        <h2 className="text-xl font-semibold tracking-tight text-ink">{t(MSG.title)}</h2>
        <p className="mt-1 text-sm text-muted">{t(MSG.intro)}</p>
      </div>

      {/* Khối Portal */}
      <section className="mb-5 rounded-2xl border border-line bg-card-2/55 p-4 sm:p-5">
        <div className="mb-4 flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-status-info-bg text-status-info"><Database className="h-5 w-5" aria-hidden="true" /></div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold text-ink">{t(MSG.portalTitle)}</h3>
              <Badge className="bg-status-info-bg text-status-info">{t(MSG.portalBadge)}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted">{t(MSG.portalHint)}</p>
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
        ) : <EmptySource text={t(MSG.portalEmpty)} />}
      </section>

      {/* File đầu vào runtime */}
      <section className="mb-5 rounded-2xl border border-line bg-card-2/55 p-4 sm:p-5">
        <div className="mb-4 flex items-start gap-3">
          <div className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-status-warn-bg text-status-warn"><UploadCloud className="h-5 w-5" aria-hidden="true" /></div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="font-semibold text-ink">{t(MSG.inputTitle)}</h3>
              <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.inputBadge)}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted">{t(MSG.inputHint)}</p>
          </div>
        </div>
        {isLoading && <Spinner label={t(MSG.readingData)} />}
        {error && <ErrorNote message={t(MSG.readError)} />}
        {!isLoading && !error && inputFiles.length === 0 && <EmptySource text={t(MSG.inputEmpty)} />}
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
              <h3 className="font-semibold text-ink">{t(MSG.expectedTitle)}</h3>
              <Badge className="bg-status-ok-bg text-status-ok">{t(MSG.expectedBadge)}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted">{t(MSG.expectedHint)}</p>
          </div>
        </div>
        {showMeEnabled && <ExpectedResultUpload sessionId={sessionId} hasFile={expectedFiles.length > 0} />}
        {isLoading && <Spinner label={t(MSG.readingExpected)} />}
        {!isLoading && !error && expectedFiles.length === 0 && <EmptySource text={t(MSG.expectedEmpty)} />}
        <div className="flex flex-col gap-4">
          {expectedFiles.map((f, i) => <FileColumns key={`${f.filename}-${i}`} file={f} />)}
        </div>
      </section>

      {recordings.length > 0 && !portalsReady && (
        <p className="mt-4 text-sm text-status-warn">
          {t(MSG.portalsPending)}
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
        <Badge className="bg-line-soft text-muted">{t(MSG.fileBadge)}</Badge>
        <span className="font-mono text-sm font-semibold text-ink" data-i18n="user-content">{file.filename}</span>
      </div>
      <div className="scrollbar-ui overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-muted">
              <th className="border-b border-line py-2 pr-3">{t(MSG.colName)}</th>
              <th className="border-b border-line py-2 pr-3">{t(MSG.colType)}</th>
              <th className="border-b border-line py-2 pr-3">{t(MSG.colSample)}</th>
              <th className="border-b border-line py-2">{t(MSG.colFormula)}</th>
            </tr>
          </thead>
          <tbody data-i18n="user-content">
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
      {cols.length === 0 && <p className="mt-2 text-sm text-muted">{t(MSG.noColumns)}</p>}
    </Card>
  );
}

function inferType(sample: unknown, isDatetime?: boolean): string {
  if (isDatetime) return t(MSG.typeDatetime);
  if (typeof sample === "number") return t(MSG.typeNumber);
  if (typeof sample === "boolean") return t(MSG.typeBoolean);
  if (typeof sample === "string" && sample.trim() !== "" && !Number.isNaN(Number(sample.replace(/[.,\s]/g, ""))))
    return t(MSG.typeNumber);
  return t(MSG.typeText);
}

function fmtSample(v: unknown): string {
  if (v === null || v === undefined) return "—";
  return String(v);
}
