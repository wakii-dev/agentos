/**
 * The "Hiển thị" choices (engine/display.ts): three presets and one control per layer. One form,
 * used by the header popover (DisplayMenu) and by Settings, so the two can never disagree. Writes go
 * through the store's actions only, which persist the choice per viewer. The header's copy also carries
 * the one-click "Mượt" (Smooth) switch: the light render quality for slower computers (Settings has the
 * full quality choice).
 */
import clsx from "clsx";
import { DISPLAY_LAYER_LABEL, DISPLAY_PRESET_HINT, DISPLAY_PRESET_IDS, DISPLAY_PRESET_LABEL, DISPLAY_TOGGLES, NAME_MODE_LABEL, NAME_MODES } from "@/engine/display";
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { Switch } from "@/ui/common";

export const DISPLAY_MSG = defineMessages({
  title: { vi: "Hiển thị", en: "Display" },
  presets: { vi: "Chế độ xem", en: "View" },
  layers: { vi: "Từng lớp thông tin", en: "Layer by layer" },
  custom: { vi: "Tuỳ chỉnh", en: "Custom" },
});

/** The Smooth quality ("Mượt", owner 2026-11-08): the header switch, Settings and the slow-machine hint say it the same way. */
export const SMOOTH_MSG = defineMessages({
  label: { vi: "Chế độ Mượt", en: "Smooth mode" },
  hint: { vi: "Hình nhẹ hơn để chạy mượt trên máy yếu", en: "Lighter graphics so slower computers run smoothly" },
  slow: { vi: "Máy đang chậm — bật chế độ Mượt?", en: "This computer is slow — turn on Smooth mode?" },
  turnOn: { vi: "Bật chế độ Mượt", en: "Turn on Smooth mode" },
  dismiss: { vi: "Để sau", en: "Not now" },
});

export function DisplayOptionsForm({ idPrefix, withSmooth = false }: { idPrefix: string; withSmooth?: boolean }) {
  useLocale();
  const smooth = useStore((s) => s.quality === "smooth");
  const setQuality = useStore((s) => s.setQuality);
  const display = useStore((s) => s.display);
  const preset = useStore((s) => s.displayPreset);
  const setPreset = useStore((s) => s.setDisplayPreset);
  const setDisplay = useStore((s) => s.setDisplay);
  const namesId = `${idPrefix}-names`;
  return (
    <div className="space-y-3" data-testid={`${idPrefix}-form`} data-preset={preset}>
      {withSmooth && (
        <div className="rounded-xl border border-line-soft">
          <Switch label={t(SMOOTH_MSG.label)} hint={t(SMOOTH_MSG.hint)} checked={smooth} onChange={() => setQuality(smooth ? "auto" : "smooth")} testId={`${idPrefix}-smooth`} />
        </div>
      )}
      <div role="radiogroup" aria-label={t(DISPLAY_MSG.presets)} className="grid gap-1">
        {DISPLAY_PRESET_IDS.map((id) => (
          <button
            key={id}
            type="button"
            role="radio"
            aria-checked={preset === id}
            data-testid={`${idPrefix}-preset-${id}`}
            onClick={() => setPreset(id)}
            className={clsx(
              "rounded-xl border px-2.5 py-1.5 text-left transition",
              preset === id ? "border-accent bg-accent-soft" : "border-line-soft hover:bg-card-2",
            )}
          >
            <span className="block text-xs font-medium text-ink">{t(DISPLAY_PRESET_LABEL[id])}</span>
            <span className="block text-[11px] leading-4 text-muted">{t(DISPLAY_PRESET_HINT[id])}</span>
          </button>
        ))}
        {preset === "custom" && <span className="px-1 text-[11px] text-muted">{t(DISPLAY_MSG.custom)}</span>}
      </div>
      <div>
        <h4 className="mb-1 text-[11px] uppercase tracking-wide text-muted">{t(DISPLAY_MSG.layers)}</h4>
        <div className="rounded-xl border border-line-soft">
          <div className="flex items-center justify-between gap-2 px-2.5 py-1.5">
            <span id={namesId} className="text-xs text-ink">{t(DISPLAY_LAYER_LABEL.names)}</span>
            <div role="radiogroup" aria-labelledby={namesId} className="flex gap-0.5 rounded-lg bg-card-2 p-0.5">
              {NAME_MODES.map((m) => (
                <button
                  key={m}
                  type="button"
                  role="radio"
                  aria-checked={display.names === m}
                  data-testid={`${idPrefix}-names-${m}`}
                  onClick={() => setDisplay({ names: m })}
                  className={clsx("rounded-md px-1.5 py-0.5 text-[11px] font-medium transition", display.names === m ? "bg-accent-soft text-ink" : "text-muted hover:text-ink")}
                >
                  {t(NAME_MODE_LABEL[m])}
                </button>
              ))}
            </div>
          </div>
          {DISPLAY_TOGGLES.map((k) => (
            <Switch key={k} label={t(DISPLAY_LAYER_LABEL[k])} checked={display[k]} onChange={() => setDisplay({ [k]: !display[k] })} testId={`${idPrefix}-layer-${k}`} />
          ))}
        </div>
      </div>
    </div>
  );
}
