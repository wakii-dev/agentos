/**
 * The shared teach conversation (R-1): every stored turn — typed here or in the
 * Portal — plus this door's turn while Tím answers it. Presentational: lines in,
 * `onSend` out; `useTeachLive` owns the state.
 */
import { useState } from "react";
import { Send } from "lucide-react";

import { Badge, Button, Card } from "@/components/ui";

import type { TeachLine } from "../teachLive";
import { RunResultView } from "./RunResultView";

export function TeachConversation({
  name,
  phase,
  lines,
  busy,
  onSend,
}: {
  name: string;
  phase: string;
  lines: readonly TeachLine[];
  busy: boolean;
  onSend: (text: string) => void;
}) {
  const [message, setMessage] = useState("");
  const send = () => {
    if (!message.trim() || busy) return;
    onSend(message);
    setMessage("");
  };
  return (
    <Card>
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink" data-testid="teach-session-name">{name || "Dạy việc"}</h3>
        {phase && (
          <span data-testid="teach-phase"><Badge className="bg-card-2 text-muted">{phase}</Badge></span>
        )}
      </div>
      <ul
        className="mt-3 flex max-h-[28rem] min-h-40 flex-col gap-2 overflow-y-auto"
        data-testid="teach-lines"
        aria-live="polite"
      >
        {lines.map((line) => (
          <li
            key={line.key}
            data-testid={`teach-line-${line.who}`}
            data-key={line.key}
            className={
              line.who === "me"
                ? "self-end rounded-xl bg-accent/10 px-3 py-2 text-sm leading-6 text-ink"
                : "rounded-xl bg-card-2 px-3 py-2 text-sm leading-6 text-ink"
            }
          >
            {line.text}
            {line.card && <div className="mt-2"><RunResultView card={line.card} /></div>}
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-col gap-2">
        <label htmlFor="teach-message" className="text-sm font-medium text-ink">Nói thêm cho rõ</label>
        <textarea
          id="teach-message"
          data-testid="teach-message"
          rows={3}
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              send();
            }
          }}
          placeholder="Ví dụ: sổ phụ lấy từ ngân hàng MB, đối chiếu theo số tài khoản"
          className="w-full resize-y rounded-xl border border-line bg-card-2 px-3 py-2 text-sm leading-6 text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
        />
        <div className="flex items-center justify-between gap-3">
          <p className="text-xs text-muted">Enter để gửi · Shift+Enter xuống dòng</p>
          <Button data-testid="teach-send" disabled={busy || !message.trim()} onClick={send}>
            <Send className="h-4 w-4" aria-hidden="true" />Gửi
          </Button>
        </div>
      </div>
    </Card>
  );
}
