/**
 * Worker profile drawer — floats in from the right (440 px), above the timeline and over the panel,
 * when a worker is selected. Modal dialog semantics: focus trap, Esc closes (selectWorker(null)),
 * focus restored.
 */
import { useCallback, useId, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion, useIsPresent, useReducedMotion } from "motion/react";
import { selectHuman, selectWorker, useStore } from "@/engine/store";
import type { Worker } from "@/domain/types";
import { COMMON, t, useLocale } from "@/i18n";
import { Tabs } from "@/ui/common";
import { useFocusTrap } from "./shell/useFocusTrap";
import { ScrollArea } from "./shell/ScrollArea";
import { BOTTOM_INSET, DRAWER_W, MARGIN, TOP_INSET } from "./shell/layout";
import { ProfileHeader } from "./profile/ProfileHeader";
import { ProfileGlance } from "./profile/ProfileGlance";
import { HumanProfile } from "./profile/HumanProfile";
import { NamedProfile } from "./profile/NamedProfile";
import { OverviewTab } from "./profile/OverviewTab";
import { ActivityTab } from "./profile/ActivityTab";
import { ProductivityTab } from "./profile/ProductivityTab";
import { EconomyTab } from "./profile/EconomyTab";
import { HistoryTab } from "./profile/HistoryTab";
import { PROFILE_MSG as MSG } from "./profile/messages";

type TabId = "overview" | "activity" | "productivity" | "economy" | "history";

const TABS: { id: TabId; label: typeof MSG.tabOverview }[] = [
  { id: "overview", label: MSG.tabOverview },
  { id: "activity", label: MSG.tabActivity },
  { id: "productivity", label: MSG.tabProductivity },
  { id: "economy", label: MSG.tabEconomy },
  { id: "history", label: MSG.tabHistory },
];

function TabContent({ tab, worker }: { tab: TabId; worker: Worker }) {
  // These two tabs read the scripted mission; Live Mode has no per-worker run data to put there.
  const live = useStore((s) => s.mode === "live");
  if (live && (tab === "activity" || tab === "history")) return <p className="m-0 text-sm text-muted">{t(COMMON.unavailable)}</p>;
  switch (tab) {
    case "overview": return <OverviewTab worker={worker} />;
    case "activity": return <ActivityTab worker={worker} />;
    case "productivity": return <ProductivityTab worker={worker} />;
    case "economy": return <EconomyTab worker={worker} />;
    case "history": return <HistoryTab worker={worker} />;
    default: {
      const never: never = tab;
      throw new Error(`WorkerProfilePanel: unknown tab ${String(never)}`);
    }
  }
}

function WorkerContent({ worker, titleId, onClose }: { worker: Worker; titleId: string; onClose: () => void }) {
  const [tab, setTab] = useState<TabId>("overview");
  return (
    <>
      <ProfileHeader worker={worker} titleId={titleId} onClose={onClose} />
      <ProfileGlance worker={worker} />
      <div className="px-4 pt-2.5 [&_[role=tab]]:whitespace-nowrap">
        <Tabs value={tab} onChange={setTab} items={TABS} label={t(MSG.tabs)} />
      </div>
      <ScrollArea role="tabpanel" resetKey={tab} contentClassName="p-4" data-testid={`profile-tab-${tab}`}>
        <TabContent tab={tab} worker={worker} />
      </ScrollArea>
    </>
  );
}

/** The modal frame: same dialog semantics, focus trap and Esc for anyone in the office. */
function Drawer({ id, children }: { id: string; children: (titleId: string, close: () => void) => ReactNode }) {
  useLocale();
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const open = useStore((s) => s.selectedWorkerId === id);
  const select = useStore((s) => s.selectWorker);
  const close = useCallback(() => select(null), [select]);
  useFocusTrap(ref, open, close);
  return (
    <div
      ref={ref}
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      tabIndex={-1}
      data-testid="worker-profile"
      data-worker-id={id}
      className="flex h-full min-h-0 flex-col outline-none"
    >
      {children(titleId, close)}
    </div>
  );
}

/**
 * The sliding surface. Closed is a state, not the end of an animation: once the selection clears,
 * the leaving drawer is out of the accessibility tree and takes no input (aria-hidden + inert), so
 * Escape closes the dialog at once even when a slow renderer stretches the slide-out to seconds.
 * `useIsPresent` is false from the moment AnimatePresence starts the exit.
 */
function DrawerFrame({ human, children }: { human: boolean; children: ReactNode }) {
  const present = useIsPresent();
  const reduced = useReducedMotion() ?? false;
  return (
    <motion.aside
      aria-label={t(MSG.dialog)}
      aria-hidden={present ? undefined : true}
      inert={!present}
      data-closing={present ? undefined : "true"}
      initial={reduced ? false : { x: DRAWER_W + 24, opacity: 0.6 }}
      animate={{ x: 0, opacity: 1 }}
      exit={reduced ? { opacity: 0 } : { x: DRAWER_W + 24, opacity: 0.6 }}
      transition={{ type: "tween", duration: reduced ? 0 : 0.28, ease: [0.2, 0.8, 0.2, 1] }}
      className="glass-strong fixed z-30 flex flex-col overflow-hidden rounded-[var(--radius-card)]"
      style={human
        ? { right: MARGIN, top: TOP_INSET, maxHeight: `calc(100vh - ${TOP_INSET + BOTTOM_INSET}px)`, width: DRAWER_W }
        : { right: MARGIN, top: TOP_INSET, bottom: BOTTOM_INSET, width: DRAWER_W }}
    >
      {children}
    </motion.aside>
  );
}

export function WorkerProfilePanel() {
  const worker = useStore((s) => selectWorker(s, s.selectedWorkerId));
  const human = useStore((s) => selectHuman(s, s.selectedWorkerId));
  const id = worker?.id ?? human?.id;
  return (
    <AnimatePresence>
      {id && (
        <DrawerFrame key="worker-profile" human={!!human}>
          {/* Keyed by person: the tab and the focus trap start fresh for someone else. */}
          <Drawer key={id} id={id}>
            {(titleId, close) => (worker
              ? <WorkerContent worker={worker} titleId={titleId} onClose={close} />
              : human && (human.name ? <NamedProfile human={human} titleId={titleId} onClose={close} /> : <HumanProfile human={human} titleId={titleId} onClose={close} />))}
          </Drawer>
        </DrawerFrame>
      )}
    </AnimatePresence>
  );
}
