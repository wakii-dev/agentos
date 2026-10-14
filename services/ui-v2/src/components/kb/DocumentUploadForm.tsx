/**
 * Tải văn bản lên + theo dõi job ingest (R-01).
 *
 * `POST /kb/documents` trả `{document_id: null, job_id, status:"processing"}` — bản
 * ghi văn bản được tạo TRONG activity, nên phải poll `GET /kb/jobs/{job_id}` tới
 * `ready`/`failed` rồi mới refresh danh sách.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { UploadCloud } from "lucide-react";
import { ApiError } from "@/lib/http";
import { kbApi } from "@/lib/kbApi";
import type { KbAudienceEntry, KbScope } from "@/lib/kbTypes";
import { Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { AUDIENCE_ALL, AudienceEditor } from "@/components/kb/AudienceEditor";
import { ScopeMultiSelect } from "@/components/kb/ScopeMultiSelect";

const POLL_MS = 2000;

function uploadErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Bạn không có quyền quản trị kho văn bản (kb.admin).";
    if (error.status === 422) return `Dữ liệu chưa hợp lệ: ${error.body || "kiểm tra lại các trường."}`;
    if (error.status === 413) return "Tệp vượt quá dung lượng cho phép.";
  }
  return "Không tải lên được — vui lòng thử lại.";
}

export function DocumentUploadForm({
  scopes, onIngested,
}: { scopes: KbScope[]; onIngested: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [docCode, setDocCode] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [effectiveTo, setEffectiveTo] = useState("");
  const [scopeIds, setScopeIds] = useState<number[]>([]);
  const [audience, setAudience] = useState<KbAudienceEntry[]>(AUDIENCE_ALL);
  const [ownerContact, setOwnerContact] = useState("");
  const [supersedesId, setSupersedesId] = useState("");
  const [formError, setFormError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);

  const job = useQuery({
    queryKey: ["kb", "job", jobId],
    queryFn: () => kbApi.getJob(jobId as string),
    enabled: !!jobId,
    refetchInterval: (query) => (query.state.data?.status === "processing" ? POLL_MS : false),
  });

  // Job đã kết thúc → refresh danh sách một lần (ready hoặc failed đều cần hiện).
  const jobStatus = job.data?.status;
  useEffect(() => {
    if (jobId && jobStatus && jobStatus !== "processing") onIngested();
  }, [jobId, jobStatus, onIngested]);

  const upload = useMutation({
    mutationFn: () =>
      kbApi.uploadDocument({
        file: file as File, title, doc_code: docCode,
        effective_from: effectiveFrom, effective_to: effectiveTo,
        scope_ids: scopeIds, audience,
        owner_contact: ownerContact, supersedes_id: supersedesId,
      }),
    onSuccess: (accepted) => {
      setJobId(accepted.job_id);
      setFile(null);
      setTitle("");
      setDocCode("");
      setSupersedesId("");
    },
  });

  const submit = () => {
    setFormError("");
    if (!file) {
      setFormError("Chọn tệp văn bản (PDF, DOCX, MD/TXT) trước khi tải lên.");
      return;
    }
    // Chặn tại FE: scope_ids là Form(...) bắt buộc ở backend; báo lỗi sớm còn tốt
    // hơn để người dùng chờ upload xong mới nhận 422.
    if (scopeIds.length === 0) {
      setFormError("Chọn ít nhất một phạm vi áp dụng.");
      return;
    }
    if (effectiveFrom && effectiveTo && effectiveTo < effectiveFrom) {
      setFormError("Ngày hết hiệu lực phải không nhỏ hơn ngày hiệu lực.");
      return;
    }
    if (audience.length === 0) {
      setFormError("Khai quyền xem — để trống thì không ai đọc được văn bản.");
      return;
    }
    upload.mutate();
  };

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">Tải văn bản lên</h3>
      <form
        className="mt-4 flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <Field
          label="Tệp văn bản"
          id="kb-file"
          hint="PDF, DOCX, XLSX, PPTX, HTML, MD hoặc TXT. Định dạng Office cũ (.doc/.ppt/.xls) cần lưu lại thành bản mới."
        >
          <input
            id="kb-file"
            type="file"
            accept=".pdf,.docx,.xlsx,.pptx,.html,.md,.txt"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </Field>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Tiêu đề" id="kb-title" hint="Để trống sẽ dùng tên tệp.">
            <TextInput id="kb-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label="Mã văn bản" id="kb-doc-code" hint="Ví dụ: QĐ-2026-015.">
            <TextInput id="kb-doc-code" value={docCode} onChange={(e) => setDocCode(e.target.value)} />
          </Field>
          <Field label="Hiệu lực từ" id="kb-eff-from">
            <TextInput id="kb-eff-from" type="date" value={effectiveFrom} onChange={(e) => setEffectiveFrom(e.target.value)} />
          </Field>
          <Field label="Hết hiệu lực" id="kb-eff-to" hint="Để trống nếu còn hiệu lực vô hạn.">
            <TextInput id="kb-eff-to" type="date" value={effectiveTo} onChange={(e) => setEffectiveTo(e.target.value)} />
          </Field>
          <Field label="Đầu mối liên hệ" id="kb-owner" hint="Hiện trong lời từ chối khi thiếu căn cứ.">
            <TextInput id="kb-owner" value={ownerContact} onChange={(e) => setOwnerContact(e.target.value)} />
          </Field>
          <Field label="Thay thế văn bản (ID)" id="kb-supersedes" hint="Bản cũ sẽ chuyển sang “đã bị thay thế”.">
            <TextInput id="kb-supersedes" inputMode="numeric" value={supersedesId} onChange={(e) => setSupersedesId(e.target.value)} />
          </Field>
        </div>

        <ScopeMultiSelect scopes={scopes} value={scopeIds} onChange={setScopeIds} />
        <AudienceEditor value={audience} onChange={setAudience} />

        {formError && <ErrorNote message={formError} />}
        {upload.isError && <ErrorNote message={uploadErrorMessage(upload.error)} />}

        <div className="flex items-center gap-3">
          <Button type="submit" disabled={upload.isPending}>
            <UploadCloud className="h-4 w-4" aria-hidden="true" />
            {upload.isPending ? "Đang tải lên…" : "Tải lên"}
          </Button>
          {jobId && job.data?.status === "processing" && <Spinner label="Đang xử lý văn bản…" />}
          {job.data?.status === "ready" && (
            <p className="text-sm text-status-ok">Đã xử lý xong — văn bản sẵn dùng.</p>
          )}
          {job.data?.status === "duplicate" && (
            <p className="text-sm text-status-warn">
              Nội dung trùng với văn bản đã có{job.data.document_id ? ` (ID ${job.data.document_id})` : ""} — không tạo bản mới.
            </p>
          )}
          {job.data?.status === "failed" && (
            <p className="text-sm text-status-err">
              Xử lý thất bại{job.data.error_code ? ` (${job.data.error_code})` : ""}.
            </p>
          )}
        </div>
      </form>
    </Card>
  );
}
