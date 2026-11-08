/**
 * The one WorkFeed every Round 3 feature reads (spec R-28): `selectFeed(state)`.
 *
 *   Demo: demoFeedAt(snapshot)                          (demo/feed.ts, memoised on the snapshot)
 *   Live: applyAssumptions(liveFeed, assumptions.current) (adapter's feed + the table in use, R-32)
 *
 * Live before the first read: an empty feed with every field missing, so every number is N/A and
 * nothing is invented. The result keeps its identity while its inputs do, so `useStore(selectFeed)`
 * re-renders only when the feed changes. Features never read `liveFeed`, an adapter or `fetch` directly.
 */
import { FEED_FIELDS, type WorkFeed } from "@/domain/types";
import { applyAssumptions } from "@/domain/assumptions";
import { demoFeedAt } from "@/demo/feed";
import { useStore, type AppState } from "./store";

/** Live Mode before anything has been read: no items, every field missing. */
export const EMPTY_LIVE_FEED: WorkFeed = Object.freeze({
  mode: "live", asOf: 0, items: [], missing: new Set(FEED_FIELDS), historyFrom: null, assumptions: null,
});

let demoMemo: { snapshot: AppState["snapshot"]; feed: WorkFeed } | null = null;
let liveMemo: { live: WorkFeed; set: AppState["assumptions"]["current"]; feed: WorkFeed } | null = null;

export function selectFeed(s: Pick<AppState, "mode" | "snapshot" | "liveFeed" | "assumptions">): WorkFeed {
  if (s.mode === "demo") {
    if (!demoMemo || demoMemo.snapshot !== s.snapshot) demoMemo = { snapshot: s.snapshot, feed: demoFeedAt(s.snapshot) };
    return demoMemo.feed;
  }
  const live = s.liveFeed ?? EMPTY_LIVE_FEED;
  const set = s.assumptions.current;
  if (!liveMemo || liveMemo.live !== live || liveMemo.set !== set) liveMemo = { live, set, feed: applyAssumptions(live, set) };
  return liveMemo.feed;
}

/** Hook: the current feed, re-rendering only when it changes. */
export function useFeed(): WorkFeed {
  return useStore(selectFeed);
}
