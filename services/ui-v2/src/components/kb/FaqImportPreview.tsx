/**
 * Phần hiển thị kết quả của hộp thoại "Nhập FAQ từ tệp" (spec kb-faq-excel-import R-9): bảng
 * xem trước từng dòng (lỗi lên đầu), nhãn mã lý do và câu lỗi cấp tệp. Tách khỏi
 * `FaqImportDialog.tsx` để mỗi tệp ≤ 300 dòng (rules.md G5).
 */
import { ApiError } from "@/lib/http";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import {
  faqImportErrorOf, type KbFaqImportAction, type KbFaqImportReason, type KbFaqImportRow,
} from "@/lib/kbFaqImportApi";
import { Badge } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  reasonMissingQuestion: { id: "kb.faq-import-preview.reason-missing-question", defaultMessage: "Thiếu câu hỏi", description: "Lý do dòng bị lỗi: ô Câu hỏi trống" },
  reasonMissingAnswer: { id: "kb.faq-import-preview.reason-missing-answer", defaultMessage: "Thiếu đáp án", description: "Lý do dòng bị lỗi: ô Đáp án trống" },
  reasonTooLong: { id: "kb.faq-import-preview.reason-too-long", defaultMessage: "Câu hỏi hoặc đáp án quá dài", description: "Lý do dòng bị lỗi: vượt độ dài tối đa" },
  reasonTooManyParaphrases: { id: "kb.faq-import-preview.reason-too-many-paraphrases", defaultMessage: "Quá nhiều cách hỏi khác", description: "Lý do dòng bị lỗi: vượt số cách hỏi khác tối đa" },
  reasonSectionNotFound: { id: "kb.faq-import-preview.reason-section-not-found", defaultMessage: "Không tìm thấy mục nguồn trong văn bản", description: "Lý do dòng bị lỗi: ô Mục nguồn không khớp mục nào hoặc khớp nhiều mục" },
  reasonGroundingBlocked: { id: "kb.faq-import-preview.reason-grounding-blocked", defaultMessage: "Đáp án không bám văn bản nguồn", description: "Lý do dòng bị lỗi: cổng bám văn bản từ chối (ví dụ số liệu không có trong mục nguồn)" },
  reasonDuplicateExisting: { id: "kb.faq-import-preview.reason-duplicate-existing", defaultMessage: "Câu hỏi đã có trong văn bản này", description: "Lý do bỏ qua dòng: trùng đúng một FAQ đang có" },
  reasonDuplicateInFile: { id: "kb.faq-import-preview.reason-duplicate-in-file", defaultMessage: "Câu hỏi trùng một dòng khác trong tệp", description: "Lý do bỏ qua dòng: trùng dòng trước đó trong cùng tệp" },
  actionNew: { id: "kb.faq-import-preview.action-new", defaultMessage: "Nhập (Chờ duyệt)", description: "Kết quả dòng: sẽ được nhập, vào Chờ duyệt" },
  actionSkip: { id: "kb.faq-import-preview.action-skip", defaultMessage: "Bỏ qua", description: "Kết quả dòng: không nhập, không phải lỗi" },
  actionError: { id: "kb.faq-import-preview.action-error", defaultMessage: "Lỗi — không nhập", description: "Kết quả dòng: lỗi, không nhập" },
  caption: { id: "kb.faq-import-preview.caption", defaultMessage: "Xem trước từng dòng của tệp nhập FAQ", description: "Caption ẩn của bảng xem trước" },
  colLine: { id: "kb.faq-import-preview.col-line", defaultMessage: "Dòng", description: "Tiêu đề cột: số dòng trong tệp" },
  colQuestion: { id: "kb.faq-import-preview.col-question", defaultMessage: "Câu hỏi", description: "Tiêu đề cột" },
  colResult: { id: "kb.faq-import-preview.col-result", defaultMessage: "Kết quả", description: "Tiêu đề cột" },
  colReason: { id: "kb.faq-import-preview.col-reason", defaultMessage: "Lý do", description: "Tiêu đề cột" },
  hidden: { id: "kb.faq-import-preview.hidden", defaultMessage: "… và {n} dòng nữa (dòng lỗi và dòng bỏ qua đã hiện ở trên).", description: "Số dòng không hiện trong bảng xem trước; {n} = số dòng" },
  nearDup: { id: "kb.faq-import-preview.near-dup", defaultMessage: "nghi trùng FAQ đã có", description: "Cảnh báo trên dòng đã ghi: câu hỏi gần giống một FAQ có sẵn" },
  errFile: { id: "kb.faq-import-preview.err-file", defaultMessage: "Tệp không hợp lệ.", description: "Lỗi cấp tệp khi server không kèm câu riêng" },
  errNothing: { id: "kb.faq-import-preview.err-nothing", defaultMessage: "Không có dòng nào để nhập.", description: "Lỗi: xác nhận nhập khi không có dòng hợp lệ" },
  errRow: { id: "kb.faq-import-preview.err-row", defaultMessage: "Dòng {line} bị từ chối: {reason}. Không FAQ nào được nhập.", description: "Lỗi: một dòng bị từ chối khi ghi nên cả tệp bị huỷ; {line} = số dòng, {reason} = lý do" },
  errRowGeneric: { id: "kb.faq-import-preview.err-row-generic", defaultMessage: "một dòng bị từ chối", description: "Lý do thay thế khi server không nêu mã lý do của dòng" },
  errRowRefused: { id: "kb.faq-import-preview.err-row-refused", defaultMessage: "bị từ chối khi lưu", description: "Lý do FAQ_IMPORT_ROW_REFUSED reason=refused: quy tắc FAQ từ chối dòng lúc ghi" },
  errRowWriteFailed: { id: "kb.faq-import-preview.err-row-write-failed", defaultMessage: "lỗi hệ thống khi lưu", description: "Lý do FAQ_IMPORT_ROW_REFUSED reason=write_failed: lỗi hệ thống lúc ghi" },
  errForbidden: { id: "kb.faq-import-preview.err-forbidden", defaultMessage: "Bạn không có quyền nhập FAQ vào văn bản này.", description: "Lỗi 403 khi nhập FAQ" },
  errReadOnly: { id: "kb.faq-import-preview.err-read-only", defaultMessage: "Tài khoản Quản trị chỉ được xem, không nhập FAQ.", description: "Lỗi: quản trị chỉ xem" },
  errNotEligible: { id: "kb.faq-import-preview.err-not-eligible", defaultMessage: "Văn bản này chưa mở để thêm FAQ.", description: "Lỗi 409: văn bản không đủ điều kiện nhận FAQ" },
  errStage: { id: "kb.faq-import-preview.err-stage", defaultMessage: "Không xác định được bước duyệt cho FAQ nhập. Liên hệ quản trị để kiểm tra chuỗi duyệt.", description: "Lỗi 409: không xác định được bước duyệt" },
  errGeneric: { id: "kb.faq-import-preview.err-generic", defaultMessage: "Không nhập được FAQ từ tệp. Vui lòng thử lại.", description: "Lỗi chung khi gọi nhập FAQ" },
});

const REASON_LABEL: Record<KbFaqImportReason, () => string> = {
  missing_question: () => t(MSG.reasonMissingQuestion),
  missing_answer: () => t(MSG.reasonMissingAnswer),
  too_long: () => t(MSG.reasonTooLong),
  too_many_paraphrases: () => t(MSG.reasonTooManyParaphrases),
  section_not_found: () => t(MSG.reasonSectionNotFound),
  grounding_blocked: () => t(MSG.reasonGroundingBlocked),
  duplicate_existing: () => t(MSG.reasonDuplicateExisting),
  duplicate_in_file: () => t(MSG.reasonDuplicateInFile),
};

/** Nhãn của mã lý do; mã lạ (backend thêm sau) hiện nguyên mã, không làm vỡ màn. */
export function importReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "";
  return (REASON_LABEL as Record<string, (() => string) | undefined>)[reason]?.() ?? reason;
}

const ACTION_BADGE: Record<KbFaqImportAction, { text: () => string; cls: string; rank: number }> = {
  error: { text: () => t(MSG.actionError), cls: "bg-status-err-bg text-status-err", rank: 0 },
  skip: { text: () => t(MSG.actionSkip), cls: "bg-line-soft text-muted", rank: 1 },
  new: { text: () => t(MSG.actionNew), cls: "bg-status-ok-bg text-status-ok", rank: 2 },
};

/** Số dòng hiện trong bảng xem trước (lỗi, bỏ qua lên đầu). */
export const PREVIEW_ROWS = 100;

/** Dòng lỗi lên đầu, rồi bỏ qua, rồi nhập; cùng loại thì theo số dòng. */
export function sortedForReview(rows: KbFaqImportRow[]): KbFaqImportRow[] {
  return [...rows].sort((a, b) =>
    (ACTION_BADGE[a.action]?.rank ?? 9) - (ACTION_BADGE[b.action]?.rank ?? 9) || a.line - b.line);
}

/** Câu lỗi hiện cho người dùng, theo mã của backend; ưu tiên `message_vi` của server. */
export function importErrorText(err: unknown): string {
  const body = faqImportErrorOf(err);
  const code = body?.error;
  if (code === "FAQ_IMPORT_ROW_REFUSED" && body?.line != null) {
    const reason = (body.reason === "refused" ? t(MSG.errRowRefused)
      : body.reason === "write_failed" ? t(MSG.errRowWriteFailed)
        : importReasonLabel(body.reason)) || t(MSG.errRowGeneric);
    // `detail` only: the server's `message_vi` already repeats "Dòng n bị từ chối …".
    const detail = body.detail?.trim();
    return `${t(MSG.errRow, { line: body.line, reason })}${detail ? ` ${detail}` : ""}`;
  }
  const fallback = (() => {
    switch (code) {
      case "FAQ_IMPORT_FILE_INVALID": return t(MSG.errFile);
      case "FAQ_IMPORT_NOTHING_TO_APPLY": return t(MSG.errNothing);
      case "ADMIN_READ_ONLY": return t(MSG.errReadOnly);
      case "FORBIDDEN_FAQ_EDIT": case "FORBIDDEN_DEPARTMENT": return t(MSG.errForbidden);
      case "DOCUMENT_NOT_ELIGIBLE": return t(MSG.errNotEligible);
      case "STAGE_AMBIGUOUS": return t(MSG.errStage);
      default: return err instanceof ApiError && err.status === 403 ? t(MSG.errForbidden) : t(MSG.errGeneric);
    }
  })();
  return faqErrorMessage(err, fallback);
}

/** Bảng xem trước/kết quả từng dòng; `rows` có thể rỗng (không vẽ gì). */
export function FaqImportPreview({ rows }: { rows: KbFaqImportRow[] }) {
  if (rows.length === 0) return null;
  const sorted = sortedForReview(rows);
  const hidden = Math.max(0, sorted.length - PREVIEW_ROWS);
  return (
    <div className="max-h-80 scrollbar-ui overflow-auto rounded-xl border border-line">
      <table className="w-full min-w-[40rem] text-left text-xs">
        <caption className="sr-only">{t(MSG.caption)}</caption>
        <thead className="bg-card-2 uppercase text-muted">
          <tr>
            <th scope="col" className="px-3 py-2">{t(MSG.colLine)}</th>
            <th scope="col" className="px-3 py-2">{t(MSG.colQuestion)}</th>
            <th scope="col" className="px-3 py-2">{t(MSG.colResult)}</th>
            <th scope="col" className="px-3 py-2">{t(MSG.colReason)}</th>
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, PREVIEW_ROWS).map((row) => {
            const badge = ACTION_BADGE[row.action] ?? ACTION_BADGE.skip;
            const notes = [
              importReasonLabel(row.reason),
              row.detail ?? "",
              ...(row.warnings.includes("near_duplicate") ? [t(MSG.nearDup)] : []),
            ].filter(Boolean);
            return (
              <tr key={row.line} className="border-t border-line-soft align-top" data-testid={`faq-import-row-${row.line}`}>
                <td className="px-3 py-2 text-muted">{row.line}</td>
                <td className="px-3 py-2" data-i18n="user-content">{row.question || "—"}</td>
                <td className="px-3 py-2"><Badge className={badge.cls}>{badge.text()}</Badge></td>
                <td className="px-3 py-2 text-muted" data-i18n="user-content">{notes.join(" · ") || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {hidden > 0 && (
        <p className="border-t border-line-soft px-3 py-2 text-xs text-muted">{t(MSG.hidden, { n: hidden })}</p>
      )}
    </div>
  );
}
