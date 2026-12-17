/**
 * Khối "Nội dung mail" của phiếu duyệt GỬI THƯ (spec approval-mail-row-reject-note R-9, R-10): hiện
 * đúng nội dung tệp `body_ref` mà bước gửi sẽ gửi — giữ xuống dòng, chữ đậm, bảng, link bấm được (tab
 * mới) — để người duyệt đọc được thư trước khi đồng ý.
 *
 * Chỉ gọi API khi phiếu có `mail_view`, còn chờ và người xem quyết định được (`can_decide !== false`);
 * ngược lại hiện câu giải thích, KHÔNG gọi (server cũng từ chối: phiếu xong / không phải người duyệt).
 * HTML từ server là chưa tin cậy ⇒ đi qua `sanitizePreviewHtml` (DOMPurify allowlist: không script,
 * không style, không ảnh từ ngoài) ngay trong `queryFn`, rồi `SafeHtml` gắn DOM đã parse — không
 * `dangerouslySetInnerHTML`. Mỗi lần đọc server ghi nhật ký ⇒ không tự đọc lại khi đổi cửa sổ, `gcTime`
 * ngắn để HTML thư không nằm lâu trong bộ nhớ.
 *
 * Không đọc được thì KHÔNG khoá nút Đồng ý (hôm nay người duyệt cũng chưa thấy nội dung): lỗi hiện rõ
 * kèm nút Thử lại, không bao giờ để trống im lặng.
 */
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { FileText } from "lucide-react";
import { ErrorNote, Spinner } from "@/components/ui";
import { SafeHtml, isBlankHtml } from "@/components/runs/preview/SafeHtml";
import { sanitizePreviewHtml } from "@/lib/artifactPreview/parseDocx";
import { approvalMailBodyApi, mailBodyErrorMessage } from "@/lib/approvalMailBodyApi";
import { mailViewOf } from "@/lib/approvalMailView";
import type { Approval } from "@/lib/approvalsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  heading: { id: "work.approvals.mail-body.heading", defaultMessage: "Nội dung mail", description: "Tiêu đề khối nội dung thư (phần thân mail sẽ gửi) trên phiếu duyệt gửi thư" },
  loading: { id: "work.approvals.mail-body.loading", defaultMessage: "Đang tải nội dung mail…", description: "Đang tải nội dung thư của phiếu duyệt" },
  empty: { id: "work.approvals.mail-body.empty", defaultMessage: "Thư không có nội dung để hiển thị.", description: "Thư của phiếu duyệt không có chữ hay ảnh nào để hiện" },
  unavailable: { id: "work.approvals.mail-body.unavailable", defaultMessage: "Nội dung mail chỉ xem được khi phiếu còn chờ và bạn là người duyệt", description: "Giải thích vì sao không hiện nội dung thư: phiếu đã xong hoặc người xem không phải người duyệt" },
});

/** Cùng khoá gốc cho mọi phiếu; KHÔNG nằm dưới `["approvals"]` để một lần quyết định lỗi không kéo đọc thư lại. */
const MAIL_BODY_KEY = "approval-mail-body";
const MAIL_BODY_CACHE_MS = 60_000;

export function MailBodyPanel({ approval }: { approval: Approval }) {
  const hasMail = mailViewOf(approval) !== null;
  const readable = hasMail && approval.status === "pending" && approval.can_decide !== false;
  const approvalId = approval.approval_id;
  const body = useQuery({
    queryKey: [MAIL_BODY_KEY, approvalId],
    queryFn: async ({ signal }) => sanitizePreviewHtml((await approvalMailBodyApi.get(approvalId, signal)).html),
    enabled: readable,
    retry: false,
    gcTime: MAIL_BODY_CACHE_MS,
    staleTime: MAIL_BODY_CACHE_MS,
    refetchOnWindowFocus: false,
  });
  if (!hasMail) return null;

  let content: ReactNode;
  if (!readable) {
    content = <p className="text-sm text-muted" data-testid="mail-body-unavailable">{t(MSG.unavailable)}</p>;
  } else if (body.isError) {
    content = <ErrorNote message={mailBodyErrorMessage(body.error)} onRetry={() => void body.refetch()} />;
  } else if (body.data === undefined) {
    content = <Spinner label={t(MSG.loading)} />;
  } else if (isBlankHtml(body.data)) {
    content = <p className="text-sm text-muted" data-testid="mail-body-empty">{t(MSG.empty)}</p>;
  } else {
    content = (
      <div className="max-h-96 scrollbar-ui overflow-auto rounded-lg border border-line bg-card px-3 py-2">
        <SafeHtml html={body.data} testId="mail-body-content" />
      </div>
    );
  }

  return (
    <section data-testid="mail-body" className="rounded-xl border border-line bg-card-2 px-4 py-3">
      <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-ink">
        <FileText className="h-4 w-4 text-accent" aria-hidden="true" />
        {t(MSG.heading)}
      </h3>
      {content}
    </section>
  );
}
