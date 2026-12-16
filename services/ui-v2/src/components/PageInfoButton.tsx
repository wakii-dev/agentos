/**
 * Nút ⓘ cạnh tiêu đề trang (spec approval-ux-wave-3 B-2): mô tả của trang nằm trong nút này thay vì
 * một đoạn chữ chiếm chỗ ở đầu trang. Bấm mở/đóng; Esc đóng và trả focus về nút; `aria-expanded` +
 * `aria-controls`. Dùng chung qua `PageHeader` (mọi trang có `desc`), không trang nào tự vẽ lại.
 */
import { useEffect, useId, useRef, useState } from "react";
import { Info } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  label: { id: "shell.page-info.label", defaultMessage: "Giới thiệu trang: {title}", description: "aria-label nút ⓘ cạnh tiêu đề trang; {title} = tên trang" },
});

export function PageInfoButton({ title, desc, descIsUserContent }: { title: string; desc: string; descIsUserContent?: boolean }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      buttonRef.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <span className="relative inline-flex">
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={t(MSG.label, { title })}
        onClick={() => setOpen((v) => !v)}
        className="grid h-7 w-7 place-items-center rounded-full text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <Info className="h-5 w-5" aria-hidden="true" />
      </button>
      {open && (
        <div
          id={panelId}
          className="absolute left-0 top-full z-20 mt-2 w-[min(36rem,calc(100vw-2rem))] rounded-xl border border-line bg-card p-4 text-sm leading-6 text-muted shadow-[var(--shadow-card)]"
        >
          <p data-i18n={descIsUserContent ? "user-content" : undefined}>{desc}</p>
        </div>
      )}
    </span>
  );
}
