/**
 * Settings → "Bảng giả định" (spec R-32, OQ-6): the four numbers the platform does not have (SLA target,
 * delay rate per hour, cost per department, setup cost of one digital worker), entered by hand for Live Mode.
 * A department × three-column table plus one setup cost, the role of the person entering (required),
 * "Lưu bản mới" (version + 1, dated, 10 kept), the saved versions with "use this one". The form logic is
 * pure in domain/assumptions.ts (`formOf`, `draftOf`); the store keeps and persists the table. Nothing is
 * sent anywhere: Live Mode stays GET-only. In Demo the section says the scripted numbers are used.
 */
import { useState } from "react";
import { Save } from "lucide-react";
import clsx from "clsx";
import { t, useLocale } from "@/i18n";
import { useStore } from "@/engine/store";
import { DEPARTMENTS } from "@/demo/departments";
import {
  ASSUMPTION_COLUMNS, draftOf, formOf,
  type AssumptionColumn, type AssumptionDraft, type AssumptionForm, type FormCell,
} from "@/domain/assumptions";
import type { AssumptionSet, DepartmentId } from "@/domain/types";
import { Button, Chip } from "@/ui/common";
import { assumedLabel } from "@/ui/common/provenanceLabels";
import { Disclosure } from "@/ui/charts";
import { ASSUME } from "./messages";

const COLUMN_LABEL: Record<AssumptionColumn, keyof typeof ASSUME> = { slaTarget: "colSla", delayRatePerHourUsd: "colDelay", teamCostUsdPerMonth: "colTeam" };

const inputClass = (bad: boolean) => clsx(
  "h-7 w-full min-w-0 rounded-md border bg-card-2 px-1.5 text-[11px] tabular-nums text-ink placeholder:text-muted",
  bad ? "border-status-err" : "border-line",
);

export function AssumptionsSection() {
  useLocale();
  const mode = useStore((s) => s.mode);
  const { current, history, corrupt } = useStore((s) => s.assumptions);
  const saveAssumptions = useStore((s) => s.saveAssumptions);
  const pickAssumptions = useStore((s) => s.pickAssumptions);
  const [saved, setSaved] = useState<number | null>(null);

  const onSave = (draft: AssumptionDraft) => {
    const set = saveAssumptions(draft, Date.now());
    setSaved(set ? set.version : null);
  };

  return (
    <section data-testid="assumptions-section">
      <h3 className="mb-1.5 text-[11px] uppercase tracking-wide text-muted">{t(ASSUME.title)}</h3>
      <div className="space-y-1.5 text-[11px]">
        {mode === "demo" && <p data-testid="assumptions-demo-note" className="m-0 text-ink-2">{t(ASSUME.demoNote)}</p>}
        {corrupt && <p role="status" data-testid="assumptions-corrupt" className="m-0 text-status-warn">{t(ASSUME.corrupt)}</p>}
        <p className="m-0 text-muted">{t(ASSUME.intro)}</p>
        <p className="m-0 text-muted">{t(ASSUME.localOnly)}</p>
        <div data-testid="assumptions-current">
          {current
            ? <Chip tone="warn" testId="assumptions-current-label">{assumedLabel(current)}</Chip>
            : <span className="text-ink-2">{t(ASSUME.none)}</span>}
        </div>
        {saved !== null && <p role="status" data-testid="assumptions-saved" className="m-0 text-status-ok">{t(ASSUME.saved, { version: saved })}</p>}
      </div>
      <div className="mt-2">
        <Disclosure title={t(ASSUME.edit)} testId="assumptions-editor">
          <AssumptionsForm key={current?.version ?? 0} initial={current} onSave={onSave} />
          {history.length > 0 && (
            <VersionList history={history} current={current} onPick={(v) => { setSaved(null); pickAssumptions(v); }} />
          )}
        </Disclosure>
      </div>
    </section>
  );
}

function AssumptionsForm({ initial, onSave }: { initial: AssumptionSet | null; onSave: (draft: AssumptionDraft) => void }) {
  const [form, setForm] = useState<AssumptionForm>(() => formOf(initial));
  const check = draftOf(form);
  const bad = new Set<FormCell>(check.invalid);
  const cellsBad = check.invalid.filter((c) => c !== "enteredByRole").length;

  const setCell = (col: AssumptionColumn, dept: DepartmentId, value: string) =>
    setForm((f) => ({ ...f, cells: { ...f.cells, [col]: { ...f.cells[col], [dept]: value } } }));

  return (
    <form
      data-testid="assumptions-form"
      className="space-y-2 text-[11px]"
      onSubmit={(e) => { e.preventDefault(); if (check.draft) onSave(check.draft); }}
    >
      <table className="w-full table-fixed border-separate border-spacing-y-1">
        <thead>
          <tr className="text-left align-bottom text-[10px] text-muted">
            <th scope="col" className="w-[28%] font-medium">{t(ASSUME.colDept)}</th>
            {ASSUMPTION_COLUMNS.map((col) => <th key={col} scope="col" className="px-0.5 font-medium">{t(ASSUME[COLUMN_LABEL[col]])}</th>)}
          </tr>
        </thead>
        <tbody>
          {DEPARTMENTS.map((dept) => (
            <tr key={dept.id} data-testid={`assumptions-row-${dept.id}`}>
              <th scope="row" className="truncate pr-1 text-left font-normal text-ink-2">{t(dept.name)}</th>
              {ASSUMPTION_COLUMNS.map((col) => {
                const label = t(ASSUME.cell, { column: t(ASSUME[COLUMN_LABEL[col]]), department: t(dept.name) });
                const isBad = bad.has(`${col}.${dept.id}`);
                return (
                  <td key={col} className="px-0.5">
                    <input
                      type={col === "slaTarget" ? "time" : "text"}
                      inputMode={col === "slaTarget" ? undefined : "decimal"}
                      value={form.cells[col][dept.id] ?? ""}
                      onChange={(e) => setCell(col, dept.id, e.target.value)}
                      aria-label={label}
                      aria-invalid={isBad || undefined}
                      placeholder="N/A"
                      data-testid={`assumption-${col}-${dept.id}`}
                      className={inputClass(isBad)}
                    />
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <label className="block">
        <span className="text-muted">{t(ASSUME.setup)}</span>
        <input
          type="text"
          inputMode="decimal"
          value={form.setupCostUsdPerWorker}
          onChange={(e) => setForm((f) => ({ ...f, setupCostUsdPerWorker: e.target.value }))}
          aria-invalid={bad.has("setupCostUsdPerWorker") || undefined}
          placeholder="N/A"
          data-testid="assumption-setupCostUsdPerWorker"
          className={clsx(inputClass(bad.has("setupCostUsdPerWorker")), "mt-0.5")}
        />
      </label>
      <p className="m-0 text-muted">{t(ASSUME.moneyHint)}</p>
      <label className="block">
        <span className="text-muted">{t(ASSUME.role)}</span>
        <input
          type="text"
          value={form.enteredByRole}
          onChange={(e) => setForm((f) => ({ ...f, enteredByRole: e.target.value }))}
          aria-invalid={bad.has("enteredByRole") || undefined}
          aria-required
          required
          placeholder={t(ASSUME.rolePlaceholder)}
          data-testid="assumption-enteredByRole"
          className={clsx(inputClass(false), "mt-0.5")}
        />
      </label>
      <div className="flex items-center justify-between gap-2">
        <span data-testid="assumptions-invalid" className="text-status-warn">
          {cellsBad > 0 ? t(ASSUME.invalid, { count: cellsBad }) : bad.has("enteredByRole") ? t(ASSUME.roleRequired) : ""}
        </span>
        <Button type="submit" size="sm" variant="primary" disabled={!check.draft} data-testid="assumptions-save">
          <Save size={13} aria-hidden />{t(ASSUME.save)}
        </Button>
      </div>
    </form>
  );
}

function VersionList({ history, current, onPick }: { history: AssumptionSet[]; current: AssumptionSet | null; onPick: (version: number) => void }) {
  return (
    <div className="text-[11px]">
      <div className="mb-1 text-ink-2">{t(ASSUME.history)}</div>
      <ul className="space-y-1" data-testid="assumptions-history">
        {[...history].reverse().map((set) => (
          <li key={set.version} data-testid={`assumptions-version-${set.version}`} className="flex items-center justify-between gap-2">
            <span className="min-w-0 truncate text-ink-2">{t(ASSUME.version, { version: set.version, date: set.savedAt, role: set.enteredByRole })}</span>
            {current?.version === set.version
              ? <Chip tone="ok">{t(ASSUME.inUse)}</Chip>
              : <Button size="sm" onClick={() => onPick(set.version)} aria-label={t(ASSUME.useAria, { version: set.version })}>{t(ASSUME.use)}</Button>}
          </li>
        ))}
      </ul>
      <p className="m-0 mt-1 text-muted">{t(ASSUME.sessionOnly)}</p>
    </div>
  );
}
