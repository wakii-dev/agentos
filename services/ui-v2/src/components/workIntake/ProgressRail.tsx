/**
 * Thanh tiến độ dọc của bước 1 (spec work-intake T-16; prototype `nav.vr`, P:216, `refresh` P:396). 9 mục
 * (`needItems`, bỏ "Ngày cần chạy" ngoài văn phòng), chấm xanh = đã điền, viền accent = mục kế tiếp cần điền;
 * bấm một chấm ⇒ cuộn tới ô và focus. `right` tính theo khung nội dung (CSS `100cqi`).
 */
import type { NeedItem } from "@/components/workIntake/workIntakeModel";
import { needLabel } from "@/components/workIntake/workIntakeCopy";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeChecklistKey } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  ready: { id: "work.intake.rail.ready", defaultMessage: "Phiếu đủ để gửi", description: "Nhãn a11y thanh tiến độ khi đủ (P:396)" },
  missing: { id: "work.intake.rail.missing", defaultMessage: "Phiếu còn {n} mục chưa điền", description: "Nhãn a11y thanh tiến độ; {n} = số mục còn thiếu (P:396)" },
  done: { id: "work.intake.rail.item-done", defaultMessage: "{label}: đã điền", description: "Nhãn a11y một mục đã điền (P:396)" },
  todo: { id: "work.intake.rail.item-todo", defaultMessage: "{label}: chưa điền", description: "Nhãn a11y một mục chưa điền (P:396)" },
});

/** Ô đích của từng mục (id trong StoryForm); "steps"/"input_files" ⇒ khối các bước. */
const TARGET: Record<WorkIntakeChecklistKey, string> = {
  title: "wi-title", steps: "wi-steps", input_files: "wi-steps", volume_count: "wi-freq", volume_minutes: "wi-mins",
  run_mode: "wi-run", recipient: "wi-to", pic: "wi-pic", go_live: "wi-golive",
};

function jump(key: WorkIntakeChecklistKey) {
  const el = document.getElementById(TARGET[key]);
  if (!el) return;
  el.scrollIntoView?.({ behavior: "smooth", block: "center" });
  const field = el.matches("input,select") ? el : el.querySelector<HTMLElement>("input,select,button");
  field?.focus({ preventScroll: true });
}

export function ProgressRail({ items }: { items: readonly NeedItem[] }) {
  const missing = items.filter((i) => !i.done);
  const next = missing[0]?.key;
  const ok = missing.length === 0;
  return (
    <nav className="wi-vr" aria-label={ok ? t(MSG.ready) : t(MSG.missing, { n: missing.length })}>
      <span className={`wi-vr-c${ok ? " wi-ok" : ""}`}>{`${items.length - missing.length}/${items.length}`}</span>
      <ol>
        {items.map((i) => (
          <li key={i.key} className={[i.done ? "wi-y" : "", i.key === next ? "wi-nx" : ""].filter(Boolean).join(" ")}>
            <button
              type="button" onClick={() => jump(i.key)}
              aria-label={t(i.done ? MSG.done : MSG.todo, { label: needLabel(i.key) })}
            >
              <i /><span>{needLabel(i.key)}</span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  );
}
