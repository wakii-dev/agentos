import { STREAM_H as H, STREAM_W as W } from "@/lib/useBrowserStream";
import type { SelectOverlayState } from "@/lib/useSelectOverlay";
import { cn } from "@/lib/format";

/**
 * Overlay HTML cho `<select>` native, đặt đè lên vị trí phần tử từ xa (theo % của khung
 * 1280×720). Presentational, dùng chung cho RecordingStudio + LiveBrowserCapture. Consumer
 * phải render component này BÊN TRONG một wrapper `relative` bao đúng khung canvas.
 */
export function SelectOverlay({
  overlay,
  onPick,
}: {
  overlay: SelectOverlayState | null;
  onPick: (value: string) => void;
}) {
  if (!overlay) return null;
  return (
    <ul
      data-testid="select-overlay"
      role="listbox"
      className="absolute z-20 max-h-48 scrollbar-ui overflow-y-auto rounded-md border border-line bg-card text-sm shadow-lg"
      style={{
        left: `${(overlay.rect.x / W) * 100}%`,
        top: `${((overlay.rect.y + overlay.rect.height) / H) * 100}%`,
        minWidth: `${(overlay.rect.width / W) * 100}%`,
      }}
    >
      {overlay.options.map((opt, i) => (
        <li key={`${i}:${opt.value}`}>
          <button
            type="button"
            role="option"
            aria-selected={opt.selected}
            className={cn(
              "block w-full px-3 py-1.5 text-left hover:bg-line-soft",
              opt.selected ? "font-semibold text-accent" : "text-ink",
            )}
            onClick={() => onPick(opt.value)}
          >
            {opt.label}
          </button>
        </li>
      ))}
    </ul>
  );
}
