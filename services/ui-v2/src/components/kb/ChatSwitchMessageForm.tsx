/**
 * "Thông báo nhân viên nhận được khi chatbot tắt" (spec kb-doc-faq-lifecycle v2 R-40, R-41):
 * sửa câu thông báo (bắt buộc, không rỗng) + đầu mối liên hệ, có ô xem trước đúng như
 * nhân viên sẽ thấy. Không có `kb.config` ⇒ ô bị khoá, không có nút Lưu.
 *
 * Bản nháp chỉ tồn tại khi người dùng gõ (`draft !== null`); không gõ thì form theo đúng
 * giá trị server. Gặp 409 `STALE_VERSION` thì GIỮ bản nháp, nạp trạng thái mới (để lần
 * Lưu sau mang `row_version` mới) và nói rõ ai vừa sửa.
 */
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import type { KbChatSwitchState } from "@/lib/kbChatSwitchTypes";
import {
  CHAT_SWITCH_CONTACT_MAX, CHAT_SWITCH_COPY as COPY, CHAT_SWITCH_MESSAGE_MAX,
} from "@/lib/kbChatSwitchLabels";
import { DOC_TEXTAREA_CLS } from "@/components/kb/DocLifecycleShared";
import { chatSwitchWriteError, useChatSwitchRefresh } from "@/components/kb/ChatSwitchShared";
import { Button, Card, ErrorNote, TextInput } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  saveError: { id: "kb.chat-switch-message-form.save-error", defaultMessage: "Không lưu được thông báo — vui lòng thử lại.", description: "Lỗi" },
  message: { id: "kb.chat-switch-message-form.message", defaultMessage: "Nội dung thông báo (bắt buộc)", description: "Nhãn" },
  contact: { id: "kb.chat-switch-message-form.contact", defaultMessage: "Đầu mối liên hệ", description: "Nhãn" },
  contactHint: { id: "kb.chat-switch-message-form.contact-hint", defaultMessage: "Hiện ngay dưới thông báo.", description: "Gợi ý" },
  preview: { id: "kb.chat-switch-message-form.preview", defaultMessage: "Xem trước", description: "Tiêu đề xem trước" },
  previewAria: { id: "kb.chat-switch-message-form.preview-aria", defaultMessage: "Xem trước thông báo", description: "aria-label" },
  saving: { id: "kb.chat-switch-message-form.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  save: { id: "kb.chat-switch-message-form.save", defaultMessage: "Lưu thông báo", description: "Nút" },
});

interface Draft { message: string; contact: string }

export function ChatSwitchMessageForm({ current, canWrite }: { current: KbChatSwitchState; canWrite: boolean }) {
  const messageId = useId();
  const contactId = useId();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const refresh = useChatSwitchRefresh();
  const value: Draft = draft ?? { message: current.message, contact: current.contact };

  const edit = (patch: Partial<Draft>) => {
    setSaved("");
    setDraft({ ...value, ...patch });
  };

  const save = useMutation({
    mutationFn: () =>
      kbChatSwitchApi.putMessage({
        message: value.message.trim(), contact: value.contact.trim(), row_version: current.row_version,
      }),
    onSuccess: (next) => {
      refresh(next);
      setDraft(null);
      setSaved(COPY.messageSaved);
    },
    onError: (err) => {
      const out = chatSwitchWriteError(err, t(MSG.saveError));
      if (out.conflict) refresh();
      setError(out.message);
    },
  });

  const submit = () => {
    setSaved("");
    if (!value.message.trim()) return setError(COPY.messageRequired);
    setError("");
    save.mutate();
  };

  return (
    <Card>
      <section aria-labelledby={`${messageId}-h`} className="flex flex-col gap-3">
        <h2 id={`${messageId}-h`} className="text-base font-semibold text-ink">{COPY.messageTitle}</h2>
        <div>
          <label htmlFor={messageId} className="text-sm font-medium text-ink">{t(MSG.message)}</label>
          <textarea
            id={messageId}
            rows={3}
            maxLength={CHAT_SWITCH_MESSAGE_MAX}
            value={value.message}
            disabled={!canWrite}
            onChange={(e) => edit({ message: e.target.value })}
            className={DOC_TEXTAREA_CLS}
          />
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={contactId} className="text-sm font-medium text-ink">{t(MSG.contact)}</label>
          <TextInput
            id={contactId}
            maxLength={CHAT_SWITCH_CONTACT_MAX}
            value={value.contact}
            disabled={!canWrite}
            onChange={(e) => edit({ contact: e.target.value })}
          />
          <p className="text-xs text-muted">{t(MSG.contactHint)}</p>
        </div>
        <div>
          <p className="text-sm font-medium text-ink">{t(MSG.preview)}</p>
          <div
            className="mt-1 max-w-xl rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
            aria-label={t(MSG.previewAria)}
            role="note"
          >
            <p className="whitespace-pre-wrap">{value.message}</p>
            <p className="mt-1 text-xs text-muted">{COPY.contactLabel} {value.contact.trim() || "—"}</p>
          </div>
        </div>
        {error && <ErrorNote message={error} />}
        {saved && <p className="text-sm text-status-ok" role="status">{saved}</p>}
        {canWrite && (
          <div>
            <Button onClick={submit} disabled={save.isPending}>
              {save.isPending ? t(MSG.saving) : t(MSG.save)}
            </Button>
          </div>
        )}
      </section>
    </Card>
  );
}
