/**
 * DEMO roster. The 14 real digital workers on the AgentOS CI environment (`source: "platform"`), each in
 * several parallel runs (src/demo/instances.ts), and the demo roles built from the platform's skill types
 * (`source: "roster"`, src/demo/rosterRoles.ts; owner decision 2026-11-07). Desks come from the pod
 * formation in src/demo/layout.ts, never typed here.
 *
 * Identity comes from `platformSnapshot.ts` and is DERIVED here, never retyped: name, delegation
 * level, skill types, workflow names (shown as capabilities) and workflow count. `kind` follows the
 * evidence: "ai" only when a skill type runs on a language model (`LLM_SKILL_TYPES`). AI workers use
 * the self-hosted tier (rules P5.1), so no demo worker sends data to an external model and token
 * cost is $0; their cost is infrastructure.
 *
 * Every operating number in `stats` is SIMULATED for 2026-10 and labelled as such wherever it is
 * shown. Task volume ranks with `ciRuns30d` where that is nonzero and total tokens sit in the same
 * order of magnitude as `PLATFORM_CI_TOTALS`. CI success rates are deliberately not used.
 *
 * Internal ids are stable handles from before the real roster: read `name`, not the id.
 * `supervisorId` is illustrative (src/demo/humans.ts): CI data does not establish a real reporting line.
 * Desks form ten team pods with their supervisor (see src/demo/pods.ts): each pod sits inside one department
 * zone, the person at the front and everyone facing the same way, toward the front entrance.
 * The executive zone holds no desks: it is the executive meeting space.
 */
import type { Message } from "@/i18n";
import type { DemoWorker, TokenUsage, Worker, WorkerKind, WorkerStats } from "@/domain/types";
import { ZERO_TOKENS } from "@/domain/types";
import { LLM_SKILL_TYPES, PLATFORM_WORKERS } from "./platformSnapshot";
import { expandInstances, instanceCount, withRunName } from "./instances";
import { memberSeat, POD_SLOTS } from "./layout";
import { castRole } from "./rosterCast";
import { ROSTER_ROLES } from "./rosterRoles";

const PERIOD = { from: "2026-10-01", to: "2026-10-31" };
const SELF_HOSTED_MODEL = "gemma-4-26b";

type SimulatedStats = Omit<WorkerStats, "period" | "provenance" | "tokens" | "workflowsParticipated"> & { tokens?: TokenUsage };
type Casting = Pick<DemoWorker, "id" | "role" | "department" | "skills" | "summary" | "look" | "baseState"> & { supervisorId: string; stats: SimulatedStats };
type Unseated = Omit<DemoWorker, "workstation">;

/**
 * The snapshot cuts long workflow names ("…"). Showing a sentence cut in half reads as a defect, so a
 * cut name shows the part before the cut, up to the last complete clause, and nothing added. The EN
 * says the same. Whole names stay verbatim in both languages: they are the real workflow names.
 */
const CUT_WORKFLOW_NAMES: Record<string, Message> = {
  'Đơn mua bảo hành boltech, hoàn tất trả hàng báo lỗi "Hủy hợp…': { vi: "Đơn mua bảo hành boltech, hoàn tất trả hàng báo lỗi", en: "boltech warranty orders that report an error when a return completes" },
  "[OmniSupport] Lỗi không đồng bộ cmt từ Fb về Omni – Comment…": { vi: "[OmniSupport] Lỗi không đồng bộ cmt từ Fb về Omni", en: "[OmniSupport] Fb comments not syncing to Omni" },
  'Đơn hoàn tất báo "Đơn hàng đã được ghi nhận thanh toán bằng…': { vi: "Đơn hoàn tất báo đơn hàng đã được ghi nhận thanh toán", en: "Completed orders that report the order as already recorded as paid" },
  "Nghiệp vụ đối chiếu tay các file excel: ví dụ C&B_Đối chiếu…": { vi: "Nghiệp vụ đối chiếu tay các file excel: ví dụ C&B", en: "Manual cross-checking of Excel files, for example C&B" },
  "Lỗi giao dịch thu hộ/ thẻ nạp đã thanh toán nhưng chưa trả k…": { vi: "Lỗi giao dịch thu hộ/ thẻ nạp đã thanh toán", en: "Errors on collection and top-up transactions already paid" },
};

/** A real workflow name, or its clean form when the snapshot cut it. Fail-loud on a new cut name. */
function capabilityOf(workflow: string): Message {
  if (!workflow.endsWith("…")) return { vi: workflow, en: workflow };
  const clean = CUT_WORKFLOW_NAMES[workflow];
  if (!clean) throw new Error(`workers: workflow name "${workflow}" is cut; add its clean form to CUT_WORKFLOW_NAMES`);
  return clean;
}

/** One real worker → the domain shape. Fail-loud on a name the snapshot does not hold. */
function cast(name: string, c: Casting): Unseated {
  const real = PLATFORM_WORKERS.find((w) => w.name === name);
  if (!real) throw new Error(`workers: "${name}" is not in the platform snapshot`);
  const kind: WorkerKind = real.skillTypes.some((s) => LLM_SKILL_TYPES.includes(s)) ? "ai" : "automation";
  if (kind === "automation" && c.stats.tokens) throw new Error(`workers: automation worker "${name}" cannot have tokens`);
  if (kind === "ai" && !c.stats.tokens) throw new Error(`workers: AI worker "${name}" needs simulated tokens`);
  const { stats, ...rest } = c;
  return {
    ...rest,
    name: real.name,
    kind,
    delegationLevel: real.delegationLevel,
    skillTypes: [...real.skillTypes],
    capabilities: real.workflows.map(capabilityOf),
    ...(kind === "ai" ? { model: SELF_HOSTED_MODEL } : {}),
    source: "platform",
    stats: { ...stats, tokens: stats.tokens ?? ZERO_TOKENS, period: PERIOD, provenance: "simulated", workflowsParticipated: real.workflowCount },
  };
}

/** The 14 real workers, once each, before parallel runs and desks. */
export const PLATFORM_CAST: readonly Unseated[] = [
  cast("An Điều Phối Ticket AMS", {
    id: "w_coordinator", supervisorId: "h_ams_lead", department: "it_ops",
    role: { vi: "Điều phối ticket AMS", en: "AMS ticket coordinator" },
    summary: { vi: "Điều phối ticket AMS qua 4 quy trình: gắn trường theo dõi và chuyển nhóm dự án, theo dõi SLA, nhắc người phụ trách và phản hồi kết quả cho người yêu cầu.", en: "Coordinates AMS tickets across 4 workflows: tags monitoring fields and routes to the project team, tracks SLA, reminds assignees and replies to requesters." },
    skills: [{ vi: "Chuyển ticket đúng nhóm", en: "Routes tickets to the right team" }, { vi: "Theo dõi SLA, nhắc người phụ trách", en: "Tracks SLA, reminds assignees" }, { vi: "Phản hồi kết quả cho người yêu cầu", en: "Replies to requesters" }],
    look: { skin: "#e8b89a", hair: "#2a1d14", outfit: "#1e2a5a", accent: "#22d3ee", build: "a" },
    baseState: "IDLE",
    stats: { tasksCompleted: 1_840, tasksFailed: 22, avgExecutionMs: 96_000, humanHoursSaved: 148, humanInterventions: 34, approvalsRequested: 64, approvalsCompliant: 64, handoffs: 1_790, tokens: { input: 3_060_000, output: 332_000, cached: 1_290_000 }, infraCostUsd: 186, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 7_400 },
  }),
  cast("An Điều Tra Đơn Hàng Thanh Toán", {
    id: "w_incident", supervisorId: "h_ams_orders", department: "it_ops",
    role: { vi: "Điều tra đơn hàng & thanh toán", en: "Order & payment investigation" },
    summary: { vi: "Điều tra đơn hàng gặp lỗi: đơn hoàn tất nhưng báo lỗi ghi nhận thanh toán, kiểm tra thông tin đơn hàng và việc gửi SMS, ZNS, OTP.", en: "Investigates problem orders: completed orders that report a payment-recording error, order information checks, and SMS, ZNS and OTP delivery." },
    skills: [{ vi: "Điều tra lỗi ghi nhận thanh toán", en: "Investigates payment-recording errors" }, { vi: "Kiểm tra thông tin đơn hàng", en: "Checks order information" }, { vi: "Kiểm tra SMS, ZNS, OTP", en: "Checks SMS, ZNS and OTP" }],
    look: { skin: "#d9a584", hair: "#1b1b1b", outfit: "#243b6b", accent: "#34d399", build: "a", glasses: true },
    baseState: "IDLE",
    stats: { tasksCompleted: 412, tasksFailed: 11, avgExecutionMs: 148_000, humanHoursSaved: 124, humanInterventions: 19, approvalsRequested: 38, approvalsCompliant: 38, handoffs: 398, infraCostUsd: 46, toolCostUsd: 8, platformCostUsd: 60, businessValueUsd: 6_200 },
  }),
  cast("An Truy Vết Thao Tác", {
    id: "w_collector", supervisorId: "h_it_access", department: "it_ops",
    role: { vi: "Truy vết thao tác", en: "Operation tracing" },
    summary: { vi: "Từ một mã đơn hoặc mã giao dịch, tra Log Center để dựng lại các thao tác đã diễn ra.", en: "From an order or transaction code, searches Log Center to reconstruct the operations that took place." },
    skills: [{ vi: "Tra log theo mã đơn", en: "Searches logs by order code" }, { vi: "Tra log theo mã giao dịch", en: "Searches logs by transaction code" }],
    look: { skin: "#c98f6c", hair: "#111111", outfit: "#1f3d33", accent: "#34d399", build: "a" },
    baseState: "IDLE",
    stats: { tasksCompleted: 168, tasksFailed: 4, avgExecutionMs: 41_000, humanHoursSaved: 46, humanInterventions: 6, approvalsRequested: 16, approvalsCompliant: 16, handoffs: 160, infraCostUsd: 38, toolCostUsd: 12, platformCostUsd: 60, businessValueUsd: 2_200 },
  }),
  cast("An Quản Trị Truy Cập Cấu Hình", {
    id: "w_integrator", supervisorId: "h_it_access", department: "it_ops",
    role: { vi: "Quản trị truy cập & cấu hình", en: "Access & configuration admin" },
    summary: { vi: "Xử lý yêu cầu quyền và cấu hình: đổi khu vực, phân quyền nhãn để nhà cung cấp thấy PO, phân quyền Confluence, Jira và tailieu. Có bước duyệt trước khi thay đổi.", en: "Handles access and configuration requests: region changes, label permissions so suppliers can see POs, and Confluence, Jira and tailieu permissions. Changes wait for approval." },
    skills: [{ vi: "Thay đổi khu vực", en: "Changes regions" }, { vi: "Phân quyền nhãn cho nhà cung cấp", en: "Grants supplier label permissions" }, { vi: "Phân quyền công cụ nội bộ", en: "Grants internal tool permissions" }],
    look: { skin: "#e3b48e", hair: "#3b2a1a", outfit: "#2b4a3f", accent: "#34d399", build: "a" },
    baseState: "IDLE",
    stats: { tasksCompleted: 236, tasksFailed: 5, avgExecutionMs: 62_000, humanHoursSaved: 52, humanInterventions: 12, approvalsRequested: 236, approvalsCompliant: 236, handoffs: 228, infraCostUsd: 30, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 2_600 },
  }),
  cast("An Dữ Liệu Tuyển Dụng TA", {
    id: "w_sentinel", supervisorId: "h_hr_director", department: "hr",
    role: { vi: "Dữ liệu tuyển dụng (TA)", en: "Recruitment data (TA)" },
    summary: { vi: "Lập báo cáo headcount khối BO và cảnh báo SLA tuyển dụng, có bước duyệt trước khi gửi. Trong bản DEMO, nhân viên này được đặt ngoại tuyến để cho thấy trạng thái đó.", en: "Prepares back-office headcount reports and recruitment SLA alerts, with an approval step before sending. In this DEMO the worker is set offline to illustrate that state." },
    skills: [{ vi: "Báo cáo headcount BO", en: "Back-office headcount reports" }, { vi: "Cảnh báo SLA tuyển dụng", en: "Recruitment SLA alerts" }],
    look: { skin: "#d4a07a", hair: "#2b2b2b", outfit: "#1c3a36", accent: "#34d399", build: "a" },
    baseState: "OFFLINE",
    stats: { tasksCompleted: 52, tasksFailed: 2, avgExecutionMs: 132_000, humanHoursSaved: 34, humanInterventions: 3, approvalsRequested: 52, approvalsCompliant: 52, handoffs: 48, infraCostUsd: 14, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 1_500 },
  }),
  cast("An Phân Tích Nhân Sự HRBP", {
    id: "w_hrbp", supervisorId: "h_hr_director", department: "hr",
    role: { vi: "Phân tích nhân sự (HRBP)", en: "HR analytics (HRBP)" },
    summary: { vi: "Lập báo cáo luân chuyển và nghỉ việc của khối Dược, nêu điểm bất thường để HRBP xem xét.", en: "Prepares pharmacy-division transfer and resignation reports and flags anomalies for HRBP review." },
    skills: [{ vi: "Báo cáo luân chuyển khối Dược", en: "Pharmacy transfer reports" }, { vi: "Báo cáo nghỉ việc khối Dược", en: "Pharmacy resignation reports" }],
    look: { skin: "#e6b795", hair: "#2e1f16", outfit: "#2a4038", accent: "#34d399", build: "b" },
    baseState: "IDLE",
    stats: { tasksCompleted: 44, tasksFailed: 1, avgExecutionMs: 166_000, humanHoursSaved: 30, humanInterventions: 2, approvalsRequested: 8, approvalsCompliant: 8, handoffs: 40, infraCostUsd: 12, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 1_200 },
  }),
  cast("An Xuất Dữ Liệu", {
    id: "w_export", supervisorId: "h_ops_director", department: "business_ops",
    role: { vi: "Xuất dữ liệu", en: "Data export" },
    summary: { vi: "Hỗ trợ xuất dữ liệu của chuỗi ICT theo yêu cầu, chỉ thực hiện sau khi được duyệt.", en: "Exports ICT-chain data on request, and only after approval." },
    skills: [{ vi: "Xuất dữ liệu chuỗi ICT", en: "Exports ICT-chain data" }, { vi: "Trình duyệt trước khi xuất", en: "Asks for approval before exporting" }],
    look: { skin: "#d6a681", hair: "#191412", outfit: "#264236", accent: "#34d399", build: "a" },
    baseState: "IDLE",
    stats: { tasksCompleted: 88, tasksFailed: 2, avgExecutionMs: 58_000, humanHoursSaved: 26, humanInterventions: 4, approvalsRequested: 88, approvalsCompliant: 88, handoffs: 84, infraCostUsd: 16, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 1_100 },
  }),
  cast("An Đối Soát Tài Chính", {
    id: "w_invoice", supervisorId: "h_cfo", department: "finance",
    role: { vi: "Đối soát giao dịch tài chính", en: "Financial transaction reconciliation" },
    summary: { vi: "Tìm giao dịch thu hộ và thẻ nạp đã thanh toán nhưng chưa hoàn tất để xử lý tiếp. Chỉ đọc và phát hiện, không tự sửa dữ liệu.", en: "Finds collection and top-up transactions that were paid but not completed, for follow-up. It only reads and detects; it does not change data." },
    skills: [{ vi: "Phát hiện giao dịch thu hộ lỗi", en: "Detects failed collections" }, { vi: "Phát hiện giao dịch thẻ nạp lỗi", en: "Detects failed top-ups" }],
    look: { skin: "#f0c7a6", hair: "#1a1410", outfit: "#2d4a2f", accent: "#34d399", build: "b" },
    baseState: "IDLE",
    stats: { tasksCompleted: 132, tasksFailed: 3, avgExecutionMs: 54_000, humanHoursSaved: 60, humanInterventions: 5, approvalsRequested: 0, approvalsCompliant: 0, handoffs: 126, infraCostUsd: 26, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 4_800 },
  }),
  cast("An Kiểm Soát Dữ Liệu Tiền Lương", {
    id: "w_business", supervisorId: "h_cfo", department: "finance",
    role: { vi: "Kiểm soát dữ liệu tiền lương", en: "Payroll data control" },
    summary: { vi: "Thay việc đối chiếu tay các file Excel, ví dụ của C&B: nhận file tải lên, so khớp, nêu chênh lệch và trình duyệt.", en: "Replaces manual cross-checking of Excel files, for example from C&B: takes uploaded files, matches them, reports differences and submits for approval." },
    skills: [{ vi: "Đối chiếu file Excel", en: "Cross-checks Excel files" }, { vi: "Phát hiện chênh lệch dữ liệu", en: "Detects data differences" }, { vi: "Báo cáo chênh lệch", en: "Reports differences" }],
    look: { skin: "#e9bb9d", hair: "#2c1a10", outfit: "#4a2c6b", accent: "#34d399", build: "b" },
    baseState: "IDLE",
    stats: { tasksCompleted: 74, tasksFailed: 1, avgExecutionMs: 124_000, humanHoursSaved: 86, humanInterventions: 7, approvalsRequested: 18, approvalsCompliant: 18, handoffs: 70, infraCostUsd: 22, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 3_900 },
  }),
  cast("An Hỗ Trợ CBNV", {
    id: "w_reporting", supervisorId: "h_hr_director", department: "hr",
    role: { vi: "Hỗ trợ cán bộ nhân viên", en: "Employee support" },
    summary: { vi: "Hỗ trợ cán bộ nhân viên qua 2 quy trình: gửi thông báo EHO trên mRSA và FPT Chat, và xử lý thông tin Fsmall.", en: "Supports employees through 2 workflows: EHO notifications on mRSA and FPT Chat, and Fsmall information." },
    skills: [{ vi: "Gửi thông báo EHO", en: "Sends EHO notifications" }, { vi: "Xử lý thông tin Fsmall", en: "Handles Fsmall information" }],
    look: { skin: "#f2cdb0", hair: "#3a2416", outfit: "#5a3a1e", accent: "#22d3ee", build: "b" },
    baseState: "IDLE",
    stats: { tasksCompleted: 148, tasksFailed: 4, avgExecutionMs: 88_000, humanHoursSaved: 38, humanInterventions: 9, approvalsRequested: 148, approvalsCompliant: 148, handoffs: 140, tokens: { input: 310_000, output: 39_000, cached: 96_000 }, infraCostUsd: 28, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 1_900 },
  }),
  cast("An Sàng Lọc Ứng Viên", {
    id: "w_marketing", supervisorId: "h_hr_director", department: "hr",
    role: { vi: "Sàng lọc ứng viên", en: "Candidate screening" },
    summary: { vi: "Đọc hồ sơ ứng viên, gồm cả hình ảnh, sàng lọc CV và trình kết quả để người phụ trách duyệt.", en: "Reads candidate files, images included, screens CVs and submits the result for approval by the person responsible." },
    skills: [{ vi: "Xử lý hình ảnh hồ sơ", en: "Processes file images" }, { vi: "Sàng lọc CV", en: "Screens CVs" }, { vi: "Báo cáo kết quả sàng lọc", en: "Reports screening results" }],
    look: { skin: "#d8a27f", hair: "#201612", outfit: "#6b2d4e", accent: "#f472b6", build: "a" },
    baseState: "IDLE",
    stats: { tasksCompleted: 186, tasksFailed: 6, avgExecutionMs: 204_000, humanHoursSaved: 112, humanInterventions: 14, approvalsRequested: 186, approvalsCompliant: 186, handoffs: 178, tokens: { input: 640_000, output: 76_000, cached: 180_000 }, infraCostUsd: 52, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 5_200 },
  }),
  cast("An Kiểm Tra KênhTíchHợp", {
    id: "w_docgen", supervisorId: "h_ops_director", department: "business_ops",
    role: { vi: "Kiểm tra kênh tích hợp", en: "Integration channel checks" },
    summary: { vi: "Kiểm tra lỗi giữa các kênh tích hợp qua 7 quy trình, ví dụ trạng thái đơn lệch giữa RSA và POS, đơn bảo hành báo lỗi khi trả hàng, bình luận từ Fb không về Omni.", en: "Checks errors between integrated channels across 7 workflows, for example order status mismatches between RSA and POS, warranty orders failing on return, and Fb comments not reaching Omni." },
    skills: [{ vi: "Đối chiếu trạng thái RSA và POS", en: "Compares RSA and POS status" }, { vi: "Kiểm tra đơn bảo hành, trả hàng", en: "Checks warranty and return orders" }, { vi: "Kiểm tra đồng bộ về Omni", en: "Checks syncing to Omni" }],
    look: { skin: "#f1c9a8", hair: "#1b120c", outfit: "#7a4a1c", accent: "#34d399", build: "b" },
    baseState: "IDLE",
    stats: { tasksCompleted: 204, tasksFailed: 9, avgExecutionMs: 78_000, humanHoursSaved: 64, humanInterventions: 8, approvalsRequested: 21, approvalsCompliant: 21, handoffs: 196, infraCostUsd: 34, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 3_400 },
  }),
  cast("An QHLĐ Hợp Đồng Đánh Giá", {
    id: "w_legal", supervisorId: "h_labour", department: "legal",
    role: { vi: "Hợp đồng & pháp lý lao động", en: "Labour contracts & relations" },
    summary: { vi: "Chạy hợp đồng thử việc và hợp đồng lao động với cán bộ nhân viên, có bước duyệt trước khi thực hiện.", en: "Runs probation and labour contracts with employees, with an approval step before anything is carried out." },
    skills: [{ vi: "Chạy hợp đồng thử việc", en: "Runs probation contracts" }, { vi: "Chạy hợp đồng lao động", en: "Runs labour contracts" }],
    look: { skin: "#deb08c", hair: "#231914", outfit: "#2f3b5c", accent: "#34d399", build: "a", glasses: true },
    baseState: "IDLE",
    stats: { tasksCompleted: 96, tasksFailed: 2, avgExecutionMs: 142_000, humanHoursSaved: 72, humanInterventions: 6, approvalsRequested: 96, approvalsCompliant: 96, handoffs: 90, infraCostUsd: 24, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 3_600 },
  }),
  cast("An Xử Lý BHXH", {
    id: "w_reviewer", supervisorId: "h_labour", department: "legal",
    role: { vi: "Xử lý chế độ BHXH", en: "Social insurance claims" },
    summary: { vi: "Kiểm tra và xử lý ticket chế độ BHXH: đọc hồ sơ, đối chiếu dữ liệu, trình duyệt rồi cập nhật kết quả.", en: "Checks and handles social insurance (BHXH) tickets: reads the file, cross-checks data, submits for approval, then records the result." },
    skills: [{ vi: "Đọc hồ sơ chế độ BHXH", en: "Reads BHXH claim files" }, { vi: "Đối chiếu dữ liệu", en: "Cross-checks data" }, { vi: "Xử lý ticket BHXH", en: "Handles BHXH tickets" }],
    look: { skin: "#f3d2b8", hair: "#2a1b12", outfit: "#3a4b7a", accent: "#93a4d4", build: "b" },
    baseState: "IDLE",
    stats: { tasksCompleted: 58, tasksFailed: 2, avgExecutionMs: 318_000, humanHoursSaved: 58, humanInterventions: 8, approvalsRequested: 58, approvalsCompliant: 58, handoffs: 54, tokens: { input: 412_000, output: 44_000, cached: 120_000 }, infraCostUsd: 34, toolCostUsd: 0, platformCostUsd: 60, businessValueUsd: 3_100 },
  }),
];

const MAX_CI_RUNS = Math.max(...PLATFORM_WORKERS.map((p) => p.ciRuns30d));
const runsOf = (w: Unseated) => PLATFORM_WORKERS.find((p) => p.name === w.name)?.ciRuns30d ?? 0;

/** Seats a roster pod by pod, in the order of `POD_SLOTS`, each member where the formation puts it. Fail-loud on a worker with no pod. */
function seat(workers: readonly Unseated[]): DemoWorker[] {
  const seats = new Map<string, Worker["workstation"]>();
  for (const s of POD_SLOTS) {
    const team = workers.filter((w) => w.supervisorId === s.headId);
    team.forEach((w, i) => seats.set(w.id, memberSeat(s.headId, i, team.length)));
  }
  return workers.map((w) => {
    const ws = seats.get(w.id);
    if (!ws) throw new Error(`workers: "${w.id}" is led by "${w.supervisorId}", who has no pod`);
    return { ...w, workstation: ws };
  });
}

/** Every run of each real worker, in casting order (src/demo/instances.ts). */
const PLATFORM_RUNS = PLATFORM_CAST.map((w) => expandInstances(w, instanceCount(runsOf(w), MAX_CI_RUNS, w.baseState === "OFFLINE")));

/**
 * Order: the 14 real workers first (their first run, in casting order, so index-based lookups that predate
 * Stage 5 still find them), then their other runs, then the demo roles. Names get their run suffix last,
 * after every spread (src/demo/instances.ts `withRunName`).
 */
export const DEMO_WORKERS: DemoWorker[] = seat([
  ...PLATFORM_RUNS.map((runs) => runs[0]),
  ...PLATFORM_RUNS.flatMap((runs) => runs.slice(1)),
  ...ROSTER_ROLES.map(castRole),
]).map(withRunName);

export const DEMO_WORKER_BY_ID: Record<string, Worker> = Object.fromEntries(DEMO_WORKERS.map((w) => [w.id, w]));
