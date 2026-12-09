/**
 * Cột hội thoại của trang Dạy việc (spec v3-teach-byot O-1).
 *
 * PRESENTATIONAL: mọi giá trị đến từ prop, mọi hành động gọi callback của trang.
 * Không `useState` cho dữ liệu bền (rules §3.6) — state duy nhất ở đây là chữ
 * đang gõ trong ô nhập, thứ không bền và không ai khác cần biết.
 *
 * Khuôn giao diện lấy từ bề mặt hội thoại v2 (`TeamChatDock` + `ChatThread`):
 * transcript → câu hỏi lại → chip trả lời nhanh → ô nhập, cộng nút "Hoàn tác"
 * cho lượt vừa làm đổi bản nháp.
 */
import { useEffect, useRef, useState } from "react";
import { RotateCcw, Send, Sparkles } from "lucide-react";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import type { TeachTurn } from "@/components/teach/teachReducer";
import type { TeachSamplePreview } from "@/lib/teachApi";
import { TeachFileDrop, TeachFileHero } from "@/components/teach/TeachFileDrop";
import { TeachRunResultCard } from "@/components/teach/TeachRunResultCard";
import { runIdFromTurnId } from "@/lib/teachRunResultApi";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  announce: { id: "teach.chat-panel.announce", defaultMessage: "Trả lời: {content}", description: "Câu đọc cho trình đọc màn hình khi có trả lời mới; {content} = nội dung trả lời" },
  region: { id: "teach.chat-panel.region", defaultMessage: "Trò chuyện dạy việc", description: "Nhãn vùng hội thoại dạy việc" },
  title: { id: "teach.chat-panel.title", defaultMessage: "Nói cho hệ thống biết bạn làm gì", description: "Tiêu đề cột hội thoại" },
  subtitle: { id: "teach.chat-panel.subtitle", defaultMessage: "Kể như bạn hướng dẫn người mới. Kéo file mẫu vào bên dưới.", description: "Phụ đề cột hội thoại" },
  example: { id: "teach.chat-panel.example", defaultMessage: "Ví dụ: <ex>“Mỗi sáng đối soát sổ phụ ngân hàng với sổ nội bộ, lệch quá 1.000 đồng thì báo tôi.”</ex>", description: "Câu ví dụ khi chưa có lượt nào; thẻ <ex> tô đậm câu mẫu" },
  log: { id: "teach.chat-panel.log", defaultMessage: "Bản ghi hội thoại", description: "Nhãn danh sách lượt hội thoại" },
  thinking: { id: "teach.chat-panel.thinking", defaultMessage: "Đang suy nghĩ…", description: "Spinner khi hệ thống đang trả lời" },
  asksBack: { id: "teach.chat-panel.asks-back", defaultMessage: "Hệ thống hỏi lại", description: "Nhãn khung câu hỏi lại của hệ thống" },
  answerBelow: { id: "teach.chat-panel.answer-below", defaultMessage: "Trả lời ngay trong ô bên dưới.", description: "Gợi ý khi câu hỏi lại không có lựa chọn nhanh" },
  inputLabel: { id: "teach.chat-panel.input-label", defaultMessage: "Mô tả việc cần làm", description: "Nhãn (ẩn) ô nhập tin" },
  placeholder: { id: "teach.chat-panel.placeholder", defaultMessage: "Mô tả việc, hoặc yêu cầu sửa: “ngưỡng lệch là 1.000 đồng”", description: "Gợi ý ô nhập tin" },
  send: { id: "teach.chat-panel.send", defaultMessage: "Gửi", description: "Nút gửi tin" },
  undo: { id: "teach.chat-panel.undo", defaultMessage: "Hoàn tác thay đổi vừa rồi", description: "Nút hoàn tác lượt vừa đổi bản nháp" },
});

/** Lượt `run_result` (R-14) ⇒ mã lượt chạy để dựng thẻ kết quả; lượt khác ⇒ `null`. */
function runResultOf(turn: TeachTurn): string | null {
  const fromCard = turn.card?.card === "run_result" && typeof turn.card.run_id === "string" ? turn.card.run_id : null;
  return fromCard ?? (turn.phase === "run_result" ? runIdFromTurnId(turn.turn_id) : null);
}

export interface TeachChatPanelProps {
  turns: TeachTurn[];
  sending: boolean;
  /** Câu hỏi lại đang chờ trả lời (lượt đã dừng). */
  pendingQuestion: { question: string; options: string[]; turnId: string } | null;
  suggestions: string[];
  toolNote: string;
  /** Bật nút hoàn tác khi lượt cuối đã làm đổi bản nháp. */
  canUndo: boolean;
  error: string | null;
  /** Chưa tạo phiên ⇒ ô nhập vẫn dùng được (câu đầu tiên tạo phiên). */
  onSend: (text: string) => void;
  onUndo: () => void;
  /** File mẫu đã nạp (chip trên ô nhập), đang đọc file, và callback nạp file (R-A5, R-A6). */
  samples: TeachSamplePreview[];
  uploading: boolean;
  onFiles: (files: File[]) => void;
}

export function TeachChatPanel({
  turns, sending, pendingQuestion, suggestions, toolNote, canUndo, error, onSend, onUndo, samples, uploading, onFiles,
}: TeachChatPanelProps) {
  const [text, setText] = useState("");
  // Lần đầu: chưa tin nhắn, chưa file ⇒ vùng kéo file lớn trong khung (R-A6); sau đó chỉ còn hàng chip.
  const firstTime = turns.length === 0 && samples.length === 0;
  const endRef = useRef<HTMLDivElement | null>(null);

  // Luôn giữ lượt mới nhất trong tầm mắt (kể cả khi chữ đang chảy về).
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [turns]);

  // Lượt trả lời vừa XONG (không còn stream) — đọc một lần cho trình đọc màn hình.
  // Bản ghi để `aria-live="off"`: nếu để polite, mỗi mảnh chữ đang stream là một lần
  // đọc chen ngang. Suy từ prop, không thêm state (TD-0531).
  const lastTurn = turns[turns.length - 1];
  const announcement = !sending && lastTurn?.role === "assistant" && !lastTurn.streaming
    ? t(MSG.announce, { content: lastTurn.content })
    : "";

  const send = (value: string) => {
    const trimmed = value.trim();
    if (!trimmed || sending) return;
    setText("");
    onSend(trimmed);
  };

  return (
    <section className="flex h-full min-h-0 min-w-0 flex-col rounded-2xl border border-line bg-card shadow-[var(--shadow-card)]" aria-label={t(MSG.region)}>
      <header className="flex items-center gap-2 border-b border-line px-5 py-4">
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-ai text-on-ai">
          <Sparkles className="h-4 w-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-ink">{t(MSG.title)}</h2>
          <p className="truncate text-xs text-muted">{t(MSG.subtitle)}</p>
        </div>
      </header>

      <div className="min-h-0 flex-1 scrollbar-ui overflow-y-auto px-5 py-4">
        {turns.length === 0 && (
          <p className="rounded-xl border border-dashed border-line bg-card-2 px-4 py-3 text-sm leading-6 text-muted">
            {tNode(MSG.example, { ex: (chunks) => <span className="text-ink">{chunks}</span> })}
          </p>
        )}
        {firstTime && <TeachFileHero />}
        <ul role="log" aria-label={t(MSG.log)} aria-live="off" className="flex flex-col gap-3">
          {turns.map((turn, index) => {
            const runId = runResultOf(turn);
            return (
            <li
              key={`${turn.turn_id ?? "turn"}-${index}`}
              className={turn.role === "user" ? "flex justify-end" : "flex flex-col items-start gap-2"}
            >
              <div
                className={
                  turn.role === "user"
                    ? "max-w-[85%] rounded-2xl bg-gradient-ai px-4 py-2.5 text-sm leading-6 text-on-ai"
                    : "max-w-[85%] whitespace-pre-wrap rounded-2xl border border-line bg-card-2 px-4 py-2.5 text-sm leading-6 text-ink"
                }
                data-i18n="user-content"
              >
                {turn.content}
                {turn.streaming && <span className="ml-1 animate-pulse text-muted">▍</span>}
              </div>
              {runId && <TeachRunResultCard runId={runId} card={turn.card} />}
            </li>
            );
          })}
        </ul>
        <p className="sr-only" role="status" aria-live="polite" data-testid="teach-chat-announcer">
          {announcement}
        </p>
        {toolNote && (
          <p className="mt-3 text-xs italic text-muted" aria-live="polite" data-i18n="user-content">{toolNote}</p>
        )}
        {sending && !turns.some((turn) => turn.streaming) && (
          <div className="mt-3"><Spinner label={t(MSG.thinking)} /></div>
        )}
        {pendingQuestion && (
          <div className="mt-3 rounded-xl border border-accent/30 bg-card-2 px-4 py-3" role="status" aria-live="polite">
            <p className="text-xs font-semibold uppercase tracking-wide text-accent">{t(MSG.asksBack)}</p>
            <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-ink" data-i18n="user-content">{pendingQuestion.question}</p>
            {pendingQuestion.options.length === 0 && (
              <p className="mt-1 text-xs text-muted">{t(MSG.answerBelow)}</p>
            )}
          </div>
        )}
        <div ref={endRef} />
      </div>

      <footer className="border-t border-line px-5 py-4">
        {error && <div className="mb-3"><ErrorNote message={error} /></div>}
        {(pendingQuestion?.options.length ? pendingQuestion.options : suggestions).length > 0 && (
          <ul className="mb-3 flex flex-wrap gap-2" data-i18n="user-content">
            {(pendingQuestion?.options.length ? pendingQuestion.options : suggestions).map((chip) => (
              <li key={chip}>
                <button
                  type="button"
                  disabled={sending}
                  onClick={() => send(chip)}
                  className="rounded-full border border-line bg-card-2 px-3 py-1.5 text-xs font-medium text-ink transition hover:border-accent disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  {chip}
                </button>
              </li>
            ))}
          </ul>
        )}
        <div className={firstTime && !uploading ? undefined : "mb-3"}><TeachFileDrop samples={samples} busy={uploading} onFiles={onFiles} showAdd={!firstTime} /></div>
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            send(text);
          }}
        >
          <label htmlFor="teach-message" className="sr-only">{t(MSG.inputLabel)}</label>
          <textarea
            id="teach-message"
            rows={2}
            value={text}
            disabled={sending}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                send(text);
              }
            }}
            placeholder={t(MSG.placeholder)}
            className="min-h-11 min-w-0 flex-1 resize-none rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
          <Button type="submit" className="shrink-0" disabled={sending || text.trim() === ""} aria-label={t(MSG.send)}>
            <Send className="h-4 w-4" aria-hidden="true" /> {t(MSG.send)}
          </Button>
        </form>
        {canUndo && !sending && (
          <Button variant="ghost" className="mt-3 px-3 py-1.5 text-xs" onClick={onUndo}>
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> {t(MSG.undo)}
          </Button>
        )}
      </footer>
    </section>
  );
}
