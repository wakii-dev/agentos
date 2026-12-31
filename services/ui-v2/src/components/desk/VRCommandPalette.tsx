import { useEffect, useMemo, useRef, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { TicketBoardRow } from "@/lib/session";
import { cmdPaletteMsgs } from "./deskWidgetMessages";

export interface PaletteAction {
  id: string;
  group: string;
  title: string;
  subtitle?: string;
  run: () => void;
}

interface VRCommandPaletteProps {
  open: boolean;
  onClose: () => void;
  bots: BotBubble[];
  tasks: BotTask[];
  gates: PendingGate[];
  tickets: TicketBoardRow[];
  actions: PaletteAction[];
  onSelectBot: (botId: string) => void;
  onSelectGate: (gate: PendingGate) => void;
  onSelectTicket: (ticketId: string) => void;
  onSelectTask: (task: BotTask) => void;
}

export function VRCommandPalette({
  open,
  onClose,
  bots,
  tasks,
  gates,
  tickets,
  actions,
  onSelectBot,
  onSelectGate,
  onSelectTicket,
  onSelectTask,
}: VRCommandPaletteProps) {
  useLocale();
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }, [open]);

  const items = useMemo<PaletteAction[]>(() => {
    const q = query.trim().toLowerCase();
    const match = (text: string) => !q || text.toLowerCase().includes(q);
    const out: PaletteAction[] = [];

    for (const a of actions) {
      if (match(`${a.group} ${a.title} ${a.subtitle ?? ""}`)) out.push(a);
    }
    for (const b of bots) {
      if (match(`${b.name} ${b.id} ${b.repo} ${b.kind} ${b.status}`)) {
        out.push({
          id: `bot-${b.id}`,
          group: t(cmdPaletteMsgs.groupBot),
          title: b.name,
          subtitle: `${b.kind} · ${b.status}${b.repo ? ` · ${b.repo}` : ""}`,
          run: () => onSelectBot(b.id),
        });
      }
    }
    for (const g of gates) {
      if (match(`${g.question} ${g.botName ?? ""} ${g.gateId}`)) {
        out.push({
          id: `gate-${g.gateId}`,
          group: t(cmdPaletteMsgs.groupGate),
          title: g.question,
          subtitle: g.botName ?? g.gateId,
          run: () => onSelectGate(g),
        });
      }
    }
    for (const tk of tasks.slice(0, 30)) {
      if (match(`${tk.title} ${tk.taskId} ${tk.botName ?? ""} ${tk.status}`)) {
        out.push({
          id: `task-${tk.taskId}`,
          group: t(cmdPaletteMsgs.groupTask),
          title: tk.title || tk.taskId,
          subtitle: `${tk.status}${tk.botName ? ` · ${tk.botName}` : ""}`,
          run: () => onSelectTask(tk),
        });
      }
    }
    for (const row of tickets.slice(0, 30)) {
      if (match(`${row.title} ${row.id} ${row.botName ?? ""} ${row.status}`)) {
        out.push({
          id: `ticket-${row.id}`,
          group: t(cmdPaletteMsgs.groupTicket),
          title: row.title || row.id,
          subtitle: `${row.status}${row.botName ? ` · ${row.botName}` : ""}`,
          run: () => onSelectTicket(row.id),
        });
      }
    }
    return out.slice(0, 28);
  }, [actions, bots, gates, onSelectBot, onSelectGate, onSelectTask, onSelectTicket, query, tasks, tickets]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/55 px-4 pt-[12vh]"
      onClick={onClose}
      data-testid="vr-command-palette"
    >
      <div
        className="w-full max-w-[540px] overflow-hidden rounded-2xl border border-white/18 bg-[#080e1c]/96 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-white/10 px-3.5 py-2.5">
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              if (e.key === "Enter" && items.length > 0) {
                e.preventDefault();
                items[0].run();
                onClose();
              }
            }}
            placeholder={t(cmdPaletteMsgs.placeholder)}
            className="min-w-0 flex-1 bg-transparent text-xs text-slate-100 placeholder:text-slate-500 outline-none"
            data-testid="vr-palette-input"
          />
          <kbd className="rounded border border-white/15 bg-white/6 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
            {t(cmdPaletteMsgs.escKey)}
          </kbd>
        </div>
        <div className="max-h-[54vh] overflow-y-auto p-1.5">
          {items.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">{t(cmdPaletteMsgs.empty)}</p>
          ) : (
            items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  item.run();
                  onClose();
                }}
                className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-xs hover:bg-white/10"
              >
                <div className="min-w-0">
                  <div className="truncate font-medium text-slate-100">{item.title}</div>
                  {item.subtitle && (
                    <div className="truncate text-[10.5px] text-slate-400">{item.subtitle}</div>
                  )}
                </div>
                <span className="shrink-0 rounded border border-white/12 bg-white/5 px-1.5 py-0.5 text-[10px] text-slate-300">
                  {item.group}
                </span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
