/**
 * Hai hộp thoại của công tắc tạm dừng chatbot (spec kb-doc-faq-lifecycle v2 R-40, R-41;
 * mockup Cấu hình → Kill switch):
 *  - **Tắt**: lý do BẮT BUỘC + ô tick xác nhận (thiếu một trong hai ⇒ báo ngay, không gửi;
 *    server vẫn kiểm lại và trả 422);
 *  - **Bật lại**: thủ công, ghi chú tuỳ chọn — không hẹn giờ.
 *
 * Mọi lần ghi mang `row_version` của lần đọc (D-12). 409 (`STALE_VERSION` /
 * `INVALID_TRANSITION`) ⇒ đóng hộp, báo ở panel và nạp lại trạng thái; lỗi khác ⇒ giữ hộp,
 * hiện câu của server.
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import type { KbChatSwitchState } from "@/lib/kbChatSwitchTypes";
import { CHAT_SWITCH_COPY as COPY, CHAT_SWITCH_REASON_MAX } from "@/lib/kbChatSwitchLabels";
import { DOC_TEXTAREA_CLS } from "@/components/kb/DocLifecycleShared";
import { chatSwitchWriteError, useChatSwitchRefresh } from "@/components/kb/ChatSwitchShared";
import { Button, ErrorNote } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  offError: { id: "kb.chat-switch-dialogs.off-error", defaultMessage: "Không tắt được chatbot — vui lòng thử lại.", description: "Lỗi tắt" },
  onError: { id: "kb.chat-switch-dialogs.on-error", defaultMessage: "Không bật lại được chatbot — vui lòng thử lại.", description: "Lỗi bật" },
  cancel: { id: "kb.chat-switch-dialogs.cancel", defaultMessage: "Huỷ bỏ", description: "Nút" },
  working: { id: "kb.chat-switch-dialogs.working", defaultMessage: "Đang thực hiện…", description: "Đang chạy" },
  off: { id: "kb.chat-switch-dialogs.off", defaultMessage: "⏻ Tắt chatbot", description: "Nút tắt" },
  on: { id: "kb.chat-switch-dialogs.on", defaultMessage: "▶ Bật lại", description: "Nút bật" },
  reasonLabel: { id: "kb.chat-switch-dialogs.reason-label", defaultMessage: "Lý do tắt (bắt buộc)", description: "Nhãn" },
  noteLabel: { id: "kb.chat-switch-dialogs.note-label", defaultMessage: "Ghi chú", description: "Nhãn" },
  reasonHint: { id: "kb.chat-switch-dialogs.reason-hint", defaultMessage: "Bắt buộc. Ghi vào nhật ký và hiện trên dải cảnh báo.", description: "Gợi ý" },
  noteHint: { id: "kb.chat-switch-dialogs.note-hint", defaultMessage: "Tuỳ chọn, ghi vào nhật ký.", description: "Gợi ý" },
});

export type ChatSwitchDialogMode = "off" | "on";

export function ChatSwitchDialog({
  mode, current, onClose, onDone,
}: {
  mode: ChatSwitchDialogMode;
  current: KbChatSwitchState;
  onClose: () => void;
  /** Kết quả cho panel: câu báo + có phải xung đột (409) không. */
  onDone: (note: string, conflict: boolean) => void;
}) {
  const off = mode === "off";
  const reasonId = useId();
  const ackId = useId();
  const [text, setText] = useState("");
  const [ack, setAck] = useState(false);
  const [error, setError] = useState("");
  const refresh = useChatSwitchRefresh();

  const act = useMutation({
    mutationFn: () =>
      off
        ? kbChatSwitchApi.turnOff({ reason: text.trim(), confirm: true, row_version: current.row_version })
        : kbChatSwitchApi.turnOn({ note: text.trim() || null, row_version: current.row_version }),
    onSuccess: (next) => {
      refresh(next);
      onDone(off ? COPY.offDone : COPY.onDone, false);
    },
    onError: (err) => {
      const out = chatSwitchWriteError(err, off ? t(MSG.offError) : t(MSG.onError));
      if (out.conflict) {
        refresh();
        onDone(out.message, true);
        return;
      }
      setError(out.message);
    },
  });

  const submit = () => {
    if (off && !text.trim()) return setError(COPY.offNeedReason);
    if (off && !ack) return setError(COPY.offNeedAck);
    setError("");
    act.mutate();
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={off ? COPY.offTitle : COPY.onTitle}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.cancel)}</Button>
          <Button variant={off ? "danger" : "primary"} onClick={submit} disabled={act.isPending}>
            {act.isPending ? t(MSG.working) : off ? t(MSG.off) : t(MSG.on)}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        {off ? (
          <div className="rounded-xl bg-status-err-bg px-3 py-2 text-status-err">
            <p className="font-semibold">{COPY.offWarning}</p>
            <p className="mt-1 whitespace-pre-wrap italic">“{current.message}”</p>
          </div>
        ) : (
          <p className="text-ink">{COPY.onBody}</p>
        )}
        <div>
          <label htmlFor={reasonId} className="font-medium text-ink">
            {off ? t(MSG.reasonLabel) : t(MSG.noteLabel)}
          </label>
          <textarea
            id={reasonId}
            rows={off ? 3 : 2}
            maxLength={CHAT_SWITCH_REASON_MAX}
            value={text}
            onChange={(e) => setText(e.target.value)}
            className={DOC_TEXTAREA_CLS}
          />
          <p className="mt-1 text-xs text-muted">
            {off ? t(MSG.reasonHint) : t(MSG.noteHint)}
          </p>
        </div>
        {off && (
          <label htmlFor={ackId} className="flex items-start gap-2 text-ink">
            <input id={ackId} type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="mt-1" />
            <span>{COPY.offAck}</span>
          </label>
        )}
        {error && <ErrorNote message={error} />}
      </div>
    </Modal>
  );
}
