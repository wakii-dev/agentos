/**
 * What walk mode shows over the stage itself: the reticle in the centre, the actions for the colleague
 * under it (E / F / G, also clickable), a caption while looking at a screen, following a packet,
 * auto-walking or riding the lift, and a one-line hint on how to look around. Rendered into the body
 * (fixed, centred on the viewport) so the dock's layout cannot move it.
 */
import { createPortal } from "react-dom";
import clsx from "clsx";
import { selectMission, selectWorkerState, useStore } from "@/engine/store";
import { useWalk, type WalkAction } from "@/engine/walkStore";
import { t, useLocale } from "@/i18n";
import { STATE_LABEL } from "@/ui/labels";
import { displayName, findPerson } from "@/scene/people";
import { FLOOR_NAME, WALK } from "./messages";

const KEY_CLASS = "rounded-md border border-line-strong bg-bg/70 px-1.5 font-mono text-[11px] text-ink";

function Action({ k, action, label }: { k: string; action: WalkAction; label: string }) {
  const act = useWalk((s) => s.act);
  return (
    <button
      type="button"
      onClick={() => act(action)}
      data-testid={`walk-action-${action}`}
      className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-line bg-card/80 px-2.5 py-1 text-xs font-medium text-ink shadow-lg backdrop-blur-md transition hover:border-accent"
    >
      <kbd className={KEY_CLASS}>{k}</kbd>
      {label}
    </button>
  );
}

/** One line about the colleague an interaction is on: their current step if they own it, else their state. */
function useCaption(): string | null {
  const activity = useWalk((s) => s.activity);
  const focusId = useWalk((s) => s.focusId);
  const floor = useWalk((s) => s.floor);
  // In the lift, where it is going: `floor` is still the one being left until the doors open.
  const rideTo = useWalk((s) => s.rideTo);
  const name = useStore((s) => { const p = findPerson(s, focusId); return p ? displayName(p) : null; });
  const detail = useStore((s) => {
    if (!focusId) return null;
    const step = selectMission(s).steps.find((x) => x.id === s.snapshot.currentStepId && x.workerId === focusId);
    if (step && s.playback !== "idle") return t(step.name);
    return s.workers.some((w) => w.id === focusId) ? t(STATE_LABEL[selectWorkerState(s, focusId)]) : null;
  });
  if (activity === "lift") return t(WALK.riding, { floor: t(FLOOR_NAME[rideTo ?? floor]) });
  if (!name) return null;
  if (activity === "screen") return detail ? `${t(WALK.screenOf, { name })} · ${detail}` : t(WALK.screenOf, { name });
  if (activity === "packet") return t(WALK.following, { name });
  if (activity === "auto") return t(WALK.walkingTo, { name });
  return null;
}

export function WalkOverlay() {
  useLocale();
  const phase = useWalk((s) => s.phase);
  const prompt = useWalk((s) => s.prompt);
  const locked = useWalk((s) => s.pointerLocked);
  const activity = useWalk((s) => s.activity);
  const stop = useWalk((s) => s.stop);
  const name = useStore((s) => { const p = findPerson(s, prompt?.id); return p ? displayName(p) : null; });
  const caption = useCaption();
  // A profile open over the stage: nothing of ours on top of it.
  const dialog = useStore((s) => s.selectedWorkerId !== null);
  if (phase !== "walking" || dialog || typeof document === "undefined") return null;
  const coarse = typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
  return createPortal(
    <div data-testid="walk-overlay" className="pointer-events-none fixed inset-0 z-[5]">
      <div
        aria-hidden
        data-testid="walk-reticle"
        className={clsx("absolute left-1/2 top-1/2 -ml-[5px] -mt-[5px] h-[10px] w-[10px] rounded-full border transition", prompt ? "scale-150 border-accent bg-accent-soft" : "border-ink/70")}
      />
      {prompt && activity === "free" && (
        // Beside the colleague, right of the reticle, not over them (final-fix review, walk: the name and the actions sat on
        // the chest of the person they are about): the reticle is on their chest, their shoulders reach about 120 px out.
        <div data-testid="walk-prompt" data-worker-id={prompt.id} className="absolute left-1/2 top-1/2 ml-[150px] flex -translate-y-1/2 flex-col items-start gap-1.5">
          {name && <span className="rounded-full bg-bg/70 px-2 py-0.5 text-xs font-semibold text-ink backdrop-blur-md">{name}</span>}
          <div className="flex flex-col items-start gap-1.5">
            <Action k="E" action="talk" label={t(WALK.talk)} />
            {prompt.screen && <Action k="F" action="screen" label={t(WALK.screen)} />}
            {prompt.follow && <Action k="G" action="follow" label={t(WALK.follow)} />}
          </div>
        </div>
      )}
      {caption && (
        <div data-testid="walk-caption" className="absolute left-1/2 top-[18%] flex -translate-x-1/2 items-center gap-2 rounded-full border border-line bg-card/80 px-3 py-1.5 text-sm text-ink shadow-lg backdrop-blur-md" role="status">
          {caption}
          {activity !== "lift" && (
            <button type="button" onClick={stop} className="pointer-events-auto rounded-full px-1.5 text-xs text-muted hover:text-ink">{t(WALK.stop)}</button>
          )}
        </div>
      )}
      {/* Someone under the reticle: the prompt says what to do, and the hint would lie over what is behind them. */}
      {!caption && !prompt && (
        <p data-testid="walk-hint" className="absolute left-1/2 top-[14%] -translate-x-1/2 rounded-full bg-bg/50 px-3 py-1 text-[11px] text-ink-2 backdrop-blur-sm">
          {coarse ? t(WALK.touchHint) : locked ? t(WALK.lockedHint) : `${t(WALK.keysHint)} · ${t(WALK.lookHint)}`}
        </p>
      )}
    </div>,
    document.body,
  );
}
