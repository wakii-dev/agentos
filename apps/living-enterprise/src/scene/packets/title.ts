/**
 * Words on a work packet and in the receiver's reply. The packet carries a compact title derived
 * from what the sender said (`ActiveLink.label`): the counted thing when there is one ("12 ticket
 * BHXH", "48 failed"), else the start of the first clause. The reply is one of a few short
 * acknowledgements, picked by a hash of the link so the same handoff always says the same thing.
 */
import type { ActiveLink } from "@/domain/types";
import { defineMessages, getLocale, type Locale, type Message } from "@/i18n";

/** Longest title on a packet card, in characters (it must read at a glance on a small card). */
export const TITLE_MAX = 22;
const WORDS = 4;
/** After a count: at most this many words, stopping at a filler word. */
const COUNT_WORDS = 3;
const FILLER = new Set(["this", "these", "the", "for", "to", "me", "please", "can", "you", "here", "giúp", "nhé", "rồi", "này", "đây", "mình", "em"]);

const MSG = defineMessages({
  fallback: { vi: "Hồ sơ công việc", en: "Work item" },
  ack0: { vi: "Đã nhận, em xử lý ngay", en: "Received, on it" },
  ack1: { vi: "Em nhận rồi nhé", en: "Got it, thanks" },
  ack2: { vi: "Để em lo phần này", en: "I'll take it from here" },
  ack3: { vi: "Vào hàng việc của em rồi", en: "In my queue now" },
});

/** The receiver's acknowledgements on docking. */
export const ACKS: readonly Message[] = [MSG.ack0, MSG.ack1, MSG.ack2, MSG.ack3];

const trimPunct = (w: string) => w.replace(/^[\s"'“”(]+|[\s"'“”).,;:!?…]+$/gu, "");

function cap(text: string): string {
  if (text.length <= TITLE_MAX) return text;
  const cut = text.slice(0, TITLE_MAX - 1);
  const space = cut.lastIndexOf(" ");
  return `${(space > 8 ? cut.slice(0, space) : cut).replace(/[\s.,;:]+$/u, "")}…`;
}

/** The compact title for a packet, in the given locale (default: the current one). */
export function packetTitle(label: Message | undefined, locale: Locale = getLocale()): string {
  const raw = label ? (label[locale] || label.vi) : "";
  const clause = raw.split(/[,.;:!?]/u)[0]?.trim() ?? "";
  const words = clause.split(/\s+/u).map(trimPunct).filter(Boolean);
  if (words.length === 0) return MSG.fallback[locale];
  const n = words.findIndex((w) => /^\d[\d.,]*%?$/u.test(w));
  if (n >= 0) {
    const out = [words[n]];
    for (const w of words.slice(n + 1, n + 1 + COUNT_WORDS)) {
      if (FILLER.has(w.toLowerCase())) break;
      out.push(w);
    }
    return cap(out.join(" "));
  }
  return cap(words.slice(0, WORDS).join(" "));
}

/** FNV-1a: a stable small hash of the link, so a handoff always answers the same way. */
export function linkHash(l: Pick<ActiveLink, "from" | "to" | "stepId">): number {
  const text = `${l.from}>${l.to}#${l.stepId}`;
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h >>> 0;
}

/** The receiver's reply when the packet docks. */
export function ackOf(l: Pick<ActiveLink, "from" | "to" | "stepId">): Message {
  return ACKS[linkHash(l) % ACKS.length];
}
