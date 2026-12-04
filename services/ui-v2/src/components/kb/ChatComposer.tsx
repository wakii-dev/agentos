/**
 * Ô soạn câu hỏi + chọn phạm vi áp dụng.
 * Bàn phím: Enter gửi, Shift+Enter xuống dòng (a11y — rules.md §3.7).
 */
import { useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Send, SquareX } from "lucide-react";
import { TIM } from "@/lib/kbLabels";
import type { KbMyScope, KbScopeOption } from "@/lib/kbTypes";
import { Button } from "@/components/ui";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  scope: { id: "kb.chat-composer.scope", defaultMessage: "Phạm vi áp dụng", description: "Nhãn ô chọn phạm vi" },
  noScope: { id: "kb.chat-composer.no-scope", defaultMessage: "Chưa chọn — hỏi lại nếu cần", description: "Lựa chọn rỗng" },
  own: { id: "kb.chat-composer.own", defaultMessage: " (bộ phận của bạn)", description: "Hậu tố phạm vi của bộ phận mình (giữ dấu cách đầu)" },
  asking: { id: "kb.chat-composer.asking", defaultMessage: "Đang hỏi trong phạm vi <b>{scope}</b>. Đổi được bất kỳ lúc nào.", description: "Phạm vi đang hỏi; <b> = tên phạm vi in đậm" },
  stop: { id: "kb.chat-composer.stop", defaultMessage: "Dừng", description: "Nút dừng trả lời" },
  send: { id: "kb.chat-composer.send", defaultMessage: "Gửi", description: "Nút gửi" },
});

const MAX_QUESTION_CHARS = 2000;

/** Trần chiều cao ô hỏi khi tự giãn (px) ở dạng gọn — quá thì cuộn trong ô. */
const COMPACT_MAX_PX = 128;

export function ChatComposer({
  scopes, activeScope, onChangeScope, onSend, onStop, streaming, compact = false,
}: {
  scopes: KbMyScope[];
  activeScope: KbScopeOption | null;
  onChangeScope: (scope: KbScopeOption | null) => void;
  onSend: (message: string) => void;
  onStop: () => void;
  streaming: boolean;
  /**
   * Dạng gọn cho màn hình điện thoại (trang chat nhúng): một hàng chọn phạm vi + một hàng ô hỏi
   * một dòng tự giãn + nút gửi bằng biểu tượng; bỏ nhãn dài và dòng gợi ý bàn phím. Chữ 16px để iOS
   * không tự phóng to khi chạm vào ô. Web để mặc định (`false`) nên giữ nguyên.
   */
  compact?: boolean;
}) {
  const [text, setText] = useState("");
  const areaRef = useRef<HTMLTextAreaElement | null>(null);

  // Ô hỏi dạng gọn tự giãn theo nội dung (field-sizing chưa có ở mọi WebView).
  useLayoutEffect(() => {
    const el = areaRef.current;
    if (!compact || !el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, COMPACT_MAX_PX)}px`;
  }, [compact, text]);

  const submit = () => {
    const message = text.trim();
    if (!message || streaming) return;
    setText("");
    onSend(message);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  if (compact) {
    return (
      <form
        className="flex flex-col gap-2 rounded-2xl border border-line bg-card p-2.5"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <label htmlFor="kb-scope-picker" className="sr-only">{t(MSG.scope)}</label>
        <select
          id="kb-scope-picker"
          value={activeScope ? String(activeScope.id) : ""}
          onChange={(e) => {
            const found = scopes.find((s) => String(s.id) === e.target.value);
            onChangeScope(found ? { id: found.id, label: found.label } : null);
          }}
          className="min-h-11 w-full min-w-0 rounded-xl border border-line bg-card-2 px-3 text-base text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
        >
          <option value="">{t(MSG.noScope)}</option>
          {scopes.map((s) => (
            <option key={s.id} value={String(s.id)}>
              {s.label}
              {s.is_own ? t(MSG.own) : ""}
            </option>
          ))}
        </select>
        <div className="flex items-end gap-2">
          <textarea
            ref={areaRef}
            id="kb-question"
            rows={1}
            value={text}
            maxLength={MAX_QUESTION_CHARS}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            aria-label={TIM.questionLabel}
            placeholder={TIM.questionPlaceholder}
            enterKeyHint="send"
            className="min-h-11 min-w-0 flex-1 resize-none rounded-xl border border-line bg-card-2 px-3 py-2.5 text-base leading-6 text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
          {streaming && (
            <Button type="button" variant="ghost" className="min-h-11 min-w-11 justify-center px-0" aria-label={t(MSG.stop)} onClick={onStop}>
              <SquareX className="h-5 w-5" aria-hidden="true" />
            </Button>
          )}
          <Button type="submit" className="min-h-11 min-w-11 justify-center px-0" aria-label={t(MSG.send)} disabled={streaming || !text.trim()}>
            <Send className="h-5 w-5" aria-hidden="true" />
          </Button>
        </div>
      </form>
    );
  }

  return (
    <form
      className="rounded-2xl border border-line bg-card p-4"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="kb-scope-picker" className="text-xs font-medium text-ink">
            {t(MSG.scope)}
          </label>
          <select
            id="kb-scope-picker"
            value={activeScope ? String(activeScope.id) : ""}
            onChange={(e) => {
              const id = e.target.value;
              const found = scopes.find((s) => String(s.id) === id);
              onChangeScope(found ? { id: found.id, label: found.label } : null);
            }}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          >
            <option value="">{t(MSG.noScope)}</option>
            {scopes.map((s) => (
              <option key={s.id} value={String(s.id)}>
                {s.label}
                {s.is_own ? t(MSG.own) : ""}
              </option>
            ))}
          </select>
        </div>
        {activeScope && (
          <p className="pb-2 text-xs text-muted">
            {tNode(MSG.asking, { scope: activeScope.label, b: (c) => <span className="font-semibold text-ink">{c}</span> })}
          </p>
        )}
      </div>

      <label htmlFor="kb-question" className="text-sm font-medium text-ink">
        {TIM.questionLabel}
      </label>
      <textarea
        id="kb-question"
        rows={3}
        value={text}
        maxLength={MAX_QUESTION_CHARS}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder={TIM.questionPlaceholder}
        aria-describedby="kb-question-hint"
        className="mt-1.5 w-full resize-y rounded-xl border border-line bg-card-2 px-3 py-2 text-sm leading-6 text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
      />
      <div className="mt-2 flex items-center justify-between gap-3">
        <p id="kb-question-hint" className="text-xs text-muted">
          {TIM.composerHint}
        </p>
        <div className="flex shrink-0 gap-2">
          {streaming && (
            <Button type="button" variant="ghost" onClick={onStop}>
              <SquareX className="h-4 w-4" aria-hidden="true" />
              {t(MSG.stop)}
            </Button>
          )}
          <Button type="submit" disabled={streaming || !text.trim()}>
            <Send className="h-4 w-4" aria-hidden="true" />
            {t(MSG.send)}
          </Button>
        </div>
      </div>
    </form>
  );
}
