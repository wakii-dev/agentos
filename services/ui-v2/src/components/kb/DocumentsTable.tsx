/**
 * Bảng kho văn bản: trạng thái · danh mục · phạm vi · hiệu lực · quyền xem.
 *
 * Ba thay đổi của spec kb-feedback-wave:
 *  - **Chi tiết** (R-10): mở màn xem bản gốc + nội dung đã trích + sửa danh mục.
 *  - **Gỡ đi qua hộp xác nhận** (R-2): gỡ văn bản RÚT THEO các câu hỏi đáp dẫn xuất,
 *    nên người làm phải thấy trước "sẽ rút N" — không gỡ im lặng như trước.
 *  - **Danh mục** (R-12) hiện thành cột: đó là trục HR lọc kho theo nghiệp vụ.
 *
 * Văn bản OCR dừng ở `ocr_review` (spec kb-ocr-scanned-pdf R-7) nên dòng đó KHÔNG
 * dùng nút "Gỡ" chung: cả hai hướng (Duyệt → ready, Bỏ → archived) đi qua cổng duyệt
 * để có vết trong `kb_gate_log` (R-8) — một đường duy nhất cho chuyển trạng thái này.
 *
 * Đợt kb-quality-wave-2 thêm hai trạng thái BỊ GIỮ ngoài phần trả lời, và bảng này
 * là chỗ HR nhìn thấy chúng (R-8 "hiện ra ở màn quản trị để HR nạp tiếp", R-17 nhánh
 * (b) "tìm thấy ở màn quản trị"): `incomplete` (dẫn chiếu phụ lục mà không có nội
 * dung · chữ vỡ quá ngưỡng) và `link_only` (chỉ có liên kết QMS). Mỗi dòng như vậy
 * nói VÌ SAO bị giữ + CẦN LÀM GÌ (`kbLabels.docHoldNote`), không chỉ ném mã lỗi.
 */
import { useState } from "react";
import { FileSearch, Trash2 } from "lucide-react";
import { audienceLabel, docHoldNote, docProvenanceLabel, docStatusLabel, effectiveWindow, processingLabel } from "@/lib/kbLabels";
import { useCapability } from "@/lib/useCapability";
import type { KbDocument } from "@/lib/kbTypes";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { DocumentRetireDialog } from "@/components/kb/DocumentRetireDialog";
import { OcrReviewActions } from "@/components/kb/OcrReviewActions";

/** Status hàng chờ duyệt OCR — khóa lấy từ `DOC_STATUSES` của migration, không tự đặt. */
const OCR_REVIEW = "ocr_review";

/** R-17 nhánh (b) — khóa từ `WAVE2_DOC_STATUSES` (migration `kb_quality_wave2`). */
const LINK_ONLY = "link_only";

const ACTION_CLS = "px-2 py-1 text-xs";

export function DocumentsTable({
  documents, loading, error, onOpen,
}: {
  documents: KbDocument[];
  loading: boolean;
  error: unknown;
  /** Mở màn chi tiết (R-10). Không truyền ⇒ ẩn nút (bảng chỉ đọc). */
  onOpen?: (documentId: number) => void;
}) {
  // Fail-open khi server chưa trả `capabilities` (xem useCapability): backend vẫn
  // là nơi từ chối thật, nên chỉ ẩn nút khi đã BIẾT chắc là không có quyền.
  const canReview = useCapability("kb.admin").allowed;
  const [retiring, setRetiring] = useState<KbDocument | null>(null);

  if (loading) return <Spinner label="Đang tải danh sách văn bản…" />;
  if (error) return <ErrorNote message="Không tải được danh sách văn bản — có thể bạn thiếu quyền kb.admin." />;
  if (documents.length === 0) {
    return <EmptyState title="Không có văn bản nào khớp" hint="Thử bỏ bớt bộ lọc, hoặc tải văn bản lên bằng biểu mẫu phía trên." />;
  }

  return (
    <div className="overflow-x-auto rounded-2xl border border-line">
      <table className="w-full min-w-[64rem] text-left text-sm">
        <caption className="sr-only">Danh sách văn bản trong kho</caption>
        <thead className="bg-card-2 text-xs uppercase text-muted">
          <tr>
            <th scope="col" className="px-4 py-3">Văn bản</th>
            <th scope="col" className="px-4 py-3">Trạng thái</th>
            <th scope="col" className="px-4 py-3">Danh mục</th>
            <th scope="col" className="px-4 py-3">Phạm vi áp dụng</th>
            <th scope="col" className="px-4 py-3">Hiệu lực</th>
            <th scope="col" className="px-4 py-3">Quyền xem</th>
            <th scope="col" className="px-4 py-3">Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((d) => {
            const status = docStatusLabel(d.status);
            const provenance = docProvenanceLabel(d.provenance);
            const hold = docHoldNote(d);
            // Danh sách KHÔNG có `processing` ⇒ chỉ kết luận được "chưa trích được
            // chữ" từ `chunk_count`; verdict đủ ba mức nằm ở màn chi tiết.
            const progress = processingLabel(d);
            return (
              <tr key={d.id} className="border-t border-line-soft align-top">
                <td className="px-4 py-3">
                  <p className="font-medium text-ink">{d.title}</p>
                  <p className="text-xs text-muted">
                    #{d.id}
                    {d.doc_code ? ` · ${d.doc_code}` : ""}
                    {d.version != null ? ` · bản ${d.version}` : ""}
                    {d.chunk_count ? ` · ${d.chunk_count} đoạn` : ""}
                  </p>
                </td>
                <td className="px-4 py-3">
                  <Badge className={status.cls}>{status.text}</Badge>
                  {progress && <p className="mt-1"><Badge className={progress.cls}>{progress.text}</Badge></p>}
                  {provenance && <p className="mt-1 text-xs text-muted">{provenance}</p>}
                  {/*
                    Văn bản bị GIỮ (R-8 chưa đầy đủ · R-12 chữ vỡ · R-17 chỉ có liên
                    kết): nói VÌ SAO + CẦN LÀM GÌ thay vì chỉ ném mã lỗi ra màn.
                    Mã lạ (chưa có bản dịch) vẫn hiện nguyên văn — không ẩn đi.
                  */}
                  {hold ? (
                    <div className="mt-1 text-xs">
                      <p className="text-ink">{hold.why}</p>
                      <p className="mt-0.5 text-muted">Cần làm: {hold.todo}</p>
                    </div>
                  ) : (
                    d.error_code && <p className="mt-1 text-xs text-status-err">{d.error_code}</p>
                  )}
                  {d.status === LINK_ONLY && d.external_url && (
                    <p className="mt-1 break-all text-xs text-muted">{d.external_url}</p>
                  )}
                </td>
                <td className="px-4 py-3 text-xs">
                  {d.category_label
                    ? <Badge className="bg-card-2 text-ink">{d.category_label}</Badge>
                    : <span className="text-muted">Chưa phân loại</span>}
                </td>
                <td className="px-4 py-3">
                  {d.scopes.length === 0 ? (
                    <span className="text-xs text-status-warn">Chưa khai phạm vi</span>
                  ) : (
                    <span className="flex flex-wrap gap-1">
                      {d.scopes.map((s) => (
                        <Badge key={s.id} className="bg-status-info-bg text-status-info">{s.label}</Badge>
                      ))}
                    </span>
                  )}
                </td>
                <td className="px-4 py-3 text-xs text-muted">{effectiveWindow(d.effective_from, d.effective_to)}</td>
                <td className="px-4 py-3 text-xs text-muted">{audienceLabel(d.audience)}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-col items-start gap-1">
                    {onOpen && (
                      <Button
                        variant="ghost"
                        className={ACTION_CLS}
                        onClick={() => onOpen(d.id)}
                        aria-label={`Xem chi tiết văn bản: ${d.title}`}
                      >
                        <FileSearch className="h-3.5 w-3.5" aria-hidden="true" />
                        Chi tiết
                      </Button>
                    )}
                    {d.status === OCR_REVIEW
                      ? canReview && <OcrReviewActions documentId={d.id} title={d.title} />
                      : d.status !== "archived" && (
                          <Button
                            variant="ghost"
                            className={ACTION_CLS}
                            onClick={() => setRetiring(d)}
                            aria-label={`Gỡ văn bản: ${d.title}`}
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                            Gỡ
                          </Button>
                        )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {retiring && (
        <DocumentRetireDialog doc={retiring} mode="archive" onClose={() => setRetiring(null)} />
      )}
    </div>
  );
}
