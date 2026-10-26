/**
 * One row of the conversation sidebar (spec cowork-chat-sessions R-6): open it,
 * and a small menu to rename it (inline, 1..120 characters) or hide it (asks
 * first; hide is a soft delete on the server). Keyboard: the menu takes focus on
 * its first item, Escape closes it and gives focus back to the "…" button.
 */
import { useEffect, useId, useRef, useState } from "react";
import { Ellipsis, EyeOff, MessageSquare, Pencil } from "lucide-react";

import { Button, TextInput } from "@/components/ui";
import { cn } from "@/lib/format";

import type { CoworkConversationBrief } from "../conversationsTransport";
import { TITLE_MAX, normalizeTitle } from "./conversationGroups";

type Mode = "idle" | "menu" | "rename" | "hide";

export function ConversationSidebarItem({ item, active, onOpen, onRename, onHide }: {
  item: CoworkConversationBrief;
  active: boolean;
  onOpen: (id: string) => void;
  onRename: (id: string, title: string) => Promise<void>;
  onHide: (id: string) => Promise<void>;
}) {
  const ids = useId();
  const [mode, setMode] = useState<Mode>("idle");
  const [draft, setDraft] = useState(item.title);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const trigger = useRef<HTMLButtonElement | null>(null);
  const firstAction = useRef<HTMLButtonElement | null>(null);
  const title = item.title || "Hội thoại";

  useEffect(() => {
    if (mode === "menu") firstAction.current?.focus();
  }, [mode]);

  const close = () => {
    setMode("idle");
    setError("");
    trigger.current?.focus();
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  };
  const run = (work: () => Promise<void>, fail: string) => {
    setBusy(true);
    void work()
      .then(() => setMode("idle"))
      .catch((e: unknown) => setError(`${fail} (${String(e)}).`))
      .finally(() => setBusy(false));
  };
  const saveTitle = () => {
    const next = normalizeTitle(draft);
    if (next === null) return setError(`Tên cần từ 1 đến ${TITLE_MAX} ký tự.`);
    if (next === item.title) return close();
    run(() => onRename(item.conversation_id, next), "Không đổi được tên");
  };

  if (mode === "rename") {
    return (
      <li data-testid="conversation-item" className="rounded-xl bg-card-2 p-2" onKeyDown={onKey}>
        <form onSubmit={(e) => { e.preventDefault(); saveTitle(); }} className="flex flex-col gap-1.5">
          <label htmlFor={`${ids}-title`} className="text-xs font-medium text-ink">Tên hội thoại</label>
          <TextInput id={`${ids}-title`} data-testid="conversation-rename-input" autoFocus maxLength={TITLE_MAX + 20}
            value={draft} onChange={(e) => setDraft(e.target.value)} className="w-full" />
          {error && <p role="alert" className="text-xs text-status-err">{error}</p>}
          <div className="flex justify-end gap-1.5">
            <Button type="button" variant="ghost" className="px-2.5 py-1 text-xs" onClick={close}>Thôi</Button>
            <Button type="submit" data-testid="conversation-rename-save" className="px-2.5 py-1 text-xs" disabled={busy}>Lưu</Button>
          </div>
        </form>
      </li>
    );
  }

  return (
    <li data-testid="conversation-item" className="relative" onKeyDown={onKey}>
      <div className={cn("group flex items-center rounded-xl transition",
        active ? "bg-accent/10 text-ink" : "text-muted hover:bg-card-2 hover:text-ink")}>
        <button type="button" data-testid="conversation-open" aria-current={active ? "true" : undefined}
          onClick={() => onOpen(item.conversation_id)}
          className="flex min-w-0 flex-1 items-center gap-1.5 rounded-xl px-3 py-2 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <MessageSquare className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate text-sm font-medium" data-testid="conversation-title">{title}</span>
        </button>
        <button type="button" ref={trigger} data-testid="conversation-menu"
          aria-label={`Tuỳ chọn cho hội thoại “${title}”`} aria-haspopup="menu" aria-expanded={mode === "menu"}
          onClick={() => setMode(mode === "menu" ? "idle" : "menu")}
          className="mr-1 shrink-0 rounded-lg p-1 text-muted hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          <Ellipsis className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
      {mode === "menu" && (
        <div role="menu" aria-label={`Tuỳ chọn cho “${title}”`}
          className="mt-1 flex flex-col gap-0.5 rounded-xl border border-line bg-card p-1 shadow-sm">
          <button type="button" role="menuitem" ref={firstAction} data-testid="conversation-rename"
            onClick={() => { setDraft(item.title); setError(""); setMode("rename"); }}
            className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-ink hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <Pencil className="h-3.5 w-3.5" aria-hidden="true" />Đổi tên
          </button>
          <button type="button" role="menuitem" data-testid="conversation-hide"
            onClick={() => { setError(""); setMode("hide"); }}
            className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm text-ink hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <EyeOff className="h-3.5 w-3.5" aria-hidden="true" />Ẩn
          </button>
        </div>
      )}
      {mode === "hide" && (
        <div role="alertdialog" aria-labelledby={`${ids}-hide`} data-testid="conversation-hide-confirm"
          className="mt-1 rounded-xl border border-line bg-card p-2.5 text-sm">
          <p id={`${ids}-hide`} className="text-ink">Ẩn hội thoại này khỏi danh sách?</p>
          {error && <p role="alert" className="mt-1 text-xs text-status-err">{error}</p>}
          <div className="mt-2 flex justify-end gap-1.5">
            <Button type="button" variant="ghost" className="px-2.5 py-1 text-xs" autoFocus onClick={close}>Thôi</Button>
            <Button type="button" variant="danger" data-testid="conversation-hide-yes" className="px-2.5 py-1 text-xs" disabled={busy}
              onClick={() => run(() => onHide(item.conversation_id), "Không ẩn được")}>Ẩn</Button>
          </div>
        </div>
      )}
    </li>
  );
}
