/**
 * Typed API + nhãn tiếng Việt cho "Nhân viên số" (`/workers`, `/workforce/org-chart`)
 * và "Đề xuất loại kỹ năng" (`/skill-types`, `/skill-type-proposals`).
 *
 * Cùng quy ước với `lib/guardApi.ts` / `lib/kbApi.ts`: route core đăng ký KHÔNG có
 * tiền tố `/api` (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/bff/api>` + path.
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 *
 * Shape bên dưới lấy nguyên từ backend, KHÔNG thêm field suy diễn:
 *   • `Worker`            ← services/runtime/workers/roster_shape.py::to_contract
 *   • `OrgUnitNode`       ← services/api/routes_org_chart.py::_assemble
 *   • `SkillType`         ← services/runtime/skill_types/__init__.py::register_skill_type
 *   • `SkillTypeProposal` ← services/runtime/skill_types/proposals.py::propose_type
 */
import { ApiError, call, qs } from "@/lib/http";

// ── Nhân viên số (worker roster) ────────────────────────────────────────────

/** Quy trình một nhân viên số phụ trách (`Worker.workflows[]`). */
export interface WorkflowRef {
  id: string;
  name: string;
  /**
   * Semver dạng CHUỖI, không phải số: `workflows.version` là
   * `TEXT NOT NULL DEFAULT '1.0.0'` (`migrations/_core_ddl_lifecycle.py:52`) và
   * contract khai `[string, 'null']`. Đừng so sánh/tính toán như số.
   */
  version?: string | null;
  status?: string | null;
}

/** Số đo sử dụng cuộn 30 ngày. `ok_rate = null` nghĩa là CHƯA chạy ca nào. */
export interface UsageStats {
  runs_30d: number;
  ok_rate: number | null;
  last_run_at: string | null;
}

export interface JobRoleRef {
  id: string;
  name: string;
}

/** Bộ phận + đường dẫn tổ tiên (breadcrumb) — `path` rỗng khi chưa gán bộ phận. */
export interface OrgUnitRef {
  id: string;
  slug: string;
  name: string;
  path: string[];
}

export interface Worker {
  worker_id: string;
  display_name: string;
  job_role: JobRoleRef | null;
  org_unit: OrgUnitRef | null;
  owner_sub: string | null;
  manager_sub: string | null;
  visibility: string;
  workplace: string;
  delegation_level: number;
  status: string;
  workflows: WorkflowRef[];
  usage: UsageStats | null;
  open_issues: number;
  created_at: string | null;
  updated_at: string | null;
}

/** Trang keyset (cursor) — KHÔNG phải phân trang theo số trang. */
export interface WorkerPage {
  items: Worker[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface WorkerListParams {
  org_unit?: string;
  visibility?: string;
  status?: string;
  q?: string;
  cursor?: string;
  limit?: number;
}

// ── Sơ đồ tổ chức (org chart) ───────────────────────────────────────────────

export interface OrgChartWorker {
  worker_id: string;
  display_name: string;
  visibility: string;
  workplace: string;
  delegation_level: number;
  status: string;
}

/** Chức danh trong một bộ phận. `default_skill_types` là NGUỒN CHUẨN của "kỹ năng". */
export interface OrgChartJobRole {
  job_role_id: string;
  name: string;
  default_skill_types: string[];
  delegation_level: number;
  workers: OrgChartWorker[];
}

export interface OrgUnitNode {
  /** `null` cho rổ "Chưa thuộc bộ phận" mà backend dựng (`_orphans`). */
  org_unit_id: string | null;
  tenant_id: string | null;
  slug: string;
  name: string;
  kind: string;
  head_sub: string | null;
  job_roles: OrgChartJobRole[];
  workers: OrgChartWorker[];
  children: OrgUnitNode[];
  worker_count: number;
}

// ── Loại kỹ năng + đề xuất ──────────────────────────────────────────────────

export interface SkillType {
  type_id: string;
  display_name: string;
  description: string;
  config_schema: Record<string, unknown>;
  delegation_level: number;
  default_tools: string[];
  execution_mode: string;
  category?: string | null;
  /** Nhãn nhóm catalog do route bổ sung (`routes_workers.list_skill_types`). */
  category_label?: string;
}

export interface ProposalHistoryEntry {
  action: string;
  by: string;
  at: string;
  reason?: string;
  fields?: string[];
}

export interface SkillTypeProposal {
  id: string;
  proposed_id: string;
  reason: string;
  suggested_config_schema: Record<string, unknown>;
  proposed_by: string;
  tenant_id?: string;
  status: string;
  created_at?: string;
  approved_by?: string;
  approved_at?: string;
  rejected_by?: string;
  rejection_reason?: string;
  rejected_at?: string;
  withdrawn_by?: string;
  withdrawn_at?: string;
  history?: ProposalHistoryEntry[];
}

/** Loại kỹ năng ĐANG có mà đề xuất sẽ thay — `null` khi mã hoàn toàn mới. */
export interface ExistingSkillType {
  display_name: string | null;
  config_schema: Record<string, unknown>;
  delegation_level: number;
  default_tools: string[];
}

export interface SkillTypeProposalDetail {
  proposal: SkillTypeProposal;
  existing_skill_type: ExistingSkillType | null;
}

export interface ProposeSkillTypeBody {
  proposed_id: string;
  reason: string;
  suggested_config_schema: Record<string, unknown>;
}

/** PATCH chỉ sửa được lý do + schema; `proposed_id` là bất biến (backend chốt). */
export interface EditProposalBody {
  reason?: string;
  suggested_config_schema?: Record<string, unknown>;
}

// ── Nhãn tiếng Việt (nguồn DUY NHẤT — mọi màn cùng đọc) ─────────────────────

/** `roster_store.VISIBILITIES` */
export const VISIBILITY_LABELS: Record<string, string> = {
  personal: "Riêng tôi",
  department: "Trong bộ phận",
  tenant: "Toàn chuỗi",
  ho: "Toàn tập đoàn",
};

/** `roster_store.WORKPLACES` */
export const WORKPLACE_LABELS: Record<string, string> = {
  cluster: "Máy chủ nền tảng",
  workstation: "Máy người dùng",
  any: "Nơi nào cũng được",
};

/** `org_units.kind` — `org_seed._KINDS` */
export const ORG_UNIT_KIND_LABELS: Record<string, string> = {
  division: "Khối",
  department: "Phòng",
  unit: "Bộ phận",
};

export interface StatusChip {
  text: string;
  /** class nền + chữ theo semantic token (rules.md §3.7 — cấm raw palette). */
  cls: string;
}

/** `roster_store.STATUSES` */
const WORKER_STATUS: Record<string, StatusChip> = {
  active: { text: "Đang làm", cls: "bg-status-ok-bg text-status-ok" },
  disabled: { text: "Tạm dừng", cls: "bg-status-warn-bg text-status-warn" },
  deprecated: { text: "Sắp ngừng", cls: "bg-status-warn-bg text-status-warn" },
  archived: { text: "Đã lưu trữ", cls: "bg-line-soft text-muted" },
};

/** Trạng thái đề xuất — `skill_types/proposals.py`. */
const PROPOSAL_STATUS: Record<string, StatusChip> = {
  pending: { text: "Chờ duyệt", cls: "bg-status-info-bg text-status-info" },
  approved: { text: "Đã duyệt", cls: "bg-status-ok-bg text-status-ok" },
  rejected: { text: "Bị từ chối", cls: "bg-status-err-bg text-status-err" },
  withdrawn: { text: "Đã rút", cls: "bg-line-soft text-muted" },
};

const PROPOSAL_ACTION_LABELS: Record<string, string> = {
  proposed: "Gửi đề xuất",
  edited: "Sửa đề xuất",
  approved: "Duyệt",
  rejected: "Từ chối",
  withdrawn: "Rút lại",
};

function chip(table: Record<string, StatusChip>, key: string | null | undefined): StatusChip {
  if (!key) return { text: "—", cls: "bg-line-soft text-muted" };
  return table[key] ?? { text: key, cls: "bg-line-soft text-muted" };
}

export function workerStatusChip(status: string | null | undefined): StatusChip {
  return chip(WORKER_STATUS, status);
}

export function proposalStatusChip(status: string | null | undefined): StatusChip {
  return chip(PROPOSAL_STATUS, status);
}

export function proposalActionLabel(action: string): string {
  return PROPOSAL_ACTION_LABELS[action] ?? action;
}

export function visibilityLabel(v: string | null | undefined): string {
  if (!v) return "—";
  return VISIBILITY_LABELS[v] ?? v;
}

export function workplaceLabel(v: string | null | undefined): string {
  if (!v) return "—";
  return WORKPLACE_LABELS[v] ?? v;
}

export function orgUnitKindLabel(kind: string | null | undefined): string {
  if (!kind) return "Bộ phận";
  return ORG_UNIT_KIND_LABELS[kind] ?? kind;
}

/**
 * Mức uỷ quyền L0–L5 (BMAD). L3 trở lên BẮT BUỘC người duyệt trước khi chạy
 * (`delegation_hint.py::requires_human_approval` phía runtime) — nói rõ ở UI để người
 * dùng biết vì sao có bước chờ duyệt.
 */
export function delegationLabel(level: number | null | undefined): string {
  const n = typeof level === "number" ? level : 0;
  return n >= 3 ? `L${n} · cần người duyệt` : `L${n} · tự chạy`;
}

/** `ok_rate` 0..1 → phần trăm; `null` = chưa có ca nào (KHÔNG hiện 0%). */
export function okRateLabel(rate: number | null | undefined): string {
  if (rate == null) return "Chưa có ca";
  return `${Math.round(rate * 100)}% đạt`;
}

// ── Lỗi ─────────────────────────────────────────────────────────────────────

/** Mã lỗi canonical trong body (`workflow_problem` → `{detail:{code,detail,…}}`). */
export function proposalErrorCode(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.body) as { detail?: { code?: string } };
    return body.detail?.code ?? null;
  } catch {
    return null;
  }
}

/**
 * Thông điệp cho người dùng. Ưu tiên `detail.detail` tiếng Việt do backend soạn
 * (một nguồn chữ, FE không viết lại luật), rồi mới tới mặc định theo HTTP status.
 */
export function workforceErrorMessage(error: unknown, fallback = "Không thực hiện được — vui lòng thử lại."): string {
  if (!(error instanceof ApiError)) return fallback;
  if (error.status === 403) return "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng.";
  try {
    const body = JSON.parse(error.body) as { detail?: { detail?: string } };
    if (body.detail?.detail) return body.detail.detail;
  } catch {
    // không phải body canonical — dùng mặc định bên dưới
  }
  if (error.status === 404) return "Không tìm thấy dữ liệu — có thể đã bị đổi hoặc bạn không có quyền xem.";
  return fallback;
}

// ── Client ──────────────────────────────────────────────────────────────────

export const workforceApi = {
  /** `GET /workers` — trang keyset các nhân viên số người gọi được xem. */
  listWorkers(params: WorkerListParams = {}): Promise<WorkerPage> {
    return call(`/workers${qs({ ...params })}`);
  },

  /** `GET /workers/{id}` — kèm quy trình phụ trách, số đo, số việc đang mở. */
  getWorker(workerId: string): Promise<Worker> {
    return call(`/workers/${encodeURIComponent(workerId)}`);
  },

  /** `GET /workforce/org-chart` — cây bộ phận → chức danh → nhân viên số. */
  getOrgChart(tenant?: string): Promise<OrgUnitNode[]> {
    return call(`/workforce/org-chart${qs({ tenant })}`);
  },

  /** `GET /skill-types` — catalog loại kỹ năng đã đăng ký. */
  listSkillTypes(): Promise<SkillType[]> {
    return call(`/skill-types`);
  },

  /** `GET /skill-type-proposals` — lọc theo trạng thái, đã khoanh theo chuỗi. */
  listProposals(status?: string): Promise<SkillTypeProposal[]> {
    return call(`/skill-type-proposals${qs({ status })}`);
  },

  /** `GET /skill-type-proposals/{id}` — kèm loại kỹ năng hiện có để so sánh. */
  getProposal(proposalId: string): Promise<SkillTypeProposalDetail> {
    return call(`/skill-type-proposals/${encodeURIComponent(proposalId)}`);
  },

  proposeSkillType(body: ProposeSkillTypeBody): Promise<SkillTypeProposal> {
    return call(`/skill-type-proposals`, { method: "POST", body });
  },

  editProposal(proposalId: string, body: EditProposalBody): Promise<SkillTypeProposal> {
    return call(`/skill-type-proposals/${encodeURIComponent(proposalId)}`, { method: "PATCH", body });
  },

  withdrawProposal(proposalId: string): Promise<SkillTypeProposal> {
    return call(`/skill-type-proposals/${encodeURIComponent(proposalId)}/withdraw`, { method: "POST" });
  },

  approveProposal(proposalId: string): Promise<SkillTypeProposal> {
    return call(`/skill-type-proposals/${encodeURIComponent(proposalId)}/approve`, { method: "POST" });
  },

  rejectProposal(proposalId: string, reason: string): Promise<SkillTypeProposal> {
    return call(`/skill-type-proposals/${encodeURIComponent(proposalId)}/reject`, {
      method: "POST",
      body: { reason },
    });
  },
};
