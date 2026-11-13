/**
 * Slim, quiet header: two small floating glass pills (hairline edge, soft shadow, the card radius)
 * with the stage showing between them — no full-width bar. The "Hiển thị" control comes first on the
 * right: what is on screen is the visitor's first choice (DisplayMenu), then "Thêm" for the secondary features
 * (MoreMenu). The DEMO badge shows only
 * when Settings asks for it (common/demoLabels.ts).
 * Left: wordmark, the FPT logo with where this demo is set (owner decision 2026-11-07: real logo
 * file from public/brand/, fixed size so nothing shifts when it loads, hidden if it fails), mode. Right: controls, which read/write the store through
 * its actions; no local mirrors.
 */
import { useEffect, useState } from "react";
import clsx from "clsx";
import { Camera, Maximize2, Minimize2, Presentation, RotateCcw } from "lucide-react";
import { BRAND_COPY, COMPANY_MARK, PLATE_WHITE, logoUrl } from "@/demo/brands";
import { useStore } from "@/engine/store";
import { CAMERA_PRESETS, PRESET_LABEL, type CameraPreset } from "@/engine/presets";
import { COMMON, defineMessages, setLocale, t, useLocale, type Locale } from "@/i18n";
import { PRODUCT } from "@/ui/labels";
import { Button, Chip, DemoBadge, IconButton } from "@/ui/common";
import { DisplayMenu } from "./DisplayMenu";
import { LiveSourceNotice } from "./LiveSourceNotice";
import { MoreMenu } from "./MoreMenu";
import { HEADER_H } from "./layout";

/** One look for both pills: floating glass, a hairline edge, a soft shadow, the card radius. */
const PILL = "glass pointer-events-auto flex h-10 items-center rounded-[var(--radius-card)] border border-line-soft shadow-[var(--shadow-card)]";

const MSG = defineMessages({
  cameraPreset: { vi: "Góc nhìn camera", en: "Camera preset" },
  locale: { vi: "Ngôn ngữ hiển thị", en: "Display language" },
  present: { vi: "Trình chiếu", en: "Present" },
  replayIntro: { vi: "Xem lại intro", en: "Replay intro" },
  enterFullscreen: { vi: "Toàn màn hình", en: "Enter fullscreen" },
  exitFullscreen: { vi: "Thoát toàn màn hình", en: "Exit fullscreen" },
  liveConnected: { vi: "Đã kết nối", en: "Connected" },
  liveConnecting: { vi: "Đang kết nối", en: "Connecting" },
  liveDisconnected: { vi: "Mất kết nối", en: "Disconnected" },
  liveError: { vi: "Lỗi kết nối", en: "Connection error" },
});

const LIVE_TONE = { connected: "ok", connecting: "info", disconnected: "idle", error: "err" } as const;
const LIVE_MSG = {
  connected: MSG.liveConnected, connecting: MSG.liveConnecting, disconnected: MSG.liveDisconnected, error: MSG.liveError,
} as const;
const LOCALES: readonly Locale[] = ["vi", "en"];

function isPreset(v: string): v is CameraPreset {
  return (CAMERA_PRESETS as readonly string[]).includes(v);
}

const MARK_H = 16;

/** The company's leaves (the name stands beside them, as text), on a small white plate: the file is drawn for white. A fixed box, so the pill keeps its width while it loads; gone if it fails. */
function CompanyMark() {
  const [failed, setFailed] = useState(false);
  if (failed) return null;
  return (
    <span className="block shrink-0 rounded-sm px-1 py-0.5" style={{ background: PLATE_WHITE }}>
      <img
        src={logoUrl(COMPANY_MARK)}
        alt={t(BRAND_COPY.companyMarkAlt)}
        width={Math.round(MARK_H * COMPANY_MARK.aspect)}
        height={MARK_H}
        draggable={false}
        onError={() => setFailed(true)}
        data-testid="header-company-mark"
        className="block select-none"
        style={{ width: Math.round(MARK_H * COMPANY_MARK.aspect), height: MARK_H }}
      />
    </span>
  );
}

function useFullscreen(): [boolean, () => void] {
  const [on, setOn] = useState(() => typeof document !== "undefined" && !!document.fullscreenElement);
  useEffect(() => {
    const sync = () => setOn(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  const toggle = () => {
    const p = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    p.catch((err: unknown) => { console.warn("fullscreen request refused", err); });
  };
  return [on, toggle];
}

export function Header() {
  const locale = useLocale();
  const mode = useStore((s) => s.mode);
  const liveState = useStore((s) => s.live.state);
  const preset = useStore((s) => s.camera.preset);
  const setCameraPreset = useStore((s) => s.setCameraPreset);
  const setPresentation = useStore((s) => s.setPresentation);
  const setIntro = useStore((s) => s.setIntro);
  const [fullscreen, toggleFullscreen] = useFullscreen();

  return (
    <div data-testid="header" className="absolute inset-x-3 top-3 flex items-center justify-between gap-3" style={{ height: HEADER_H }}>
      <div className={clsx(PILL, "min-w-0 gap-2.5 px-3")}>
        <h1 className="m-0 whitespace-nowrap text-[11px] font-semibold tracking-[0.22em] text-ink" title={t(PRODUCT.subtitle)}>
          {t(PRODUCT.title)}
        </h1>
        <span aria-hidden className="h-3.5 w-px bg-line" />
        <CompanyMark />
        <span data-testid="product-context" className="whitespace-nowrap text-[11px] text-ink-2">{t(PRODUCT.context)}</span>
        {mode === "demo" ? (
          <DemoBadge />
        ) : (
          <>
            <Chip tone={LIVE_TONE[liveState]} pulse={liveState === "connected"} className="whitespace-nowrap uppercase tracking-wider" testId="live-badge">
              {t(COMMON.live)} · {t(LIVE_MSG[liveState])}
            </Chip>
            <LiveSourceNotice />
          </>
        )}
      </div>

      <div className={clsx(PILL, "shrink-0 gap-1 px-1.5")}>
        <DisplayMenu />
        {/* Owner 2026-11-08 (fewer features on the main screen): X-Ray, the day in 60 s, Ask, What-If, the proposal card and
            the heartbeat HUD are one calm entry, "Thêm", beside the display menu (moreFeatures.ts lists them). */}
        <MoreMenu />
        <span aria-hidden className="mx-0.5 h-4 w-px bg-line" />
        <Camera aria-hidden className="ml-1 h-3.5 w-3.5 text-muted" />
        <select
          aria-label={t(MSG.cameraPreset)}
          value={preset}
          onChange={(e) => { if (isPreset(e.target.value)) setCameraPreset(e.target.value); }}
          className="h-7 rounded-lg bg-transparent px-1 text-xs text-ink-2 hover:bg-card-2 hover:text-ink"
        >
          {CAMERA_PRESETS.map((p) => <option key={p} value={p}>{t(PRESET_LABEL[p])}</option>)}
        </select>

        <span aria-hidden className="mx-0.5 h-4 w-px bg-line" />
        <div role="group" aria-label={t(MSG.locale)} className="flex">
          {LOCALES.map((l) => (
            <button
              key={l}
              type="button"
              aria-pressed={locale === l}
              onClick={() => setLocale(l)}
              className={clsx("h-7 rounded-md px-1.5 text-[11px] font-semibold uppercase tracking-wide transition", locale === l ? "bg-accent-soft text-ink" : "text-muted hover:text-ink")}
            >
              {l}
            </button>
          ))}
        </div>

        <span aria-hidden className="mx-0.5 h-4 w-px bg-line" />
        <Button size="sm" variant="ghost" className="whitespace-nowrap" onClick={() => setPresentation({ active: true, scene: 0 })} data-testid="present-button">
          <Presentation aria-hidden className="h-4 w-4" />
          {t(MSG.present)}
        </Button>
        <IconButton label={t(MSG.replayIntro)} onClick={() => setIntro("pending")} data-testid="replay-intro">
          <RotateCcw aria-hidden className="h-4 w-4" />
        </IconButton>
        <IconButton label={fullscreen ? t(MSG.exitFullscreen) : t(MSG.enterFullscreen)} aria-pressed={fullscreen} onClick={toggleFullscreen}>
          {fullscreen ? <Minimize2 aria-hidden className="h-4 w-4" /> : <Maximize2 aria-hidden className="h-4 w-4" />}
        </IconButton>
      </div>
    </div>
  );
}
