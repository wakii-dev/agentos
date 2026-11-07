/**
 * Vertical scroller for floating panels: edge fades and a "more below" control in a band of its own,
 * so the cue never prints over a row. Keyboard reachable (arrow keys scroll it); `resetKey`
 * returns to the top when the content is replaced (another view, another tab).
 */
import { useEffect, type HTMLAttributes, type ReactNode } from "react";
import clsx from "clsx";
import { ChevronDown } from "lucide-react";
import { defineMessages, t, useLocale } from "@/i18n";
import { useScrollFade } from "./useScrollFade";

const MSG = defineMessages({
  more: { vi: "Xem thêm", en: "More below" },
});

/** One press shows the next screenful, keeping a little of the last one for context. */
const PAGE_RATIO = 0.8;

export function ScrollArea({ children, resetKey, className, contentClassName, ...rest }: HTMLAttributes<HTMLDivElement> & {
  children: ReactNode;
  resetKey?: string;
  contentClassName?: string;
}) {
  useLocale();
  const { ref, edges, style } = useScrollFade<HTMLDivElement>("y");

  useEffect(() => {
    if (ref.current) ref.current.scrollTop = 0;
  }, [resetKey, ref]);

  return (
    <div className={clsx("flex min-h-0 flex-1 flex-col", className)}>
      <div
        {...rest}
        ref={ref}
        tabIndex={0}
        style={style}
        data-more-below={edges.end ? "true" : "false"}
        className="scroll-thin min-h-0 flex-1 overflow-y-auto overscroll-contain focus-visible:[outline-offset:-2px]!"
      >
        <div className={clsx("pb-4", contentClassName)}>{children}</div>
      </div>
      {/* Kept while scrollable, even at the very end: the content must not jump as the cue goes away. */}
      {(edges.start || edges.end) && (
        <div className="flex h-8 shrink-0 items-center justify-center border-t border-line-soft">
          {edges.end && (
            <button
              type="button"
              data-testid="scroll-more"
              onClick={() => { const el = ref.current; el?.scrollBy?.({ top: el.clientHeight * PAGE_RATIO, behavior: "smooth" }); }}
              className="flex h-6 items-center gap-1 whitespace-nowrap rounded-full pl-2.5 pr-2 text-[11px] font-medium text-ink-2 hover:bg-card-2 hover:text-ink"
            >
              {t(MSG.more)}
              <ChevronDown aria-hidden className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
