/**
 * Whether the DEMO badges show (owner 2026-11-07, R6-6: "bỏ chữ demo, biểu diễn như thật"). Hidden
 * by default; Settings → "Hiện nhãn DEMO" brings every badge back at once, because every badge reads
 * this one hook (`DemoBadge`). Honesty does not depend on it: Settings → Giới thiệu always says the
 * operating figures are simulated, the 14 platform workers keep their provenance line, and Live Mode
 * never shows a simulated number. Kept per viewer in localStorage.
 */
import { create } from "zustand";

export const DEMO_LABELS_KEY = "living-enterprise.demo-labels";

function load(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(DEMO_LABELS_KEY) === "on";
  } catch {
    return false;
  }
}

interface DemoLabelsState { show: boolean; setShow(v: boolean): void }

export const useDemoLabels = create<DemoLabelsState>()((set) => ({
  show: load(),
  setShow: (show) => {
    try {
      if (typeof localStorage !== "undefined") localStorage.setItem(DEMO_LABELS_KEY, show ? "on" : "off");
    } catch (err) {
      // Private mode or a full quota: the choice still applies for this visit.
      console.warn("demo labels: could not persist the choice", err);
    }
    set({ show });
  },
}));

/** The one switch every DEMO badge reads. */
export function useShowDemoLabels(): boolean {
  return useDemoLabels((s) => s.show);
}
