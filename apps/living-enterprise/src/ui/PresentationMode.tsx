/**
 * Presentation Mode (meta-prompt §15): one compact chrome block docked bottom-right of the free
 * stage area (the Mission HUD prefers bottom-left and moves away from this block by itself), holding the scene title, the voiceover caption, a 5-segment rail and the controls.
 * Everything else stays clickable and readable (pointer-events none outside the block). Mounted
 * only while `presentation.active`. Keyboard: ← → Space Esc. The script is simulated, so Live Mode
 * is suspended for the duration and restored on exit.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight, Maximize, Minimize, Pause, Play, RotateCcw, X } from "lucide-react";
import clsx from "clsx";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { Button, DemoBadge, IconButton } from "@/ui/common";
import { PRODUCT } from "@/ui/labels";
import { closeShow, SCENES } from "@/ui/presentation/script";
import { PRES } from "@/ui/presentation/messages";
import { usePresentationClock } from "@/ui/presentation/usePresentationClock";
import { useChromeRect } from "@/ui/presentation/useChromeRect";
import { PublishedFacts } from "@/ui/presentation/PublishedFacts";

export function PresentationMode() {
  const active = useStore((s) => s.presentation.active);
  return active ? <Overlay /> : null;
}

function Overlay() {
  useLocale();
  const navigate = useNavigate();
  const setPresentation = useStore((s) => s.setPresentation);
  // The store owns the scene: the header's Present button writes it too, so a local copy would drift.
  const scene = useStore((s) => s.presentation.scene);
  const [previous] = useState(() => { const s = useStore.getState(); return { mode: s.mode, speed: s.speed }; });
  const frame = useChromeRect(scene);
  const [fullscreen, setFullscreen] = useState(() => typeof document !== "undefined" && !!document.fullscreenElement);
  const atEnd = scene >= SCENES.length;
  const introPlaying = useStore((s) => s.intro === "playing");
  // The replayed intro has its own captions and skip button.
  const showCaption = atEnd || scene > 0 || !introPlaying;

  // `useNavigate` changes identity on every route change — keep it behind a ref so playing a
  // scene depends on the scene alone, not on the route that scene just navigated to.
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;
  const play = useCallback((i: number) => {
    const st = useStore.getState();
    const s = SCENES[i];
    if (s) { navigateRef.current(s.route); s.enter(st); }
    else closeShow(st);
  }, []);

  const go = useCallback((i: number) => {
    setPresentation({ active: true, scene: Math.max(0, Math.min(SCENES.length, i)) });
  }, [setPresentation]);

  const exit = useCallback(() => {
    if (document.fullscreenElement) void document.exitFullscreen?.();
    setPresentation({ active: false, scene: 0 });
    // Back to normal mode: scene 2 opens a profile drawer and a close-up the user never asked for; act 3
    // may have left the command bar open.
    const st = useStore.getState();
    st.closeCommandBar();
    st.selectWorker(null);
    st.focusDepartment(null);
    st.setSpeed(previous.speed);
    if (previous.mode === "live") st.setMode("live");
  }, [setPresentation, previous]);

  const clock = usePresentationClock(scene, () => go(scene + 1));
  const { paused, setPaused, restartScene } = clock;
  // Selecting the scene already showing replays it; any other scene goes through the store.
  const jump = (i: number) => {
    if (i !== scene) { go(i); return; }
    play(i);
    restartScene();
  };

  useEffect(() => {
    if (useStore.getState().mode === "live") useStore.getState().setMode("demo");
  }, []);

  // Every scene change, from any writer, plays that scene once.
  useEffect(() => { play(scene); }, [scene, play]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Arrows and Space belong to a focused field (composer, scrubber, speed select).
      if (e.key !== "Escape" && e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (e.key === "ArrowRight") { e.preventDefault(); go(scene + 1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); go(Math.max(0, scene - 1)); }
      else if (e.key === " ") { e.preventDefault(); setPaused(!paused); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); exit(); }
    };
    // Capture phase: the profile drawer opened by scene 2 has a focus trap that stops Esc.
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [scene, go, exit, paused, setPaused]);

  useEffect(() => {
    const onFs = () => setFullscreen(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", onFs);
    return () => document.removeEventListener("fullscreenchange", onFs);
  }, []);

  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen?.();
    else void document.documentElement.requestFullscreen?.();
  };

  const current = SCENES[scene];
  return (
    <div data-testid="presentation-mode" role="region" aria-label={t(PRES.region)} className="pointer-events-none fixed inset-0 z-40 animate-fade">
      <div data-testid="presentation-frame" className={clsx("absolute flex flex-col justify-end p-3", !frame && "inset-0")} style={frame ?? undefined}>
        <div data-testid="presentation-chrome" title={t(PRES.keys)} className={clsx("pointer-events-auto w-full max-w-[560px] space-y-2 rounded-2xl border border-line-strong bg-card-solid px-4 py-3 shadow-[var(--shadow-float)]", showCaption ? "ml-auto" : "mx-auto")}>
          <div className="flex items-center gap-2">
            <span className="shrink-0 text-[11px] uppercase tracking-wide text-muted">{atEnd ? t(PRES.endTitle) : t(PRES.sceneOf, { i: scene + 1, n: SCENES.length })}</span>
            <DemoBadge />
            <span data-testid="presentation-title" className="min-w-0 flex-1 text-sm font-semibold leading-snug text-ink [text-wrap:balance]">{atEnd ? t(PRODUCT.title) : t(current.title)}</span>
            <IconButton label={t(fullscreen ? PRES.exitFullscreen : PRES.fullscreen)} onClick={toggleFullscreen}>{fullscreen ? <Minimize size={16} aria-hidden /> : <Maximize size={16} aria-hidden />}</IconButton>
            <IconButton label={t(PRES.skip)} onClick={exit} data-testid="presentation-exit"><X size={16} aria-hidden /></IconButton>
          </div>
          {showCaption && current?.published && <PublishedFacts />}
          {showCaption && (
            <div data-testid="presentation-caption">
              {atEnd
                ? <p className="text-lg font-semibold leading-snug tracking-tight text-ink">{t(PRODUCT.tagline).split(/(?<=\.)\s+/).map((line) => <span key={line} className="block">{line}</span>)}</p>
                : <p className="text-[15px] leading-relaxed text-ink" aria-live="polite">{t(current.caption)}</p>}
            </div>
          )}
          <div className="flex items-center gap-2">
            <ol className="flex flex-1 gap-1.5" aria-label={t(PRES.progress)}>
              {SCENES.map((s, i) => (
                <li key={s.id} className="h-1.5 flex-1 overflow-hidden rounded-full bg-line-strong">
                  <button type="button" aria-label={`${t(PRES.sceneOf, { i: i + 1, n: SCENES.length })}: ${t(s.title)}`} aria-current={i === scene ? "step" : undefined} onClick={() => jump(i)} className="block h-full w-full">
                    <span aria-hidden className="block h-full rounded-full bg-accent transition-[width] duration-200" style={{ width: i < scene || atEnd ? "100%" : i === scene ? `${Math.round(clock.progress * 100)}%` : "0%" }} />
                  </button>
                </li>
              ))}
            </ol>
            <IconButton label={t(PRES.prev)} onClick={() => go(scene - 1)} disabled={scene === 0} data-testid="presentation-prev"><ChevronLeft size={16} aria-hidden /></IconButton>
            <IconButton label={t(clock.paused ? PRES.resumeAuto : PRES.pauseAuto)} onClick={() => clock.setPaused(!clock.paused)} aria-pressed={clock.paused} disabled={atEnd}>{clock.paused ? <Play size={16} aria-hidden /> : <Pause size={16} aria-hidden />}</IconButton>
            <IconButton label={t(PRES.restart)} onClick={() => jump(0)}><RotateCcw size={16} aria-hidden /></IconButton>
            <Button size="sm" variant="primary" className="whitespace-nowrap" onClick={() => (atEnd ? exit() : go(scene + 1))} data-testid="presentation-next">
              {atEnd ? t(PRES.skip) : t(PRES.next)}<ChevronRight size={14} aria-hidden />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
