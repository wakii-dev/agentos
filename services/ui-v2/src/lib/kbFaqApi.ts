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
  KbApprovalChain, KbApprovalQueue, KbApprovalStageInput, KbApprovalStageList,
  KbApprovalStagePatch, KbApprovalStageRow, KbConflict, KbDocumentRelease, KbExportFile,
  KbExportFormat, KbFact, KbFaq, KbFaqCreateInput, KbFaqDetail,
  KbFaqListResponse, KbFaqPatchInput, KbFaqRevision, KbGateLogEntry,
  KbParaphraseSuggestions, KbUnansweredFilters, KbUnansweredPage,
} from "@/lib/kbFaqTypes";

export interface KbFaqFilters {
  status?: string;
  origin?: string;
  needs_review?: boolean;
  document_id?: number;
  /** R-12 — danh mục của VĂN BẢN NGUỒN (FAQ kế thừa, AD-10). */
  category_id?: number;
  /**
   * kb-harness-hardening **R-11** — chỉ những FAQ đang nghi trùng (`true`) hoặc chỉ
   * những FAQ không nghi trùng (`false`). Bỏ trống = mọi FAQ.
   */
  needs_dup_review?: boolean;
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

  /**
   * R-6 — gửi lại FAQ cho người soạn kèm yêu cầu chỉnh sửa (`changes_requested`).
   *
   * `note` BẮT BUỘC (rỗng/toàn khoảng trắng ⇒ 422 kèm `message_vi`): "yêu cầu chỉnh
   * sửa" mà không nói sửa gì thì người nhận không làm được gì. Hành động này rút
   * FAQ khỏi câu trả lời nhanh và ghi một dòng `kb_gate_log`.
   *
   * Nguồn hợp lệ: `candidate`/`published`/`rejected`/`changes_requested`.
   * `retracted`/`archived` ⇒ **409 `INVALID_TRANSITION`** (đường về của chúng là
   * "Khôi phục", có chạy lại cổng).
   */
  requestChanges(faqId: number, note: string): Promise<KbFaq> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/request-changes`, {
      method: "POST", body: { note },
    });
  },

  /**
   * R-11 — xin AI gợi ý cách hỏi tương đương. **Không lưu gì** (HITL): người sửa
   * chọn/sửa rồi lưu bằng `patchFaq({ paraphrases })`.
   * 503 `PARAPHRASE_UNAVAILABLE` khi model không dùng được — hiện `message_vi`.
   */
  paraphraseSuggestions(faqId: number): Promise<KbParaphraseSuggestions> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/paraphrase-suggestions`, {
      method: "POST",
    });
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

  /**
   * R-32 (wave-4 T-13) — XOÁ MỀM một FAQ, giữ nguyên nhật ký cổng. Không hard
   * delete, không `@router.delete`: trạng thái chuyển sang `deleted` (trạng thái
   * CUỐI, không nằm trong bất kỳ truy vấn khôi phục nào — quyết định của con người
   * không bị hồi sinh), ghi một dòng `kb_gate_log` verdict `deleted`.
   *
   * Nút này CHỈ hiện khi server đưa `"delete"` vào `row.allowed_actions`: quyền xoá
   * (AD-3: ai được quyết trong chuỗi của FAQ thì được xoá) do Governance quyết, FE
   * không suy ra từ `status`. Idempotent phía backend (xoá lần hai là no-op).
   */
  deleteFaq(faqId: number, reason = ""): Promise<KbFaq> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/delete`, {
      method: "POST", body: { reason },
    });
  },

  resolveConflict(conflictId: number): Promise<{ ok: boolean; conflict_id: number; status: string }> {
    return call(`/kb/conflicts/${encodeURIComponent(String(conflictId))}/resolve`, { method: "POST" });
  },

  // ── Chuỗi phê duyệt (R-19 · D-2) ───────────────────────────────────────────

  /**
   * Các bước duyệt của tenant + quyền của người đang xem ở từng bước.
   *
   * **Đây là nguồn duy nhất của các bước.** Màn lặp `stages`, không đếm bước, không
   * đặt tên bước, không gán vai trong code: đổi 3 cấp ↔ 2 cấp là sửa dữ liệu
   * (`kb_approval_stage`), nên một bản copy trong FE sẽ sai ngay hôm sau.
   * `stages: []` ⇒ chưa cấu hình chuỗi, ẩn bề mặt duyệt.
   */
  approvalChain(category = ""): Promise<KbApprovalChain> {
    return call(`/kb/approval/chain${qs({ category })}`);
  },

  /**
   * Chuỗi NHƯ ĐÃ CẤU HÌNH + cảnh báo D-A2 + từ vựng (R-13 — tab quản trị).
   *
   * Khác `approvalChain()`: đây là CẤU HÌNH (mọi dòng, cả dùng chung và theo danh
   * mục), không phải chuỗi đã phân giải cho một danh mục.
   */
  listApprovalStages(includeArchived = false): Promise<KbApprovalStageList> {
    return call(`/kb/approval/stages${qs({ include_archived: includeArchived })}`);
  },

  /**
   * Thêm / cấu hình lại MỘT bước cho đơn vị này.
   *
   * Gửi lại đúng `(category, stage_key)` đã có = sửa dòng đó; gửi `stage_key` hiện
   * chỉ tồn tại ở hàng DÙNG CHUNG = tạo bản riêng của đơn vị (đúng hợp đồng của
   * `POST /kb/categories`). Ghi mà làm chuỗi có bước không ai quyết được ⇒ **422 kèm
   * `applied: true`** — dòng ĐÃ LƯU, nên màn phải refetch rồi hiện cảnh báo, không
   * được hiểu là "lưu thất bại".
   */
  createApprovalStage(body: KbApprovalStageInput): Promise<KbApprovalStageRow> {
    return call(`/kb/approval/stages`, { method: "POST", body });
  },

  /**
   * Sửa nhãn / vai / thứ tự / SoD, hoặc **lưu trữ** (`status: "archived"` = xoá mềm).
   *
   * `stage_key` và `category` không sửa được: cả hai định danh hàng chờ người ta
   * đang mở. Hàng DÙNG CHUNG trả **409 `STAGE_IS_SHARED`** kèm đúng cách làm (POST
   * cùng mã để có bản riêng).
   */
  patchApprovalStage(
    stageId: number, body: KbApprovalStagePatch,
  ): Promise<KbApprovalStageRow> {
    return call(`/kb/approval/stages/${encodeURIComponent(String(stageId))}`, {
      method: "PATCH", body,
    });
  },

  /**
   * FAQ đang chờ ở MỘT bước (`stage` = `stage_key` lấy từ `approvalChain`).
   *
   * `stage_key` lạ ⇒ **409 `STAGE_NOT_FOUND`**, không phải danh sách rỗng.
   */
  approvalQueue(params: {
    stage: string; category?: string; document_id?: number; limit?: number;
  }): Promise<KbApprovalQueue> {
    return call(`/kb/approval/queue${qs({ ...params })}`);
  },

  /** Đưa FAQ (trở lại) chuỗi duyệt ở bước 1 — "gửi duyệt". */
  submitFaq(faqId: number): Promise<KbFaq> {
    return call(`/kb/approval/faq/${encodeURIComponent(String(faqId))}/submit`, { method: "POST" });
  },

  /**
   * Bước hiện tại đồng ý MỘT câu (chỉ bước `per_question`).
   *
   * Qua bước CUỐI là lúc FAQ được phát hành — đường duy nhất vào T1. Bước
   * `per_document` trả **409 `WRONG_GRANULARITY`**: dùng `approveDocument`.
   */
  approveFaq(faqId: number, note = ""): Promise<KbFaq> {
    return call(`/kb/approval/faq/${encodeURIComponent(String(faqId))}/approve`, {
      method: "POST", body: { note },
    });
  },

  /**
   * Bước hiện tại từ chối FAQ. `reason` **BẮT BUỘC** (rỗng ⇒ 422 kèm `message_vi`):
   * từ chối mà không nói vì sao thì người soạn không sửa được. Backend đồng thời
   * **xoá embedding** nên hàng bị từ chối không thể phục vụ kể cả khi trạng thái bị
   * lật — không có cửa "sống mà không chứng minh được".
   */
  rejectFaq(faqId: number, reason: string): Promise<KbFaq> {
    return call(`/kb/approval/faq/${encodeURIComponent(String(faqId))}/reject`, {
      method: "POST", body: { reason },
    });
  },

  /**
   * Phát hành TOÀN BỘ FAQ đang chờ của một văn bản (bước `per_document`).
   *
   * Gửi kèm `stage` = `stage_key` màn đang hiện để quyết định đúng bước người dùng
   * đang nhìn (bỏ trống ⇒ backend tự chọn bước thấp nhất mà người này được quyết).
   * Một giao dịch duy nhất: không có "nửa văn bản đã phát hành".
   */
  approveDocument(
    documentId: number, params: { stage?: string; note?: string } = {},
  ): Promise<KbDocumentRelease> {
    return call(`/kb/approval/documents/${encodeURIComponent(String(documentId))}/approve`, {
      method: "POST", body: { stage: params.stage ?? "", note: params.note ?? "" },
    });
  },

  // ── Câu chưa trả lời được (R-26a) ──────────────────────────────────────────

  /**
   * Backlog câu chưa trả lời — trả **cả phong bì** (không chỉ mảng): `total` là số
   * câu khớp bộ lọc (cảnh báo trước khi xuất) và `reasons` là từ vựng của ô lọc lý
   * do, nên FE không hardcode danh sách lý do.
   */
  listUnanswered(filters: KbUnansweredFilters = {}): Promise<KbUnansweredPage> {
    return call(`/kb/unanswered${qs({ ...filters })}`);
  },

  /**
   * Xuất backlog ra Excel/CSV — **cùng bộ lọc với danh sách**, cố ý KHÔNG gửi
   * `limit`: tệp là toàn bộ tập khớp (tối đa 5 000 dòng), chuyển `limit` của trang
   * vào đây sẽ âm thầm cắt danh sách việc của người phụ trách. Quá trần ⇒ **422
   * `BACKLOG_EXPORT_TOO_LARGE`** kèm `message_vi` (fail-loud, không cắt bớt).
   *
   * Phản hồi là NHỊ PHÂN: `call()` trả `Blob` khi `content-type` không phải JSON,
   * nên không có đường fetch thứ hai nào ở đây (rules.md §13.1.3).
   */
  async exportUnanswered(
    filters: KbUnansweredFilters = {}, format: KbExportFormat = "xlsx",
  ): Promise<KbExportFile> {
    // Liệt kê TƯỜNG MINH các khoá được chuyển tiếp — `limit` của trang cố ý không
    // có trong danh sách này, nên không thể lọt vào tệp xuất do một lần sửa sau.
    const { date_from, date_to, reason, category_id, include_resolved } = filters;
    const blob = await call<Blob>(`/kb/unanswered/export${qs({
      date_from, date_to, reason, category_id, include_resolved, format,
    })}`);
    return { blob, filename: exportFilename(format) };
  },
};

/**
 * Tên tệp tải về. Backend đặt tên chuẩn trong `Content-Disposition`, nhưng `call()`
 * chỉ trả THÂN phản hồi (header không ra tới đây) nên tên được dựng lại theo đúng
 * quy ước đó — `kb-unanswered-<YYYYMMDD>.<ext>`, tiếng Anh kebab-case (rules.md
 * §13.1). Nợ: cho `lib/http.ts` trả kèm header để chỉ còn một nguồn tên tệp.
 */
function exportFilename(format: KbExportFormat): string {
  const d = new Date();
  const stamp = [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("");
  return `kb-unanswered-${stamp}.${format}`;
}

/**
 * Lưu tệp đã tải về. Tách khỏi `exportUnanswered` vì đây là việc của DOM, không
 * phải của tầng HTTP — và để test khẳng định được "đã xin đúng tệp" mà không cần
 * dựng `URL.createObjectURL` trong jsdom.
 */
export function saveExportFile(file: KbExportFile): void {
  const href = URL.createObjectURL(file.blob);
  const a = document.createElement("a");
  a.href = href;
  a.download = file.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(href);
}

// ── Nhãn tiếng Việt cho từ vựng đóng của backend ─────────────────────────────
// Tách sang `lib/kbFaqLabels.ts` (rules.md §6.2 budget). Re-export để caller
// import `@/lib/kbFaqApi` vẫn thấy đúng các helper này — bề mặt công khai không đổi.
export {
  faqStatusLabel, faqStatusTone, faqActionLabel, gateDecisionLabel,
  gateReasonLabel, conflictKindLabel, faqSectionLabel,
} from "@/lib/kbFaqLabels";

/** Thân lỗi API đã bóc khỏi `{detail: …}` của FastAPI. */
interface ApiErrorBody {
  error?: string;
  message_vi?: string;
  detail?: string;
  fields?: Record<string, string>;
  status?: string;
}

/** Bóc `{detail: {...}}` (FastAPI bọc một lớp) — body không phải JSON ⇒ null. */
function errorBody(err: unknown): ApiErrorBody | null {
  const raw = (err as { body?: string } | null)?.body;
  if (typeof raw !== "string" || !raw.trim()) return null;
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    const d = parsed.detail;
    if (typeof d === "string") return { detail: d };
    if (d && typeof d === "object") return d as ApiErrorBody;
    return null;
  } catch {
    // Thân lỗi không phải JSON (proxy/ingress) — caller dùng fallback.
    return null;
  }
}

/**
 * Mã lỗi máy đọc được (`detail.error`) — để màn phân biệt "chưa có quyền" với
 * "dữ liệu sai", thay vì đọc chuỗi tiếng Việt (chuỗi đổi được, mã thì không).
 */
export function faqErrorCode(err: unknown): string | null {
  return errorBody(err)?.error ?? null;
}

/**
 * Câu tiếng Việt gắn với mã lỗi — chỉ dùng khi backend KHÔNG kèm `message_vi`.
 *
 * `FORBIDDEN_FAQ_EDIT` (#10) là lỗi hay gặp nhất của HR: trước đây màn chỉ hiện
 * "Không lưu được FAQ", nên người dùng tưởng dữ liệu sai trong khi gốc là thiếu
 * quyền `kb.faq.edit`.
 */
const ERROR_CODE_MESSAGES: Record<string, string> = {
  FORBIDDEN_FAQ_EDIT: "Anh chị chưa có quyền sửa FAQ (kb.faq.edit) — liên hệ quản trị nền tảng để được cấp quyền.",
  FAQ_NOT_FOUND: "Không tìm thấy FAQ này (có thể đã bị xoá hoặc thuộc đơn vị khác).",
  INVALID_TRANSITION: "Trạng thái hiện tại của FAQ không cho phép thao tác này.",
  PARAPHRASE_UNAVAILABLE: "Tím chưa đề xuất được cách hỏi lúc này — vui lòng thử lại sau ít phút.",
  VALIDATION_ERROR: "Dữ liệu chưa hợp lệ.",
  CATEGORY_IS_SHARED: "Danh mục dùng chung không sửa trực tiếp được.",
  SHORTHAND_SHARED_READONLY: "Mục dùng chung không sửa trực tiếp được.",
  // R-19 — chuỗi phê duyệt. Backend LUÔN kèm `message_vi` cho các mã này (và
  // `stage_key` + `required_role` với 403), nên đây chỉ là lưới cuối khi phong bì
  // lỗi bị proxy/ingress làm mất.
  FORBIDDEN_APPROVAL_STAGE: "Bước duyệt này thuộc vai khác — anh chị không quyết được ở đây.",
  STAGE_NOT_EDITABLE: "Bước duyệt này chỉ soát, không sửa được nội dung FAQ.",
  NOT_IN_CHAIN: "FAQ này không còn chờ ở bước duyệt nào (đã phát hành hoặc đã từ chối).",
  WRONG_GRANULARITY: "Bước duyệt này không nhận thao tác đó — kiểm lại duyệt từng câu hay theo văn bản.",
  NOTHING_PENDING: "Không còn câu nào của văn bản này chờ ở bước duyệt đó.",
  STAGE_NOT_FOUND: "Không có bước duyệt này đang hoạt động.",
  ALREADY_PUBLISHED: "FAQ đang được dùng để trả lời — hãy gỡ hoặc yêu cầu chỉnh sửa trước.",
  NO_CHAIN: "Đơn vị chưa cấu hình chuỗi phê duyệt FAQ.",
  // R-13 — chuỗi theo danh mục + phân tách nhiệm vụ. Backend luôn kèm `message_vi`
  // (có nêu tên danh mục / tên bước trước), đây là lưới cuối.
  STAGE_AMBIGUOUS: "Bước duyệt chỉ cấu hình theo danh mục mà nội dung này chưa có danh mục — hệ thống không chọn hộ.",
  FORBIDDEN_SOD: "Bước này yêu cầu người duyệt khác người đã xử lý ở bước trước.",
  STAGE_IS_SHARED: "Bước dùng chung không sửa trực tiếp được — tạo bước riêng của đơn vị với cùng mã.",
  // R-26a — xuất backlog quá trần: fail-loud thay vì cắt bớt danh sách việc.
  BACKLOG_EXPORT_TOO_LARGE: "Số câu khớp bộ lọc vượt giới hạn mỗi lần xuất — hãy thu hẹp khoảng ngày rồi xuất lại.",
};

/**
 * Thông điệp tiếng Việt từ lỗi API — thứ tự ưu tiên có chủ đích:
 *
 *  1. `message_vi` — câu backend soạn riêng cho người dùng (R-6 bắt mọi lỗi của
 *     router FAQ phải có); hiện NGUYÊN VĂN vì đó là thông tin hành động được
 *     (ví dụ: số trong đáp án không có trong mục nguồn).
 *  2. `detail` — câu giải thích của các router cũ (chưa có `message_vi`).
 *  3. câu theo **mã lỗi** — để "chưa có quyền" không bị hiện thành "dữ liệu lỗi".
 *  4. `fields` — lỗi theo trường của pydantic.
 *  5. `fallback` của nơi gọi.
 */
export function faqErrorMessage(err: unknown, fallback = "Không thực hiện được."): string {
  const body = errorBody(err);
  if (!body) return fallback;
  if (body.message_vi?.trim()) return body.message_vi;
  if (body.detail?.trim()) return body.detail;
  if (body.error && ERROR_CODE_MESSAGES[body.error]) return ERROR_CODE_MESSAGES[body.error];
  const fields = body.fields;
  if (fields && typeof fields === "object") {
    const joined = Object.entries(fields).map(([k, v]) => `${k}: ${v}`).join("; ");
    if (joined.trim()) return joined;
  }
  return fallback;
}
