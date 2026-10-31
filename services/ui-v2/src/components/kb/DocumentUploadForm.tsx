/**
 * Thêm văn bản vào kho — **tệp tải lên** hoặc **liên kết QMS** (R-01, R-17; v2 R-28, R-31,
 * R-33, R-49).
 *
 * v2:
 *  - **Bắt buộc** (R-28 + Autonomous Decision): mã văn bản, ngày hiệu lực (được chọn ngày quá
 *    khứ), danh mục nghiệp vụ (R-25 — phòng ban sở hữu), phạm vi áp dụng. FE báo sớm; server
 *    kiểm lại (422 `DOC_CODE_REQUIRED` / `EFFECTIVE_FROM_REQUIRED`, `message_vi` hiện nguyên văn).
 *  - **Kiểm trùng trước khi tải** (`useDocDuplicateGate`, SHA-256 ở trình duyệt).
 *  - **Liên kết QMS** đọc nội dung MỘT lần; không đọc được ⇒ 422 `QMS_UNREADABLE` (không lưu
 *    gì) — hiện `message_vi` + `reason_text` của server. Không còn "chỉ lưu liên kết".
 *
 * `POST /kb/documents` và `POST /kb/documents/link` trả `{document_id: null, job_id}` — dòng văn
 * bản tạo TRONG activity ⇒ poll `GET /kb/jobs/{job_id}` tới kết cục rồi làm tươi danh sách.
 * Danh mục gửi kèm upload được server ghi lên job và đặt vào dòng lúc tạo (S11 F-3) — không
 * còn PATCH bước 2. Danh sách danh mục do trang mẹ lọc theo phòng ban người xem có cấp (R-4).
 * Văn bản thay thế chỉ có ở đường tệp (endpoint link không nhận `supersedes_id`).
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link2, UploadCloud } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { linkUnreadableOf } from "@/lib/kbLifecycleApi";
import type { KbAudienceEntry, KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentLinkResult } from "@/lib/kbDocTypes";
import { missingUploadField, uploadErrorMessage } from "@/lib/kbDocLabels";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { AUDIENCE_ALL, AudienceEditor } from "@/components/kb/AudienceEditor";
import { DocumentIngestOutcome } from "@/components/kb/DocumentIngestOutcome";
import { DocReplacementPicker } from "@/components/kb/DocReplacementPicker";
import { validateDocDates } from "@/components/kb/DocLifecycleShared";
import { DocumentSourceFields, type KbDocSource } from "@/components/kb/DocumentSourceFields";
import { DocDuplicateNotice, useDocDuplicateGate } from "@/components/kb/DocUploadDuplicates";
import { ScopeMultiSelect } from "@/components/kb/ScopeMultiSelect";
import { UploadCategoryPicker } from "@/components/kb/UploadCategoryPicker";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  linkError: { id: "kb.document-upload-form.link-error", defaultMessage: "Không tạo được văn bản từ liên kết — vui lòng thử lại.", description: "Lỗi" },
  needAudience: { id: "kb.document-upload-form.need-audience", defaultMessage: "Khai quyền xem — để trống thì không ai đọc được văn bản.", description: "Lỗi thiếu quyền xem" },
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
  checking: { id: "kb.document-upload-form.checking", defaultMessage: "Đang kiểm trùng…", description: "Đang chạy" },
  readingLink: { id: "kb.document-upload-form.reading-link", defaultMessage: "Đang đọc liên kết…", description: "Đang chạy" },
  addLink: { id: "kb.document-upload-form.add-link", defaultMessage: "Thêm bằng liên kết", description: "Nút" },
  uploading: { id: "kb.document-upload-form.uploading", defaultMessage: "Đang tải lên…", description: "Đang chạy" },
  upload: { id: "kb.document-upload-form.upload", defaultMessage: "Tải lên", description: "Nút" },
});

const POLL_MS = 2000;

/** Lỗi của đường liên kết: QMS không đọc được ⇒ câu + lý do của server. */
function linkErrorMessage(err: unknown): string {
  const unreadable = linkUnreadableOf(err);
  if (unreadable) return [unreadable.message_vi, unreadable.reason_text].filter(Boolean).join(" — ");
  return faqErrorMessage(err, t(MSG.linkError));
}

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
  const [formError, setFormError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [linkResult, setLinkResult] = useState<KbDocumentLinkResult | null>(null);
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

  /** Dọn các field "của riêng một lần thêm"; metadata chung giữ lại cho lần sau. */
  const accepted = (nextJob: string | null, link: KbDocumentLinkResult | null) => {
    setJobId(nextJob);
    setLinkResult(link);
    setFile(null);
    setUrl("");
    setTitle("");
    setDocCode("");
    setSupersedes({ id: "" });
    setCategoryId("");
  };

  const upload = useMutation({
    mutationFn: () => kbApi.uploadDocument({
      file: file as File, title, doc_code: docCode.trim(),
      effective_from: effectiveFrom, effective_to: effectiveTo,
      scope_ids: scopeIds, audience, owner_contact: ownerContact,
      supersedes_id: supersedes.id, category_id: categoryId,
    }),
    onSuccess: (out) => accepted(out.job_id, null),
  });

  const createFromLink = useMutation({
    mutationFn: () => kbApi.createDocumentFromLink({
      url: url.trim(), mode: "auto", title, doc_code: docCode.trim(),
      effective_from: effectiveFrom, effective_to: effectiveTo || null,
      scope_ids: scopeIds, audience, owner_contact: ownerContact || null,
      category_id: Number(categoryId),
    }),
    onSuccess: (result) => accepted(result.job_id, result),
  });

  const submit = async () => {
    setFormError("");
    const missing = missingUploadField({
      source, docCode, effectiveFrom, categoryId, scopeCount: scopeIds.length,
      hasSource: source === "file" ? !!file : /^https?:\/\/\S+$/i.test(url.trim()),
    });
    const problem = missing ?? validateDocDates(effectiveFrom, effectiveTo)
      ?? (audience.length === 0 ? t(MSG.needAudience) : null);
    if (problem) {
      setFormError(problem);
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

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">{t(MSG.title)}</h3>
      <form className="mt-4 flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <DocumentSourceFields source={source} onSource={setSource} onFile={setFile} url={url} onUrl={setUrl} />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t(MSG.docTitle)} id="kb-title" hint={t(MSG.docTitleHint)}>
            <TextInput id="kb-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={t(MSG.code)} id="kb-doc-code"
            hint={t(MSG.codeHint)}>
            <TextInput id="kb-doc-code" value={docCode} aria-required="true"
              onChange={(e) => setDocCode(e.target.value)} />
          </Field>
          <Field label={t(MSG.from)} id="kb-eff-from"
            hint={t(MSG.fromHint)}>
            <TextInput id="kb-eff-from" type="date" value={effectiveFrom} aria-required="true"
              onChange={(e) => setEffectiveFrom(e.target.value)} />
          </Field>
          <Field label={t(MSG.to)} id="kb-eff-to"
            hint={t(MSG.toHint)}>
            <TextInput id="kb-eff-to" type="date" value={effectiveTo} onChange={(e) => setEffectiveTo(e.target.value)} />
          </Field>
          <Field label={t(MSG.owner)} id="kb-owner" hint={t(MSG.ownerHint)}>
            <TextInput id="kb-owner" value={ownerContact} onChange={(e) => setOwnerContact(e.target.value)} />
          </Field>
          <UploadCategoryPicker title={title} categories={categories} categoryId={categoryId}
            onCategoryId={setCategoryId} />
        </div>

        {/* UC8: chọn văn bản cũ bằng tìm kiếm; Cấp 2 xác nhận sau. Chỉ đường tệp. */}
        {source === "file" && (
          <DocReplacementPicker value={supersedes.id} label={supersedes.label}
            onChange={(id, label) => setSupersedes({ id, label })} />
        )}

        <ScopeMultiSelect scopes={scopes} value={scopeIds} onChange={setScopeIds} />
        <AudienceEditor value={audience} onChange={setAudience} />

        {formError && <ErrorNote message={formError} />}
        <DocDuplicateNotice found={dup.found} ack={dup.ack} onAck={dup.setAck} error={dup.error}
          onReplace={source === "file"
            ? (d) => {
              setSupersedes({ id: String(d.document_id), label: `${d.display_code ?? `#${d.document_id}`} · ${d.title}` });
              resetDup();
            }
            : undefined} />
        {upload.isError && <ErrorNote message={uploadErrorMessage(upload.error)} />}
        {createFromLink.isError && <ErrorNote message={linkErrorMessage(createFromLink.error)} />}

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={pending}>
            {source === "link"
              ? <Link2 className="h-4 w-4" aria-hidden="true" />
              : <UploadCloud className="h-4 w-4" aria-hidden="true" />}
            {dup.checking ? t(MSG.checking)
              : source === "link" ? (pending ? t(MSG.readingLink) : t(MSG.addLink))
                : (pending ? t(MSG.uploading) : t(MSG.upload))}
          </Button>
          <DocumentIngestOutcome job={jobId ? job.data : undefined} link={linkResult} />
        </div>
      </form>
    </Card>
  );
}
