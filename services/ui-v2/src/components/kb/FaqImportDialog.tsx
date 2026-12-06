/**
 * Nhập FAQ hàng loạt từ tệp `.xlsx` / `.csv` cho MỘT văn bản (spec kb-faq-excel-import R-1, R-9).
 *
 * Mẫu `DictionaryImportDialog`: chọn văn bản → tải tệp mẫu → chọn tệp → **Xem trước** gọi
 * `importFaq(dryRun=true)` (thuần đọc, dòng lỗi lên đầu) → **Xác nhận nhập n dòng** gọi lại với
 * `dryRun=false` (một transaction). FAQ nhập luôn vào Chờ duyệt, kể cả với Cấp 2 (OQ-1); server
 * là chốt quyền và trạng thái văn bản (403 / 409 hiện nguyên văn). Văn bản chọn được theo
 * cùng luật BR-18 với `FaqAddDialog` (`allowed_actions` có `add_faq`).
 */
import { useEffect, useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { SearchBox } from "@/components/SearchBox";
import { kbApi } from "@/lib/kbApi";
import { saveExportFile } from "@/lib/fileDownload";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { kbFaqImportApi, type KbFaqImportResult } from "@/lib/kbFaqImportApi";
import { Button, ErrorNote, Field } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { isAddEligible } from "@/components/kb/FaqAddDialog";
import { FaqImportPreview, importErrorText } from "@/components/kb/FaqImportPreview";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "kb.faq-import-dialog.title", defaultMessage: "Nhập FAQ từ tệp", description: "Tiêu đề hộp thoại nhập FAQ từ tệp" },
  close: { id: "kb.faq-import-dialog.close", defaultMessage: "Đóng", description: "Nút đóng" },
  cancel: { id: "kb.faq-import-dialog.cancel", defaultMessage: "Huỷ", description: "Nút huỷ" },
  intro: { id: "kb.faq-import-dialog.intro", defaultMessage: "Nhập nhiều FAQ cho một văn bản từ tệp Excel hoặc CSV. Mọi FAQ nhập từ tệp vào Chờ duyệt, kể cả khi bạn là Trưởng bộ phận.", description: "Giải thích luồng nhập FAQ từ tệp" },
  search: { id: "kb.faq-import-dialog.search", defaultMessage: "Tìm văn bản gốc", description: "Nhãn ô tìm văn bản" },
  searchPh: { id: "kb.faq-import-dialog.search-ph", defaultMessage: "Gõ mã hoặc tên văn bản", description: "Placeholder ô tìm văn bản" },
  doc: { id: "kb.faq-import-dialog.doc", defaultMessage: "Văn bản gốc", description: "Nhãn ô chọn văn bản" },
  docHint: { id: "kb.faq-import-dialog.doc-hint", defaultMessage: "Chỉ hiện văn bản Chờ hiệu lực / Hiệu lực đã xử lý xong.", description: "Gợi ý ô chọn văn bản" },
  pick: { id: "kb.faq-import-dialog.pick", defaultMessage: "— Chọn văn bản —", description: "Lựa chọn rỗng" },
  docN: { id: "kb.faq-import-dialog.doc-n", defaultMessage: "Văn bản #{id}", description: "Tên thay thế văn bản; {id} = số" },
  serving: { id: "kb.faq-import-dialog.serving", defaultMessage: " (đang tra cứu)", description: "Hậu tố văn bản đang dùng để trả lời (giữ dấu cách đầu)" },
  template: { id: "kb.faq-import-dialog.template", defaultMessage: "Tải tệp mẫu", description: "Nút tải tệp Excel mẫu" },
  templateError: { id: "kb.faq-import-dialog.template-error", defaultMessage: "Không tải được tệp mẫu — vui lòng thử lại.", description: "Lỗi tải tệp mẫu" },
  file: { id: "kb.faq-import-dialog.file", defaultMessage: "Tệp FAQ (.xlsx hoặc .csv)", description: "Nhãn ô chọn tệp" },
  format: { id: "kb.faq-import-dialog.format", defaultMessage: "Cột: Câu hỏi*, Đáp án*, Mục nguồn, Cách hỏi khác. Để trống Mục nguồn thì đáp án được kiểm với toàn văn bản. Tối đa 300 dòng, 2 MiB.", description: "Hướng dẫn định dạng tệp" },
  reading: { id: "kb.faq-import-dialog.reading", defaultMessage: "Đang đọc tệp…", description: "Đang xem trước" },
  preview: { id: "kb.faq-import-dialog.preview", defaultMessage: "Xem trước", description: "Nút xem trước" },
  importing: { id: "kb.faq-import-dialog.importing", defaultMessage: "Đang nhập…", description: "Đang nhập" },
  confirm: { id: "kb.faq-import-dialog.confirm", defaultMessage: "Xác nhận nhập {n} dòng", description: "Nút xác nhận nhập; {n} = số dòng sẽ nhập" },
  planSummary: { id: "kb.faq-import-dialog.plan-summary", defaultMessage: "{total} dòng: {new} nhập · {skip} bỏ qua · {error} lỗi.", description: "Tóm tắt xem trước; các {…} là số dòng theo kết quả" },
  nothing: { id: "kb.faq-import-dialog.nothing", defaultMessage: "Không có dòng nào để nhập: tệp chỉ gồm dòng bỏ qua hoặc lỗi.", description: "Không có dòng nào nhập được" },
  done: { id: "kb.faq-import-dialog.done", defaultMessage: "Đã nhập {n} FAQ vào Chờ duyệt.", description: "Kết quả nhập; {n} = số FAQ đã tạo" },
  doneNearDup: { id: "kb.faq-import-dialog.done-near-dup", defaultMessage: "{n} FAQ nghi trùng với FAQ đã có. Xem lại ở danh sách.", description: "Cảnh báo sau nhập; {n} = số FAQ nghi trùng" },
});

const FIELD_CLS =
  "w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink " +
  "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";
const ACCEPT = ".xlsx,.csv";
const DEBOUNCE_MS = 300;

const docLine = (d: KbLifecycleDocument) =>
  [d.display_code || d.doc_code, d.title].filter(Boolean).join(" · ") + (d.serving ? t(MSG.serving) : "");

export function FaqImportDialog({ defaultDocumentId, onClose, onImported }: {
  /** Văn bản đặt sẵn khi mở từ nút trên dòng nhóm. */
  defaultDocumentId?: number | null;
  onClose: () => void;
  /** Gọi sau khi ghi xong để làm tươi danh sách FAQ. */
  onImported: () => void;
}) {
  const docId = useId();
  const fileId = useId();
  const [term, setTerm] = useState("");
  const [debounced, setDebounced] = useState("");
  const [documentId, setDocumentId] = useState(defaultDocumentId ? String(defaultDocumentId) : "");
  const [file, setFile] = useState<File | null>(null);
  const [plan, setPlan] = useState<KbFaqImportResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(term.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [term]);

  const docs = useQuery({
    queryKey: ["kb", "documents", "faq-import", debounced],
    queryFn: () => kbApi.listDocuments({ status: "ready", q: debounced || undefined, limit: 50 }),
  });
  const eligible = (docs.data?.documents ?? []).filter(isAddEligible);
  const picked = eligible.find((d) => String(d.id) === documentId);

  const run = useMutation({
    mutationFn: (dryRun: boolean) =>
      kbFaqImportApi.importFaq({ documentId: Number(documentId), file: file as File, dryRun }),
    onMutate: () => setError(""),
    onSuccess: (result) => {
      setPlan(result);
      if (!result.dry_run) onImported();
    },
    onError: (err) => setError(importErrorText(err)),
  });
  const template = useMutation({
    mutationFn: async () => saveExportFile(await kbFaqImportApi.downloadImportTemplate()),
    onMutate: () => setError(""),
    onError: () => setError(t(MSG.templateError)),
  });

  const applied = plan?.applied ?? null;
  const writable = plan?.summary.new ?? 0;
  const nearDup = (plan?.rows ?? []).filter((r) => r.warnings.includes("near_duplicate")).length;
  const reset = () => { setPlan(null); setError(""); };

  return (
    <Modal open size="lg" onClose={onClose} title={t(MSG.title)}
      footer={applied ? <Button onClick={onClose}>{t(MSG.close)}</Button> : (
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          {plan == null ? (
            <Button disabled={!file || !/^\d+$/.test(documentId) || run.isPending} onClick={() => run.mutate(true)}>
              {run.isPending ? t(MSG.reading) : t(MSG.preview)}
            </Button>
          ) : (
            <Button disabled={writable === 0 || run.isPending} onClick={() => run.mutate(false)}>
              {run.isPending ? t(MSG.importing) : t(MSG.confirm, { n: writable })}
            </Button>
          )}
        </>
      )}>
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="text-xs text-muted">{t(MSG.intro)}</p>
        <SearchBox label={t(MSG.search)} value={term} onChange={setTerm} placeholder={t(MSG.searchPh)} />
        <Field id={docId} label={t(MSG.doc)} hint={t(MSG.docHint)}>
          <select id={docId} className={FIELD_CLS} value={documentId}
            onChange={(e) => { setDocumentId(e.target.value); reset(); }}>
            <option value="">{t(MSG.pick)}</option>
            {documentId && !picked && <option value={documentId}>{t(MSG.docN, { id: documentId })}</option>}
            {eligible.map((d) => <option key={d.id} value={String(d.id)} data-i18n="user-content">{docLine(d)}</option>)}
          </select>
        </Field>

        <div className="flex flex-col gap-1">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={fileId} className="text-xs font-medium text-ink">{t(MSG.file)}</label>
            <Button variant="ghost" className="px-2 py-1 text-xs" disabled={template.isPending}
              onClick={() => template.mutate()}>
              {t(MSG.template)}
            </Button>
          </div>
          <input id={fileId} type="file" accept={ACCEPT}
            onChange={(e) => { setFile(e.target.files?.[0] ?? null); reset(); }}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
          <p className="text-xs text-muted">{t(MSG.format)}</p>
        </div>

        {error && <ErrorNote message={error} />}

        {applied && (
          <div className="rounded-xl bg-status-ok-bg px-3 py-2 text-status-ok" role="status">
            <p className="font-semibold">{t(MSG.done, { n: applied.created })}</p>
            {nearDup > 0 && <p className="mt-1 text-xs text-status-warn">{t(MSG.doneNearDup, { n: nearDup })}</p>}
          </div>
        )}

        {plan && !applied && (
          <p className="rounded-xl bg-card-2 px-3 py-2">
            <span className="font-semibold" data-i18n="user-content">{plan.filename}</span> · {t(MSG.planSummary, {
              total: plan.summary.total, new: plan.summary.new, skip: plan.summary.skip, error: plan.summary.error,
            })}
          </p>
        )}

        {plan && <FaqImportPreview rows={plan.rows} />}

        {plan && writable === 0 && !applied && <p className="text-xs text-muted">{t(MSG.nothing)}</p>}
      </div>
    </Modal>
  );
}
