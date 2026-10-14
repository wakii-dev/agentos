import { useCallback, useEffect, useRef, useState } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Send, XCircle, RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';

// <ChatThread> — shared chat surface (spec teams-new-ai-native-redesign D-2.5 / T-1.4).
// Unifies the 3 divergent chat doors (TeamCreation step-1 refine, AgentProfilePanel
// per-agent chat, DirectivePanel) behind ONE bubble/auto-scroll/typing/error/max-h
// pattern. The component is presentation-only: the caller owns the message list,
// the pending flag and the transport (REST or SSE streaming) — so the same thread
// renders a buffered reply, a token-by-token stream (AC-1.1) or a mock reply with
// its badge (AC-1.4) without knowing which transport produced it.

export interface ChatThreadMessage {
  role: 'user' | 'assistant';
  text: string;
  /** Render as a red error row with a retry affordance (re-sends the preceding user turn). */
  error?: boolean;
  /** This assistant bubble is still receiving tokens — show the trailing cursor. */
  streaming?: boolean;
  /** Keyless/mock reply (AC-1.4) — labelled so a canned answer never poses as AI. */
  mock?: boolean;
}

export interface ChatThreadProps {
  messages: ChatThreadMessage[];
  /** True while a request is in flight — locks input + send + chips (AC-1.3, no double-send). */
  pending: boolean;
  /** Click-to-send quick replies (AC-5.1 chips), rendered above the composer. */
  suggestedReplies?: string[];
  onSend: (text: string) => void;
  /** Hard-disable the whole composer (e.g. session gone / phase forbids chat). */
  disabled?: boolean;
  /** Caller-localized hint shown when the thread has no messages yet. */
  emptyHint?: string;
}

// Staggered delays (ms) for the three typing dots — matches the design-language
// pulse token; inline animationDelay only (no raw transition durations).
const TYPING_DOT_DELAYS = [0, 150, 300];

export function ChatThread({
  messages,
  pending,
  suggestedReplies = [],
  onSend,
  disabled = false,
  emptyHint,
}: ChatThreadProps) {
  const intl = useIntl();
  const [input, setInput] = useState('');
  const endRef = useRef<HTMLDivElement>(null);

  const locked = pending || disabled;

  // Auto-scroll on every thread change: new message, streamed token growth
  // (parent re-creates the array per delta) and the typing indicator toggling.
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, pending]);

  // Single send door — every path (Enter, button, chip, retry) funnels through
  // the same lock so an in-flight request can never be doubled (AC-1.3).
  const sendText = useCallback((text: string) => {
    const trimmed = text.trim();
    if (!trimmed || pending || disabled) return;
    onSend(trimmed);
  }, [pending, disabled, onSend]);

  const submitComposer = useCallback(() => {
    const trimmed = input.trim();
    if (!trimmed || pending || disabled) return;
    onSend(trimmed);
    setInput('');
  }, [input, pending, disabled, onSend]);

  // For an error row: the text of the nearest preceding user turn, so "retry"
  // re-sends exactly what failed (the parent appends a fresh turn as usual).
  const retryTextFor = useCallback((errorIdx: number): string | null => {
    for (let i = errorIdx - 1; i >= 0; i--) {
      if (messages[i].role === 'user' && messages[i].text.trim()) return messages[i].text;
    }
    return null;
  }, [messages]);

  return (
    <div data-testid="chat-thread" className="space-y-2">
      {/* Thread — bounded height + scroll; role=log announces appended turns. */}
      <div
        data-testid="chat-thread-messages"
        role="log"
        aria-label={intl.formatMessage({ id: 'chat_thread.thread_label', defaultMessage: 'Hội thoại' })}
        className="max-h-[320px] overflow-y-auto space-y-2 pr-1"
      >
        {messages.length === 0 && !pending && emptyHint && (
          <p data-testid="chat-thread-empty" className="text-sm text-muted-foreground py-2">
            {emptyHint}
          </p>
        )}

        {messages.map((msg, i) => {
          if (msg.error) {
            const retryText = retryTextFor(i);
            return (
              <div
                key={i}
                data-testid={`chat-thread-msg-${i}`}
                role="alert"
                className="text-sm rounded-lg px-3 py-2 bg-paper-2 mr-8 space-y-1.5"
              >
                <div className="flex items-start gap-1.5 text-status-err">
                  <XCircle className="h-4 w-4 mt-0.5 shrink-0" strokeWidth={1.75} aria-hidden />
                  <span className="whitespace-pre-wrap">{msg.text}</span>
                </div>
                {retryText !== null && (
                  <Button
                    size="sm"
                    variant="outline"
                    data-testid={`chat-thread-retry-${i}`}
                    onClick={() => sendText(retryText)}
                    disabled={locked}
                  >
                    <RotateCcw className="h-3.5 w-3.5 mr-1" strokeWidth={1.75} aria-hidden />
                    <FormattedMessage id="chat_thread.retry" defaultMessage="Thử lại" />
                  </Button>
                )}
              </div>
            );
          }
          return (
            <div
              key={i}
              data-testid={`chat-thread-msg-${i}`}
              className={`text-sm rounded-lg px-3 py-2 ${msg.role === 'user' ? 'bg-accent-soft text-ink ml-8' : 'bg-paper-2 text-ink mr-8'}`}
            >
              <span className="whitespace-pre-wrap">
                {msg.text}
                {msg.streaming && (
                  /* Streaming cursor on the bubble still receiving tokens (AC-1.1). */
                  <span data-testid={`chat-thread-cursor-${i}`} className="animate-pulse" aria-hidden>▍</span>
                )}
              </span>
              {msg.mock && (
                <div className="mt-1">
                  <Badge variant="outline" data-testid={`chat-thread-mock-${i}`} className="text-[10px] px-1.5 py-0 text-muted-foreground">
                    <FormattedMessage id="chat_thread.mock_badge" defaultMessage="Trả lời tự động (chưa bật AI)" />
                  </Badge>
                </div>
              )}
            </div>
          );
        })}

        {/* Typing indicator — three staggered dots while the request is in flight. */}
        {pending && (
          <div
            data-testid="chat-thread-typing"
            role="status"
            aria-label={intl.formatMessage({ id: 'chat_thread.typing', defaultMessage: 'Đang trả lời…' })}
            className="w-fit text-sm rounded-lg px-3 py-2 bg-paper-2 text-muted-foreground mr-8"
          >
            <span className="inline-flex gap-1" aria-hidden>
              {TYPING_DOT_DELAYS.map((delay) => (
                <span key={delay} className="animate-pulse" style={{ animationDelay: `${delay}ms` }}>●</span>
              ))}
            </span>
          </div>
        )}
        <div ref={endRef} data-testid="chat-thread-end" />
      </div>

      {/* Suggested replies — click-to-send chips (DirectivePanel chip styling). */}
      {suggestedReplies.length > 0 && (
        <div
          className="flex flex-wrap gap-2"
          role="group"
          aria-label={intl.formatMessage({ id: 'chat_thread.suggestions', defaultMessage: 'Gợi ý trả lời' })}
        >
          {suggestedReplies.map((s, i) => (
            <button
              key={s}
              type="button"
              data-testid={`chat-thread-chip-${i}`}
              className="rounded-full border border-line-soft px-3 py-1 text-xs text-ink hover:bg-paper-2 transition-colors disabled:opacity-50 disabled:pointer-events-none"
              onClick={() => sendText(s)}
              disabled={locked}
            >
              {s}
            </button>
          ))}
        </div>
      )}

      {/* Composer — textarea so Shift+Enter inserts a newline; Enter sends. */}
      <div className="flex gap-2">
        <textarea
          data-testid="chat-thread-input"
          rows={1}
          className="flex-1 min-h-[40px] max-h-[120px] rounded-md border border-input bg-background px-3 py-2 text-sm resize-none focus:outline-none focus:ring-2 focus:ring-ring disabled:opacity-50"
          placeholder={intl.formatMessage({ id: 'chat_thread.placeholder', defaultMessage: 'Nhập tin nhắn…' })}
          aria-label={intl.formatMessage({ id: 'chat_thread.placeholder', defaultMessage: 'Nhập tin nhắn…' })}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              // Enter sends; the lock inside submitComposer guards a double-send
              // while a request is in flight. Shift+Enter falls through → newline.
              e.preventDefault();
              submitComposer();
            }
          }}
          disabled={locked}
        />
        <Button
          size="icon"
          data-testid="chat-thread-send"
          onClick={submitComposer}
          disabled={!input.trim() || locked}
          aria-label={intl.formatMessage({ id: 'chat_thread.send', defaultMessage: 'Gửi' })}
        >
          <Send className="h-4 w-4" strokeWidth={1.5} aria-hidden />
        </Button>
      </div>
    </div>
  );
}
