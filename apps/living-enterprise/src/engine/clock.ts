/** requestAnimationFrame clock → store.tick. Mount once (App). Pauses when the tab is hidden. */
import { useEffect } from "react";
import { useStore } from "./store";

export function useClock(): void {
  useEffect(() => {
    let raf = 0;
    let last = performance.now();
    const loop = (now: number) => {
      const dt = Math.min(250, now - last); // clamp after tab switch so time never "jumps"
      last = now;
      useStore.getState().tick(dt);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    const onVis = () => { last = performance.now(); };
    document.addEventListener("visibilitychange", onVis);
    return () => { cancelAnimationFrame(raf); document.removeEventListener("visibilitychange", onVis); };
  }, []);
}
