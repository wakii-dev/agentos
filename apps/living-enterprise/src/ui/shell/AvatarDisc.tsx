/**
 * Initials disc shared by roster, profile and timeline. Ring = the worker's outfit colour (matches
 * the 3D avatar), glow = classification (AI cyan / Automation green). Hex colours are inline on
 * purpose: they must match the three.js materials (tokens are CSS-only).
 */
import clsx from "clsx";
import type { AvatarLook, WorkerKind } from "@/domain/types";
import { KIND_HEX } from "@/ui/labels";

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

function hexToRgba(hex: string, alpha: number): string {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map((c) => c + c).join("") : h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

export function AvatarDisc({ name, kind, look, size = "md", glow = true, className }: {
  name: string;
  kind: WorkerKind | "human";
  look?: AvatarLook;
  size?: AvatarSize;
  glow?: boolean;
  className?: string;
}) {
  const ring = kind === "human" ? "var(--color-human)" : look?.outfit ?? KIND_HEX[kind];
  const shadow = kind !== "human" && glow ? `0 0 0 2px ${ring}, 0 0 14px ${hexToRgba(KIND_HEX[kind], 0.45)}` : `0 0 0 2px ${ring}`;
  return (
    <span
      aria-hidden
      className={clsx("inline-flex shrink-0 select-none items-center justify-center rounded-full bg-card-solid font-semibold tracking-wide text-ink", SIZE[size], className)}
      style={{ boxShadow: shadow }}
    >
      {initialsOf(name)}
    </span>
  );
}
