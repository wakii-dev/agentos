/**
 * Demo adapter — Demo Mode IS the scripted store (missions + DEMO roster). Connecting only
 * resets the live-mode residue (roster, live states, summary) so switching live → demo never
 * leaves measured workers in a simulated office. Never touches the network.
 */
import { useStore } from "@/engine/store";
import { DEMO_WORKERS } from "@/demo/workers";
import type { PlatformAdapter } from "./types";

export function createDemoAdapter(): PlatformAdapter {
  return {
    kind: "demo",
    connect() {
      const s = useStore.getState();
      s.setLive({ state: "disconnected" }, DEMO_WORKERS, {});
      s.setLiveSummary(null);
      return () => { /* nothing to tear down: the scripted store owns demo playback */ };
    },
  };
}
