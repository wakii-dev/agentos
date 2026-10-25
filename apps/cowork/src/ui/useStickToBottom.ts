/**
 * Conditional stick-to-bottom for the chat feed (spec cowork-chat-sessions R-1).
 *
 * Same model as the portal's `useTranscriptScroll` (services/ui-v2 kb), plus the
 * one rule the Cowork chat needs on top of it:
 *
 *  1. **Reader at the bottom ⇒ follow.** New content (a turn, a streamed delta, a
 *     run update) keeps the list pinned to the newest message.
 *  2. **Reader scrolled up ⇒ stay.** The list does not move; `hasNew` turns on so
 *     the view can offer "Tin mới ↓". Jumping (or scrolling back down by hand)
 *     clears it.
 *
 * "At the bottom" is sampled on every scroll event — i.e. BEFORE the next content
 * lands — so a growing list cannot flip the answer by itself. Runs in
 * `useLayoutEffect` so the jump happens before paint (no visible flicker), as the
 * portal hook does.
 */
import { type DependencyList, useCallback, useLayoutEffect, useRef, useState } from "react";

/** Slack (px) under which the reader counts as "at the bottom" (rounding, borders). */
export const STICK_THRESHOLD_PX = 24;

export interface StickToBottom {
  /** Attach to the scrolling element. */
  scrollRef: React.RefObject<HTMLDivElement | null>;
  /** Attach to the scrolling element's `onScroll`. */
  onScroll: () => void;
  /** New content arrived while the reader was scrolled up. */
  hasNew: boolean;
  /** Scrolls to the newest content and resumes following. */
  jumpToBottom: () => void;
}

function distanceFromBottom(el: HTMLElement): number {
  return el.scrollHeight - el.scrollTop - el.clientHeight;
}

export function useStickToBottom(contentDeps: DependencyList): StickToBottom {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  /** Was the reader at the bottom at the last scroll event? Starts pinned. */
  const pinned = useRef(true);
  const [hasNew, setHasNew] = useState(false);

  const onScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    pinned.current = distanceFromBottom(el) <= STICK_THRESHOLD_PX;
    if (pinned.current) setHasNew(false);
  }, []);

  const jumpToBottom = useCallback(() => {
    const el = scrollRef.current;
    pinned.current = true;
    setHasNew(false);
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    if (pinned.current) el.scrollTop = el.scrollHeight;
    else if (distanceFromBottom(el) > STICK_THRESHOLD_PX) setHasNew(true);
    // The caller names what "new content" is (turns, runs…), like the portal hook.
  }, contentDeps);

  return { scrollRef, onScroll, hasNew, jumpToBottom };
}
