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
import type { TeachDraft, TeachSkillCard, TeachTrialVerdict } from "@/lib/teachApi";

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

/** Các bước của bản nháp, theo đúng thứ tự server trả về. */
export function draftSteps(draft: TeachDraft | null): TeachStepView[] {
  if (!draft) return [];
  const cards = draft.team_proposal?.skills;
  if (Array.isArray(cards) && cards.length > 0) return cards.map(stepFromCard);
  // Bản nháp cũ: chỉ có sơ đồ, chưa có thẻ kỹ năng → vẫn hiện số bước, không bịa tên.
  const nodes = draft.current_graph?.nodes;
  if (!Array.isArray(nodes)) return [];
  return nodes.map((node) => ({
    id: node.id,
    name: "",
    mission: "",
    kindLabel: stepKindLabel(node.type),
    sources: [],
    system: null,
  }));
}

/** Những gì hệ thống đã hiểu — để người dùng sửa bằng lời nếu sai. */
export interface TeachUnderstandingView {
  summary: string;
  dataSources: { name: string; description: string }[];
  openQuestions: string[];
  rules: string[];
  approvals: string[];
}

export function draftUnderstanding(draft: TeachDraft | null): TeachUnderstandingView {
  const analysis = draft?.analysis ?? null;
  return {
    summary: (analysis?.summary ?? "").trim(),
    dataSources: (analysis?.data_sources ?? [])
      .map((source) => ({
        name: (source?.name ?? "").trim(),
        description: (source?.description ?? "").trim(),
      }))
      .filter((source) => source.name !== "" || source.description !== ""),
    openQuestions: (analysis?.clarification_needed ?? []).filter(Boolean),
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
}

/** Một dòng kết quả của bước, đã chuẩn hoá + có nhãn tiếng Việt. */
export interface TeachTrialRowView {
  id: string;
  name: string;
  /** `pass` | `error` | `warning` | `skipped` | `simulated` | `unknown`. */
  status: string;
  statusLabel: string;
  note: string;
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
      };
    }),
    blocking: (verdict.blocking ?? [])
      .map((issue) => (issue?.message ?? "").trim())
      .filter((text) => text !== ""),
    realPass: Boolean(verdict.real_pass),
  };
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
