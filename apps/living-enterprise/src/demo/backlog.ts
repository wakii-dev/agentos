/**
 * The scripted day's work queues, one flow per department (spec R-20, R-21, R-27, R-32; T-12). Demo Mode
 * only: Live never reads this file, it shows N/A or the assumption table (R-32, OQ-6).
 *
 * Every number has one reason line (`Scripted.why`), shown beside it wherever a feature lists its
 * assumptions. Where the roster already says it, the number is derived, never typed:
 *   λ  arrivals [items/h]        = Σ tasksCompleted of the department's workers (October) / 176 working hours
 *   c0 per worker [items/h]      = 3 600 000 / mean avgExecutionMs of the department's workers
 *   q  approval share [0..1]     = Σ approvalsRequested / Σ tasksCompleted
 *   v  value per item [USD]      = valuePerTask(Σ businessValueUsd, items per month)   (domain/economics.ts)
 * Finance is the exception: its queue counts supplier invoices, not runs, so λ, c0 and q are scripted
 * with their reasons. The R-27 scenario: at 15:45 the week's supplier batch lands, and at 16:30 exactly
 * 2 000 invoices are waiting with the 17:30 close ahead (the batch size is solved so that holds).
 *
 * The queue is simulated once at load, item by item, deterministic (no randomness, no wall clock):
 *   arrivals    open queue before 08:00 · steady λ from 08:00 · one batch at its time (FIFO after earlier ones)
 *   processing  n = digital workers not OFFLINE, each one item at a time for 1/c0 h, FIFO, from 08:00:
 *               start_k = max(created_k, 08:00, finish_{k−n}) · finish_k = start_k + 1/c0
 *   approval    item k needs one when ⌊(k+1)·q⌋ > ⌊k·q⌋ (exact share q); the approver decides in order at
 *               A per hour: decided_j = max(finish_k, decided_{j−1}) + 1/A; until then it waits (control step)
 * `flowItemsAt(clock)` turns that into WorkItems: queued, running, waiting for approval, and the last
 * `DEMO_HISTORY_MS` of done work (the pulse needs ≥ 30 min), plus the scripted waits for data or a login.
 */
import type { DepartmentId, Worker, WorkItem } from "@/domain/types";
import type { Message } from "@/i18n";
import { valuePerTask } from "@/domain/economics";
import { WORK_HOURS_PER_MONTH } from "@/domain/forecast";
import { DEMO_WORKERS } from "./workers";
import { DEMO_HUMAN_BY_ID } from "./humans";
import { clockAt, MS_PER_HOUR, MS_PER_MINUTE } from "./clock";

/** A scripted number and why it has that value. */
export interface Scripted<T> {
  readonly value: T;
  readonly why: Message;
}
const s = <T>(value: T, vi: string, en: string): Scripted<T> => ({ value, why: { vi, en } });

/** H of §Design: working hours in a month (one constant, owned by domain/forecast.ts). */
export { WORK_HOURS_PER_MONTH };
/** The office opens: work arrives and is processed from here. */
export const DAY_OPEN = "08:00";
/** The simulation runs this far, past the 18:00 end of the day replay. */
export const SIM_END = "20:00";
/** Finished work the feed keeps (the pulse needs at least 30 minutes of history). */
export const DEMO_HISTORY_MS = 30 * MS_PER_MINUTE;

/** A wait the script holds on purpose: an item stuck on missing data or a login, never on the worker. */
export interface StuckWait {
  readonly kind: "data" | "login";
  readonly since: string;
  /** "HH:mm" when it is resolved; null = still waiting at the end of the day. */
  readonly until: string | null;
  readonly workerId: string;
  readonly why: Message;
}

export interface BacklogFlow {
  readonly groupId: DepartmentId;
  /** What one item is. */
  readonly unit: Message;
  /** Items already waiting when the office opens. */
  readonly openQueue: Scripted<number>;
  /** λ [items/h] from 08:00. */
  readonly arrivalsPerHour: Scripted<number>;
  /** A one-off arrival; its size is solved so that `queueTarget` items are queued at `queueAt`. */
  readonly batch: { readonly at: string; readonly queueAt: string; readonly queueTarget: Scripted<number> } | null;
  /** c0 [items/h] for one digital worker. */
  readonly perWorkerPerHour: Scripted<number>;
  /** q: share of items that need a person's approval. */
  readonly approvalShare: Scripted<number>;
  /** A [approvals/h] the approver gets through. */
  readonly approvalsPerHour: Scripted<number>;
  /** The person who approves (HumanColleague id): shown by role, never by name. */
  readonly approverId: string;
  /** "HH:mm" Vietnam time; null = no SLA target for this department. */
  readonly slaTarget: Scripted<string | null>;
  /** USD per hour one waiting item costs. */
  readonly delayRatePerHourUsd: Scripted<number>;
  /** v [USD/item]; null when the department has no completed work to divide by. */
  readonly valuePerItemUsd: Scripted<number | null>;
  readonly stuck: readonly StuckWait[];
}

/** Digital workers of a department that are not OFFLINE, in roster order: the flow's servers (= signals' capacity). */
export function onlineWorkersOf(groupId: DepartmentId, roster: readonly Worker[] = DEMO_WORKERS): Worker[] {
  return roster.filter((w) => w.department === groupId && w.baseState !== "OFFLINE");
}

interface Totals { tasks: number; approvals: number; valueUsd: number; meanExecMs: number }
function totalsOf(groupId: DepartmentId): Totals {
  const ws = onlineWorkersOf(groupId);
  if (ws.length === 0) throw new Error(`backlog: department "${groupId}" has no digital worker to process its queue`);
  const sum = (f: (w: Worker) => number) => ws.reduce((a, w) => a + f(w), 0);
  return { tasks: sum((w) => w.stats.tasksCompleted), approvals: sum((w) => w.stats.approvalsRequested), valueUsd: sum((w) => w.stats.businessValueUsd), meanExecMs: sum((w) => w.stats.avgExecutionMs) / ws.length };
}

const END_OF_DAY = s<string | null>("18:00", "Việc trong ngày phải xong trước 18:00, giờ kết thúc ngày làm việc", "The day's work must be done by 18:00, the end of the working day");
const APPROVER_PACE = s(12, "Người duyệt xem một phiếu mất khoảng 5 phút", "An approver takes about 5 minutes per request");

interface FlowScript {
  groupId: DepartmentId;
  unit: [string, string];
  openQueue: Scripted<number>;
  approverId: string;
  delay: Scripted<number>;
  stuck?: StuckWait[];
}

/** A department whose queue is its own runs: λ, c0, q and v come from the roster's October numbers. */
function fromRoster(f: FlowScript): BacklogFlow {
  const t = totalsOf(f.groupId);
  return {
    groupId: f.groupId, unit: { vi: f.unit[0], en: f.unit[1] }, openQueue: f.openQueue,
    arrivalsPerHour: s(t.tasks / WORK_HOURS_PER_MONTH, "Số việc tháng 10 của khối chia 176 giờ làm một tháng", "The department's October work divided by 176 working hours a month"),
    batch: null,
    perWorkerPerHour: s(MS_PER_HOUR / t.meanExecMs, "Một giờ chia thời gian làm một việc trung bình của nhân viên số trong khối", "One hour divided by the department's average time per item"),
    approvalShare: s(t.tasks > 0 ? Math.min(1, t.approvals / t.tasks) : 0, "Số lần xin duyệt chia số việc của tháng 10", "October approval requests divided by October work"),
    approvalsPerHour: APPROVER_PACE, approverId: f.approverId, slaTarget: END_OF_DAY, delayRatePerHourUsd: f.delay,
    valuePerItemUsd: s(valuePerTask(t.valueUsd, t.tasks), "Giá trị tháng 10 của khối chia số việc của tháng", "The department's October value divided by its October work"),
    stuck: f.stuck ?? [],
  };
}

const none = s(0, "Không có việc tồn từ hôm trước", "Nothing left over from the day before");

/** Finance counts supplier invoices: the R-27 scenario (Kế toán, 2 000 invoices, close at 17:30). */
function financeFlow(): BacklogFlow {
  const t = totalsOf("finance");
  const arrivals = s(120, "Khoảng 21.000 hoá đơn đầu vào một tháng của chuỗi, chia 176 giờ làm", "About 21,000 supplier invoices a month across the chain, over 176 working hours");
  return {
    groupId: "finance", unit: { vi: "hoá đơn", en: "invoices" }, openQueue: none, arrivalsPerHour: arrivals,
    batch: { at: "15:45", queueAt: "16:30", queueTarget: s(2_000, "Thứ Sáu 15:45 nhà cung cấp gửi lô hoá đơn nhập hàng của tuần; lúc 16:30 còn 2.000 hoá đơn chờ", "On Friday at 15:45 suppliers send the week's batch of invoices; at 16:30, 2,000 are still waiting") },
    perWorkerPerHour: s(300, "Đối chiếu tự động một hoá đơn với đơn mua và phiếu nhập mất khoảng 12 giây", "Matching one invoice to its purchase order and receipt automatically takes about 12 seconds"),
    approvalShare: s(0.01, "Khoảng 1 hoá đơn trên 100 lệch số tiền và cần người duyệt", "About 1 invoice in 100 has a difference in amount and needs approval"),
    approvalsPerHour: s(30, "Giám đốc Tài chính duyệt một khoản lệch nhỏ mất khoảng 2 phút", "The Finance Director takes about 2 minutes to approve a small difference"),
    approverId: "h_cfo",
    slaTarget: s<string | null>("17:30", "Kế toán khoá sổ hoá đơn trong ngày lúc 17:30", "Accounting closes the day's invoices at 17:30"),
    delayRatePerHourUsd: s(2.5, "Mỗi giờ một hoá đơn chờ duyệt làm mất khoảng 2,5 USD chiết khấu thanh toán sớm", "Each hour an invoice waits for approval loses about USD 2.50 of early-payment discount"),
    valuePerItemUsd: s(valuePerTask(t.valueUsd, arrivals.value * WORK_HOURS_PER_MONTH), "Giá trị tháng 10 của khối chia số hoá đơn một tháng", "The department's October value divided by a month of invoices"),
    stuck: [],
  };
}

/** One flow per department that has digital workers (the executive space has none, so no flow: N/A there). */
export const DEMO_BACKLOG: readonly BacklogFlow[] = [
  fromRoster({ groupId: "it_ops", unit: ["ticket", "tickets"], openQueue: s(6, "6 ticket mở từ tối qua, chờ ca sáng", "6 tickets opened last night, waiting for the morning shift"), approverId: "h_it_access",
    delay: s(6, "Một giờ ticket chờ là một giờ cửa hàng bán hàng gián đoạn, khoảng 6 USD", "An hour a ticket waits is an hour of disrupted sales in a store, about USD 6"),
    stuck: [{ kind: "login", since: "15:50", until: "16:50", workerId: "w_incident", why: { vi: "Chờ cửa hàng đăng nhập lại để lấy mã OTP", en: "Waiting for the store to sign in again for an OTP" } }] }),
  financeFlow(),
  fromRoster({ groupId: "hr", unit: ["hồ sơ", "files"], openQueue: s(3, "3 hồ sơ ứng viên nộp ngoài giờ", "3 candidate files sent after hours"), approverId: "h_hr_director",
    delay: s(1.5, "Hồ sơ chờ kéo dài thời gian tuyển, khoảng 1,5 USD mỗi giờ", "A waiting file stretches hiring time, about USD 1.50 an hour") }),
  fromRoster({ groupId: "legal", unit: ["hồ sơ", "files"], openQueue: s(2, "2 hồ sơ BHXH gửi sau giờ làm hôm qua", "2 BHXH files sent after hours yesterday"), approverId: "h_labour",
    delay: s(2, "Hồ sơ BHXH chậm làm cán bộ nhân viên nhận chế độ chậm, khoảng 2 USD mỗi giờ", "A late BHXH file delays an employee's benefit, about USD 2 an hour"),
    stuck: [0, 1].map((): StuckWait => ({ kind: "data", since: "09:40", until: null, workerId: "w_reviewer", why: { vi: "Ticket BHXH thiếu chứng từ, chờ cán bộ nhân viên bổ sung", en: "BHXH ticket missing a document, waiting for the employee to send it" } })) }),
  fromRoster({ groupId: "business_ops", unit: ["yêu cầu", "requests"], openQueue: none, approverId: "h_ops_director",
    delay: s(4, "Yêu cầu xuất dữ liệu chờ làm chậm báo cáo chuỗi, khoảng 4 USD mỗi giờ", "A waiting data export holds up a chain report, about USD 4 an hour") }),
  fromRoster({ groupId: "fpt_shop", unit: ["đơn", "orders"], openQueue: s(4, "4 đơn online đặt đêm qua", "4 online orders placed overnight"), approverId: "h_fptshop_lead",
    delay: s(5, "Đơn online chờ lâu thì khách huỷ, khoảng 5 USD mỗi giờ", "Customers cancel online orders that wait, about USD 5 an hour") }),
  fromRoster({ groupId: "pharmacy", unit: ["đơn thuốc", "prescriptions"], openQueue: s(3, "3 đơn thuốc gửi qua ứng dụng lúc sáng sớm", "3 prescriptions sent through the app early in the morning"), approverId: "h_pharmacy_lead",
    delay: s(4, "Đơn thuốc chờ thì khách đi nhà thuốc khác, khoảng 4 USD mỗi giờ", "A waiting prescription sends the customer elsewhere, about USD 4 an hour"),
    stuck: [{ kind: "data", since: "16:05", until: "16:55", workerId: "w_lc_rx", why: { vi: "Ảnh đơn thuốc mờ, chờ khách chụp lại", en: "Prescription photo is blurred, waiting for the customer to retake it" } }] }),
  fromRoster({ groupId: "vaccination", unit: ["lịch hẹn", "bookings"], openQueue: s(5, "5 đăng ký tiêm gửi ngoài giờ", "5 vaccination sign-ups sent after hours"), approverId: "h_vaccine_lead",
    delay: s(3, "Lịch hẹn chờ xác nhận làm khách lỡ mũi tiêm, khoảng 3 USD mỗi giờ", "A booking left unconfirmed makes a customer miss a dose, about USD 3 an hour") }),
];

export const DEMO_BACKLOG_BY_GROUP: Readonly<Partial<Record<DepartmentId, BacklogFlow>>> = Object.fromEntries(DEMO_BACKLOG.map((f) => [f.groupId, f]));

/** S of §Design: one-off cost of one more digital worker (Demo; Live reads the assumption table). */
export const DEMO_SETUP_COST_USD_PER_WORKER = s(1_200, "Cấu hình, chạy thử và duyệt đưa vào vận hành: khoảng 3 ngày công kỹ sư", "Setup, a trial run and sign-off to go live: about 3 engineer-days");

/** The plain numbers a forecast needs for one department (§Design forecast inputs); null when it has no flow. */
export interface ScriptedInputs {
  perWorkerPerHour: number; approvalShare: number; approvalsPerHour: number; slaTarget: string | null;
  delayRatePerHourUsd: number; valuePerItemUsd: number | null; setupCostUsdPerWorker: number; workers: number;
}
export function scriptedInputsOf(groupId: DepartmentId): ScriptedInputs | null {
  const f = DEMO_BACKLOG_BY_GROUP[groupId];
  if (!f) return null;
  return {
    perWorkerPerHour: f.perWorkerPerHour.value, approvalShare: f.approvalShare.value, approvalsPerHour: f.approvalsPerHour.value,
    slaTarget: f.slaTarget.value, delayRatePerHourUsd: f.delayRatePerHourUsd.value, valuePerItemUsd: f.valuePerItemUsd.value,
    setupCostUsdPerWorker: DEMO_SETUP_COST_USD_PER_WORKER.value, workers: onlineWorkersOf(groupId).length,
  };
}

// ── simulation (built once at load) ──────────────────────────────────────────────────────────

interface Sim {
  flow: BacklogFlow;
  workerIds: string[];
  /** Per item, ms epoch: created, processing start, processing end, final (approval decided, or the end). */
  created: Float64Array; start: Float64Array; finish: Float64Array; final: Float64Array;
  needsApproval: Uint8Array;
  /** Approval items in order, and when each is decided (non-decreasing). */
  approvals: Int32Array; decided: Float64Array;
  /** The batch size actually used (solved), 0 without a batch. */
  batchCount: number;
}

/** Number of entries ≤ x in a non-decreasing array. */
function upperBound(a: ArrayLike<number>, x: number): number {
  let lo = 0, hi = a.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (a[mid] <= x) lo = mid + 1; else hi = mid; }
  return lo;
}
/** Number of entries < x in a non-decreasing array. */
function lowerBound(a: ArrayLike<number>, x: number): number {
  let lo = 0, hi = a.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (a[mid] < x) lo = mid + 1; else hi = mid; }
  return lo;
}

function arrivals(f: BacklogFlow, batchCount: number): number[] {
  const open = clockAt(DAY_OPEN), end = clockAt(SIM_END);
  const lambda = f.arrivalsPerHour.value;
  const gap = lambda > 0 ? MS_PER_HOUR / lambda : 0;
  const out: number[] = [];
  for (let k = f.openQueue.value; k > 0; k--) out.push(gap > 0 ? open - k * gap : open);
  const batchAt = f.batch ? clockAt(f.batch.at) : Infinity;
  let batched = batchCount === 0;
  for (let j = 1; gap > 0 && open + j * gap <= end; j++) {
    const t = open + j * gap;
    if (!batched && t > batchAt) { for (let b = 0; b < batchCount; b++) out.push(batchAt); batched = true; }
    out.push(t);
  }
  if (!batched) for (let b = 0; b < batchCount; b++) out.push(batchAt);
  return out;
}

function simulate(f: BacklogFlow, batchCount: number): Sim {
  const workerIds = onlineWorkersOf(f.groupId).map((w) => w.id);
  const n = workerIds.length;
  const created = Float64Array.from(arrivals(f, batchCount));
  const len = created.length;
  const start = new Float64Array(len), finish = new Float64Array(len), final = new Float64Array(len);
  const needsApproval = new Uint8Array(len);
  const serviceMs = MS_PER_HOUR / f.perWorkerPerHour.value;
  const open = clockAt(DAY_OPEN);
  for (let k = 0; k < len; k++) {
    start[k] = Math.max(created[k], open, k >= n ? finish[k - n] : open);
    finish[k] = start[k] + serviceMs;
  }
  const q = f.approvalShare.value;
  const decideMs = MS_PER_HOUR / f.approvalsPerHour.value;
  const ap: number[] = [], dec: number[] = [];
  let prev = -Infinity;
  for (let k = 0; k < len; k++) {
    final[k] = finish[k];
    if (Math.floor((k + 1) * q) <= Math.floor(k * q)) continue;
    needsApproval[k] = 1;
    prev = Math.max(finish[k], prev) + decideMs;
    final[k] = prev;
    ap.push(k); dec.push(prev);
  }
  return { flow: f, workerIds, created, start, finish, final, needsApproval, approvals: Int32Array.from(ap), decided: Float64Array.from(dec), batchCount };
}

/** Items queued (arrived, not started) at `clock`. */
function queuedIn(sim: Sim, clock: number): number {
  return upperBound(sim.created, clock) - upperBound(sim.start, clock);
}

/** The batch is solved so that exactly `queueTarget` items are queued at `queueAt`; fail-loud if it cannot be. */
function build(f: BacklogFlow): Sim {
  if (!f.batch) return simulate(f, 0);
  const at = clockAt(f.batch.queueAt), target = f.batch.queueTarget.value;
  let sim = simulate(f, target);
  for (let i = 0; i < 3 && queuedIn(sim, at) !== target; i++) sim = simulate(f, Math.max(0, sim.batchCount + target - queuedIn(sim, at)));
  if (queuedIn(sim, at) !== target) throw new Error(`backlog: ${f.groupId} cannot hold ${target} queued at ${f.batch.queueAt}`);
  return sim;
}

const SIMS: readonly Sim[] = DEMO_BACKLOG.map(build);
const SIM_BY_GROUP = new Map(SIMS.map((x) => [x.flow.groupId, x]));

/** The solved batch size of a department's flow (0 without one). */
export function batchSizeOf(groupId: DepartmentId): number {
  return SIM_BY_GROUP.get(groupId)?.batchCount ?? 0;
}

export interface FlowState { queued: number; running: number; waitingApproval: number; done: number }

/** Counts of a department's flow at `clock` (done = all finished today, not only the history window). */
export function flowStateAt(groupId: DepartmentId, clock: number): FlowState | null {
  const sim = SIM_BY_GROUP.get(groupId);
  if (!sim) return null;
  const nStarted = upperBound(sim.start, clock), nFinished = upperBound(sim.finish, clock);
  const decidedBy = upperBound(sim.decided, clock);
  const waitingApproval = lowerBound(sim.approvals, nFinished) - decidedBy;
  return { queued: upperBound(sim.created, clock) - nStarted, running: nStarted - nFinished, waitingApproval, done: nFinished - waitingApproval };
}

// ── items ────────────────────────────────────────────────────────────────────────────────────

type Kind = "queued" | "running" | "waiting_approval" | "done";

interface Cache { key: string; items: WorkItem[]; objects: Record<Kind, Map<number, WorkItem>> }
const caches = new Map<Sim, Cache>();

function itemOf(sim: Sim, c: Cache, k: number, kind: Kind): WorkItem {
  const hit = c.objects[kind].get(k);
  if (hit) return hit;
  const { flow } = sim;
  const started = kind !== "queued";
  const waiting = kind === "waiting_approval";
  const item: WorkItem = {
    id: `flow:${flow.groupId}:${k}`, groupId: flow.groupId, workerIds: [sim.workerIds[k % sim.workerIds.length]],
    status: kind, createdAt: sim.created[k], startedAt: started ? sim.start[k] : null,
    finishedAt: kind === "done" ? sim.final[k] : null, waitingSince: waiting ? sim.finish[k] : null,
    workflowId: `flow:${flow.groupId}`,
    ...(sim.needsApproval[k] ? { approverId: flow.approverId, approverRole: DEMO_HUMAN_BY_ID[flow.approverId]?.role ?? null } : {}),
  };
  c.objects[kind].set(k, item);
  return item;
}

function simItemsAt(sim: Sim, clock: number): WorkItem[] {
  const from = clock - DEMO_HISTORY_MS;
  const nCreated = upperBound(sim.created, clock), nStarted = upperBound(sim.start, clock), nFinished = upperBound(sim.finish, clock);
  const lo = lowerBound(sim.finish, from), apLo = lowerBound(sim.decided, from), apHi = upperBound(sim.decided, clock);
  const key = `${nCreated}|${nStarted}|${nFinished}|${lo}|${apLo}|${apHi}`;
  let c = caches.get(sim);
  if (!c) { c = { key: "", items: [], objects: { queued: new Map(), running: new Map(), waiting_approval: new Map(), done: new Map() } }; caches.set(sim, c); }
  if (c.key === key) return c.items;
  const out: WorkItem[] = [];
  // Approval items that left processing before the history window but were decided inside it (or not yet).
  for (let j = apLo; j < sim.approvals.length; j++) {
    const k = sim.approvals[j];
    if (k >= lo) break;
    out.push(itemOf(sim, c, k, sim.final[k] > clock ? "waiting_approval" : "done"));
  }
  for (let k = lo; k < nFinished; k++) {
    if (sim.final[k] > clock) out.push(itemOf(sim, c, k, "waiting_approval"));
    else if (sim.final[k] >= from) out.push(itemOf(sim, c, k, "done"));
  }
  for (let k = nFinished; k < nStarted; k++) out.push(itemOf(sim, c, k, "running"));
  for (let k = nStarted; k < nCreated; k++) out.push(itemOf(sim, c, k, "queued"));
  c.key = key;
  c.items = out;
  return out;
}

const STUCK = DEMO_BACKLOG.flatMap((f) => f.stuck.map((w, i) => {
  const since = clockAt(w.since), until = w.until === null ? null : clockAt(w.until);
  const base = { id: `flow:${f.groupId}:wait:${i}`, groupId: f.groupId, workerIds: [w.workerId], createdAt: since, startedAt: since, workflowId: `flow:${f.groupId}` };
  const status = w.kind === "data" ? "waiting_data" as const : "waiting_login" as const;
  return {
    since, until,
    waiting: { ...base, status, finishedAt: null, waitingSince: since } satisfies WorkItem,
    done: until === null ? null : ({ ...base, status: "done", finishedAt: until, waitingSince: null } satisfies WorkItem),
  };
}));

/** Every department's scripted work at `clock` (ms epoch on the scripted day). Same clock, same array content. */
export function flowItemsAt(clock: number): WorkItem[] {
  const out: WorkItem[] = [];
  for (const sim of SIMS) { const items = simItemsAt(sim, clock); for (let i = 0; i < items.length; i++) out.push(items[i]); }
  for (const w of STUCK) {
    if (clock < w.since) continue;
    if (w.until === null || clock < w.until) out.push(w.waiting);
    else if (w.done && w.until >= clock - DEMO_HISTORY_MS) out.push(w.done);
  }
  return out;
}
