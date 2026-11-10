/**
 * The intro's closing title card (IntroOverlay owns it: 3.5 s, then a 0.8 s fade, low in the centre of the stage). While
 * it is up, the stage's own bottom-centre surface waits: the "Giao việc" pill and its first-time hint sat on top of it at
 * the end of the tour (final review, intro 09 and 10). One flag, written by the overlay only.
 */
import { create } from "zustand";

interface IntroCardState {
  shown: boolean;
  set(shown: boolean): void;
}

export const useIntroCard = create<IntroCardState>()((set) => ({
  shown: false,
  set: (shown) => set({ shown }),
}));
