/**
 * `/` or Ctrl/⌘+K opens the stage command bar from anywhere in the office. A focused field keeps its
 * keys (typing "/" in the composer must not reopen it); the show is left alone. Live Mode opens it too,
 * for questions only (R-19).
 */
import { useEffect } from "react";
import { useStore } from "@/engine/store";

const FIELD = /^(INPUT|TEXTAREA|SELECT)$/;

/** Pure: does this key press ask for the command bar? */
export function isCommandKey(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">): boolean {
  if (e.altKey || e.shiftKey) return false;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") return true;
  return e.key === "/" && !e.ctrlKey && !e.metaKey;
}

export function useCommandShortcut(enabled: boolean): void {
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isCommandKey(e)) return;
      if (e.target instanceof HTMLElement && (FIELD.test(e.target.tagName) || e.target.isContentEditable)) return;
      const s = useStore.getState();
      if (s.intro !== "done") return;
      e.preventDefault();
      s.openCommandBar();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}
