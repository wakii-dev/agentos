/**
 * The LED info card for the person under the pointer (owner 2026-11-07: "bản thông tin kiểu led nhìn
 * cho hiện đại"): dark glass with an edge glowing in the person's kind colour, a dot-matrix title,
 * then role, team lead, live state with a pulse, the step they are on, today's output and autonomy
 * (nameplateInfo.ts says what; a person gets the warm version, no metric). CSS only: the mono face of
 * the existing font stack, a text-shadow glow and a dot mask from gradients; no web font, no image.
 *
 * ONE card for the whole office, mounted in the nameplate layer and placed every frame by the
 * projector (`ledCard` below, NameplateProjector.tsx), with a thin leader line to the head. It fades
 * in 120 ms, keeps the last person's content while it fades out, keeps the hover while the pointer is
 * on it (NameplateHover.ts), and a click opens the profile.
 */
import { useMemo, useState, type CSSProperties } from "react";
import clsx from "clsx";
import { useStore } from "@/engine/store";
import { t, useLocale } from "@/i18n";
import { STATE_TONE } from "@/ui/labels";
import { CARD_MSG, cardInfo, type CardInfo, type CardKind } from "./nameplateInfo";
import { hoverEnter, hoverLeave } from "./NameplateHover";

/** The card and its leader line, written by ref callbacks, read by the projector. */
export const ledCard: { el: HTMLDivElement | null; line: HTMLDivElement | null } = { el: null, line: null };

const EDGE: Record<CardKind, string> = { ai: "var(--color-ai)", automation: "var(--color-automation)", human: "var(--color-human)", unknown: "var(--color-xray-na)" };
const DOT: Record<(typeof STATE_TONE)[keyof typeof STATE_TONE], string> = {
  ok: "bg-status-ok", warn: "bg-status-warn", err: "bg-status-err", info: "bg-status-info", idle: "bg-status-idle", offline: "bg-status-offline", ai: "bg-ai",
};

/** The dot-matrix mask over the glass: tiny lit points in the kind colour, a faint scanline sweep. */
const MATRIX: CSSProperties = {
  backgroundImage: "radial-gradient(color-mix(in srgb, var(--edge) 28%, transparent) 0.7px, transparent 1px), linear-gradient(180deg, color-mix(in srgb, var(--edge) 10%, transparent), transparent 42%)",
  backgroundSize: "4px 4px, 100% 100%",
};

/** A stable string for the selector (a fresh object every call would re-render forever), parsed back once. */
function infoKey(id: string | null): (s: Parameters<typeof cardInfo>[0]) => string {
  return (s) => {
    const info = id ? cardInfo(s, id) : null;
    return info ? JSON.stringify(info) : "";
  };
}

function Body({ info }: { info: CardInfo }) {
  const tone = STATE_TONE[info.state];
  return (
    <>
      <span aria-hidden className="pointer-events-none absolute inset-0 rounded-[inherit] opacity-70" style={MATRIX} />
      <div className="relative">
        <div className="flex items-start justify-between gap-2">
          <span
            data-testid="led-card-title"
            className="min-w-0 font-mono text-[13px] font-semibold uppercase leading-[17px] tracking-[0.12em] [overflow-wrap:anywhere]"
            style={{ color: "color-mix(in srgb, var(--edge) 55%, var(--color-ink))", textShadow: "0 0 6px color-mix(in srgb, var(--edge) 70%, transparent), 0 0 14px color-mix(in srgb, var(--edge) 35%, transparent)" }}
          >
            {info.title}
          </span>
          <span className="mt-0.5 flex shrink-0 items-center gap-1 font-mono text-[10px] uppercase tracking-wider text-ink-2">
            <span aria-hidden className={clsx("h-1.5 w-1.5 rounded-full", DOT[tone], info.live && "animate-pulse-soft")} style={{ boxShadow: "0 0 6px currentColor" }} />
            {info.stateLabel}
          </span>
        </div>
        <div className="mt-0.5 font-mono text-[10px] uppercase leading-[14px] tracking-[0.1em] text-muted">{info.subtitle}</div>
        <div className="mt-1 text-[12px] leading-4 text-ink-2">{info.role}</div>
        {info.lines.length > 0 && (
          <dl className="m-0 mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 border-t pt-1.5" style={{ borderColor: "color-mix(in srgb, var(--edge) 22%, transparent)" }}>
            {info.lines.map((l) => (
              <div key={l.label} className="contents">
                <dt className="font-mono text-[10px] uppercase leading-4 tracking-wider text-muted">{l.label}</dt>
                <dd className="m-0 text-[12px] leading-4 tabular-nums text-ink">{l.value}</dd>
              </div>
            ))}
          </dl>
        )}
        <div className="mt-1.5 text-[10px] text-muted">{t(CARD_MSG.open)}</div>
      </div>
    </>
  );
}

export function LedCard() {
  useLocale();
  const hovered = useStore((s) => s.hoveredWorkerId);
  // Hold the last person while the card fades out, so it never empties mid-fade (derived state).
  const [id, setId] = useState<string | null>(hovered);
  if (hovered && hovered !== id) setId(hovered);
  const key = useStore(useMemo(() => infoKey(id), [id]));
  const info = useMemo<CardInfo | null>(() => (key ? (JSON.parse(key) as CardInfo) : null), [key]);
  return (
    <>
      <div
        ref={(el) => { ledCard.line = el; }}
        aria-hidden
        data-testid="led-card-leader"
        className="pointer-events-none absolute left-0 top-0 h-[1.5px] origin-left rounded-full"
        style={{ opacity: 0, transition: "opacity 120ms ease-out", background: "linear-gradient(90deg, var(--edge), color-mix(in srgb, var(--edge) 45%, transparent))", boxShadow: "0 0 6px var(--edge)", ["--edge" as string]: info ? EDGE[info.kind] : EDGE.ai }}
      >
        {/* The end on the head: a small lit dot, so the line plainly lands on someone. */}
        <span className="absolute -left-[3px] -top-[2.5px] h-1.5 w-1.5 rounded-full" style={{ background: "var(--edge)", boxShadow: "0 0 8px var(--edge)" }} />
      </div>
      <div
        ref={(el) => { ledCard.el = el; }}
        role="button"
        tabIndex={-1}
        data-testid="led-card"
        data-person={info?.id}
        data-kind={info?.kind}
        onPointerEnter={() => { if (id) hoverEnter(id); }}
        onPointerLeave={() => { if (id) hoverLeave(id); }}
        onClick={(e) => { e.stopPropagation(); if (id) useStore.getState().focusWorker(id); }}
        className="nameplate-hit absolute left-0 top-0 w-[288px] whitespace-normal rounded-[14px] border bg-bg/85 px-3 py-2.5 backdrop-blur-md will-change-transform"
        style={{
          opacity: 0,
          visibility: "hidden",
          transition: "opacity 120ms ease-out",
          ["--edge" as string]: info ? EDGE[info.kind] : EDGE.ai,
          borderColor: "color-mix(in srgb, var(--edge) 55%, transparent)",
          boxShadow: "0 0 0 1px color-mix(in srgb, var(--edge) 18%, transparent), 0 0 22px color-mix(in srgb, var(--edge) 28%, transparent), var(--shadow-float)",
        }}
      >
        {info && <Body info={info} />}
      </div>
    </>
  );
}
