/**
 * Chi tiết một báo cáo trên `/feedback/:feedbackId` (spec platform-feedback R-9, R-10, AD-11): Modal trên
 * trang danh sách — mô tả, loại/mức độ/trạng thái, dòng thời gian + tệp tải được, form trả lời.
 * `GET /feedback/{id}` trả LỒNG `{feedback, events, attachments}`; không phải của mình ⇒ 404.
 * Lead của mảng (1c, R-21, AD-37) mở được báo cáo của người cùng mảng nhưng CHỈ XEM: `canReply` = người xem
 * là người báo ⇒ không phải thì ẩn form trả lời (backend cũng trả 404 cho lượt trả lời đó).
 */
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { enumLabel } from "@/lib/enumLabel";
import { fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { feedbackApi } from "@/lib/feedbackApi";
import { CATEGORY_LABELS, SEVERITY_LABELS } from "@/components/feedback/feedbackMessages";
import { FeedbackStatusBadge } from "@/components/feedback/FeedbackStatusBadge";
import { FeedbackTimeline } from "@/components/feedback/FeedbackTimeline";
import { FeedbackReplyForm } from "@/components/feedback/FeedbackReplyForm";
import { FEEDBACK_KEYS, isFeedbackEnabled, useFeedbackSettings } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  title: { id: "feedback.detail.title", defaultMessage: "Báo cáo {code}", description: "Tiêu đề Modal chi tiết; {code} = mã FB-xxxx" },
  titleLoading: { id: "feedback.detail.title-loading", defaultMessage: "Chi tiết báo cáo", description: "Tiêu đề Modal khi chưa tải xong" },
  loading: { id: "feedback.detail.loading", defaultMessage: "Đang tải báo cáo…", description: "Spinner tải chi tiết" },
  loadError: { id: "feedback.detail.load-error", defaultMessage: "Không tải được báo cáo — có thể mã không đúng hoặc báo cáo không phải của bạn.", description: "Lỗi tải chi tiết" },
  readOnly: { id: "feedback.detail.read-only", defaultMessage: "Bạn đang xem báo cáo của người khác — chỉ xem, không trả lời được.", description: "Lead (tab Của mảng / Tất cả) mở báo cáo của người khác (chỉ xem)" },
  category: { id: "feedback.detail.category", defaultMessage: "Loại", description: "Nhãn loại" },
  severity: { id: "feedback.detail.severity", defaultMessage: "Mức độ", description: "Nhãn mức độ" },
  status: { id: "feedback.detail.status", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  created: { id: "feedback.detail.created", defaultMessage: "Gửi lúc", description: "Nhãn thời điểm gửi" },
  description: { id: "feedback.detail.description", defaultMessage: "Mô tả", description: "Nhãn mô tả của báo cáo" },
  closed: { id: "feedback.detail.closed", defaultMessage: "Báo cáo đã đóng — không trả lời thêm được. Gửi báo cáo mới nếu vẫn còn vấn đề.", description: "Khi báo cáo đã đóng" },
  expired: { id: "feedback.detail.expired-attachments", defaultMessage: "{n} tệp đã hết hạn lưu và đã được xoá.", description: "Số tệp đính kèm đã hết hạn lưu và bị xoá (R-16); {n} = số tệp" },
});

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-sm text-ink">{children}</dd>
    </div>
  );
}

/**
 * `viewerSub`: `username` của `/auth/me` (cùng giá trị server ghi vào `reporter_sub`); `null` khi chưa biết.
 * `readOnlyFallback`: dùng khi chưa biết người xem — mở từ tab "Của mảng" ⇒ coi là chỉ xem.
 * `viewerCanTriage`: team AI (`feedback.triage`) trả lời được mọi báo cáo (backend ghi `actor_kind=team`) —
 * giữ hành vi trước 1c khi team AI mở liên kết `/feedback/{id}` (vd từ tệp xuất); chỉ lead mới bị chỉ xem.
 */
function canReplyTo(reporterSub: string, viewerSub: string | null | undefined, readOnlyFallback: boolean): boolean {
  return viewerSub ? reporterSub === viewerSub : !readOnlyFallback;
}

export function FeedbackDetailModal({
  feedbackId, onClose, viewerSub = null, readOnlyFallback = false, viewerCanTriage = false,
}: {
  feedbackId: string;
  onClose: () => void;
  viewerSub?: string | null;
  readOnlyFallback?: boolean;
  viewerCanTriage?: boolean;
}) {
  const detail = useQuery({
    queryKey: FEEDBACK_KEYS.detail(feedbackId),
    queryFn: () => feedbackApi.get(feedbackId),
    retry: false,
  });
  const settings = useFeedbackSettings();
  const fb = detail.data?.feedback;
  const isReporter = fb ? canReplyTo(fb.reporter_sub, viewerSub, readOnlyFallback) : false;
  const canReply = isReporter || (Boolean(fb) && viewerCanTriage);

  return (
    <Modal open onClose={onClose} size="lg" title={fb ? t(MSG.title, { code: fb.code }) : t(MSG.titleLoading)}>
      {detail.isLoading && <Spinner label={t(MSG.loading)} />}
      {detail.isError && <ErrorNote message={formatApiError(detail.error, t(MSG.loadError))} />}
      {detail.data && fb && (
        <div className="flex flex-col gap-4">
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Meta label={t(MSG.category)}>{enumLabel(CATEGORY_LABELS, fb.category, "feedback.category")}</Meta>
            <Meta label={t(MSG.severity)}>{enumLabel(SEVERITY_LABELS, fb.severity, "feedback.severity")}</Meta>
            <Meta label={t(MSG.status)}><FeedbackStatusBadge status={fb.status} /></Meta>
            <Meta label={t(MSG.created)}>{fmtDateTime(fb.created_at)}</Meta>
          </dl>
          <div>
            <p className="text-xs text-muted">{t(MSG.description)}</p>
            <p className="mt-1 whitespace-pre-wrap break-words text-sm text-ink [overflow-wrap:anywhere]" data-i18n="user-content">
              {fb.description}
            </p>
          </div>
          <FeedbackTimeline
            feedbackId={fb.feedback_id} events={detail.data.events} attachments={detail.data.attachments}
            viewerIsReporter={isReporter}
          />
          {detail.data.expired_attachments > 0 && (
            <p className="text-sm text-muted">{t(MSG.expired, { n: detail.data.expired_attachments })}</p>
          )}
          {!canReply ? (
            <p className="text-sm text-muted">{t(MSG.readOnly)}</p>
          ) : fb.status === "closed" ? (
            <p className="text-sm text-muted">{t(MSG.closed)}</p>
          ) : settings.data && isFeedbackEnabled(settings) ? (
            <FeedbackReplyForm feedbackId={fb.feedback_id} limits={settings.data.limits} needInfo={fb.status === "need_info"} />
          ) : null}
        </div>
      )}
    </Modal>
  );
}
