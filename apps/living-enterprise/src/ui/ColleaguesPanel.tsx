/**
 * Everyone in the office, grouped by department (DEPARTMENTS order) and, inside it, by person: each
 * lead with their team under them (shell/DepartmentGroup). Filters on one line: All / AI / Automation / People chips + a state select
 * (seven more chips cannot fit a 400 px panel without wrapping) + search. The panel subscribes to the
 * state VECTORS with a shallow compare (re-renders only when some state flips); each row subscribes to
 * its own slice. Counts keep digital workers and people apart: nobody here adds them together.
 */
import { useMemo, useState } from "react";
import clsx from "clsx";
import { Search } from "lucide-react";
import { useShallow } from "zustand/react/shallow";
import { selectWorkerState, useStore } from "@/engine/store";
import { WORKER_STATES, type WorkerKind, type WorkerState } from "@/domain/types";
import { defineMessages, t, useLocale } from "@/i18n";
import { STATE_LABEL } from "@/ui/labels";
import { DepartmentGroup } from "./shell/DepartmentGroup";
import { hasAnyRelation } from "./shell/team";

type KindFilter = "all" | WorkerKind | "human";
type StateFilter = "all" | WorkerState;

function isStateFilter(v: string): v is StateFilter {
  return v === "all" || (WORKER_STATES as readonly string[]).includes(v);
}

const MSG = defineMessages({
  title: { vi: "Đồng nghiệp", en: "Colleagues" },
  count: { vi: "{n} nhân viên số", en: "{n} digital workers" },
  countOf: { vi: "{shown}/{total} nhân viên số", en: "{shown} of {total} digital workers" },
  countHumans: { vi: "{n} nhân viên", en: "{n} employees" },
  relation: { vi: "Quan hệ phụ trách là minh hoạ.", en: "Who leads whom is illustrative." },
  filters: { vi: "Bộ lọc danh sách", en: "Roster filters" },
  all: { vi: "Tất cả", en: "All" },
  ai: { vi: "AI", en: "AI" },
  automation: { vi: "Tự động hoá", en: "Automation" },
  human: { vi: "Nhân viên", en: "Employees" },
  stateFilter: { vi: "Lọc theo trạng thái", en: "Filter by state" },
  anyState: { vi: "Trạng thái", en: "State" },
  search: { vi: "Tìm theo tên hoặc vai trò", en: "Search by name or role" },
  empty: { vi: "Không có ai khớp bộ lọc.", en: "Nobody matches the filter." },
});

function FilterChip({ active, onClick, children }: { active: boolean; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={clsx(
        "h-7 shrink-0 whitespace-nowrap rounded-full border px-2 text-[11px] font-medium transition",
        active ? "border-accent bg-accent-soft text-ink" : "border-line text-muted hover:text-ink",
      )}
    >
      {children}
    </button>
  );
}

export function ColleaguesPanel({ compact = false }: { compact?: boolean }) {
  const locale = useLocale();
  const workers = useStore((s) => s.workers);
  const humans = useStore((s) => s.humans);
  const departments = useStore((s) => s.departments);
  const states = useStore(useShallow((s) => s.workers.map((w) => selectWorkerState(s, w.id))));
  const humanStates = useStore(useShallow((s) => s.humans.map((h) => selectWorkerState(s, h.id))));
  const [kind, setKind] = useState<KindFilter>("all");
  const [stateFilter, setStateFilter] = useState<StateFilter>("all");
  const [query, setQuery] = useState("");
  // States matter to the list only when it is filtered by state; otherwise a tick that flips one keeps the
  // same arrays, so the department groups (memo) do not render again (each row follows its own worker).
  const byState = stateFilter === "all" ? null : states;
  const byHumanState = stateFilter === "all" ? null : humanStates;

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return workers.filter((w, i) => {
      if (kind === "human" || (kind !== "all" && w.kind !== kind)) return false;
      if (byState && byState[i] !== stateFilter) return false;
      if (!q) return true;
      return w.name.toLowerCase().includes(q) || t(w.role).toLowerCase().includes(q);
    });
    // `locale` matters: role text is translated inside the filter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workers, byState, kind, stateFilter, query, locale]);

  const visiblePeople = useMemo(() => {
    const q = query.trim().toLowerCase();
    return humans.filter((h, i) => {
      if (kind !== "all" && kind !== "human") return false;
      if (byHumanState && byHumanState[i] !== stateFilter) return false;
      return !q || t(h.role).toLowerCase().includes(q) || t(h.responsibility).toLowerCase().includes(q);
    });
    // `locale` matters: role and responsibility are translated inside the filter.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [humans, byHumanState, kind, stateFilter, query, locale]);

  const chips: { id: KindFilter; label: string }[] = [
    { id: "all", label: t(MSG.all) },
    { id: "ai", label: t(MSG.ai) },
    { id: "automation", label: t(MSG.automation) },
    // No people in Live Mode: no filter that could only ever show an empty list.
    ...(humans.length > 0 ? [{ id: "human" as const, label: t(MSG.human) }] : []),
  ];

  return (
    <section data-testid="colleagues-panel" aria-label={t(MSG.title)} className={clsx("flex flex-col", compact ? "gap-2" : "gap-3")}>
      <header className="flex items-baseline justify-between gap-2">
        <h2 className="m-0 text-[15px] font-semibold tracking-tight text-ink">{t(MSG.title)}</h2>
        <span data-testid="roster-count" className="whitespace-nowrap text-[11px] tabular-nums text-muted">
          {visible.length === workers.length ? t(MSG.count, { n: workers.length }) : t(MSG.countOf, { shown: visible.length, total: workers.length })}
          {humans.length > 0 && <span className="text-human"> · {t(MSG.countHumans, { n: visiblePeople.length })}</span>}
        </span>
      </header>
      <label className="relative block">
        <Search aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label={t(MSG.search)}
          placeholder={t(MSG.search)}
          className="h-8 w-full rounded-lg border border-line bg-card-2 pl-8 pr-2 text-xs text-ink placeholder:text-muted"
        />
      </label>
      <div role="group" aria-label={t(MSG.filters)} data-testid="roster-filters" className="flex items-center gap-1">
        {chips.map((c) => (
          <FilterChip key={c.id} active={kind === c.id} onClick={() => setKind(c.id)}>{c.label}</FilterChip>
        ))}
        <select
          aria-label={t(MSG.stateFilter)}
          data-testid="roster-state-filter"
          value={stateFilter}
          onChange={(e) => { if (isStateFilter(e.target.value)) setStateFilter(e.target.value); }}
          className={clsx(
            "ml-auto h-7 min-w-[92px] flex-1 rounded-full border bg-transparent px-2 text-[11px] font-medium",
            stateFilter === "all" ? "border-line text-muted" : "border-accent bg-accent-soft text-ink",
          )}
        >
          <option value="all">{t(MSG.anyState)}</option>
          {WORKER_STATES.map((st) => <option key={st} value={st}>{t(STATE_LABEL[st])}</option>)}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        {departments.map((dept) => <DepartmentGroup key={dept.id} dept={dept} workers={visible} people={visiblePeople} compact={compact} />)}
        {visible.length + visiblePeople.length === 0 && <p className="px-2 text-xs text-muted">{t(MSG.empty)}</p>}
        {hasAnyRelation(workers, humans) && <p data-testid="relation-illustrative" className="m-0 px-2 pt-1 text-[11px] text-muted">{t(MSG.relation)}</p>}
      </div>
    </section>
  );
}
