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
import { TeachRunResultCard } from "@/components/teach/TeachRunResultCard";
import { runIdFromTurnId } from "@/lib/teachRunResultApi";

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
}

export function TeachChatPanel({
  turns, sending, pendingQuestion, suggestions, toolNote, canUndo, error, onSend, onUndo,
}: TeachChatPanelProps) {
  const [text, setText] = useState("");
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
    ? `Trả lời: ${lastTurn.content}`
    : "";

  const send = (value: string) => {
    const trimmed = value.trim();
    if (!trimmed || sending) return;
    setText("");
    onSend(trimmed);
  };

  return (
    <section className="flex h-full min-h-0 flex-col rounded-2xl border border-line bg-card shadow-[var(--shadow-card)]" aria-label="Trò chuyện dạy việc">
      <header className="flex items-center gap-2 border-b border-line px-5 py-4">
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-ai text-on-ai">
          <Sparkles className="h-4 w-4" aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-ink">Nói cho hệ thống biết bạn làm gì</h2>
          <p className="truncate text-xs text-muted">Kể như bạn hướng dẫn người mới. Kéo file mẫu vào bên dưới.</p>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
        {turns.length === 0 && (
          <p className="rounded-xl border border-dashed border-line bg-card-2 px-4 py-3 text-sm leading-6 text-muted">
            Ví dụ: <span className="text-ink">“Mỗi sáng đối soát sổ phụ ngân hàng với sổ nội bộ, lệch quá 1.000 đồng thì báo tôi.”</span>
          </p>
        )}
        <ul role="log" aria-label="Bản ghi hội thoại" aria-live="off" className="flex flex-col gap-3">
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
          <p className="mt-3 text-xs italic text-muted" aria-live="polite">{toolNote}</p>
        )}
        {sending && !turns.some((turn) => turn.streaming) && (
          <div className="mt-3"><Spinner label="Đang suy nghĩ…" /></div>
        )}
        {pendingQuestion && (
          <div className="mt-3 rounded-xl border border-accent/30 bg-card-2 px-4 py-3" role="status" aria-live="polite">
            <p className="text-xs font-semibold uppercase tracking-wide text-accent">Hệ thống hỏi lại</p>
            <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-ink">{pendingQuestion.question}</p>
            {pendingQuestion.options.length === 0 && (
              <p className="mt-1 text-xs text-muted">Trả lời ngay trong ô bên dưới.</p>
            )}
          </div>
        )}
        <div ref={endRef} />
      </div>

      <footer className="border-t border-line px-5 py-4">
        {error && <div className="mb-3"><ErrorNote message={error} /></div>}
        {(pendingQuestion?.options.length ? pendingQuestion.options : suggestions).length > 0 && (
          <ul className="mb-3 flex flex-wrap gap-2">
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
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            send(text);
          }}
        >
          <label htmlFor="teach-message" className="sr-only">Mô tả việc cần làm</label>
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
            placeholder="Mô tả việc, hoặc yêu cầu sửa: “ngưỡng lệch là 1.000 đồng”"
            className="min-h-11 flex-1 resize-none rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
          <Button type="submit" disabled={sending || text.trim() === ""} aria-label="Gửi">
            <Send className="h-4 w-4" aria-hidden="true" /> Gửi
          </Button>
        </form>
        {canUndo && !sending && (
          <Button variant="ghost" className="mt-3 px-3 py-1.5 text-xs" onClick={onUndo}>
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" /> Hoàn tác thay đổi vừa rồi
          </Button>
        )}
      </footer>
    </section>
  );
}
