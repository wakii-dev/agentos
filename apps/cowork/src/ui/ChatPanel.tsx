/**
 * The chat column — same anatomy as the portal's "Hỏi đáp quy định": Tím's
 * greeting, ui-v2 ChatBubble per turn (citations folded in), cards under the
 * answer, composer at the bottom.
 */
import { useState } from "react";
import { ArrowDown, Send } from "lucide-react";

import { Button, ErrorNote } from "@/components/ui";
import { ChatBubble } from "@/components/kb/ChatBubble";
import { TimGreeting } from "@/components/kb/TimGreeting";
import type { KbCitation } from "@/lib/kbTypes";

import type { ChatCard, CitationCard } from "../cards";
import { CardView, RunStatusView } from "./CardView";
import { CHAT_DROP_ZONE } from "../ipcChatAttach";
import { type ChatAttachState, ChatAttachControls, ChatDropHint, useChatAttach } from "./ChatAttach";
import type { CoworkChat } from "./useCoworkChat";
import { useStickToBottom } from "./useStickToBottom";

/** A Cowork `citation` card in the shape the portal's CitationList renders. */
function toKbCitation(card: CitationCard): KbCitation {
  return {
    chunk_id: null, document_id: 0, doc_code: null, title: card.title,
    section_path: card.section ?? "", page_from: null, effective_from: null, snippet: "",
  };
}

function Composer({ chat, attach, onSent }: { chat: CoworkChat; attach: ChatAttachState; onSent: () => void }) {
  const [text, setText] = useState("");
  const uploading = attach.pending?.phase === "uploading";
  const ready = attach.pending?.phase === "ready";
  const submit = () => {
    if (chat.busy || uploading) return;
    if (ready) {
      // One attachment per message; the typed words travel with it.
      const attachment = attach.take();
      if (attachment) {
        chat.attach(attachment, text);
        setText("");
        onSent();
      }
      return;
    }
    if (!text.trim()) return;
    chat.ask(text);
    setText("");
    // R-1: your own message always brings you back to the bottom, even if you had
    // scrolled up to read (only incoming content respects the reader's position).
    onSent();
  };
  return (
    <form data-testid="composer" className="shrink-0 rounded-2xl border border-line bg-card p-4"
      onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <label htmlFor="chat-input" className="text-sm font-medium text-ink">Câu hỏi hoặc việc cần làm</label>
      <textarea id="chat-input" data-testid="chat-input" rows={2} value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
        placeholder="Ví dụ: 1 năm nghỉ phép bao nhiêu ngày? · log giúp nghỉ phép thứ 3 tuần sau"
        className="mt-1.5 w-full resize-y rounded-xl border border-line bg-card-2 px-3 py-2 text-sm leading-6 text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent" />
      <ChatAttachControls attach={attach} disabled={chat.busy} />
      <div className="mt-2 flex items-center justify-between gap-3">
        <p className="text-xs text-muted">Enter để gửi · Shift+Enter xuống dòng</p>
        <Button type="submit" data-testid="chat-send" disabled={chat.busy || uploading || (!text.trim() && !ready)}>
          <Send className="h-4 w-4" aria-hidden="true" />Gửi
        </Button>
      </div>
    </form>
  );
}

export function ChatPanel({ chat, onReview, onOpenRun }: {
  chat: CoworkChat;
  onReview: (approvalId: string) => void;
  /** R-16: watch a shift live in the "Lượt chạy" tab (desktop only). */
  onOpenRun?: (runId: string) => void;
}) {
  // R-1: follow new content only while the reader is at the bottom.
  const feed = useStickToBottom([chat.turns, chat.runs]);

  const runs = Object.values(chat.runs);
  // H8: the chat column is a drop target (the host routes a drop by its point).
  const attach = useChatAttach(chat.conversationId);
  return (
    <section data-drop-zone={CHAT_DROP_ZONE} data-testid="chat-column"
      className={`flex min-h-0 min-w-0 flex-1 flex-col gap-4 rounded-2xl transition ${attach.dragOver ? "ring-2 ring-accent" : ""}`}>
      <ChatDropHint attach={attach} />
      {/* R-1: the feed is the ONLY scroller, and `relative` makes it the containing
          block of absolutely positioned descendants (the cards' `sr-only` table
          captions) — without it they resolved against the viewport and grew the
          whole document by the feed's full height. */}
      <div className="relative flex min-h-0 flex-1 flex-col">
        <div ref={feed.scrollRef} onScroll={feed.onScroll} data-testid="feed" aria-live="polite"
          className="relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1">
          {chat.turns.length === 0 && <TimGreeting onPick={(q) => chat.ask(q)} disabled={chat.busy} />}
          {chat.turns.map((turn) => {
            if (turn.role === "notice") {
              return turn.tone === "error"
                ? <div key={turn.id} data-testid="chat-error"><ErrorNote message={turn.text} /></div>
                : <p key={turn.id} className="rounded-xl bg-status-info-bg px-4 py-2 text-sm text-status-info">{turn.text}</p>;
            }
            if (turn.role === "user") {
              return <div key={turn.id} data-testid="chat-user"><ChatBubble role="user" text={turn.text} /></div>;
            }
            const citations = turn.cards.filter((c): c is CitationCard => c.card === "citation");
            const others = turn.cards.filter((c: ChatCard) => c.card !== "citation");
            if (!turn.text && !turn.streaming && others.length === 0 && citations.length === 0) return null;
            return (
              <div key={turn.id} className="flex flex-col gap-3">
                {(turn.text || turn.streaming || citations.length > 0) && (
                  <div {...(citations.length > 0 ? { "data-testid": "card-citation" } : {})}>
                    <div data-testid="assistant-text">
                      <ChatBubble role="assistant" text={turn.text} streaming={turn.streaming}
                        citations={citations.map(toKbCitation)} citationsOpenable={false} />
                    </div>
                  </div>
                )}
                {others.map((card, i) => (
                  <CardView key={`${turn.id}-${i}`} card={card} chat={chat} onReview={onReview}
                    onOpenRun={onOpenRun} />
                ))}
              </div>
            );
          })}
          {runs.map((run) => <RunStatusView key={run.run_id} card={run} onOpen={onOpenRun} />)}
        </div>
        {feed.hasNew && (
          <Button variant="ghost" data-testid="feed-new-messages" aria-label="Tin mới — cuộn xuống tin mới nhất"
            className="absolute bottom-3 left-1/2 -translate-x-1/2 px-3 py-1.5 text-xs" onClick={feed.jumpToBottom}>
            Tin mới<ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
          </Button>
        )}
      </div>
      <Composer chat={chat} attach={attach} onSent={feed.jumpToBottom} />
    </section>
  );
}
