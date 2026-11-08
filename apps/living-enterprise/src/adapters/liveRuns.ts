/**
 * Live run history for the Round 3 feed (spec R-28, §Design "Nguồn dữ liệu Live"): `GET /v2/runs`, read-only.
 *
 * Source contract (both sides read, G8): `RunBrief` / `Paginated` ← services/ui-v2/src/lib/types.ts, built by
 * services/api/_v2_shapes.py::run_brief over services/api/routes_v2_runs.py::v2_list_runs
 * (`page` ≥ 1, `page_size` 1..200, newest `started_at` first, envelope `{ items, page, page_size, total }`).
 * Status vocabulary: contracts/openapi/agentos-core.yaml `RunStatus` + the v2 leftovers `queued` / `success`.
 *
 *   read      at most RUNS_MAX_PAGES × RUNS_PAGE_SIZE newest runs; stops early at the end of the list
 *   historyFrom  null when the whole list was read; else the oldest `started_at` read (signals shorten W to it)
 *   createdAt    `created_at`, else `started_at`: services/runtime/store.py::create_run is the only writer of
 *                `runs` and stamps `started_at` at insert, so it is the arrival time; neither ⇒ null (left out of λ)
 *   timestamps   ISO 8601 with an offset or "Z"; anything else ⇒ null (never read as local time)
 *   status       unknown value ⇒ the run is left out and counted in `unknownStatuses`, never guessed
 */
import type { WorkItem, WorkStatus } from "@/domain/types";
import { isRecord, type RunGroupIndex } from "./liveMapping";

export interface PortalRunBrief {
  run_id: string;
  workflow_id: string | null;
  workflow_name?: string | null;
  status: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_ms?: number | null;
  created_at?: string | null;
}
export interface PortalRunPage { items: PortalRunBrief[]; page: number; page_size: number; total: number }

export const RUNS_PAGE_SIZE = 100;
export const RUNS_MAX_PAGES = 10;

export function isRunPage(v: unknown): v is PortalRunPage {
  return isRecord(v) && Array.isArray(v.items) && typeof v.total === "number"
    && v.items.every((r) => isRecord(r) && typeof r.run_id === "string" && r.run_id !== "");
}

/** `runs.status` (and the verb of a `run.<status>` event) → work status; null = not a run status we know. */
const RUN_STATUS: Record<string, WorkStatus> = {
  pending: "queued", queued: "queued",
  running: "running",
  awaiting_approval: "waiting_approval",
  awaiting_login: "waiting_login",
  succeeded: "done", success: "done",
  // Terminal and not a success: "degraded" is "Dừng có lý do" on the portal (services/ui-v2/src/lib/labels.ts).
  failed: "failed", partially_failed: "failed", cancelled: "failed", degraded: "failed",
};

export function workStatusOfRun(status: string | null | undefined): WorkStatus | null {
  return status ? RUN_STATUS[status] ?? null : null;
}

const ISO_WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$/;

/** ms epoch of an ISO 8601 time with a zone; anything else ⇒ null. */
export function parseTime(v: unknown): number | null {
  if (typeof v !== "string" || !ISO_WITH_ZONE.test(v)) return null;
  const ms = Date.parse(v);
  return Number.isFinite(ms) ? ms : null;
}

/** One run → one work item; null when the status is unknown. Department through the workflow (null = not known). */
export function mapRun(run: PortalRunBrief, groups: RunGroupIndex): WorkItem | null {
  const status = workStatusOfRun(run.status);
  if (!status) return null;
  const startedAt = parseTime(run.started_at);
  const finishedAt = status === "done" || status === "failed" ? parseTime(run.finished_at) : null;
  const group = run.workflow_id ? groups.get(run.workflow_id) : undefined;
  return {
    id: run.run_id,
    groupId: group?.groupId ?? null,
    workerIds: group ? [...group.workerIds] : [],
    status,
    createdAt: parseTime(run.created_at) ?? startedAt,
    startedAt,
    finishedAt,
    waitingSince: null,
    workflowId: run.workflow_id ?? null,
  };
}

export interface RunsRead {
  items: WorkItem[];
  /** Oldest `started_at` read when the list was cut (page cap or a later page failing); null = the whole list. */
  historyFrom: number | null;
  /** Runs left out because their status is not one we know, by status value. */
  unknownStatuses: Record<string, number>;
}

export type GetJson = (path: string) => Promise<unknown>;

/**
 * Reads the newest runs page by page. The first page failing (HTTP, network, shape) throws: the caller marks
 * `runs` missing. A later page failing keeps what was read and cuts the history there (`historyFrom`).
 */
export async function readRuns(getJson: GetJson, groups: RunGroupIndex, now: number): Promise<RunsRead> {
  const runs: PortalRunBrief[] = [];
  let complete = false;
  for (let page = 1; page <= RUNS_MAX_PAGES; page++) {
    let body: unknown;
    try {
      body = await getJson(`/v2/runs?page=${page}&page_size=${RUNS_PAGE_SIZE}`);
      if (!isRunPage(body)) throw new Error("bad_payload");
    } catch (err) {
      if (page === 1) throw err;
      break;
    }
    runs.push(...body.items);
    if (body.items.length < RUNS_PAGE_SIZE || page * RUNS_PAGE_SIZE >= body.total) { complete = true; break; }
  }
  const items: WorkItem[] = [];
  const unknownStatuses: Record<string, number> = {};
  const seen = new Set<string>();
  for (const run of runs) {
    if (seen.has(run.run_id)) continue; // a run that moved between two page reads
    seen.add(run.run_id);
    const item = mapRun(run, groups);
    if (item) items.push(item);
    else { const k = String(run.status); unknownStatuses[k] = (unknownStatuses[k] ?? 0) + 1; }
  }
  return { items, historyFrom: complete ? null : oldestStart(runs, now), unknownStatuses };
}

/** The oldest known `started_at`; none known ⇒ `now` (nothing before it is known, every rate is N/A). */
function oldestStart(runs: readonly PortalRunBrief[], now: number): number {
  let oldest = Infinity;
  for (const r of runs) {
    const t = parseTime(r.started_at);
    if (t !== null && t < oldest) oldest = t;
  }
  return Number.isFinite(oldest) ? oldest : now;
}
