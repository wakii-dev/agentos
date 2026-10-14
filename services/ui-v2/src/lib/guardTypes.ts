/**
 * Kiểu dữ liệu cho màn "An toàn nội dung" (spec llm-guardrails T-9 · R-2, R-10).
 *
 * Mọi tên trường PHẢI khớp `snake_case` của backend (`services/api/routes_guard.py`
 * + `services/runtime/ai/guard/{policy_store,event_query}.py`); FE không tự đổi
 * sang camelCase (rules.md §3.7 — một hợp đồng, không nhân bản).
 */

/** Hướng kiểm: `input` = câu người dùng, `output` = câu trợ lý trả lời. */
export type GuardDirection = "input" | "output";

/** Hành động của một nhóm: chặn / cho phép / chuyển đầu mối hỗ trợ (tự hại). */
export type GuardAction = "allow" | "block" | "escalate";

/** Cách phán quyết được quyết (quan sát được, giải thích vì sao bị chặn). */
export type GuardSource = "fastpath" | "cache" | "model" | "error";

/** Luật một nhóm nội dung: hành động + mô tả (dùng sinh prompt policy). */
export interface GuardCategoryRule {
  action: GuardAction;
  describe: string;
}

/** Chính sách guard đã resolve cho tenant + surface của người gọi. */
export interface GuardPolicy {
  surface: string;
  /** `null` = chính sách mặc định của nền tảng; chuỗi = override của tenant. */
  tenant_id: string | null;
  version: number;
  /** `tenant` = đang xem override của tenant; `default` = mặc định nền tảng/fixture. */
  source: "tenant" | "default";
  categories: Record<string, GuardCategoryRule>;
  allow_examples: string[];
  fail_closed: boolean;
  support_contact: string;
  /** Toàn bộ nhóm hợp lệ — editor render được cả nhóm mà override đã bỏ. */
  known_categories: string[];
}

/** Thân PATCH chính sách (ghi đè toàn phần cho tenant+surface). */
export interface GuardPolicyPatch {
  surface?: string;
  /** Phiên bản override đang sửa (0 khi còn ở mặc định) — khóa lạc quan. */
  base_version: number;
  categories: Record<string, GuardCategoryRule>;
  allow_examples: string[];
  fail_closed: boolean;
  support_contact: string;
}

/** Một dòng nhật ký quyết định guard (`guard_event`) — chỉ chữ đã redact. */
export interface GuardEvent {
  id: number;
  surface: string;
  direction: GuardDirection;
  category: string;
  action: GuardAction;
  source: GuardSource;
  /** Câu đã che danh tính (không bao giờ là chữ gốc). */
  text_redacted: string;
  model: string;
  latency_ms: number | null;
  turn_id: string | null;
  policy_version: number;
  created_at: string;
}

/** Trang nhật ký + con trỏ keyset trang sau (`null` = hết trang). */
export interface GuardEventsResponse {
  events: GuardEvent[];
  next_cursor: string | null;
}

export interface GuardEventFilters {
  direction?: GuardDirection;
  category?: string;
  action?: GuardAction;
  days?: number;
  limit?: number;
  cursor?: string;
}

/** Một ô đếm theo `direction × category × action`. */
export interface GuardStatBucket {
  direction: GuardDirection;
  category: string;
  action: GuardAction;
  count: number;
}

export interface GuardStats {
  days: number;
  total: number;
  by: GuardStatBucket[];
}
