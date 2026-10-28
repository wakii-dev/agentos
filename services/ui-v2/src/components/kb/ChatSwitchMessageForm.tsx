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
      const out = chatSwitchWriteError(err, "Không lưu được thông báo — vui lòng thử lại.");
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
          <label htmlFor={messageId} className="text-sm font-medium text-ink">Nội dung thông báo (bắt buộc)</label>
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
          <label htmlFor={contactId} className="text-sm font-medium text-ink">Đầu mối liên hệ</label>
          <TextInput
            id={contactId}
            maxLength={CHAT_SWITCH_CONTACT_MAX}
            value={value.contact}
            disabled={!canWrite}
            onChange={(e) => edit({ contact: e.target.value })}
          />
          <p className="text-xs text-muted">Hiện ngay dưới thông báo.</p>
        </div>
        <div>
          <p className="text-sm font-medium text-ink">Xem trước</p>
          <div
            className="mt-1 max-w-xl rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink"
            aria-label="Xem trước thông báo"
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
              {save.isPending ? "Đang lưu…" : "Lưu thông báo"}
            </Button>
          </div>
        )}
      </section>
    </Card>
  );
}
