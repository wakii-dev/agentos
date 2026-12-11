/**
 * Thêm văn bản vào kho — **tệp tải lên** hoặc **liên kết QMS** (R-01, R-17; v2 R-28, R-31,
 * R-33, R-49; spec kb-upload-form-errors).
 *
 * v2:
 *  - **Bắt buộc** (R-28 + Autonomous Decision): mã văn bản, ngày hiệu lực (được chọn ngày quá
 *    khứ), danh mục nghiệp vụ (R-25 — phòng ban sở hữu), phạm vi áp dụng. FE kiểm CẢ form một
 *    lượt (`uploadFieldErrors`), hiện lỗi dưới từng ô và focus ô lỗi đầu; server kiểm lại (422
 *    `DOC_CODE_REQUIRED` / `EFFECTIVE_FROM_REQUIRED`, `message_vi` hiện nguyên văn).
 *  - **Kiểm trùng trước khi tải** (`useDocDuplicateGate`, SHA-256 ở trình duyệt).
 *  - **Liên kết QMS** đọc nội dung MỘT lần; không đọc được ⇒ 422 `QMS_UNREADABLE` (không lưu
 *    gì) — hiện `message_vi` + `reason_text` của server. Không còn "chỉ lưu liên kết".
 *  - Lỗi server theo nguyên nhân (`uploadProblem`): `fields` gắn vào ô, câu còn lại ở `ErrorNote`.
 *  - Tải lên được nhận ⇒ reset cả form (trừ lựa chọn nguồn): không để văn bản sau mang dữ liệu
 *    của văn bản trước.
 *  - #3123: biểu mẫu nằm trong hộp thoại mở bằng nút "Thêm văn bản". Được nhận ⇒ đóng, kết quả
 *    nạp hiện trên trang. Đóng khi đang nhập dở ⇒ hỏi lại ở chân hộp thoại; bỏ ⇒ reset form.
 *
 * `POST /kb/documents` và `POST /kb/documents/link` trả `{document_id: null, job_id}` — dòng văn
 * bản tạo TRONG activity ⇒ poll `GET /kb/jobs/{job_id}` tới kết cục rồi làm tươi danh sách.
 * Danh mục gửi kèm upload được server ghi lên job và đặt vào dòng lúc tạo (S11 F-3) — không
 * còn PATCH bước 2. Danh sách danh mục do trang mẹ lọc theo phòng ban người xem có cấp (R-4).
 * Văn bản thay thế chỉ có ở đường tệp (endpoint link không nhận `supersedes_id`).
 */
import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import type { KbAudienceEntry, KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentLinkResult } from "@/lib/kbDocTypes";
import {
  UPLOAD_FIELD_ORDER, uploadFieldErrors, uploadProblem,
  type UploadField, type UploadFieldErrors,
} from "@/lib/kbDocLabels";
import { Button, ErrorNote, Field, TextInput, fieldErrorProps } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { AUDIENCE_ALL, AudienceEditor } from "@/components/kb/AudienceEditor";
import { DocumentIngestOutcome } from "@/components/kb/DocumentIngestOutcome";
import { DocReplacementPicker } from "@/components/kb/DocReplacementPicker";
import { DocumentSourceFields, type KbDocSource } from "@/components/kb/DocumentSourceFields";
import { DocDuplicateNotice, useDocDuplicateGate } from "@/components/kb/DocUploadDuplicates";
import { DocUploadDialogFooter } from "@/components/kb/DocUploadDialogFooter";
import { ScopeMultiSelect } from "@/components/kb/ScopeMultiSelect";
import { UploadCategoryPicker } from "@/components/kb/UploadCategoryPicker";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  linkError: { id: "kb.document-upload-form.link-error", defaultMessage: "Không tạo được văn bản từ liên kết — vui lòng thử lại.", description: "Lỗi" },
  title: { id: "kb.document-upload-form.title", defaultMessage: "Thêm văn bản", description: "Tiêu đề" },
  docTitle: { id: "kb.document-upload-form.doc-title", defaultMessage: "Tiêu đề", description: "Nhãn" },
  docTitleHint: { id: "kb.document-upload-form.doc-title-hint", defaultMessage: "Để trống sẽ dùng tên tệp hoặc tên suy từ liên kết.", description: "Gợi ý" },
  code: { id: "kb.document-upload-form.code", defaultMessage: "Mã văn bản *", description: "Nhãn" },
  codeHint: { id: "kb.document-upload-form.code-hint", defaultMessage: "Bắt buộc. Ví dụ: QĐ-2026-015. Trùng mã với văn bản đang mở thì hệ thống gợi ý dùng văn bản mới này để thay văn bản cũ.", description: "Gợi ý" },
  from: { id: "kb.document-upload-form.from", defaultMessage: "Hiệu lực từ *", description: "Nhãn" },
  fromHint: { id: "kb.document-upload-form.from-hint", defaultMessage: "Bắt buộc. Được chọn ngày quá khứ, hôm nay hoặc tương lai.", description: "Gợi ý" },
  to: { id: "kb.document-upload-form.to", defaultMessage: "Hết hiệu lực", description: "Nhãn" },
  toHint: { id: "kb.document-upload-form.to-hint", defaultMessage: "Để trống nếu còn hiệu lực vô hạn. Nếu có: phải sau hôm nay và sau ngày hiệu lực.", description: "Gợi ý" },
  owner: { id: "kb.document-upload-form.owner", defaultMessage: "Đầu mối liên hệ", description: "Nhãn" },
  ownerHint: { id: "kb.document-upload-form.owner-hint", defaultMessage: "Hiện trong lời từ chối khi thiếu căn cứ.", description: "Gợi ý" },
});

const POLL_MS = 2000;

/** Id phần tử nhận focus cho từng ô lỗi (thứ tự: `UPLOAD_FIELD_ORDER`). */
const FOCUS_ID: Record<UploadField, string> = {
  file: "kb-file", url: "kb-url", docCode: "kb-doc-code", effectiveFrom: "kb-eff-from",
  effectiveTo: "kb-eff-to", category: "kb-category", scopes: "kb-scopes", audience: "kb-audience",
};

export function DocumentUploadForm({ scopes, categories = [], onIngested }: {
  scopes: KbScope[];
  /** Danh mục nghiệp vụ đang hoạt động mà người xem được tải vào (R-4, trang mẹ lọc). */
  categories?: KbCategory[];
  onIngested: () => void;
}) {
  const [source, setSource] = useState<KbDocSource>("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [docCode, setDocCode] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [effectiveTo, setEffectiveTo] = useState("");
  const [scopeIds, setScopeIds] = useState<number[]>([]);
  const [audience, setAudience] = useState<KbAudienceEntry[]>(AUDIENCE_ALL);
  const [ownerContact, setOwnerContact] = useState("");
  const [supersedes, setSupersedes] = useState<{ id: string; label?: string }>({ id: "" });
  const [categoryId, setCategoryId] = useState("");
  const [fieldErrors, setFieldErrors] = useState<UploadFieldErrors>({});
  /**
   * Đổi sau mỗi lần tải lên được nhận: dựng lại các ô có state riêng — `input type=file` (không
   * xoá được bằng state), thẻ đề xuất danh mục AI, ô tìm văn bản bị thay.
   */
  const [resetKey, setResetKey] = useState(0);
  const [jobId, setJobId] = useState<string | null>(null);
  const [linkResult, setLinkResult] = useState<KbDocumentLinkResult | null>(null);
  const [open, setOpen] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const formId = useId();
  const formRef = useRef<HTMLFormElement>(null);
  const dup = useDocDuplicateGate();
  const { reset: resetDup } = dup;

  // Đổi thứ được kiểm trùng ⇒ kết quả kiểm cũ (và lựa chọn "vẫn tải lên") không còn đúng.
  useEffect(() => {
    resetDup();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ phản ứng với dữ liệu kiểm trùng
  }, [source, file, url, docCode, categoryId]);

  const job = useQuery({
    queryKey: ["kb", "job", jobId],
    queryFn: () => kbApi.getJob(jobId as string),
    enabled: !!jobId,
    refetchInterval: (query) => (query.state.data?.status === "processing" ? POLL_MS : false),
  });

  const jobStatus = job.data?.status;
  useEffect(() => {
    if (!jobId || !jobStatus || jobStatus === "processing") return;
    onIngested();
  }, [jobId, jobStatus, onIngested]);

  /** Xoá lỗi của các ô vừa được người dùng sửa; ô khác giữ nguyên. */
  const clear = (...keys: UploadField[]) => setFieldErrors((prev) => {
    if (!keys.some((k) => k in prev)) return prev;
    const next = { ...prev };
    keys.forEach((k) => delete next[k]);
    return next;
  });

  /** Về trạng thái ban đầu (R-5), trừ lựa chọn nguồn; hộp thoại đóng. */
  const resetForm = () => {
    setOpen(false);
    setConfirmClose(false);
    setFile(null);
    setUrl("");
    setTitle("");
    setDocCode("");
    setEffectiveFrom("");
    setEffectiveTo("");
    setOwnerContact("");
    setSupersedes({ id: "" });
    setCategoryId("");
    setScopeIds([]);
    setAudience(AUDIENCE_ALL);
    setFieldErrors({});
    setResetKey((k) => k + 1);
    resetDup();
  };

  /** Tải lên được nhận ⇒ reset + đóng; kết quả nạp hiện trên trang. */
  const accepted = (nextJob: string | null, link: KbDocumentLinkResult | null) => {
    setJobId(nextJob);
    setLinkResult(link);
    resetForm();
  };

  const onError = (err: unknown) => setFieldErrors((prev) => ({ ...prev, ...uploadProblem(err).fields }));

  const upload = useMutation({
    mutationFn: () => kbApi.uploadDocument({
      file: file as File, title, doc_code: docCode.trim(),
      effective_from: effectiveFrom, effective_to: effectiveTo,
      scope_ids: scopeIds, audience, owner_contact: ownerContact,
      supersedes_id: supersedes.id, category_id: categoryId,
    }),
    onSuccess: (out) => accepted(out.job_id, null),
    onError,
  });

  const createFromLink = useMutation({
    mutationFn: () => kbApi.createDocumentFromLink({
      url: url.trim(), mode: "auto", title, doc_code: docCode.trim(),
      effective_from: effectiveFrom, effective_to: effectiveTo || null,
      scope_ids: scopeIds, audience, owner_contact: ownerContact || null,
      category_id: Number(categoryId),
    }),
    onSuccess: (result) => accepted(result.job_id, result),
    onError,
  });
  const [{ reset: resetUpload }, { reset: resetLink }] = [upload, createFromLink];

  /** Đổi nguồn (R-4): bỏ lỗi ô nguồn cũ + lỗi server của lần gửi trước; lỗi ô chung giữ nguyên. */
  const onSource = (next: KbDocSource) => {
    setSource(next);
    clear("file", "url");
    resetUpload();
    resetLink();
  };

  const submit = async () => {
    resetUpload();
    resetLink();
    const errors = uploadFieldErrors({
      source, docCode, effectiveFrom, effectiveTo, categoryId, scopeCount: scopeIds.length, audience,
      hasSource: source === "file" ? !!file : /^https?:\/\/\S+$/i.test(url.trim()),
    });
    setFieldErrors(errors);
    const first = UPLOAD_FIELD_ORDER.find((k) => errors[k]);
    if (first) {
      formRef.current?.querySelector<HTMLElement>(`#${FOCUS_ID[first]}`)?.focus();
      return;
    }
    const ok = await dup.passes({
      categoryId, docCode, file: source === "file" ? file : null, replacingId: supersedes.id,
    });
    if (!ok) return;
    if (source === "link") createFromLink.mutate();
    else upload.mutate();
  };

  const pending = upload.isPending || createFromLink.isPending || dup.checking;
  const dirty = !!(file || url || title || docCode || effectiveFrom || effectiveTo || ownerContact
    || categoryId || supersedes.id || scopeIds.length || audience !== AUDIENCE_ALL);
  const discard = () => { resetUpload(); resetLink(); resetForm(); };
  const keep = () => { setConfirmClose(false); formRef.current?.focus(); }; // nút vừa bấm biến mất ⇒ focus về form
  /** Esc / × / bấm ra ngoài / Huỷ: đang gửi ⇒ bỏ qua; đang hỏi ⇒ ở lại; nhập dở ⇒ hỏi; còn lại ⇒ đóng. */
  const requestClose = () => {
    if (pending) return;
    if (confirmClose) keep();
    else if (dirty) setConfirmClose(true);
    else discard();
  };
  const uploadMessage = upload.isError ? uploadProblem(upload.error).message : "";
  const linkMessage = createFromLink.isError ? uploadProblem(createFromLink.error, t(MSG.linkError)).message : "";
  const err = (k: UploadField) => fieldErrorProps(FOCUS_ID[k], fieldErrors[k]);

  return (
    <>
      <Button className="ml-auto" onClick={() => setOpen(true)}>
        <Plus className="h-4 w-4" aria-hidden="true" /> {t(MSG.title)}
      </Button>
      {(jobId || linkResult) && (
        <div className="w-full"><DocumentIngestOutcome job={jobId ? job.data : undefined} link={linkResult} /></div>
      )}
      <Modal open={open} size="lg" onClose={requestClose} title={t(MSG.title)}
        footer={(
          <DocUploadDialogFooter formId={formId} pending={pending} confirming={confirmClose}
            source={source} checking={dup.checking}
            onCancel={requestClose} onKeep={keep} onDiscard={discard} />
        )}>
      <form id={formId} ref={formRef} tabIndex={-1} className="flex flex-col gap-4 focus:outline-none"
        onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <DocumentSourceFields key={`source-${resetKey}`} source={source} onSource={onSource}
          onFile={(f) => { setFile(f); clear("file"); }}
          url={url} onUrl={(v) => { setUrl(v); clear("url"); }}
          fileError={fieldErrors.file} urlError={fieldErrors.url} />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t(MSG.docTitle)} id="kb-title" hint={t(MSG.docTitleHint)}>
            <TextInput id="kb-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={t(MSG.code)} id="kb-doc-code" hint={t(MSG.codeHint)} error={fieldErrors.docCode}>
            <TextInput id="kb-doc-code" value={docCode} aria-required="true" {...err("docCode")}
              onChange={(e) => { setDocCode(e.target.value); clear("docCode"); }} />
          </Field>
          <Field label={t(MSG.from)} id="kb-eff-from" hint={t(MSG.fromHint)} error={fieldErrors.effectiveFrom}>
            <TextInput id="kb-eff-from" type="date" value={effectiveFrom} aria-required="true"
              {...err("effectiveFrom")}
              onChange={(e) => { setEffectiveFrom(e.target.value); clear("effectiveFrom", "effectiveTo"); }} />
          </Field>
          <Field label={t(MSG.to)} id="kb-eff-to" hint={t(MSG.toHint)} error={fieldErrors.effectiveTo}>
            <TextInput id="kb-eff-to" type="date" value={effectiveTo} {...err("effectiveTo")}
              onChange={(e) => { setEffectiveTo(e.target.value); clear("effectiveTo"); }} />
          </Field>
          <Field label={t(MSG.owner)} id="kb-owner" hint={t(MSG.ownerHint)}>
            <TextInput id="kb-owner" value={ownerContact} onChange={(e) => setOwnerContact(e.target.value)} />
          </Field>
          <UploadCategoryPicker key={`category-${resetKey}`} title={title} categories={categories} categoryId={categoryId}
            error={fieldErrors.category}
            onCategoryId={(v) => { setCategoryId(v); clear("category"); }} />
        </div>

        {/* UC8: chọn văn bản cũ bằng tìm kiếm; Cấp 2 xác nhận sau. Chỉ đường tệp. */}
        {source === "file" && (
          <DocReplacementPicker key={`replaces-${resetKey}`} value={supersedes.id} label={supersedes.label}
            onChange={(id, label) => setSupersedes({ id, label })} />
        )}

        <ScopeMultiSelect scopes={scopes} value={scopeIds} error={fieldErrors.scopes}
          onChange={(ids) => { setScopeIds(ids); clear("scopes"); }} />
        {/* Lỗi quyền xem nằm ngay dưới khối; `AudienceEditor` thuộc spec kb-audience-directory-picker. */}
        <div id="kb-audience" tabIndex={-1} className="flex flex-col gap-2 focus:outline-none">
          <AudienceEditor value={audience} onChange={(rows) => { setAudience(rows); clear("audience"); }} />
          {fieldErrors.audience && <ErrorNote message={fieldErrors.audience} />}
        </div>

        {uploadMessage && <ErrorNote message={uploadMessage} />}
        {linkMessage && <ErrorNote message={linkMessage} />}
        <DocDuplicateNotice found={dup.found} ack={dup.ack} onAck={dup.setAck} error={dup.error}
          onReplace={source === "file"
            ? (d) => {
              setSupersedes({ id: String(d.document_id), label: `${d.display_code ?? `#${d.document_id}`} · ${d.title}` });
              resetDup();
            }
            : undefined} />
      </form>
      </Modal>
    </>
  );
}
