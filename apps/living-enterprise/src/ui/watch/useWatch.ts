/**
 * Reads the coordinator's view of the company once a second (spec R-27): `watchOf` on the one feed
 * (`selectFeed`), and registers every new proposal in the store (`openProposal`, an id already known keeps
 * its status). Polled, not per frame: the feed moves with every frame of the office, a proposal does not.
 */
import { useEffect, useState } from "react";
import { selectFeed } from "@/engine/feed";
import { useStore, type AppState } from "@/engine/store";
import { watchContextOf, watchOf, type WatchResult } from "@/engine/watch";

const POLL_MS = 1_000;
const EMPTY: WatchResult = { ready: false, asOf: 0, proposals: [], quiet: [] };

export function readWatch(s: AppState): WatchResult {
  const feed = selectFeed(s);
  return watchOf(feed, s.workers, watchContextOf(feed, s.workers));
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
