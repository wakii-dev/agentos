/**
 * Reads the coordinator's view of the company once a second (spec R-27): `watchOf` on the one feed
 * (`selectFeed`), and registers every new proposal in the store (`openProposal`, an id already known keeps
 * its status). Polled, not per frame: the feed moves with every frame of the office, a proposal does not.
 */
import { useEffect, useState } from "react";
import type { Worker } from "@/domain/types";
import { selectFeed } from "@/engine/feed";
import { useStore, type AppState } from "@/engine/store";
import { demoWatchContext, liveWatchContext, watchOf, type WatchContext, type WatchResult } from "@/engine/watch";

const POLL_MS = 1_000;
const EMPTY: WatchResult = { ready: false, asOf: 0, proposals: [], quiet: [] };

let demoMemo: { workers: readonly Worker[]; ctx: WatchContext } | null = null;

function contextOf(s: AppState): WatchContext {
  const feed = selectFeed(s);
  if (s.mode === "live") return liveWatchContext(feed, s.workers);
  if (!demoMemo || demoMemo.workers !== s.workers) demoMemo = { workers: s.workers, ctx: demoWatchContext(s.workers) };
  return demoMemo.ctx;
}

export function readWatch(s: AppState): WatchResult {
  return watchOf(selectFeed(s), s.workers, contextOf(s));
}

export function useWatch(active: boolean): WatchResult {
  const [result, setResult] = useState<WatchResult>(EMPTY);
  useEffect(() => {
    if (!active) return;
    const poll = () => {
      const s = useStore.getState();
      const r = readWatch(s);
      for (const p of r.proposals) if (!s.proposals.some((x) => x.id === p.id)) useStore.getState().openProposal(p.id);
      setResult(r);
    };
    poll();
    const id = window.setInterval(poll, POLL_MS);
    return () => window.clearInterval(id);
  }, [active]);
  return active ? result : EMPTY;
}
