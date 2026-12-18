/**
 * A question in front of the person, whichever tab is open: the frame the folder
 * question (#3300) and the machine link warning (#3327) share. Keeps the focus
 * inside, "Escape" means "Để sau", and gives the focus back when it closes.
 */
import { type ReactNode, useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";

export function PromptDialog({ testid, data, icon, title, children, onLater }: {
  testid: string;
  data?: Readonly<Record<`data-${string}`, string | undefined>>;
  icon: ReactNode;
  title: string;
  children: ReactNode;
  /** "Escape"; absent while the answer is on its way. */
  onLater?: () => void;
}) {
  const panel = useRef<HTMLDivElement | null>(null);
  const later = useRef(onLater);
  later.current = onLater;
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const buttons = () => [...(panel.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? [])];
    // The panel, not a button: someone typing must not press one with the next space.
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector("[role=alertdialog]")) return;  // the forced update is on top
      if (e.key === "Escape") {
        e.preventDefault();
        return later.current?.();
      }
      if (e.key !== "Tab") return;
      const all = buttons();
      const at = all.indexOf(document.activeElement as HTMLButtonElement);
      e.preventDefault();
      all[e.shiftKey ? (at <= 0 ? all.length - 1 : at - 1) : (at + 1) % all.length]?.focus();
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      // Not when another dialog has the focus by now.
      const at = document.activeElement;
      if (at === null || at === document.body) before?.focus();
    };
  }, []);

  // Below the forced-update layer (z-50): an app that must update comes first.
  return createPortal(
    <div data-testid={testid} {...data}
      className="fixed inset-0 z-40 flex items-center justify-center bg-ink/40 p-4">
      <div ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={bodyId}
        className="flex w-full max-w-md flex-col gap-3 rounded-2xl border border-line bg-card p-5 shadow-2xl focus:outline-none">
        <h2 id={titleId} className="flex items-center gap-2 text-lg font-semibold text-ink">{icon}{title}</h2>
        <div id={bodyId} className="flex flex-col gap-3 text-sm">{children}</div>
      </div>
    </div>,
    document.body,
  );
}
