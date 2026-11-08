/**
 * The Header button "Xuyên thấu" (spec R-24): on and off, key X anywhere but a text field, Esc leaves. Turning
 * it on from the default view lifts the camera over the floor (the floor's own preset, its ceiling off), so
 * every department of the floor is seen at once; turning it off puts the default view back if the camera is
 * still there. A department in focus keeps its framing.
 */
import { useEffect } from "react";
import clsx from "clsx";
import { ScanEye } from "lucide-react";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import type { CameraPreset } from "@/engine/presets";
import { Button } from "@/ui/common";
import { XRAY_MSG as MSG } from "./messages";

/** The plan view X-Ray takes from the default view, and the view it gives back. */
const FROM: CameraPreset = "executive-overview";
const PLAN: CameraPreset = "floor-2";
let lifted = false;

export function setXrayOn(on: boolean): void {
  const s = useStore.getState();
  if (on === s.xray.on) return;
  s.setXray(on);
  if (on && s.camera.preset === FROM && !s.camera.department && !s.presentation.active) {
    s.setCameraPreset(PLAN);
    lifted = true;
  } else if (!on) {
    if (lifted && useStore.getState().camera.preset === PLAN) useStore.getState().setCameraPreset(FROM);
    lifted = false;
  }
}

const typing = (e: KeyboardEvent) => {
  const el = e.target as HTMLElement | null;
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
};

export function useXrayKeys(): void {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || typing(e)) return;
      const s = useStore.getState();
      if ((e.key === "x" || e.key === "X") && s.intro === "done" && s.view === "office" && !s.day.playing) {
        e.preventDefault();
        setXrayOn(!s.xray.on);
      } else if (e.key === "Escape" && s.xray.on) {
        setXrayOn(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

export function XrayToggleButton() {
  useLocale();
  const on = useStore((s) => s.xray.on);
  const office = useStore((s) => s.view === "office" && !s.day.playing);
  const label = on ? t(MSG.buttonOff) : t(MSG.buttonOn);
  return (
    <>
      <span aria-hidden className="mx-0.5 h-4 w-px bg-line" />
      <Button
        size="sm"
        variant="ghost"
        data-testid="xray-toggle"
        aria-label={label}
        title={label}
        aria-pressed={on}
        disabled={!office && !on}
        onClick={() => setXrayOn(!on)}
        className={clsx("whitespace-nowrap", on && "bg-accent-soft text-ink")}
      >
        <ScanEye aria-hidden className="h-4 w-4" />
        {t(MSG.button)}
      </Button>
    </>
  );
}
