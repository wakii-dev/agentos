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
 *  - **không lấy được** ⇒ chỉ còn metadata + liên kết (`status='link_only'`), và
 *    màn này nói thẳng rằng văn bản đó **không** được dùng làm căn cứ trả lời, kèm
 *    lý do `reason_text` **nguyên văn của backend** + việc cần làm tiếp.
 *
 * Presentational: không gọi API, không giữ state — biểu mẫu sở hữu job polling và
 * việc gán danh mục (rules.md §13.1: một chỗ quyết định, không mở đường thứ hai).
 */
import { docHoldNote, docStatusLabel, isDocOnHold } from "@/lib/kbLabels";
import type { KbIngestJob } from "@/lib/kbTypes";
import type { KbDocumentLinkResult } from "@/lib/kbDocTypes";
import { Badge, ErrorNote, Spinner } from "@/components/ui";

/** Khối "vì sao bị giữ + cần làm gì" dùng chung cho link_only và ingest thất bại. */
function HoldNote({ status, errorCode }: { status: string; errorCode: string | null }) {
  const note = docHoldNote({ status, error_code: errorCode });
  if (!note) return null;
  return (
    <>
      <p className="mt-1 text-xs text-ink">{note.why}</p>
      <p className="mt-1 text-xs text-muted">Cần làm: {note.todo}</p>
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
  job, link, categoryError,
}: {
  /** `GET /kb/jobs/{id}` của lần nạp đang theo dõi (tệp tải lên HOẶC nhánh (a) của link). */
  job?: KbIngestJob;
  /** Kết quả `POST /kb/documents/link` — giữ lại để nói rõ đã đi nhánh nào. */
  link?: KbDocumentLinkResult | null;
  /** Danh mục chưa gán được ở bước 2 (R-12) — văn bản vẫn nạp xong. */
  categoryError?: string;
}) {
  const linkOnly = link?.mode === "link_only";
  const status = docStatusLabel(link?.status ?? null);
  const held = heldStatus(job);

  return (
    <div className="flex flex-col gap-2">
      {/* Nhánh (a): nói rõ nội dung ĐÃ lấy được từ liên kết, phần còn lại giống upload. */}
      {link?.mode === "ingest" && (
        <p className="text-sm text-status-ok" role="status">
          Đã lấy được nội dung từ liên kết — đang nạp như một tệp tải lên.
        </p>
      )}

      {/* Nhánh (b): KHÔNG có nội dung. Nói thẳng, không hứa văn bản sẽ trả lời được. */}
      {linkOnly && link && (
        <div className="rounded-xl bg-status-info-bg px-4 py-3" role="status">
          <p className="text-sm font-semibold text-status-info">
            <Badge className={status.cls}>{status.text}</Badge>
            {link.document_id != null ? ` · văn bản #${link.document_id}` : ""}
          </p>
          {/* `reason_text` là câu của backend — hiện nguyên văn, không ghép lại ở FE. */}
          {link.reason_text && <p className="mt-1 text-xs text-ink">{link.reason_text}</p>}
          <p className="mt-1 text-xs text-ink">
            Văn bản này <strong>chưa có nội dung</strong> nên Tím không dùng nó làm căn cứ trả lời.
            Nó vẫn nằm trong kho để anh chị quản lý (lọc trạng thái “Chỉ có liên kết”).
          </p>
          <HoldNote status={link.status} errorCode={link.reason} />
          <p className="mt-1 break-all text-xs text-muted">{link.external_url}</p>
        </div>
      )}

      {job?.status === "processing" && <Spinner label="Đang xử lý văn bản…" />}
      {job?.status === "ready" && !held && (
        <p className="text-sm text-status-ok" role="status">Đã xử lý xong — văn bản sẵn dùng.</p>
      )}
      {/* Văn bản bị GIỮ: đã nạp xong việc của nó nhưng Tím không dùng được làm căn
          cứ. Nói bằng nhãn vòng đời của văn bản ("Chưa đầy đủ" / "Chỉ có liên
          kết") + vì sao/cần làm gì — KHÔNG phải "Xử lý thất bại" (ingest không
          sụp) và càng không phải "sẵn dùng". */}
      {held && (
        <div className="rounded-xl bg-status-warn-bg px-4 py-3" role="status">
          <p className="text-sm font-semibold text-status-warn">
            <Badge className={docStatusLabel(held).cls}>{docStatusLabel(held).text}</Badge>
            {job?.document_id != null ? ` · văn bản #${job.document_id}` : ""}
          </p>
          <p className="mt-1 text-xs text-ink">
            Văn bản đã được tạo nhưng <strong>chưa dùng được</strong> làm căn cứ trả lời.
            Nó vẫn nằm trong kho để anh chị xử lý tiếp (lọc theo trạng thái “{docStatusLabel(held).text}”).
          </p>
          <HoldNote status={held} errorCode={job?.document_error_code ?? null} />
        </div>
      )}
      {job?.status === "duplicate" && (
        <p className="text-sm text-status-warn" role="status">
          Nội dung trùng với văn bản đã có{job.document_id ? ` (ID ${job.document_id})` : ""} — không tạo bản mới.
        </p>
      )}
      {job?.status === "failed" && !held && (
        <div className="rounded-xl bg-status-err-bg px-4 py-3" role="status">
          <p className="text-sm text-status-err">
            Xử lý thất bại{job.error_code ? ` (${job.error_code})` : ""}.
          </p>
          <HoldNote status="failed" errorCode={job.error_code} />
        </div>
      )}

      {categoryError && <ErrorNote message={categoryError} />}
    </div>
  );
}
