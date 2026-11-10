/**
 * The contextual panel of the current view, floating over the stage. Open/closed lives in the store
 * (`panelOpen`; App.tsx sets the default per view). A closed panel stays mounted but out of reach
 * (`visibility: hidden` + `inert`), so what the user typed or filtered survives, and the toggle stays
 * on screen with the view's name, so closing it never strands the view.
 */
import { useId, type ReactNode } from "react";
import clsx from "clsx";
import { PanelRightClose, PanelRightOpen } from "lucide-react";
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { VIEW_LABEL } from "@/ui/labels";
import { BOTTOM_INSET, MARGIN, PANEL_W, TOP_INSET } from "./layout";
import { selectRevealOpen, useReveal } from "./reveal/revealStore";
import { ScrollArea } from "./ScrollArea";
import { selectDrawerOpen } from "./useHudSlot";

const SLIDE_MS = 240;

const MSG = defineMessages({
  open: { vi: "Mở bảng {name}", en: "Open the {name} panel" },
  close: { vi: "Thu gọn bảng {name}", en: "Collapse the {name} panel" },
});

/**
 * Panels bring their own glass card (`Panel` in ui/common). Inside this floating surface that would
 * be a card in a card, so the inner one gives up its chrome. Important: `.glass` is unlayered CSS.
 * Their FoldFade (always on, sized for that card's padding) gives way to ScrollArea's fade, which
 * appears only while there is more to scroll to.
 */
const FLATTEN_INNER_CARD = "[&>section.glass]:border-transparent! [&>section.glass]:bg-transparent! [&>section.glass]:p-0! [&>section.glass]:shadow-none! [&>section.glass]:[backdrop-filter:none]! [&>section.glass]:[-webkit-backdrop-filter:none]! [&_[data-testid=fold-fade]]:hidden";

export function ContextPanel({ children }: { children: ReactNode }) {
  useLocale();
  const view = useStore((s) => s.view);
  const open = useStore((s) => s.panelOpen);
  const setOpen = useStore((s) => s.setPanelOpen);
  const introDone = useStore((s) => s.intro === "done");
  const bodyId = useId();
  // The Living Office has no panel of its own: it shows the roster, which holds people too.
  const name = t(VIEW_LABEL[view === "office" ? "colleagues" : view]);
  const shown = open && introDone;
  // A profile takes this spot: one surface at a time, not one stacked on the other. Hidden at once and
  // back at once; what was typed or filtered here stays. No delay here: a delayed `visibility` only
  // applies on a rendered frame, and on a slow renderer that left the panel showing for seconds.
  const covered = useStore(selectDrawerOpen);
  const reachable = shown && !covered;
  // The toggle is chrome too: it steps back with the rest while the Value Reveal has the stage.
  const demo = useStore((s) => s.mode === "demo");
  const dimmed = useReveal(selectRevealOpen) && demo;

  return (
    <div
      data-testid="context-panel"
      data-open={shown ? "true" : "false"}
      className="pointer-events-none fixed z-10 transition-transform ease-out"
      style={{
        right: MARGIN,
        top: TOP_INSET,
        bottom: BOTTOM_INSET,
        width: PANEL_W,
        // Closed: the panel is off screen and the toggle stays a whole pill, one margin in from the edge
        // (flush with the edge it read as cut off). Open: the toggle is a tab on the panel's edge.
        transform: shown ? "none" : `translateX(${PANEL_W}px)`,
        transitionDuration: `${SLIDE_MS}ms`,
        visibility: introDone ? "visible" : "hidden",
      }}
    >
      <button
        type="button"
        data-testid="panel-toggle"
        aria-expanded={shown}
        aria-controls={bodyId}
        aria-label={t(shown ? MSG.close : MSG.open, { name })}
        title={t(shown ? MSG.close : MSG.open, { name })}
        style={{ visibility: covered ? "hidden" : undefined }}
        inert={dimmed}
        data-dimmed={dimmed ? "true" : "false"}
        onClick={() => setOpen(!open)}
        className={clsx(
          "glass pointer-events-auto absolute right-full top-3 flex h-8 items-center gap-1.5 whitespace-nowrap px-2 text-xs font-medium text-ink-2 transition-[color,opacity] duration-500 hover:text-ink",
          shown ? "rounded-l-xl rounded-r-none border-r-0!" : "rounded-xl",
          dimmed && "opacity-15",
        )}
      >
        {shown ? <PanelRightClose aria-hidden className="h-4 w-4" /> : <PanelRightOpen aria-hidden className="h-4 w-4" />}
        {!shown && name}
      </button>
      <aside
        id={bodyId}
        data-testid="right-panel"
        aria-label={name}
        inert={!reachable}
        className="glass-strong pointer-events-auto flex h-full flex-col overflow-hidden rounded-[var(--radius-card)]"
        // Closing with the toggle hides it after the slide, so the exit stays visible.
        style={{ visibility: reachable ? "visible" : "hidden", transition: `visibility 0s linear ${shown ? 0 : SLIDE_MS}ms` }}
      >
        <ScrollArea resetKey={view} contentClassName={`p-3 ${FLATTEN_INNER_CARD}`}>{children}</ScrollArea>
      </aside>
    </div>
  );
}
