import { useEffect, useRef, useState } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { BotBubble, BotSession } from "@/lib/companyTypes";

const msgs = defineMessages({
  cmdTask: { id: "shell.chat.cmd-task", defaultMessage: "Xếp hàng task mới vào DAG", description: "Gợi ý lệnh /task trong ô chat" },
  cmdRetry: { id: "shell.chat.cmd-retry", defaultMessage: "Thử lại task thất bại", description: "Gợi ý lệnh /retry trong ô chat" },
  cmdDispatch: { id: "shell.chat.cmd-dispatch", defaultMessage: "Giao task chạy ngay", description: "Gợi ý lệnh /dispatch trong ô chat" },
});

type SuggestionItem = {
  id: string;
  kind: "bot" | "ticket" | "command";
  label: string;
  sublabel: string;
  insertText: string;
};

export function ChatAutocomplete({
  draft,
  cursorPos,
  bots,
  sessions,
  tickets = [],
  onSelectSuggestion,
}: {
  draft: string;
  cursorPos: number;
  bots: BotBubble[];
  sessions: BotSession[];
  tickets?: Array<{ id: string; title: string }>;
  onSelectSuggestion: (newDraft: string, newCursor: number) => void;
}) {
  useLocale();
  const [activeTrigger, setActiveTrigger] = useState<"@" | "#" | "/" | null>(null);
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);

  useEffect(() => {
    const textBefore = draft.slice(0, cursorPos);
    const lastAt = textBefore.lastIndexOf("@");
    const lastHash = textBefore.lastIndexOf("#");
    const lastSlash = textBefore.lastIndexOf("/");

    const maxIdx = Math.max(lastAt, lastHash, lastSlash);
    if (maxIdx === -1 || maxIdx < textBefore.lastIndexOf(" ")) {
      setActiveTrigger(null);
      setQuery("");
      return;
    }

    const trig = textBefore[maxIdx] as "@" | "#" | "/";
    const sub = textBefore.slice(maxIdx + 1);
    if (sub.includes("\n") || sub.includes(" ")) {
      setActiveTrigger(null);
      setQuery("");
      return;
    }

    setActiveTrigger(trig);
    setQuery(sub);
    setSelectedIndex(0);
  }, [draft, cursorPos]);

  const suggestions = (() => {
    if (!activeTrigger) return [];
    const q = query.toLowerCase();
    if (activeTrigger === "@") {
      const items: SuggestionItem[] = [];
      for (const b of bots) {
        items.push({
          id: `bot-${b.id}`,
          kind: "bot",
          label: `@${b.name}`,
          sublabel: b.repo || b.status,
          insertText: `@${b.name} `,
        });
      }
      for (const s of sessions) {
        items.push({
          id: `sess-${s.sessionId}`,
          kind: "bot",
          label: `@session-${s.sessionId.slice(-6)}`,
          sublabel: s.repo || s.status,
          insertText: `@session-${s.sessionId.slice(-6)} `,
        });
      }
      return items.filter((i) => i.label.toLowerCase().includes(q) || i.sublabel.toLowerCase().includes(q));
    }
    if (activeTrigger === "#") {
      return tickets
        .map((tk) => ({
          id: `tk-${tk.id}`,
          kind: "ticket" as const,
          label: `#${tk.id}`,
          sublabel: tk.title,
          insertText: `#${tk.id} `,
        }))
        .filter((i) => i.label.toLowerCase().includes(q) || i.sublabel.toLowerCase().includes(q));
    }
    if (activeTrigger === "/") {
      const cmds = [
        { label: "/task", sublabel: t(msgs.cmdTask), insertText: "/task " },
        { label: "/retry", sublabel: t(msgs.cmdRetry), insertText: "/retry " },
        { label: "/dispatch", sublabel: t(msgs.cmdDispatch), insertText: "/dispatch " },
      ];
      return cmds
        .map((c) => ({
          id: `cmd-${c.label}`,
          kind: "command" as const,
          label: c.label,
          sublabel: c.sublabel,
          insertText: c.insertText,
        }))
        .filter((i) => i.label.toLowerCase().includes(q) || i.sublabel.toLowerCase().includes(q));
    }
    return [];
  })();

  const listRef = useRef<HTMLDivElement>(null);

  if (!activeTrigger || suggestions.length === 0) return null;

  const selectItem = (item: SuggestionItem) => {
    const textBefore = draft.slice(0, cursorPos);
    const trigIdx = textBefore.lastIndexOf(activeTrigger);
    const before = draft.slice(0, trigIdx);
    const after = draft.slice(cursorPos);
    const next = before + item.insertText + after;
    onSelectSuggestion(next, before.length + item.insertText.length);
    setActiveTrigger(null);
  };

  return (
    <div
      ref={listRef}
      className="absolute bottom-full left-0 mb-2 max-h-52 w-80 overflow-y-auto rounded-xl border border-white/15 bg-[#0f172a]/98 p-1.5 shadow-2xl z-30"
      data-testid="chat-autocomplete-popover"
    >
      {suggestions.map((item, idx) => (
        <button
          key={item.id}
          type="button"
          onClick={() => selectItem(item)}
          onMouseEnter={() => setSelectedIndex(idx)}
          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left transition-colors ${
            idx === selectedIndex ? "bg-cyan-500/20 text-white" : "text-slate-200 hover:bg-white/5"
          }`}
          data-testid={`autocomplete-item-${item.id}`}
        >
          <span className="font-mono text-xs font-bold text-cyan-300">{item.label}</span>
          <span className="min-w-0 truncate text-[11px] bbgo-muted">{item.sublabel}</span>
        </button>
      ))}
    </div>
  );
}
