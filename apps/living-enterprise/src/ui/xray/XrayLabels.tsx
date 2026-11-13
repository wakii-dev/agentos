/**
 * One value card per department over its zone (spec R-24): the department, its number in the lens's unit
 * (N/A when there is none) and, on the Bottleneck lens, the cost of waiting. Placed every frame by the scene
 * (scene/xray/labels.ts); a click flies to the department. The colour bar repeats the zone's step, and the
 * number is always written: never colour alone.
 */
import { t, useLocale } from "@/i18n";
import type { DepartmentId } from "@/domain/types";
import type { XrayView } from "@/engine/xray";
import { useStore } from "@/engine/store";
import { DEPARTMENT_SHORT } from "@/ui/labels";
import { registerXrayLabel } from "@/scene/xray/labels";
import { XRAY_NA_HEX, xrayScaleOf } from "@/scene/sharedUniforms";
import { delayText, valueText } from "./format";
import { XRAY_MSG as MSG } from "./messages";

function Label({ id, view }: { id: DepartmentId; view: XrayView }) {
  const c = view.cells[id];
  const hex = c?.step === null || c?.step === undefined ? XRAY_NA_HEX : xrayScaleOf(view.lens)[c.step];
  const focused = useStore((s) => s.focusedDepartment === id);
  return (
    <button
      type="button"
      ref={(el) => registerXrayLabel(id, el)}
      data-testid={`xray-label-${id}`}
      data-value={c?.value ?? "na"}
      data-step={c?.step ?? "na"}
      aria-label={t(MSG.showDept, { dept: t(DEPARTMENT_SHORT[id]) })}
      onClick={() => useStore.getState().focusDepartment(id)}
      className="glass pointer-events-auto absolute left-0 top-0 flex items-stretch overflow-hidden rounded-md border border-line-soft text-left shadow-[var(--shadow-card)]"
      style={{ visibility: "hidden", outline: focused ? `2px solid ${hex}` : undefined }}
    >
      <span aria-hidden className="w-1.5 shrink-0" style={{ background: hex }} />
      <span className="px-2 py-1">
        <span className="block text-[10px] font-semibold uppercase tracking-wide text-muted">{t(DEPARTMENT_SHORT[id])}</span>
        <span className="block whitespace-nowrap text-[13px] font-semibold tabular-nums text-ink">{valueText(view.unit, c?.value ?? null, c)}</span>
        {view.lens === "bottleneck" && c && c.value !== null && c.waiting > 0 && (
          <span className="block whitespace-nowrap text-[11px] tabular-nums text-ink-2">{t(MSG.waitCost)} {delayText(c.delay)}</span>
        )}
      </span>
    </button>
  );
}

export function XrayLabels({ view }: { view: XrayView }) {
  useLocale();
  return (
    <div data-testid="xray-labels" className="pointer-events-none fixed inset-0 z-[15]">
      {view.order.map((id) => <Label key={id} id={id} view={view} />)}
    </div>
  );
}
