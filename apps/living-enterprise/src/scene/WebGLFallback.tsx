/**
 * DOM fallback when WebGL is unavailable: the roster grouped by department with state chips, so
 * the page is still informative (and the smoke lane can assert on it). Tokens only, bilingual.
 */
import { useStore } from "@/engine/store";
import { defineMessages, t, useLocale } from "@/i18n";
import { KIND_LABEL, STATE_LABEL, STATE_TONE } from "@/ui/labels";
import type { WorkerState } from "@/domain/types";
import clsx from "clsx";
import { MonitorOff } from "lucide-react";

const MSG = defineMessages({
  title: { vi: "Không thể hiển thị văn phòng 3D", en: "The 3D office cannot be displayed" },
  body: { vi: "Trình duyệt này không hỗ trợ WebGL. Dưới đây là danh sách nhân viên số theo phòng ban.", en: "This browser does not support WebGL. Here is the digital workforce by department." },
});

const TONE_CLASS: Record<(typeof STATE_TONE)[WorkerState], string> = {
  ok: "bg-status-ok-bg text-status-ok",
  warn: "bg-status-warn-bg text-status-warn",
  err: "bg-status-err-bg text-status-err",
  info: "bg-status-info-bg text-status-info",
  idle: "bg-status-idle-bg text-status-idle",
  offline: "bg-status-idle-bg text-status-offline",
  ai: "bg-ai-soft text-ai",
};

export function WebGLFallback() {
  useLocale();
  const workers = useStore((s) => s.workers);
  const departments = useStore((s) => s.departments);
  // Selectors must return stable references: pick the two slices and derive per row in render.
  const mode = useStore((s) => s.mode);
  const snapshotStates = useStore((s) => s.snapshot.workerStates);
  const liveStates = useStore((s) => s.liveStates);
  const stateOf = (id: string): WorkerState => (mode === "live" ? liveStates[id] : snapshotStates[id]) ?? "IDLE";
  return (
    <div data-testid="webgl-fallback" className="scroll-thin absolute inset-0 overflow-auto p-6 text-ink">
      <div className="glass mx-auto max-w-3xl rounded-[var(--radius-card)] p-5">
        <div className="mb-4 flex items-start gap-3">
          <MonitorOff aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-muted" />
          <div>
            <h2 className="m-0 text-base font-semibold">{t(MSG.title)}</h2>
            <p className="m-0 mt-1 text-sm text-muted">{t(MSG.body)}</p>
          </div>
        </div>
        {departments.map((d) => {
          const members = workers.filter((w) => w.department === d.id);
          if (members.length === 0) return null;
          return (
            <section key={d.id} className="mb-4">
              <h3 className="m-0 mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{t(d.name)}</h3>
              <ul className="m-0 list-none p-0">
                {members.map((w) => {
                  const st = stateOf(w.id);
                  return (
                    <li key={w.id} className="flex items-center justify-between gap-3 border-t border-line py-2 text-sm first:border-t-0">
                      <span className="min-w-0 truncate"><span className="font-medium">{w.name}</span> <span className="text-muted">· {t(w.role)}</span></span>
                      <span className="flex shrink-0 gap-1">
                        <span className={clsx("rounded-full px-1.5 text-[11px] leading-5", w.kind === "ai" ? "bg-ai-soft text-ai" : "bg-automation-soft text-automation")}>{t(KIND_LABEL[w.kind])}</span>
                        <span className={clsx("rounded-full px-1.5 text-[11px] leading-5", TONE_CLASS[STATE_TONE[st]])}>{t(STATE_LABEL[st])}</span>
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </div>
    </div>
  );
}
