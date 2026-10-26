/**
 * Chiếu bản nháp của phiên dạy sang thứ người dùng đọc được — **thuần**, không
 * I/O, nên test được bằng dữ liệu cố định và không lệch giữa các bề mặt.
 *
 * Hai luật nghiệp vụ nằm ở đây (không rải ra component):
 *   • **Các bước** lấy từ `team_proposal.skills` (thẻ kỹ năng đã dựng). Bản nháp
 *     cũ chỉ còn `current_graph` thì vẫn hiện được số bước — thiếu tên thì nói
 *     thẳng "chưa đặt tên", KHÔNG bịa tên.
 *   • **Sẵn sàng kích hoạt** = có ít nhất một bước VÀ lần chạy thử gần nhất đạt.
 *     `publish_gate_enabled` của phiên quyết định "đạt" là `real_pass` (chạy thật)
 *     hay chỉ cần không có bước nào lỗi — đọc đúng cờ của server để cổng ở FE và
 *     cổng ở backend không nói hai điều khác nhau.
 *
 * Nhãn hiển thị tiếng Việt, định danh tiếng Anh (rules §13.1).
 */
import type { TeachDraft, TeachRuleQuestion, TeachSkillCard, TeachTrialVerdict } from "@/lib/teachApi";
import { isDeviceOp } from "@/components/teach/teachDeviceModel";
import { type TeachTrialOutputView, trialOutputView } from "@/components/teach/teachTrialOutputModel";
import {
  dryRunView, elementQuestions, graphNode, graphNodeIds, isPendingNode, pendingNodes, pendingQuestions,
  pendingSkillType, pendingView, type TeachDryRunView, type TeachPendingView,
} from "@/components/teach/teachPendingModel";

/** Một bước của quy trình, đã sẵn sàng để render. */
export interface TeachStepView {
  id: string;
  /** Tên hiển thị; rỗng ⇒ component hiện "Bước chưa đặt tên". */
  name: string;
  /** Việc của bước, một câu. */
  mission: string;
  /** Nhãn tiếng Việt của loại việc. */
  kindLabel: string;
  /** Nguồn dữ liệu bước này đọc (nếu biết). */
  sources: string[];
  /**
   * Hệ thống công ty bước này đọc/ghi qua công cụ MCP (spec mcp-enablement R-4) — field
   * NGHIỆP VỤ, không phải trình sửa thao tác (§3.5): đổi công cụ thì nói với trợ lý,
   * bản nháp đổi trên server rồi `HYDRATE` nạp lại. `null` = bước không gọi hệ thống.
   */
  system: TeachStepSystem | null;
  /**
   * Bước lặp (node `type: "map"`): các bước chạy BÊN TRONG nó, một lần cho mỗi dòng của danh
   * sách tham số. Thân bước KHÔNG là bước cấp trên riêng (S2-H: đếm bước = bước cấp trên).
   */
  body?: TeachStepView[];
  /** Phiên v2 (teach-compose-v2 D-6): bước CHỜ — chưa dựng được, giữ đúng chỗ trong luồng. */
  pending?: TeachPendingView;
  /** Câu hỏi gắn với phần tử của bước này (R-9) — trả lời trong hội thoại, không qua editor. */
  questions?: string[];
  /** Kết quả chạy khô trên file mẫu (D-7). */
  dryRun?: TeachDryRunView;
}

/** Công cụ hệ thống của một bước, đã sẵn sàng để hiển thị. */
export interface TeachStepSystem {
  /** Tên trong danh mục, `mcp:<server>.<tool>`. */
  tool: string;
  /** "inside · leave_balance" — tên đọc được, không có tiền tố kỹ thuật. */
  label: string;
  effects: "read" | "write";
  /** "Chỉ đọc" | "Ghi — cần duyệt trước". */
  effectsLabel: string;
}

/** Nhãn tiếng Việt cho loại kỹ năng (không dùng từ kỹ thuật ở bề mặt người dùng). */
const KIND_LABELS: Record<string, string> = {
  fetch: "Lấy dữ liệu",
  upload: "Nhận file",
  api: "Gọi hệ thống",
  transform: "Xử lý dữ liệu",
  reconcile: "Đối soát",
  report: "Lập báo cáo",
  approval: "Chờ duyệt",
  notify: "Thông báo",
  db_insert: "Ghi vào hệ thống",
  action: "Ghi vào hệ thống",
  map: "Chạy lặp",
};

export function stepKindLabel(skillType: string | undefined): string {
  if (!skillType) return "Việc khác";
  return KIND_LABELS[skillType] ?? "Việc khác";
}

const MCP_TOOL = /^mcp:([a-z][a-z0-9-]*)\.([A-Za-z0-9][A-Za-z0-9_.-]*)$/;

/** Công cụ hệ thống của thẻ; tên lạ ⇒ `null` (không hiện chuỗi chưa kiểm). */
export function stepSystem(card: TeachSkillCard): TeachStepSystem | null {
  const tool = card.config_draft?.tool ?? "";
  const match = MCP_TOOL.exec(tool);
  if (!match) return null;
  // Không rõ đọc/ghi ⇒ coi là GHI (cùng chiều an toàn với backend: nhãn lạ = ghi).
  const effects = card.config_draft?.tool_effects === "read" ? "read" : "write";
  return {
    tool,
    label: `${match[1]} · ${match[2]}`,
    effects,
    effectsLabel: effects === "read" ? "Chỉ đọc" : "Ghi — cần duyệt trước",
  };
}

function stepFromCard(card: TeachSkillCard): TeachStepView {
  return {
    id: card.id,
    name: (card.name ?? "").trim(),
    mission: (card.mission ?? "").trim(),
    kindLabel: stepKindLabel(card.skill_type),
    sources: Array.isArray(card.sources) ? card.sources.filter(Boolean) : [],
    system: stepSystem(card),
  };
}

type GraphNode = NonNullable<NonNullable<TeachDraft["current_graph"]>["nodes"]>[number];

function mapStepView(node: GraphNode, body: TeachStepView[]): TeachStepView {
  return {
    id: node.id,
    name: (node.data?.label ?? "").trim() || "Lặp theo danh sách",
    mission: "Chạy bước bên trong một lần cho mỗi dòng của danh sách tham số.",
    kindLabel: stepKindLabel("map"),
    sources: [],
    system: null,
    body,
  };
}

/**
 * Lồng thân bước lặp vào node map: ở chỗ thân bước đứng, hiện node map chứa nó (S2-H — thân
 * bước vẫn có trong `nodes`/thẻ nhưng chạy BÊN TRONG map). `idsOf` = các mã có thể trỏ tới thẻ.
 */
function nestMapBodies(
  steps: { view: TeachStepView; ids: string[] }[], draft: TeachDraft,
): TeachStepView[] {
  const maps = (draft.current_graph?.nodes ?? []).filter((node) => node.type === "map" && node.data?.body);
  const out: TeachStepView[] = [];
  const hasBody = (map: GraphNode) => steps.some((step) => step.ids.includes(String(map.data?.body)));
  for (const step of steps) {
    const self = maps.find((map) => map.id === step.view.id);
    if (self) { // node map tự nó: hiện ở chỗ thân bước; thân không tìm thấy ⇒ vẫn hiện map (không giấu)
      if (!hasBody(self)) out.push(mapStepView(self, []));
      continue;
    }
    const map = maps.find((node) => step.ids.includes(String(node.data?.body)));
    out.push(map ? mapStepView(map, [step.view]) : step.view);
  }
  return out;
}

type StepEntry = { view: TeachStepView; ids: string[] };

function pendingStepView(node: GraphNode): TeachStepView {
  return {
    id: node.id, name: "", mission: "", kindLabel: stepKindLabel(pendingSkillType(node)),
    sources: [], system: null, pending: pendingView(node),
  };
}

/**
 * Phiên v2 (D-6 · D-7 · R-9): gắn chạy khô + câu hỏi của phần tử vào bước, và chèn node CHỜ
 * (không có thẻ kỹ năng) vào ĐÚNG chỗ của nó theo thứ tự `current_graph` — sau bước đứng ngay
 * trước nó trong sơ đồ. Phiên v1 (không có node chờ / chạy khô / câu hỏi gắn phần tử) không đổi.
 */
function withComposeV2(steps: StepEntry[], draft: TeachDraft): StepEntry[] {
  const decorate = (entry: StepEntry): StepEntry => {
    const node = entry.ids.map((id) => graphNode(draft, id)).find(Boolean);
    const dryRun = dryRunView(node);
    const questions = node ? elementQuestions(draft, node.id) : [];
    if (!dryRun && questions.length === 0) return entry;
    return { ...entry, view: { ...entry.view, ...(dryRun ? { dryRun } : {}), ...(questions.length ? { questions } : {}) } };
  };
  const out = steps.map(decorate);
  let after = -1;
  for (const node of draft.current_graph?.nodes ?? []) {
    if (isPendingNode(node)) {
      if (out.some((entry) => entry.ids.includes(node.id))) continue;
      const view = { ...pendingStepView(node), questions: elementQuestions(draft, node.id) };
      out.splice(after + 1, 0, { view, ids: [node.id] });
      after += 1;
      continue;
    }
    const at = out.findIndex((entry) => entry.ids.includes(node.id));
    if (at >= 0) after = at;
  }
  return out;
}

/** Các bước cấp trên của bản nháp, theo đúng thứ tự server trả về (thân bước lặp nằm trong map). */
export function draftSteps(draft: TeachDraft | null): TeachStepView[] {
  if (!draft) return [];
  const cards = draft.team_proposal?.skills;
  if (Array.isArray(cards) && cards.length > 0) {
    return nestMapBodies(withComposeV2(cards.map((card) => ({
      view: stepFromCard(card),
      ids: [card.id, card.skill_spec?.skill_id ?? "", card.config_draft?.step_key ?? ""].filter(Boolean),
    })), draft), draft);
  }
  // Bản nháp cũ: chỉ có sơ đồ, chưa có thẻ kỹ năng → vẫn hiện số bước, không bịa tên.
  const nodes = draft.current_graph?.nodes;
  if (!Array.isArray(nodes)) return [];
  return nestMapBodies(withComposeV2(nodes.filter((node) => !isPendingNode(node)).map((node) => ({
    view: { id: node.id, name: "", mission: "", kindLabel: stepKindLabel(node.type), sources: [], system: null },
    ids: [node.id],
  })), draft), draft);
}

/** Những gì hệ thống đã hiểu — để người dùng sửa bằng lời nếu sai. */
export interface TeachUnderstandingView {
  summary: string;
  dataSources: { name: string; description: string }[];
  /** Câu người dạy PHẢI trả lời: câu bộ dựng đội hỏi lại vì một bước chưa dựng được (R-9). */
  openQuestions: string[];
  /** Ghi chú không chặn: câu hỏi thêm của bước phân tích (`clarification_needed`) và
   * `rule_questions` với `blocking: false` (teach-unpivot-honest-build R-2). */
  notes: string[];
  rules: string[];
  approvals: string[];
}

/**
 * `team_proposal.rule_questions` → câu hỏi (chặn) / ghi chú (`blocking: false`), không trùng.
 * Câu gắn với một phần tử CÓ trong sơ đồ (`element_id`, R-9) hiện trên chính bước đó, không lặp ở đây.
 */
function proposalQuestions(draft: TeachDraft | null, blocking: boolean): string[] {
  const onStep = graphNodeIds(draft);
  return (draft?.team_proposal?.rule_questions ?? [])
    .filter((item) => (item?.blocking === false) !== blocking)
    .filter((item) => !(item?.element_id && onStep.has(item.element_id)))
    .map((item) => (item?.question ?? "").trim())
    .filter((text) => text !== "");
}

/**
 * Câu hỏi quy tắc còn CHỜ người dạy (R-10, review REV3-7): quy tắc bị giữ lại để hỏi là một
 * bước CHƯA dựng, nên chưa được kích hoạt. Không tính: ghi chú (`blocking: false` — bước đã
 * dựng) và câu hỏi danh sách của bước lặp (`map_step_id` — danh sách nhập ở form kích hoạt).
 * Node CHỜ của phiên v2 LUÔN là câu hỏi mở (D-6), kể cả khi server không kèm `rule_questions`.
 * Cùng luật với cổng server `_teams_contract.open_rule_questions`.
 */
export function openRuleQuestions(draft: TeachDraft | null): TeachRuleQuestion[] {
  const held = (draft?.team_proposal?.rule_questions ?? [])
    .filter((item) => item && item.blocking !== false && !item.map_step_id);
  return [...held, ...pendingQuestions(draft, held)];
}

export function draftUnderstanding(draft: TeachDraft | null): TeachUnderstandingView {
  const analysis = draft?.analysis ?? null;
  // R-2 (teach-unpivot-honest-build): chỉ câu hỏi CHẶN của bộ dựng đội là câu hỏi; câu hỏi
  // thêm của bước phân tích (`clarification_needed`) không gắn với bước nào chưa dựng nên
  // là ghi chú — cùng luật với Cowork `teachDraftModel.draftUnderstanding`. Một câu có ở cả
  // hai nguồn hiện MỘT lần, dưới dạng câu hỏi.
  const openQuestions = [...new Set(proposalQuestions(draft, true))];
  const asked = new Set(openQuestions);
  const clarifications = (analysis?.clarification_needed ?? [])
    .map((text) => (typeof text === "string" ? text.trim() : ""))
    .filter((text) => text !== "" && !asked.has(text));
  return {
    summary: (analysis?.summary ?? "").trim(),
    dataSources: (analysis?.data_sources ?? [])
      .map((source) => ({
        name: (source?.name ?? "").trim(),
        description: (source?.description ?? "").trim(),
      }))
      .filter((source) => source.name !== "" || source.description !== ""),
    openQuestions,
    notes: [...new Set([...clarifications, ...proposalQuestions(draft, false)])],
    rules: (analysis?.business_rules ?? [])
      .map((rule) => [rule?.condition, rule?.action].filter(Boolean).join(" → "))
      .filter((text) => text !== ""),
    approvals: (analysis?.human_gates ?? [])
      .map((gate) => [gate?.role, gate?.required_action].filter(Boolean).join(": "))
      .filter((text) => text !== ""),
  };
}

/** Phán quyết chạy thử đã chuẩn hoá cho hiển thị. */
export interface TeachTrialView {
  /** `pass` | `error` | `simulated` | `partial` | `not_ready` | `` (chưa chạy). */
  status: string;
  label: string;
  rows: TeachTrialRowView[];
  blocking: string[];
  /** Lần chạy này là chạy thật (đủ điều kiện kích hoạt khi cổng xuất bản bật). */
  realPass: boolean;
  /** So cột đầu ra với đầu ra mong muốn (R-4) — `null` khi BE không gửi. */
  output: TeachTrialOutputView | null;
}

/** Một dòng kết quả của bước, đã chuẩn hoá + có nhãn tiếng Việt. */
export interface TeachTrialRowView {
  id: string;
  name: string;
  /** `pass` | `error` | `warning` | `skipped` | `simulated` | `unknown`. */
  status: string;
  statusLabel: string;
  note: string;
  /** Chạy trên đầu vào của một bước đang chờ (D-6) — kết quả chưa phản ánh bước đó. */
  upstreamPending?: boolean;
}

const TRIAL_LABELS: Record<string, string> = {
  pass: "Chạy thử đạt",
  error: "Chạy thử có bước lỗi",
  simulated: "Chạy thử chưa dùng dữ liệu thật",
  partial: "Chạy thử chưa trọn vẹn",
  not_ready: "Chưa đủ điều kiện chạy thử",
};

/**
 * Từ vựng `status` của MỖI BƯỚC do BE phát (`trial_runner` `pass|error|warning`,
 * `trial_activity` `simulated`, `trial_inputs._SKIPPED` = `skipped`, rollup dùng `fail`).
 * `fail` → `error` như ở mức phán quyết; trạng thái lạ → `unknown` để nói "chưa rõ" chứ
 * KHÔNG mượn nhãn của trạng thái khác. Trước đây mọi thứ không-phải-pass/error đều hiện
 * "Chưa dùng dữ liệu thật", nên một bước THẤT BẠI hay BỊ BỎ trông như chỉ là mô phỏng.
 */
const ROW_STATUS_LABELS: Record<string, string> = {
  pass: "Đạt",
  error: "Lỗi",
  warning: "Cảnh báo",
  skipped: "Chưa chạy",
  simulated: "Chưa dùng dữ liệu thật",
  unknown: "Chưa rõ",
};

export function trialRowStatus(raw: string | undefined): string {
  const status = String(raw ?? "");
  if (status === "fail") return "error";
  return status in ROW_STATUS_LABELS && status !== "unknown" ? status : "unknown";
}

export function trialRowLabel(status: string): string {
  return ROW_STATUS_LABELS[status] ?? ROW_STATUS_LABELS.unknown;
}

/**
 * Từ vựng `overall_status` của BE (`trial_verdict._gate_status` + `routes_teams_trial`):
 * `pass | fail | simulated | partial | not_ready`. BE nói `fail`, không nói `error` —
 * thiếu ánh xạ này thì một lần chạy thử CÓ BƯỚC LỖI hiện "Đã chạy thử" và readiness coi
 * như đạt (lỗi biên FE↔BE, E2E 2026-10-18). Chuẩn hoá về MỘT chỗ, mọi nơi đọc qua đây.
 */
export function trialStatus(verdict: TeachTrialVerdict): string {
  if (verdict.not_ready) return "not_ready";
  const raw = String(verdict.overall_status ?? "");
  return raw === "fail" ? "error" : raw;
}

export function trialView(verdict: TeachTrialVerdict | null): TeachTrialView | null {
  if (!verdict) return null;
  const status = trialStatus(verdict);
  return {
    status,
    label: TRIAL_LABELS[status] ?? "Đã chạy thử",
    rows: (verdict.results ?? []).map((row) => {
      const rowStatus = trialRowStatus(row.status);
      return {
        id: row.skill_id,
        name: row.skill_name || row.skill_id,
        status: rowStatus,
        statusLabel: trialRowLabel(rowStatus),
        note: (row.error || row.output_summary || "").trim(),
        ...(row.upstream_pending ? { upstreamPending: true } : {}),
      };
    }),
    blocking: (verdict.blocking ?? [])
      .map((issue) => (issue?.message ?? "").trim())
      .filter((text) => text !== ""),
    realPass: Boolean(verdict.real_pass),
    output: trialOutputView(verdict),
  };
}

/**
 * Cổng node máy (R-10): mỗi bước làm trên máy phải có bằng chứng = lần "Chạy thử bước
 * này" ĐẠT còn hiệu lực, do SERVER gắn vào dòng chạy thử của bước (`device_evidence`,
 * `trial_device_evidence.py`). Không có dòng / không có bằng chứng ⇒ coi là CHƯA chạy thử
 * (fail-closed — không suy "chắc đã thử"). Trả lý do cho bước đầu tiên chưa đạt, `""` = đủ.
 */
export function deviceEvidenceProblem(draft: TeachDraft, trial: TeachTrialVerdict): string {
  const rows = trial.results ?? [];
  for (const card of draft.team_proposal?.skills ?? []) {
    if (!(card.skill_spec?.operations ?? []).some(isDeviceOp)) continue;
    const ids = [card.id, card.skill_spec?.skill_id].filter(Boolean);
    const status = rows.find((row) => ids.includes(row.skill_id))?.device_evidence?.status;
    if (status === "pass") continue;
    const name = (card.name ?? "").trim() || "làm trên máy";
    return status === "stale"
      ? `Bước “${name}” đã đổi sau lần chạy thử — bấm “Chạy thử bước này” rồi chạy thử lại quy trình.`
      : `Bước “${name}” chưa chạy thử — bấm “Chạy thử bước này” trên máy, rồi chạy thử lại quy trình.`;
  }
  return "";
}

export interface TeachReadiness {
  ready: boolean;
  /** Lý do chưa kích hoạt được — hiện ngay cạnh nút, không để người dùng đoán. */
  reason: string;
}

/**
 * Trạng thái chạy thử MỞ được cổng kích hoạt — **allow-list**, không phải deny-list.
 * BE thêm một trạng thái mới (hoặc trả thiếu `overall_status`) thì FE phải nói "chưa đọc
 * được", KHÔNG được mặc định cho qua: mặc định-cho-qua chính là lỗi G-9 (BE nói `fail`,
 * FE chỉ biết `error` ⇒ coi như đạt).
 */
const ACTIVATABLE_TRIAL_STATUS = new Set(["pass", "simulated"]);

/** Lý do chưa kích hoạt được, theo trạng thái BE đã biết. */
const TRIAL_BLOCK_REASONS: Record<string, string> = {
  not_ready: "Lần chạy thử gần nhất báo chưa đủ điều kiện — xem chi tiết bên dưới.",
  error: "Lần chạy thử gần nhất có bước lỗi — sửa rồi chạy lại.",
  partial: "Lần chạy thử gần nhất có bước chưa chạy được — xem chi tiết bên dưới.",
};

/**
 * Có được kích hoạt chưa. Cố ý KHÔNG tự suy "chắc là xanh": chưa chạy thử thì
 * chưa sẵn sàng, bản nháp đổi sau khi chạy thử thì phải chạy lại.
 */
export function activationReadiness(input: {
  draft: TeachDraft | null;
  trial: TeachTrialVerdict | null;
  trialStale: boolean;
}): TeachReadiness {
  const { draft, trial, trialStale } = input;
  if (!draft) return { ready: false, reason: "Hãy mô tả việc cần làm để bắt đầu." };
  if (draftSteps(draft).length === 0) {
    return { ready: false, reason: "Chưa có bước nào — hãy mô tả thêm để hệ thống dựng các bước." };
  }
  const waiting = pendingNodes(draft).length;
  if (waiting > 0) {
    return { ready: false, reason: `Còn ${waiting} bước đang chờ bạn trả lời — trả lời câu hỏi trong hội thoại rồi mới kích hoạt được.` };
  }
  const held = openRuleQuestions(draft).length;
  if (held > 0) return { ready: false, reason: `Còn ${held} câu hỏi về quy tắc chưa trả lời.` };
  if (!trial) return { ready: false, reason: "Hãy chạy thử một lần trước khi kích hoạt." };
  if (trialStale) return { ready: false, reason: "Bản nháp vừa thay đổi — hãy chạy thử lại." };
  const status = trialStatus(trial);
  if (!ACTIVATABLE_TRIAL_STATUS.has(status)) {
    return {
      ready: false,
      reason: TRIAL_BLOCK_REASONS[status]
        ?? "Chưa đọc được kết quả lần chạy thử gần nhất — hãy chạy thử lại.",
    };
  }
  const deviceProblem = deviceEvidenceProblem(draft, trial);
  if (deviceProblem) return { ready: false, reason: deviceProblem };
  if (draft.publish_gate_enabled && !trial.real_pass) {
    return { ready: false, reason: "Cần một lần chạy thử THẬT đạt yêu cầu trước khi kích hoạt." };
  }
  if (status === "simulated") {
    // Cổng xuất bản tắt ⇒ được kích hoạt, nhưng KHÔNG để nhãn "chưa dùng dữ liệu thật"
    // đứng một mình như thể đã đạt: nói rõ phần nào còn mô phỏng (fail-loud, rules §0).
    return {
      ready: true,
      reason: "Chạy thử còn bước mô phỏng (chưa dùng dữ liệu thật) — kích hoạt được, kết quả thật có khi quy trình chạy.",
    };
  }
  return { ready: true, reason: "" };
}
