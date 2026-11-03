/**
 * Panel "Báo lỗi & góp ý" (spec platform-feedback R-2, R-5, R-6, R-8, AD-11, AD-13): Modal có focus trap
 * (Esc đóng, trả focus về nút nổi). Bản nháp (loại, mức độ, mô tả, tệp) nằm ở `FeedbackButton` để panel
 * ẩn trong lúc chụp/quay mà không mất dữ liệu; panel chỉ hiển thị + gửi.
 */
import { useId } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, RequiredMark, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { buildCreateForm, feedbackApi } from "@/lib/feedbackApi";
import {
  FEEDBACK_CATEGORIES, FEEDBACK_SEVERITIES, type Feedback, type FeedbackCategory, type FeedbackLimits,
  type FeedbackSeverity,
} from "@/lib/feedbackTypes";
import type { CaptureErrorCode } from "@/components/feedback/screenCapture";
import type { FeedbackContext } from "@/components/feedback/diagnostics";
import { CATEGORY_LABELS, FEEDBACK_MSG, SEVERITY_LABELS } from "@/components/feedback/feedbackMessages";
import { FeedbackAttachments } from "@/components/feedback/FeedbackAttachments";
import { FeedbackContextPreview } from "@/components/feedback/FeedbackContextPreview";
import { FEEDBACK_KEYS } from "@/components/feedback/useFeedbackSettings";

const MSG = defineMessages({
  title: { id: "feedback.panel.title", defaultMessage: "Báo lỗi & góp ý", description: "Tiêu đề panel báo lỗi" },
  intro: { id: "feedback.panel.intro", defaultMessage: "Gửi lỗi, câu hỏi cách dùng hoặc góp ý cho team AI. Bạn sẽ nhận mã báo cáo để theo dõi.", description: "Mô tả ngắn đầu panel" },
  category: { id: "feedback.panel.category", defaultMessage: "Loại", description: "Nhãn chọn loại báo cáo" },
  severity: { id: "feedback.panel.severity", defaultMessage: "Mức độ", description: "Nhãn chọn mức độ ảnh hưởng" },
  description: { id: "feedback.panel.description", defaultMessage: "Mô tả", description: "Nhãn ô mô tả" },
  descriptionPlaceholder: { id: "feedback.panel.description-placeholder", defaultMessage: "Bạn đang làm gì, điều gì xảy ra, bạn mong đợi điều gì?", description: "Placeholder ô mô tả" },
  descriptionHint: { id: "feedback.panel.description-hint", defaultMessage: "Bắt buộc, tối đa {max} ký tự ({used}/{max}).", description: "Gợi ý dưới ô mô tả; {used} = số ký tự đã nhập" },
  descriptionMissing: { id: "feedback.panel.description-missing", defaultMessage: "Hãy nhập mô tả để gửi.", description: "Lý do nút gửi bị khoá khi mô tả trống" },
  privacy: { id: "feedback.panel.privacy", defaultMessage: "Ảnh chụp và video có thể chứa dữ liệu trên màn hình của bạn (tên khách hàng, số điện thoại…). Hãy kiểm tra trước khi gửi. Thông tin gửi kèm đã được che token, email và số điện thoại.", description: "Cảnh báo quyền riêng tư trong panel" },
  retention: { id: "feedback.panel.retention", defaultMessage: "Tệp đính kèm được lưu {days} ngày, hoặc {closedDays} ngày sau khi báo cáo đóng.", description: "Thời hạn lưu tệp đính kèm (R-16); {days}, {closedDays} = số ngày từ settings" },
  submit: { id: "feedback.panel.submit", defaultMessage: "Gửi đến team AI", description: "Nút gửi báo cáo" },
  submitting: { id: "feedback.panel.submitting", defaultMessage: "Đang gửi…", description: "Trạng thái đang gửi báo cáo" },
  cancel: { id: "feedback.panel.cancel", defaultMessage: "Huỷ", description: "Nút đóng panel không gửi" },
  submitError: { id: "feedback.panel.submit-error", defaultMessage: "Không gửi được báo cáo — vui lòng thử lại.", description: "Lỗi chung khi gửi thất bại" },
  success: { id: "feedback.panel.success", defaultMessage: "Đã ghi nhận – {code}", description: "Thông báo gửi thành công; {code} = mã FB-xxxx (là link tới chi tiết)" },
  successHint: { id: "feedback.panel.success-hint", defaultMessage: "Team AI sẽ xem và cập nhật trạng thái. Bạn theo dõi và trả lời trong trang Báo cáo của tôi.", description: "Giải thích sau khi gửi thành công" },
  another: { id: "feedback.panel.another", defaultMessage: "Gửi báo cáo khác", description: "Nút bắt đầu báo cáo mới sau khi gửi" },
  close: { id: "feedback.panel.close", defaultMessage: "Đóng", description: "Nút đóng panel sau khi gửi" },
});

const FIELD_CLASS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export interface FeedbackDraft {
  category: FeedbackCategory;
  severity: FeedbackSeverity;
  description: string;
  files: File[];
}

export function FeedbackPanel({
  open, onClose, draft, onDraftChange, limits, context, fileProblem, notice,
  onAddFiles, onRemoveFile, onScreenshot, onRecord, submitted, onSubmitted, onNew,
}: {
  open: boolean;
  onClose: () => void;
  draft: FeedbackDraft;
  onDraftChange: (patch: Partial<FeedbackDraft>) => void;
  limits: FeedbackLimits;
  context: FeedbackContext;
  fileProblem: string | null;
  notice: CaptureErrorCode | null;
  onAddFiles: (files: File[]) => void;
  onRemoveFile: (index: number) => void;
  onScreenshot: () => void;
  onRecord: () => void;
  submitted: Feedback | null;
  onSubmitted: (feedback: Feedback) => void;
  onNew: () => void;
}) {
  const id = useId();
  const formId = `${id}-form`;
  const hintId = `${id}-description-hint`;
  const missingId = `${id}-description-missing`;
  const queryClient = useQueryClient();
  const send = useMutation({
    mutationFn: () => feedbackApi.submit(buildCreateForm({
      category: draft.category, severity: draft.severity, description: draft.description.trim(),
      context, files: draft.files,
    })),
    onSuccess: (feedback) => {
      void queryClient.invalidateQueries({ queryKey: FEEDBACK_KEYS.mine });
      onSubmitted(feedback);
    },
  });

  const missing = draft.description.trim() === "";
  const blocked = missing || fileProblem !== null || send.isPending;

  if (submitted) {
    const detailPath = `/feedback/${encodeURIComponent(submitted.feedback_id)}`;
    return (
      <Modal
        open={open} onClose={onClose} title={t(MSG.title)} size="lg"
        footer={(
          <>
            <Link to="/feedback" onClick={onClose} className="mr-auto text-sm font-medium text-accent hover:underline">{t(FEEDBACK_MSG.myReports)}</Link>
            <Button type="button" variant="ghost" onClick={onNew}>{t(MSG.another)}</Button>
            <Button type="button" onClick={onClose}>{t(MSG.close)}</Button>
          </>
        )}
      >
        <div className="flex flex-col gap-2" role="status">
          <p className="text-lg font-semibold text-status-ok">
            {tNode(MSG.success, {
              code: <Link to={detailPath} onClick={onClose} className="underline">{submitted.code}</Link>,
            })}
          </p>
          <p className="text-sm text-muted">{t(MSG.successHint)}</p>
        </div>
      </Modal>
    );
  }

  return (
    <Modal
      open={open} onClose={onClose} title={t(MSG.title)} size="lg"
      footer={(
        <>
          <Link to="/feedback" onClick={onClose} className="mr-auto text-sm font-medium text-accent hover:underline">{t(FEEDBACK_MSG.myReports)}</Link>
          <Button type="button" variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button type="submit" form={formId} disabled={blocked} aria-describedby={missing ? missingId : undefined}>
            {send.isPending ? t(MSG.submitting) : t(MSG.submit)}
          </Button>
        </>
      )}
    >
      <form
        id={formId}
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!blocked) send.mutate();
        }}
      >
        <p className="text-sm text-muted">{t(MSG.intro)}</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-category`} className="text-sm font-medium text-ink">{t(MSG.category)}</label>
            <select
              id={`${id}-category`} className={FIELD_CLASS} value={draft.category}
              onChange={(e) => onDraftChange({ category: e.target.value as FeedbackCategory })}
            >
              {FEEDBACK_CATEGORIES.map((c) => <option key={c} value={c}>{t(CATEGORY_LABELS[c])}</option>)}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor={`${id}-severity`} className="text-sm font-medium text-ink">{t(MSG.severity)}</label>
            <select
              id={`${id}-severity`} className={FIELD_CLASS} value={draft.severity}
              onChange={(e) => onDraftChange({ severity: e.target.value as FeedbackSeverity })}
            >
              {FEEDBACK_SEVERITIES.map((s) => <option key={s} value={s}>{t(SEVERITY_LABELS[s])}</option>)}
            </select>
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${id}-description`} className="text-sm font-medium text-ink">
            {t(MSG.description)}
            <RequiredMark />
          </label>
          <textarea
            id={`${id}-description`} className={FIELD_CLASS} rows={5} required
            maxLength={limits.max_description} value={draft.description}
            placeholder={t(MSG.descriptionPlaceholder)}
            aria-describedby={missing ? `${hintId} ${missingId}` : hintId}
            aria-invalid={missing || undefined}
            onChange={(e) => onDraftChange({ description: e.target.value })}
          />
          <p id={hintId} className="text-xs text-muted">
            {t(MSG.descriptionHint, { max: limits.max_description, used: draft.description.length })}
          </p>
          {missing && <p id={missingId} className="text-xs text-status-warn">{t(MSG.descriptionMissing)}</p>}
        </div>
        <FeedbackAttachments
          idPrefix={`${id}-panel`} files={draft.files} limits={limits} problem={fileProblem} notice={notice}
          onAddFiles={onAddFiles} onRemove={onRemoveFile} onScreenshot={onScreenshot} onRecord={onRecord}
          disabled={send.isPending}
        />
        <FeedbackContextPreview context={context} />
        <p className="rounded-xl bg-status-warn-bg px-3 py-2 text-xs text-status-warn">{t(MSG.privacy)}</p>
        <p className="text-xs text-muted">
          {t(MSG.retention, { days: limits.attachment_retention_days, closedDays: limits.closed_retention_days })}
        </p>
        {send.isPending && <Spinner label={t(MSG.submitting)} />}
        {send.isError && <ErrorNote message={formatApiError(send.error, t(MSG.submitError))} />}
      </form>
    </Modal>
  );
}
