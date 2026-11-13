/**
 * Kết quả của một lần THÊM văn bản — nói đúng chuyện đã xảy ra (spec
 * kb-quality-wave-2 **R-17**, kèm R-8/R-12 khi ingest giữ văn bản lại).
 *
 * Tách khỏi `DocumentUploadForm` vì hai lẽ: (1) ngân sách 300 LOC của `.tsx`
 * (rules.md §6.2) khi biểu mẫu nhận thêm nguồn "liên kết"; (2) đây là MỘT việc
 * liền mạch — "văn bản tôi vừa thêm ra sao" — và nó phải nói **cả hai kết quả của
 * R-17 một cách trung thực**:
 *
 *  - **lấy được nội dung** ⇒ đi đúng đường ingest của tệp tải lên (poll job), nên
 *    hiện tiến trình y như upload;
 *  - **không lấy được** ⇒ v2 R-33: server từ chối (422 `QMS_UNREADABLE`), không tạo văn
 *    bản — biểu mẫu hiện lỗi đó; ở đây không còn nhánh "chỉ có liên kết".
 *
 * Presentational: không gọi API, không giữ state — biểu mẫu sở hữu job polling và
 * việc gán danh mục (rules.md §13.1: một chỗ quyết định, không mở đường thứ hai).
 */
import { docHoldNote, docStatusLabel, isDocOnHold } from "@/lib/kbLabels";
import type { KbIngestJob } from "@/lib/kbTypes";
import type { KbDocumentLinkResult } from "@/lib/kbDocTypes";
import { Badge, Spinner } from "@/components/ui";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  todo: { id: "kb.document-ingest-outcome.todo", defaultMessage: "Cần làm: {todo}", description: "Việc cần làm" },
  linkOk: { id: "kb.document-ingest-outcome.link-ok", defaultMessage: "Đã lấy được nội dung từ liên kết — đang nạp như một tệp tải lên.", description: "Trạng thái" },
  processing: { id: "kb.document-ingest-outcome.processing", defaultMessage: "Đang xử lý văn bản…", description: "Spinner" },
  ready: { id: "kb.document-ingest-outcome.ready", defaultMessage: "Đã xử lý xong — văn bản sẵn dùng.", description: "Trạng thái" },
  docN: { id: "kb.document-ingest-outcome.doc-n", defaultMessage: " · văn bản #{id}", description: "Hậu tố số văn bản" },
  held: { id: "kb.document-ingest-outcome.held", defaultMessage: "Văn bản đã được tạo nhưng <b>chưa dùng được</b> làm căn cứ trả lời. Nó vẫn nằm trong kho để anh chị xử lý tiếp (lọc theo trạng thái “{state}”).", description: "Giải thích văn bản bị giữ; <b> in đậm" },
  dup: { id: "kb.document-ingest-outcome.dup", defaultMessage: "Nội dung trùng với văn bản đã có — không tạo bản mới.", description: "Trùng nội dung" },
  dupId: { id: "kb.document-ingest-outcome.dup-id", defaultMessage: "Nội dung trùng với văn bản đã có (ID {id}) — không tạo bản mới.", description: "Trùng nội dung kèm ID" },
  failed: { id: "kb.document-ingest-outcome.failed", defaultMessage: "Xử lý thất bại.", description: "Thất bại" },
  failedCode: { id: "kb.document-ingest-outcome.failed-code", defaultMessage: "Xử lý thất bại ({code}).", description: "Thất bại kèm mã" },
});

/** Khối "vì sao bị giữ + cần làm gì" của văn bản bị giữ và ingest thất bại. */
function HoldNote({ status, errorCode }: { status: string; errorCode: string | null }) {
  const note = docHoldNote({ status, error_code: errorCode });
  if (!note) return null;
  return (
    <>
      <p className="mt-1 text-xs text-ink">{note.why}</p>
      <p className="mt-1 text-xs text-muted">{t(MSG.todo, { todo: note.todo })}</p>
    </>
  );
}

/**
 * Trạng thái GIỮ của văn bản lần nạp này tạo ra, hoặc `null`.
 *
 * Đọc `document_status` của CHÍNH VĂN BẢN, KHÔNG suy từ `job.status`: từ vựng của
 * job chỉ có 4 giá trị và không giá trị nào nói được "có văn bản nhưng bị giữ
 * ngoài phần trả lời", nên một bản `incomplete` (R-8/R-12) hay `link_only`
 * (R-17b) về `status="failed"` — in "Đã xử lý xong — văn bản sẵn dùng." cho nó là
 * đúng lỗi silent-wrong TD-0402 đi xoá.
 *
 * `job.status === "processing"` ⇒ `null`: lần nạp chưa có kết cục (vd văn bản
 * `ocr_review` còn chờ người duyệt), hiện tiến trình chứ không kết luận.
 * Backend cũ không trả `document_status` ⇒ `undefined` ⇒ `null` ⇒ màn giữ nguyên
 * hành vi cũ, không bịa ra một khối "bị giữ".
 */
function heldStatus(job?: KbIngestJob): string | null {
  const status = job?.document_status ?? null;
  if (job?.status === "processing" || !isDocOnHold(status)) return null;
  return status;
}

export function DocumentIngestOutcome({
  job, link,
}: {
  /** `GET /kb/jobs/{id}` của lần nạp đang theo dõi (tệp tải lên HOẶC nhánh (a) của link). */
  job?: KbIngestJob;
  /** Kết quả `POST /kb/documents/link` — giữ lại để nói rõ đã đi nhánh nào. */
  link?: KbDocumentLinkResult | null;
}) {
  const held = heldStatus(job);

  return (
    <div className="flex flex-col gap-2">
      {/* Liên kết đọc được: nói rõ nội dung ĐÃ lấy được, phần còn lại giống upload. */}
      {link?.mode === "ingest" && (
        <p className="text-sm text-status-ok" role="status">
          {t(MSG.linkOk)}
        </p>
      )}

      {job?.status === "processing" && <Spinner label={t(MSG.processing)} />}
      {job?.status === "ready" && !held && (
        <p className="text-sm text-status-ok" role="status">{t(MSG.ready)}</p>
      )}
      {/* Văn bản bị GIỮ: đã nạp xong việc của nó nhưng Tím không dùng được làm căn
          cứ. Nói bằng nhãn vòng đời của văn bản ("Chưa đầy đủ" / "Chỉ có liên
          kết") + vì sao/cần làm gì — KHÔNG phải "Xử lý thất bại" (ingest không
          sụp) và càng không phải "sẵn dùng". */}
      {held && (
        <div className="rounded-xl bg-status-warn-bg px-4 py-3" role="status">
          <p className="text-sm font-semibold text-status-warn">
            <Badge className={docStatusLabel(held).cls}>{docStatusLabel(held).text}</Badge>
            {job?.document_id != null ? t(MSG.docN, { id: job.document_id }) : ""}
          </p>
          <p className="mt-1 text-xs text-ink">
            {tNode(MSG.held, { state: docStatusLabel(held).text, b: (c) => <strong>{c}</strong> })}
          </p>
          <HoldNote status={held} errorCode={job?.document_error_code ?? null} />
        </div>
      )}
      {job?.status === "duplicate" && (
        <p className="text-sm text-status-warn" role="status">
          {job.document_id ? t(MSG.dupId, { id: job.document_id }) : t(MSG.dup)}
        </p>
      )}
      {job?.status === "failed" && !held && (
        <div className="rounded-xl bg-status-err-bg px-4 py-3" role="status">
          <p className="text-sm text-status-err">
            {job.error_code ? t(MSG.failedCode, { code: job.error_code }) : t(MSG.failed)}
          </p>
          <HoldNote status="failed" errorCode={job.error_code} />
        </div>
      )}
    </div>
  );
}
