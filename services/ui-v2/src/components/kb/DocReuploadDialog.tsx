/**
 * UC6 — tải lại tệp cho CÙNG văn bản (spec kb-doc-faq-lifecycle R-13, BR-13), hai bước:
 *
 *  1. **Xem trước** (`confirm=false`, không ghi gì): server nói "Sẽ gỡ N FAQ, trong
 *     đó M FAQ thêm thủ công" — câu `message_vi` hiện nguyên văn. Văn bản đang tra cứu
 *     ⇒ 409 `DOCUMENT_SERVING` ở ngay bước này (không phải sau khi chọn tệp).
 *  2. **Xác nhận** kèm tệp: FAQ hoạt động được gỡ, tệp mới xử lý trên cùng văn bản;
 *     poll `GET /kb/jobs/{job_id}` tới khi xong (cùng khuôn `DocumentUploadForm`).
 */
import { useId, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { kbApi } from "@/lib/kbApi";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbLifecycleDocument } from "@/lib/kbDocTypes";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { docWriteError } from "@/components/kb/DocLifecycleShared";

const POLL_MS = 2000;

const JOB_TEXT: Record<string, string> = {
  processing: "Đang xử lý tệp mới…",
  ready: "Đã xử lý xong tệp mới — FAQ sẽ được sinh lại từ nội dung mới.",
  failed: "Xử lý tệp mới thất bại — xem lỗi ở dòng văn bản.",
};

export function DocReuploadDialog({
  doc, onClose, onChanged,
}: { doc: KbLifecycleDocument; onClose: () => void; onChanged: () => void }) {
  const fileId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [jobId, setJobId] = useState<string | null>(null);
  const rowVersion = doc.row_version ?? 0;

  const fail = (err: unknown, fallback: string) => {
    const out = docWriteError(err, fallback);
    setError(out.message);
    if (out.stale) onChanged();
  };

  const preview = useMutation({
    mutationFn: () => kbLifecycleApi.previewReupload(doc.id, rowVersion),
    onMutate: () => setError(""),
    onError: (err) => fail(err, "Không xem trước được — vui lòng thử lại."),
  });

  const confirm = useMutation({
    mutationFn: () => kbLifecycleApi.confirmReupload(doc.id, rowVersion, file as File),
    onMutate: () => setError(""),
    onSuccess: (out) => {
      if (!out.confirm_required) setJobId(out.job_id);
      onChanged();
    },
    onError: (err) => fail(err, "Không tải lại được tệp — vui lòng thử lại."),
  });

  const job = useQuery({
    queryKey: ["kb", "job", jobId],
    queryFn: () => kbApi.getJob(jobId as string),
    enabled: !!jobId,
    refetchInterval: (q) => (q.state.data?.status === "processing" ? POLL_MS : false),
  });

  const previewed = preview.data?.confirm_required ? preview.data : null;
  const step: "preview" | "confirm" | "done" = jobId ? "done" : previewed ? "confirm" : "preview";

  return (
    <Modal
      open
      onClose={onClose}
      title="Tải lại tệp văn bản"
      footer={
        step === "done" ? (
          <Button onClick={onClose}>Đóng</Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>Huỷ</Button>
            {step === "preview" ? (
              <Button onClick={() => preview.mutate()} disabled={preview.isPending}>
                {preview.isPending ? "Đang kiểm…" : "Xem trước ảnh hưởng"}
              </Button>
            ) : (
              <Button
                variant="danger"
                onClick={() => confirm.mutate()}
                disabled={confirm.isPending || !file}
              >
                {confirm.isPending ? "Đang tải lên…" : "Xác nhận tải lại"}
              </Button>
            )}
          </>
        )
      }
    >
      <div className="flex flex-col gap-3 text-sm text-ink">
        <p className="font-semibold">{doc.display_code ? `${doc.display_code} · ` : ""}{doc.title}</p>
        {step === "preview" && (
          <p className="text-muted">
            Tệp mới thay nội dung của chính văn bản này. Trước khi chọn tệp, xem trước số FAQ sẽ bị gỡ.
          </p>
        )}
        {previewed && step === "confirm" && (
          <>
            <p className="rounded-xl bg-status-warn-bg px-3 py-2 font-semibold text-status-warn" role="status">
              {previewed.message_vi}
            </p>
            <div>
              <label htmlFor={fileId} className="text-xs font-medium text-ink">Tệp mới</label>
              <input
                id={fileId}
                type="file"
                className="mt-1 block w-full text-xs text-ink"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </div>
          </>
        )}
        {step === "done" && (
          job.data ? (
            <p role="status" className={job.data.status === "failed" ? "text-status-err" : "text-ink"}>
              {JOB_TEXT[job.data.status] ?? job.data.status}
            </p>
          ) : (
            <Spinner label="Đang theo dõi xử lý tệp mới…" />
          )
        )}
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
