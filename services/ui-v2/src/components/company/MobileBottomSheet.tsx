import { useEffect, useState } from "react";

export function MobileBottomSheet({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}) {
  const [startY, setStartY] = useState<number | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    if (open) window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end bg-black/60 backdrop-blur-sm md:hidden"
      onClick={onClose}
      data-testid="mobile-bottom-sheet-backdrop"
    >
      <div
        className="w-full max-h-[85vh] overflow-y-auto rounded-t-2xl border-t border-white/25 bg-[#0d1424] p-5 text-slate-100 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
        onTouchStart={(e) => setStartY(e.touches[0].clientY)}
        onTouchMove={(e) => {
          if (startY !== null && e.touches[0].clientY - startY > 100) {
            onClose();
          }
        }}
        onTouchEnd={() => setStartY(null)}
        data-testid="mobile-bottom-sheet"
      >
        <div className="mx-auto mb-3 h-1 w-12 rounded-full bg-white/30" />
        <div className="flex items-center justify-between border-b border-white/10 pb-3">
          <h2 className="text-sm font-semibold text-white">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            className="cursor-pointer rounded-md bg-white/10 px-2.5 py-1 text-xs text-slate-200"
          >
            ×
          </button>
        </div>
        <div className="mt-4 pb-6">{children}</div>
      </div>
    </div>
  );
}
