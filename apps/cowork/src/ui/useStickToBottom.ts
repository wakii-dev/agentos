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
 *  3. **Another conversation ⇒ bottom.** `resetKey` changing (a resumed or new
 *     conversation, R-5) pins the list to its newest message again.
 *  4. **Older page above ⇒ stay on the same message.** `anchorKey` (the first
 *     item's id) changing while the reader is up means content was PREPENDED
 *     ("Tải tin cũ hơn"): the list shifts by the added height, so what was on
 *     screen stays put, and that is not "new" content.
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

export interface StickOptions {
  /** Changes when another conversation is shown ⇒ jump to its bottom. */
  readonly resetKey?: string;
  /** The first item's id — a change while scrolled up means an older page was prepended. */
  readonly anchorKey?: string | null;
}

export function useStickToBottom(contentDeps: DependencyList, options: StickOptions = {}): StickToBottom {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  /** Was the reader at the bottom at the last scroll event? Starts pinned. */
  const pinned = useRef(true);
  const [hasNew, setHasNew] = useState(false);
  const { resetKey, anchorKey = null } = options;
  const lastReset = useRef(resetKey);
  const lastAnchor = useRef(anchorKey);
  /** scrollHeight after the last content change — what a prepend grew it from. */
  const lastHeight = useRef(0);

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
    const reset = lastReset.current !== resetKey;
    const prepended = !reset && lastAnchor.current !== null && lastAnchor.current !== anchorKey;
    lastReset.current = resetKey;
    lastAnchor.current = anchorKey;
    if (reset) {
      pinned.current = true;
      setHasNew(false);
    }
    if (pinned.current) el.scrollTop = el.scrollHeight;
    else if (prepended) el.scrollTop += el.scrollHeight - lastHeight.current;
    else if (distanceFromBottom(el) > STICK_THRESHOLD_PX) setHasNew(true);
    lastHeight.current = el.scrollHeight;
    // The caller names what "new content" is (turns, runs…), like the portal hook.
  }, [...contentDeps, resetKey, anchorKey]);

  return { scrollRef, onScroll, hasNew, jumpToBottom };
}
