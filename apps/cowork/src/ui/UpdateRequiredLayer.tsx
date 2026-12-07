/**
 * The layer a forced build puts over the whole app (spec
 * cowork-appcenter-distribution R-7: "is_force ⇒ lớp chặn không tắt được, chỉ
 * có nút Cập nhật").
 *
 * Not the shared `Modal`: that one closes on Esc, on the backdrop and with an ×,
 * and this one must not close at all. It is an `alertdialog` with a focus trap —
 * Tab and Shift+Tab stay on the one button, Esc does nothing — and it is lifted
 * only when the host stops reporting `required` (the new build is running).
 */
import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { Download } from "lucide-react";

import { Button } from "@/components/ui";

export function UpdateRequiredLayer({ message, notes, actionLabel, busy, outcome, onUpdate }: {
  message: string;
  notes: string | null;
  actionLabel: string;
  busy: boolean;
  /** What happened after the last press ("Đã mở link tải…" / the error code). */
  outcome: string;
  onUpdate: () => void;
}) {
  const panel = useRef<HTMLDivElement | null>(null);
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    const focusButton = () => panel.current?.querySelector<HTMLButtonElement>("button")?.focus();
    focusButton();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        // Nothing underneath may react either: the app is locked.
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      if (e.key !== "Tab") return;
      // One focusable element: keep focus on it in both directions.
      e.preventDefault();
      focusButton();
    };
    document.addEventListener("keydown", onKey, true);
    // Focus that leaves the layer (a click on the dimmed app) comes straight back.
    const onFocusIn = (e: FocusEvent) => {
      if (panel.current && !panel.current.contains(e.target as Node)) focusButton();
    };
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocusIn);
    };
  }, []);

  // Portal to <body>: an ancestor with a transform would make `fixed` relative
  // to it and leave part of the app uncovered (same reason as the shared Modal).
  return createPortal(
    <div data-testid="update-required" className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4">
      <div ref={panel} role="alertdialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={bodyId}
        className="flex w-full max-w-md flex-col gap-3 rounded-2xl border border-line bg-card p-5 shadow-2xl">
        <h2 id={titleId} className="flex items-center gap-2 text-lg font-semibold text-ink">
          <Download className="h-5 w-5" aria-hidden="true" />Cần cập nhật RAI Cowork
        </h2>
        <p id={bodyId} className="text-sm text-ink">{message}</p>
        {notes && <p data-testid="update-notes" className="whitespace-pre-line text-sm text-muted">{notes}</p>}
        {outcome && <p role="status" className="text-sm text-muted">{outcome}</p>}
        <div className="flex justify-end">
          <Button disabled={busy} onClick={onUpdate}>{actionLabel}</Button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
