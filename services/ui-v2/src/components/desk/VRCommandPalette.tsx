import { useEffect, useMemo, useRef, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { TicketBoardRow } from "@/lib/session";
import type { TaskChatPreset } from "./vrTaskChatGrid";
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
  userKey?: string | null;
  bots: BotBubble[];
  tasks: BotTask[];
  gates: PendingGate[];
  tickets: TicketBoardRow[];
  presets?: TaskChatPreset[];
  actions: PaletteAction[];
  onSelectBot: (botId: string) => void;
  onSelectGate: (gate: PendingGate) => void;
  onSelectTicket: (ticketId: string) => void;
  onSelectTask: (task: BotTask) => void;
  onSelectPreset?: (preset: TaskChatPreset) => void;
}

const PALETTE_RECENT_PREFIX = "agentos.vr_desk.palette_recent.v1.";
const MAX_RECENT_PALETTE_ITEMS = 6;

function paletteRecentKey(userKey?: string | null): string {
  return `${PALETTE_RECENT_PREFIX}${(userKey || "anon").trim().toLowerCase()}`;
}

function loadRecentPaletteIds(userKey?: string | null): string[] {
  try {
    if (typeof window === "undefined" || !window.localStorage) return [];
    const raw = window.localStorage.getItem(paletteRecentKey(userKey));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((x): x is string => typeof x === "string" && x.trim().length > 0)
      .slice(0, MAX_RECENT_PALETTE_ITEMS);
  } catch {
    return [];
  }
}

function saveRecentPaletteIds(userKey: string | null | undefined, ids: string[]): void {
  try {
    if (typeof window === "undefined" || !window.localStorage) return;
    window.localStorage.setItem(
      paletteRecentKey(userKey),
      JSON.stringify(ids.slice(0, MAX_RECENT_PALETTE_ITEMS)),
    );
  } catch {
    /* ignore storage quota */
  }
}

export function VRCommandPalette({
  open,
  onClose,
  userKey,
  bots,
  tasks,
  gates,
  tickets,
  presets = [],
  actions,
  onSelectBot,
  onSelectGate,
  onSelectTicket,
  onSelectTask,
  onSelectPreset,
}: VRCommandPaletteProps) {
  useLocale();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const [recentIds, setRecentIds] = useState<string[]>(() => loadRecentPaletteIds(userKey));
  const inputRef = useRef<HTMLInputElement>(null);
  const itemRefs = useRef<Array<HTMLButtonElement | null>>([]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActiveIndex(0);
    setRecentIds(loadRecentPaletteIds(userKey));
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }, [open, userKey]);

  const items = useMemo<PaletteAction[]>(() => {
    const q = query.trim().toLowerCase();
    const match = (text: string) => !q || text.toLowerCase().includes(q);
    const out: PaletteAction[] = [];

    for (const a of actions) {
      if (match(`${a.group} ${a.title} ${a.subtitle ?? ""}`)) out.push(a);
    }
    if (onSelectPreset) {
      for (const preset of presets) {
        if (
          match(
            `${preset.name} preset tab ${t(cmdPaletteMsgs.groupPreset)} ${preset.isDefault ? `default ${t(cmdPaletteMsgs.presetDefaultTag)}` : ""}`,
          )
        ) {
          const defaultNote = preset.isDefault ? ` · ${t(cmdPaletteMsgs.presetDefaultTag)}` : "";
          out.push({
            id: `preset-${preset.id}`,
            group: t(cmdPaletteMsgs.groupPreset),
            title: preset.isDefault ? `★ ${preset.name}` : preset.name,
            subtitle: `${t(cmdPaletteMsgs.presetMeta, { n: preset.panels.length })}${defaultNote}`,
            run: () => onSelectPreset(preset),
          });
        }
      }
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
    const byId = new Map<string, PaletteAction>();
    for (const entry of out) {
      if (!byId.has(entry.id)) byId.set(entry.id, entry);
    }
    const recentLabel = t(cmdPaletteMsgs.groupRecent);
    const recentItems: PaletteAction[] = [];
    const seenRecent = new Set<string>();
    for (const rid of recentIds) {
      const hit = byId.get(rid);
      if (hit && !seenRecent.has(rid)) {
        seenRecent.add(rid);
        recentItems.push({ ...hit, group: recentLabel });
      }
    }
    const remaining = out.filter((entry) => !seenRecent.has(entry.id));
    return [...recentItems, ...remaining].slice(0, 32);
  }, [actions, bots, gates, onSelectBot, onSelectGate, onSelectPreset, onSelectTask, onSelectTicket, presets, query, recentIds, tasks, tickets]);

  const executeItem = (item: PaletteAction) => {
    const nextRecents = [item.id, ...recentIds.filter((id) => id !== item.id)].slice(
      0,
      MAX_RECENT_PALETTE_ITEMS,
    );
    setRecentIds(nextRecents);
    saveRecentPaletteIds(userKey, nextRecents);
    item.run();
    onClose();
  };

  useEffect(() => {
    setActiveIndex(0);
  }, [query, items.length]);

  useEffect(() => {
    const el = itemRefs.current[activeIndex];
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [activeIndex]);

  if (!open) return null;

  const safeActive = items.length > 0 ? Math.min(activeIndex, items.length - 1) : 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/55 px-4 pt-[12vh]"
      onClick={onClose}
      data-testid="vr-command-palette"
    >
      <div
        className="w-full max-w-[560px] overflow-hidden rounded-2xl border border-white/18 bg-[#080e1c]/96 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-white/10 px-3.5 py-2.5">
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                onClose();
              } else if (e.key === "ArrowDown" && items.length > 0) {
                e.preventDefault();
                setActiveIndex((prev) => (prev + 1) % items.length);
              } else if (e.key === "ArrowUp" && items.length > 0) {
                e.preventDefault();
                setActiveIndex((prev) => (prev - 1 + items.length) % items.length);
              } else if (e.key === "Enter" && items.length > 0) {
                e.preventDefault();
                executeItem(items[safeActive]);
              }
            }}
            placeholder={t(cmdPaletteMsgs.placeholder)}
            className="min-w-0 flex-1 bg-transparent text-xs text-slate-100 placeholder:text-slate-500 outline-none"
            data-testid="vr-palette-input"
            aria-activedescendant={items[safeActive] ? `vr-palette-opt-${items[safeActive].id}` : undefined}
          />
          <kbd className="rounded border border-white/15 bg-white/6 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
            {t(cmdPaletteMsgs.escKey)}
          </kbd>
        </div>
        <div className="max-h-[54vh] overflow-y-auto p-1.5" role="listbox">
          {items.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500">{t(cmdPaletteMsgs.empty)}</p>
          ) : (
            items.map((item, idx) => {
              const isSelected = idx === safeActive;
              return (
                <button
                  key={item.id}
                  id={`vr-palette-opt-${item.id}`}
                  ref={(node) => {
                    itemRefs.current[idx] = node;
                  }}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  data-testid={`vr-palette-item-${item.id}`}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => executeItem(item)}
                  className={`flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-xs transition-colors ${
                    isSelected ? "bg-sky-500/22 ring-1 ring-sky-400/35" : "hover:bg-white/10"
                  }`}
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
              );
            })
          )}
        </div>
        <div className="flex items-center justify-between border-t border-white/10 bg-white/[0.02] px-3.5 py-1.5 text-[10px] text-slate-400">
          <span>{t(cmdPaletteMsgs.hintNav)}</span>
          <span className="font-mono tabular-nums">{`${items.length}`}</span>
        </div>
      </div>
    </div>
  );
}
