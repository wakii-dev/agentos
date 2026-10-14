/**
 * Typed API cho màn FAQ / nhật ký cổng / mâu thuẫn (spec T-21 · R-28).
 *
 * Cùng quy ước với `lib/kbApi.ts`: route KB đăng ký THẲNG trên API app không có
 * prefix `/api` (ingress strip — rules.md §5.6), nên FE gọi `<BASE=/api>` + `/kb/...`.
 * Tách file để nhánh FAQ và nhánh tài liệu/hội thoại không tranh nhau một module.
 *
 * Mọi page/component gọi qua đây (rules.md §3.7: cấm raw fetch ngoài lib).
 */
import { call, qs } from "@/lib/http";
import type {
  KbConflict, KbFact, KbFaq, KbFaqCreateInput, KbFaqDetail, KbFaqListResponse,
  KbFaqPatchInput, KbFaqRevision, KbGateLogEntry,
} from "@/lib/kbFaqTypes";

export interface KbFaqFilters {
  status?: string;
  origin?: string;
  needs_review?: boolean;
  document_id?: number;
  /** Tìm trong câu hỏi + đáp án (ILIKE phía backend). */
  q?: string;
  limit?: number;
}

export const kbFaqApi = {
  // ── Đọc (kb.admin) ─────────────────────────────────────────────────────────

  /**
   * Danh sách FAQ, gồm cả `rejected`/`retracted`: không có hàng chờ duyệt nên đây
   * là chỗ duy nhất quản trị KB thấy được cổng đã từ chối cái gì (R-24).
   */
  listFaq(filters: KbFaqFilters = {}): Promise<KbFaqListResponse> {
    return call(`/kb/faq${qs({ ...filters })}`);
  },

  getFaq(faqId: number): Promise<KbFaqDetail> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}`);
  },

  async listRevisions(faqId: number, limit = 50): Promise<KbFaqRevision[]> {
    const r = await call<{ revisions?: KbFaqRevision[] }>(
      `/kb/faq/${encodeURIComponent(String(faqId))}/revisions${qs({ limit })}`,
    );
    return r.revisions ?? [];
  },

  async listFacts(params: { status?: string; document_id?: number; limit?: number } = {}): Promise<KbFact[]> {
    const r = await call<{ facts?: KbFact[] }>(`/kb/facts${qs({ ...params })}`);
    return r.facts ?? [];
  },

  async listGateLog(params: { decision?: string; limit?: number } = {}): Promise<KbGateLogEntry[]> {
    const r = await call<{ entries?: KbGateLogEntry[] }>(`/kb/gate-log${qs({ ...params })}`);
    return r.entries ?? [];
  },

  async listConflicts(params: { include_resolved?: boolean; limit?: number } = {}): Promise<KbConflict[]> {
    const r = await call<{ conflicts?: KbConflict[] }>(`/kb/conflicts${qs({ ...params })}`);
    return r.conflicts ?? [];
  },

  // ── Sửa (kb.faq.edit) ──────────────────────────────────────────────────────

  /**
   * Thêm FAQ thủ công. Backend trả 422 kèm thông điệp tiếng Việt nếu số/ngày trong
   * đáp án không có trong mục văn bản nguồn — KHÔNG lưu kèm cảnh báo.
   */
  createFaq(input: KbFaqCreateInput): Promise<KbFaq> {
    return call(`/kb/faq`, { method: "POST", body: input });
  },

  /** Sửa FAQ ⇒ `origin='manual'`; lần sinh lại tự động sẽ không ghi đè nữa (R-28). */
  patchFaq(faqId: number, body: KbFaqPatchInput): Promise<KbFaq> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}`, { method: "PATCH", body });
  },

  /** Gỡ khỏi T1 (soft): T2 vẫn trả lời được từ văn bản nguồn. */
  retractFaq(faqId: number, reason = ""): Promise<KbFaq> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/retract`, {
      method: "POST", body: { reason },
    });
  },

  /** Khôi phục — backend CHẠY LẠI cổng, có thể trả 422 nếu điều kiện vẫn chưa đạt. */
  restoreFaq(faqId: number): Promise<KbFaq> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/restore`, { method: "POST" });
  },

  /** Xác nhận bản sửa tay sau khi mục nguồn đổi — xoá cờ "cần xem lại". */
  acknowledgeFaq(faqId: number): Promise<KbFaq> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/acknowledge`, { method: "POST" });
  },

  resolveConflict(conflictId: number): Promise<{ ok: boolean; conflict_id: number; status: string }> {
    return call(`/kb/conflicts/${encodeURIComponent(String(conflictId))}/resolve`, { method: "POST" });
  },
};

// ── Nhãn tiếng Việt cho từ vựng đóng của backend ─────────────────────────────

const FAQ_STATUS_LABELS: Record<string, string> = {
  candidate: "Chờ cổng",
  published: "Đang xuất bản",
  rejected: "Cổng từ chối",
  retracted: "Đã gỡ",
  archived: "Lưu trữ",
};

const GATE_DECISION_LABELS: Record<string, string> = {
  published: "Xuất bản",
  rejected: "Từ chối",
  retracted: "Gỡ",
  restored: "Khôi phục",
  superseded: "Bị thay thế",
};

/** `faq_gate.REASONS` → tiếng Việt. Mã lạ được hiện nguyên trạng, không ẩn đi. */
const GATE_REASON_LABELS: Record<string, string> = {
  ok: "Đạt đủ 5 điều kiện",
  answer_empty: "Đáp án rỗng",
  answer_not_verbatim: "Đáp án không phải trích nguyên văn",
  claim_not_in_source: "Số/ngày không có trong mục nguồn",
  fact_value_unverified: "Giá trị không nằm trong đoạn bằng chứng",
  scope_mismatch: "Phạm vi trích được khác cấu hình nguồn",
  no_scope: "Văn bản nguồn chưa khai phạm vi",
  conflict: "Mâu thuẫn cùng phạm vi",
  source_not_effective: "Văn bản nguồn không còn hiệu lực",
  source_changed: "Mục nguồn đã thay đổi",
  section_missing: "Không tìm thấy mục nguồn",
  duplicate: "Trùng nội dung đã có",
  negative_feedback: "Nhiều lượt 👎",
  manual: "Người dùng thao tác",
};

const CONFLICT_KIND_LABELS: Record<string, string> = {
  value: "Khác giá trị cùng phạm vi",
  doc_date: "Không xếp được thứ tự theo ngày",
};

export const faqStatusLabel = (v: string): string => FAQ_STATUS_LABELS[v] ?? v;
export const gateDecisionLabel = (v: string): string => GATE_DECISION_LABELS[v] ?? v;
export const gateReasonLabel = (v: string): string => GATE_REASON_LABELS[v] ?? (v || "—");
export const conflictKindLabel = (v: string): string => CONFLICT_KIND_LABELS[v] ?? v;

/**
 * Thông điệp tiếng Việt từ lỗi API.
 *
 * Backend trả 422 `{detail: {error, detail}}` với câu tiếng Việt nói rõ vì sao không
 * lưu được (ví dụ: số không có trong mục nguồn). Phải hiện NGUYÊN VĂN cho người sửa —
 * đây là thông tin hành động được, không phải lỗi kỹ thuật cần che.
 */
export function faqErrorMessage(err: unknown, fallback = "Không thực hiện được."): string {
  const raw = (err as { body?: string } | null)?.body;
  if (typeof raw === "string" && raw.trim()) {
    try {
      const parsed = JSON.parse(raw) as { detail?: unknown };
      const d = parsed.detail;
      if (typeof d === "string" && d.trim()) return d;
      if (d && typeof d === "object") {
        const inner = (d as { detail?: unknown }).detail;
        if (typeof inner === "string" && inner.trim()) return inner;
      }
    } catch {
      // Thân lỗi không phải JSON (proxy/ingress) — dùng fallback bên dưới.
    }
  }
  return fallback;
}
