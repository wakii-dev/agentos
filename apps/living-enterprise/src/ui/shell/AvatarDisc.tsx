/**
 * Initials disc shared by roster, profile and timeline. Ring = the kind's colour (KINDS: AI aqua teal,
 * automation orchid, people warm sand), glow = a digital worker, squared = automation. Colours come
 * from the kind tokens (styles.css), the same palette as the 3D (ui/labels.ts KIND_HEX).
 */
import clsx from "clsx";
import type { AvatarLook, WorkerKind } from "@/domain/types";

export type AvatarSize = "xs" | "sm" | "md" | "lg" | "xl";

const SIZE: Record<AvatarSize, string> = {
  xs: "h-6 w-6 text-[10px]",
  sm: "h-7 w-7 text-[11px]",
  md: "h-9 w-9 text-xs",
  lg: "h-12 w-12 text-sm",
  xl: "h-16 w-16 text-lg",
};

/**
 * Two letters from the words that tell colleagues apart. Digital workers are named "An <what they
 * do>", so "An" is skipped when at least two words follow: "An Điều Tra Đơn Hàng" → "ĐT". With one
 * word after it, "An" is the given name: "An Khang" → "AK".
 */
export function initialsOf(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const words = parts[0] === "An" && parts.length > 2 ? parts.slice(1) : parts;
  return words.slice(0, 2).map((p) => p.charAt(0).toUpperCase()).join("");
}

export function AvatarDisc({ name, kind, size = "md", glow = true, className }: {
  name: string;
  kind: WorkerKind | "human";
  /** Accepted for callers' convenience; the ring is the kind's colour, not the outfit's (KINDS). */
  look?: AvatarLook;
  size?: AvatarSize;
  glow?: boolean;
  className?: string;
}) {
  // KINDS: the ring is the kind's own colour for everyone, the glow marks a digital worker, and an
  // automation worker's disc is squared like its station; a person's is round with no light.
  const ring = `0 0 0 2px var(${KIND_VAR[kind]})`;
  const glowVar = kind === "human" || !glow ? null : GLOW_VAR[kind];
  const shadow = glowVar ? `${ring}, var(${glowVar})` : ring;
  return (
    <span
      aria-hidden
      data-kind={kind}
      className={clsx("inline-flex shrink-0 select-none items-center justify-center bg-card-solid font-semibold tracking-wide text-ink", kind === "automation" ? "rounded-[28%]" : "rounded-full", SIZE[size], className)}
      style={{ boxShadow: shadow }}
    >
      {initialsOf(name)}
    </span>
  );
}

// A kind not known (Live) takes the neutral "no data" token and no kind's glow.
const KIND_VAR: Record<WorkerKind | "human", string> = { ai: "--color-ai", automation: "--color-automation", human: "--color-human", unknown: "--color-xray-na" };
const GLOW_VAR: Record<WorkerKind, string | null> = { ai: "--shadow-glow-ai", automation: "--shadow-glow-automation", unknown: null };
