/**
 * Typed API cho màn **Năng lực & thẻ mô tả** (spec capability-registry-orchestrator T-4b,
 * T-19b, R-3).
 *
 * BE: `services/api/routes_capabilities.py` — đăng ký thẳng, không prefix `/api` (rules §5.6),
 * gọi qua `call()` của `lib/http.ts`. Module riêng theo mẫu `mcpCredentialsApi` (mỗi bề mặt
 * một client) để `api.ts` không vượt ngân sách dòng.
 *
 * Hợp đồng (field-by-field, snake_case như backend):
 *   - thẻ = một dòng `capability_cards` (`id, label, kind, card_version, card_hash,
 *     version_ref, version_hash, body, status, …`), `body` song ngữ `vi` / `en`;
 *   - danh sách dùng envelope con trỏ `{items, has_more, next_cursor}` (api-contract §3).
 */
import { ApiError, call, qs } from "@/lib/http";
import { adminErrorMessage } from "@/lib/adminApi";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

export type CardStatus = "draft" | "approved" | "retired";
export type CardKind =
  | "workflow" | "skill" | "kb" | "status" | "teach" | "smalltalk" | "out_of_scope" | "none";

export interface CardNotThis { hint: string; see: string | null }

export interface CardLang {
  name: string;
  purpose: string;
  keys: string[];
  examples: string[];
  not_this: CardNotThis[];
  /** Chỉ ở `en`: ai dịch / ai duyệt (T-19b). `null` = chưa có. */
  translated_by?: string | null;
  reviewed_by?: string | null;
}

export interface CardSlot { name: string; type: string; required: boolean }

export interface CardBody {
  kind: CardKind;
  family: string;
  label: string;
  vi: CardLang;
  en: CardLang;
  slots: CardSlot[];
  filters?: Record<string, unknown>;
  source?: { ref: string; version_hash: string };
}

export interface CapabilityCard {
  id: string;
  tenant_id: string;
  label: string;
  kind: CardKind;
  card_version: number;
  card_hash: string;
  version_ref: string;
  version_hash: string;
  body: CardBody;
  status: CardStatus;
  generated_by: string | null;
  approved_by: string | null;
  approved_at: string | null;
  retired_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface Page<T> { items: T[]; has_more: boolean; next_cursor: string | null }

export interface Coverage { tenant_id: string; missing_examples: string[]; uncovered_cards: string[] }

export interface ApproveResult {
  card_id: string; status: "approved"; indexed: boolean; index_rows?: number; superseded: string[];
}

export interface ReviseResult { card_id: string; created: boolean; status: CardStatus; from_card: string }

/** Phần người duyệt được sửa (slot / nguồn do phiên bản đang chạy quyết định). */
export type CardLangEdit = Pick<CardLang, "name" | "purpose" | "keys" | "examples" | "not_this">;
export interface CardRevision { vi?: Partial<CardLangEdit>; en?: Partial<CardLangEdit> }

export interface Suggestion {
  event_id: number;
  turn_id: string;
  text: string;
  label: string;
  routed_target: string | null;
  /** `confirmed` = người dùng xác nhận đúng; `corrected` = người dùng chọn nhãn khác. */
  verdict: "confirmed" | "corrected";
  created_at: string;
}

export type RegistryKind = "workflow" | "worker" | "skill" | "tool";
export interface RegistryItem {
  kind: RegistryKind;
  id: string;
  label: string | null;
  ref: string;
  version_hash: string;
  tenant_id: string;
  name: string;
  purpose: string;
  inputs: { name: string; type: string; required: boolean }[];
  owner_sub: string | null;
  status: string;
  instances: { tenant_id: string; id: string }[];
}

/** Câu tối thiểu cho lý do từ chối (khớp `RejectBody` / `RetireBody` backend). */
export const MIN_REJECT_REASON = 3;
/** Giới hạn khớp `CardLangEdit` backend (`routes_capabilities.py`). */
export const MAX_EXAMPLES = 3;
export const MAX_NOT_THIS = 2;

const MSG = defineMessages({
  statusDraft: { id: "admin.capabilities.card-status-draft", defaultMessage: "Chờ duyệt", description: "Trạng thái thẻ năng lực: bản nháp chờ duyệt" },
  statusApproved: { id: "admin.capabilities.card-status-approved", defaultMessage: "Đã duyệt", description: "Trạng thái thẻ năng lực: đã duyệt" },
  statusRetired: { id: "admin.capabilities.card-status-retired", defaultMessage: "Đã gỡ", description: "Trạng thái thẻ năng lực: đã gỡ" },
  kindWorkflow: { id: "admin.capabilities.card-kind-workflow", defaultMessage: "Quy trình", description: "Loại thẻ năng lực: quy trình" },
  kindSkill: { id: "admin.capabilities.card-kind-skill", defaultMessage: "Kỹ năng", description: "Loại thẻ năng lực: kỹ năng" },
  kindKb: { id: "admin.capabilities.card-kind-kb", defaultMessage: "Hỏi đáp quy định", description: "Loại thẻ năng lực: hỏi đáp quy định (kho văn bản)" },
  kindStatus: { id: "admin.capabilities.card-kind-status", defaultMessage: "Tra trạng thái", description: "Loại thẻ năng lực: tra trạng thái" },
  kindTeach: { id: "admin.capabilities.card-kind-teach", defaultMessage: "Dạy việc", description: "Loại thẻ năng lực: dạy việc" },
  kindSmalltalk: { id: "admin.capabilities.card-kind-smalltalk", defaultMessage: "Trò chuyện", description: "Loại thẻ năng lực: trò chuyện xã giao" },
  kindOutOfScope: { id: "admin.capabilities.card-kind-out-of-scope", defaultMessage: "Ngoài phạm vi", description: "Loại thẻ năng lực: ngoài phạm vi" },
  kindNone: { id: "admin.capabilities.card-kind-none", defaultMessage: "Không phương án", description: "Loại thẻ năng lực: không có phương án phù hợp" },
  notFound: { id: "admin.capabilities.not-found", defaultMessage: "Không tìm thấy — mục này đã được người khác xử lý hoặc không thuộc chuỗi của bạn.", description: "Lỗi 404 ở màn năng lực" },
});

/** Nhãn trạng thái thẻ — giữ descriptor, dịch lúc hiển thị (`t(x.message)`). */
export const CARD_STATUS_LABEL: Record<CardStatus, { message: MessageDescriptor; cls: string }> = {
  draft: { message: MSG.statusDraft, cls: "bg-status-warn-bg text-status-warn" },
  approved: { message: MSG.statusApproved, cls: "bg-status-ok-bg text-status-ok" },
  retired: { message: MSG.statusRetired, cls: "bg-line-soft text-muted" },
};

/** Nhãn loại thẻ — descriptor, dịch lúc hiển thị. */
export const CARD_KIND_LABEL: Record<CardKind, MessageDescriptor> = {
  workflow: MSG.kindWorkflow, skill: MSG.kindSkill, kb: MSG.kindKb, status: MSG.kindStatus,
  teach: MSG.kindTeach, smalltalk: MSG.kindSmalltalk, out_of_scope: MSG.kindOutOfScope, none: MSG.kindNone,
};

/** Thẻ của một quy trình ⇒ id quy trình (để "Sinh lại thẻ"); thẻ hệ thống ⇒ `null`. */
export function workflowIdOf(card: Pick<CapabilityCard, "label">): string | null {
  return card.label.startsWith("workflow:") ? card.label.slice("workflow:".length) : null;
}

/** 409 khi duyệt thẻ quy trình = phiên bản đang chạy đã đổi (hoặc thẻ đã gỡ). */
export function isConflict(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409;
}

export function capabilityErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.status === 404) {
    return t(MSG.notFound);
  }
  return adminErrorMessage(error, fallback);
}

const enc = encodeURIComponent;

export const capabilitiesApi = {
  listCards(params: { status?: CardStatus; cursor?: string | null; limit?: number }): Promise<Page<CapabilityCard>> {
    return call(`/capabilities/cards${qs({ ...params, cursor: params.cursor ?? undefined })}`);
  },
  generate(body: { workflow_ids?: string[]; system?: boolean }): Promise<unknown> {
    return call("/capabilities/cards/generate", { method: "POST", body });
  },
  approve(cardId: string): Promise<ApproveResult> {
    return call(`/capabilities/cards/${enc(cardId)}/approve`, { method: "POST" });
  },
  retire(cardId: string, reason: string): Promise<{ card_id: string; status: "retired" }> {
    return call(`/capabilities/cards/${enc(cardId)}/retire`, { method: "POST", body: { reason } });
  },
  revise(cardId: string, body: CardRevision): Promise<ReviseResult> {
    return call(`/capabilities/cards/${enc(cardId)}`, { method: "PUT", body });
  },
  coverage(): Promise<Coverage> {
    return call("/capabilities/coverage");
  },
  curation(cursor?: string | null): Promise<Page<Suggestion>> {
    return call(`/capabilities/curation${qs({ cursor: cursor ?? undefined })}`);
  },
  approveSuggestion(eventId: number): Promise<{ event_id: number; status: "curated"; example_id: number; label: string }> {
    return call(`/capabilities/curation/${eventId}/approve`, { method: "POST" });
  },
  rejectSuggestion(eventId: number, reason: string): Promise<{ event_id: number; status: "rejected" }> {
    return call(`/capabilities/curation/${eventId}/reject`, { method: "POST", body: { reason } });
  },
  registry(params: { kind?: RegistryKind; cursor?: string | null }): Promise<Page<RegistryItem>> {
    return call(`/capabilities/registry${qs({ ...params, cursor: params.cursor ?? undefined })}`);
  },
};

/** Khoá TanStack Query — mọi mutation invalidate cả nhánh `["capabilities"]`. */
export const capabilityKeys = {
  all: ["capabilities"] as const,
  cards: (status: string) => ["capabilities", "cards", status] as const,
  coverage: ["capabilities", "coverage"] as const,
  curation: ["capabilities", "curation"] as const,
  registry: (kind: string) => ["capabilities", "registry", kind] as const,
};
