/**
 * Thêm văn bản vào kho — **tệp tải lên** hoặc **liên kết QMS** (R-01, R-17).
 *
 * `POST /kb/documents` (tệp) và nhánh (a) của `POST /kb/documents/link` (lấy được
 * nội dung) trả về cùng một biên nhận `{document_id: null, job_id}` — dòng văn bản
 * được tạo TRONG activity, nên phải poll `GET /kb/jobs/{job_id}` tới
 * `ready`/`failed` rồi mới refresh danh sách. Nhánh (b) (không lấy được nội dung)
 * trả dòng văn bản NGAY với `status='link_only'`; `DocumentIngestOutcome` nói rõ
 * nó chưa có nội dung và **không** được dùng làm căn cứ.
 *
 * Một biểu mẫu cho cả hai nguồn (không fork màn): metadata là như nhau, chỉ khác
 * chỗ lấy nội dung. Hai chi tiết KHÔNG được bỏ qua:
 *  - **R-12**: backend KIỂM `category_id` lúc nhận nhưng chỉ GHI được sau khi job
 *    tạo dòng ⇒ phải PATCH ở bước 2 (nhánh (b) thì ghi ngay, không cần PATCH).
 *  - **Văn bản thay thế** chỉ có ở đường tệp: endpoint link không nhận
 *    `supersedes_id`, nên ô đó ẩn khi chọn liên kết — gửi rồi bị bỏ im lặng còn tệ
 *    hơn không cho chọn.
 */
import { useCallback, useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link2, UploadCloud } from "lucide-react";
import { ApiError, isPermissionDenied, NO_PERMISSION_MESSAGE } from "@/lib/http";
import { kbApi } from "@/lib/kbApi";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import type { KbAudienceEntry, KbScope } from "@/lib/kbTypes";
import type { KbCategory, KbDocumentLinkResult } from "@/lib/kbDocTypes";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { AUDIENCE_ALL, AudienceEditor } from "@/components/kb/AudienceEditor";
import { DocumentIngestOutcome } from "@/components/kb/DocumentIngestOutcome";
import { DocReplacementPicker } from "@/components/kb/DocReplacementPicker";
import { validateDocDates } from "@/components/kb/DocLifecycleShared";
import { DocumentSourceFields, type KbDocSource } from "@/components/kb/DocumentSourceFields";
import { ScopeMultiSelect } from "@/components/kb/ScopeMultiSelect";
import { UploadCategoryPicker } from "@/components/kb/UploadCategoryPicker";

const POLL_MS = 2000;

function uploadErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (isPermissionDenied(error)) return NO_PERMISSION_MESSAGE;
    if (error.status === 403) return "Bạn không có quyền quản trị kho văn bản (kb.admin).";
    // BR-07 / BR-09 (spec kb-doc-faq-lifecycle): 422 VALIDATION_ERROR, 409
    // REPLACE_TARGET_* / REPLACEMENT_IN_PROGRESS mang `message_vi` — hiện nguyên văn.
    if (error.status === 409) return faqErrorMessage(error, "Không chọn được văn bản thay thế này.");
    if (error.status === 422) {
      return faqErrorMessage(error, `Dữ liệu chưa hợp lệ: ${error.body || "kiểm tra lại các trường."}`);
    }
    if (error.status === 413) return "Tệp vượt quá dung lượng cho phép.";
  }
  return "Không tải lên được — vui lòng thử lại.";
}

export function DocumentUploadForm({
  scopes, categories = [], onIngested,
}: {
  scopes: KbScope[];
  /** R-12 — danh mục nghiệp vụ đang hoạt động; rỗng ⇒ ô chọn chỉ có "Chưa phân loại". */
  categories?: KbCategory[];
  onIngested: () => void;
}) {
  const [source, setSource] = useState<KbDocSource>("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [linkOnly, setLinkOnly] = useState(false);
  const [title, setTitle] = useState("");
  const [docCode, setDocCode] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [effectiveTo, setEffectiveTo] = useState("");
  const [scopeIds, setScopeIds] = useState<number[]>([]);
  const [audience, setAudience] = useState<KbAudienceEntry[]>(AUDIENCE_ALL);
  const [ownerContact, setOwnerContact] = useState("");
  const [supersedesId, setSupersedesId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [formError, setFormError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const [linkResult, setLinkResult] = useState<KbDocumentLinkResult | null>(null);
  /** Danh mục đang chờ ghi ở bước 2 (xem docstring §R-12). */
  const [pendingCategory, setPendingCategory] = useState("");
  const [categoryError, setCategoryError] = useState("");

  const job = useQuery({
    queryKey: ["kb", "job", jobId],
    queryFn: () => kbApi.getJob(jobId as string),
    enabled: !!jobId,
    refetchInterval: (query) => (query.state.data?.status === "processing" ? POLL_MS : false),
  });

  /**
   * Bước 2 của R-12: job xong mới có `document_id` để gán danh mục. Lỗi ở bước này
   * được nói ra (văn bản đã nạp xong, chỉ danh mục chưa gán) thay vì im lặng — người
   * dùng sửa lại được ở màn chi tiết.
   */
  const assignCategory = useCallback(async (documentId: number, category: string) => {
    try {
      await kbApi.patchDocument(documentId, { category_id: Number(category) });
      setCategoryError("");
    } catch {
      setCategoryError(
        "Văn bản đã nạp xong nhưng chưa gán được danh mục — vào Chi tiết văn bản để chọn lại.",
      );
    } finally {
      setPendingCategory("");
    }
  }, []);

  // Job đã kết thúc → refresh danh sách một lần (ready hoặc failed đều cần hiện).
  const jobStatus = job.data?.status;
  const jobDocumentId = job.data?.document_id ?? null;
  useEffect(() => {
    if (!jobId || !jobStatus || jobStatus === "processing") return;
    if (pendingCategory && jobDocumentId) void assignCategory(jobDocumentId, pendingCategory);
    onIngested();
  }, [jobId, jobStatus, jobDocumentId, pendingCategory, assignCategory, onIngested]);

  /** Dọn các field "của riêng một lần thêm"; metadata chung giữ lại cho lần sau. */
  const clearEntry = () => {
    setFile(null);
    setUrl("");
    setTitle("");
    setDocCode("");
    setSupersedesId("");
    setCategoryId("");
  };

  const upload = useMutation({
    mutationFn: () =>
      kbApi.uploadDocument({
        file: file as File, title, doc_code: docCode,
        effective_from: effectiveFrom, effective_to: effectiveTo,
        scope_ids: scopeIds, audience,
        owner_contact: ownerContact, supersedes_id: supersedesId,
        category_id: categoryId,
      }),
    onSuccess: (accepted) => {
      setJobId(accepted.job_id);
      setLinkResult(null);
      // Giữ lại để ghi ở bước 2; ô chọn trên form được dọn như các field khác.
      setPendingCategory(categoryId);
      setCategoryError("");
      clearEntry();
    },
  });

  const createFromLink = useMutation({
    mutationFn: () =>
      kbApi.createDocumentFromLink({
        url: url.trim(), mode: linkOnly ? "link_only" : "auto",
        title, doc_code: docCode || null,
        effective_from: effectiveFrom || null, effective_to: effectiveTo || null,
        scope_ids: scopeIds, audience,
        owner_contact: ownerContact || null,
        category_id: categoryId ? Number(categoryId) : null,
      }),
    onSuccess: (result) => {
      setLinkResult(result);
      setCategoryError("");
      if (result.mode === "ingest" && result.job_id) {
        // Nhánh (a) đi đúng đường ingest ⇒ cũng cần bước 2 cho danh mục.
        setJobId(result.job_id);
        setPendingCategory(categoryId);
      } else {
        // Nhánh (b): dòng văn bản (kèm danh mục) đã ghi xong ⇒ refresh ngay.
        setJobId(null);
        onIngested();
      }
      clearEntry();
    },
  });

  const submit = () => {
    setFormError("");
    if (source === "file" && !file) {
      setFormError("Chọn tệp văn bản (PDF, DOCX, MD/TXT) trước khi tải lên.");
      return;
    }
    if (source === "link" && !/^https?:\/\/\S+$/i.test(url.trim())) {
      setFormError("Dán liên kết văn bản, bắt đầu bằng http:// hoặc https://");
      return;
    }
    // Chặn tại FE: scope_ids là Form(...) bắt buộc ở backend; báo lỗi sớm còn tốt
    // hơn để người dùng chờ upload xong mới nhận 422.
    if (scopeIds.length === 0) {
      setFormError("Chọn ít nhất một phạm vi áp dụng.");
      return;
    }
    // BR-07: hiệu lực quá khứ được nhận; hết hiệu lực phải sau hôm nay và sau hiệu lực.
    const dateError = validateDocDates(effectiveFrom, effectiveTo);
    if (dateError) {
      setFormError(dateError);
      return;
    }
    if (audience.length === 0) {
      setFormError("Khai quyền xem — để trống thì không ai đọc được văn bản.");
      return;
    }
    if (source === "link") createFromLink.mutate();
    else upload.mutate();
  };

  const pending = upload.isPending || createFromLink.isPending;

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">Thêm văn bản</h3>
      <form
        className="mt-4 flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <DocumentSourceFields
          source={source}
          onSource={setSource}
          onFile={setFile}
          url={url}
          onUrl={setUrl}
          linkOnly={linkOnly}
          onLinkOnly={setLinkOnly}
        />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tiêu đề" id="kb-title" hint="Để trống sẽ dùng tên tệp hoặc tên suy từ liên kết.">
            <TextInput id="kb-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label="Mã văn bản" id="kb-doc-code" hint="Ví dụ: QĐ-2026-015.">
            <TextInput id="kb-doc-code" value={docCode} onChange={(e) => setDocCode(e.target.value)} />
          </Field>
          <Field label="Hiệu lực từ" id="kb-eff-from">
            <TextInput id="kb-eff-from" type="date" value={effectiveFrom} onChange={(e) => setEffectiveFrom(e.target.value)} />
          </Field>
          <Field label="Hết hiệu lực" id="kb-eff-to" hint="Để trống nếu còn hiệu lực vô hạn; nếu khai, phải sau hôm nay.">
            <TextInput id="kb-eff-to" type="date" value={effectiveTo} onChange={(e) => setEffectiveTo(e.target.value)} />
          </Field>
          <Field label="Đầu mối liên hệ" id="kb-owner" hint="Hiện trong lời từ chối khi thiếu căn cứ.">
            <TextInput id="kb-owner" value={ownerContact} onChange={(e) => setOwnerContact(e.target.value)} />
          </Field>
          <UploadCategoryPicker
            title={title}
            categories={categories}
            categoryId={categoryId}
            onCategoryId={setCategoryId}
          />
        </div>

        {/* R-7 / UC8: chọn văn bản cũ bằng tìm kiếm; Cấp 2 xác nhận sau. Chỉ đường tệp. */}
        {source === "file" && <DocReplacementPicker value={supersedesId} onChange={setSupersedesId} />}

        <ScopeMultiSelect scopes={scopes} value={scopeIds} onChange={setScopeIds} />
        <AudienceEditor value={audience} onChange={setAudience} />

        {formError && <ErrorNote message={formError} />}
        {upload.isError && <ErrorNote message={uploadErrorMessage(upload.error)} />}
        {createFromLink.isError && (
          <ErrorNote
            message={faqErrorMessage(
              createFromLink.error,
              "Không tạo được văn bản từ liên kết — vui lòng thử lại.",
            )}
          />
        )}

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" disabled={pending}>
            {source === "link" ? (
              <Link2 className="h-4 w-4" aria-hidden="true" />
            ) : (
              <UploadCloud className="h-4 w-4" aria-hidden="true" />
            )}
            {source === "link"
              ? (pending ? "Đang xử lý liên kết…" : "Thêm bằng liên kết")
              : (pending ? "Đang tải lên…" : "Tải lên")}
          </Button>
          <DocumentIngestOutcome
            job={jobId ? job.data : undefined}
            link={linkResult}
            categoryError={categoryError}
          />
        </div>
      </form>
    </Card>
  );
}
