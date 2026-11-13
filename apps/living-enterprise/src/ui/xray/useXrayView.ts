/**
 * The X-Ray as the overlay shows it: engine/xray.ts on the one feed (`selectFeed`), every lens over one read
 * of the signals, 4 times a second while X-Ray is on and right away when the mode or the table changes.
 * Polled, not per frame: the feed moves every frame, a legend does not need to.
 */
import { useEffect, useState } from "react";
import type { WorkFeed, XrayLens } from "@/domain/types";
import { selectFeed } from "@/engine/feed";
import { useStore } from "@/engine/store";
import { readXrayAll, type XrayView } from "@/engine/xray";

const POLL_MS = 250;

export interface XrayRead { all: Record<XrayLens, XrayView>; feed: WorkFeed }

export function useXrayView(): XrayRead | null {
  const on = useStore((s) => s.xray.on);
  const mode = useStore((s) => s.mode);
  const table = useStore((s) => s.assumptions.current);
  const [read, setRead] = useState<XrayRead | null>(null);
  useEffect(() => {
    if (!on) { setRead(null); return; }
    const poll = () => { const s = useStore.getState(); const feed = selectFeed(s); setRead({ all: readXrayAll(s, feed, Date.now()), feed }); };
    poll();
    const id = window.setInterval(poll, POLL_MS);
    return () => window.clearInterval(id);
  }, [on, mode, table]);
  return on ? read : null;
}
