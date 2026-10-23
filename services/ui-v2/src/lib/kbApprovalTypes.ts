/**
 * Kiểu dữ liệu cho CHUỖI PHÊ DUYỆT FAQ (R-19 · D-2 · R-13) — tách khỏi
 * `lib/kbFaqTypes.ts` để giữ ngân sách dòng (rules.md §6.2). Không đổi hành vi:
 * các kiểu dưới đây được `kbFaqTypes.ts` re-export nguyên vẹn nên mọi caller/test
 * import `@/lib/kbFaqTypes` vẫn chạy.
 *
 * Mọi tên trường ở đây PHẢI khớp `snake_case` của backend
 * (`services/api/routes_kb_approval.py` + `services/runtime/knowledge/*`);
 * FE không tự đổi sang camelCase.
 */
import type { KbFaq } from "@/lib/kbFaqTypes";

// ── Chuỗi phê duyệt FAQ (R-19 · D-2) ─────────────────────────────────────────

/**
 * `kb_approval_stage.granularity` — MỨC duyệt của một bước, là **dữ liệu**:
 *  - `per_question` — duyệt/từ chối TỪNG câu (`POST /kb/approval/faq/{id}/approve`);
 *  - `per_document` — phát hành cả bộ FAQ của một văn bản trong MỘT quyết định
 *    (`POST /kb/approval/documents/{id}/approve`).
 *
 * Bấm sai mức ⇒ backend trả **409 `WRONG_GRANULARITY`**: một bước duyệt thế nào là
 * cấu hình của bước đó, không phải lựa chọn của màn.
 */
export type KbApprovalGranularity = "per_question" | "per_document";

/**
 * `kb_approval_stage.sod_mode` — phân tách nhiệm vụ, là DỮ LIỆU của bước (R-13).
 * `off` (mặc định, OQ-16 — như v2) ⇒ không ràng buộc người. `no_prev_actor` ⇒ ai đã
 * gửi/duyệt FAQ này ở bước LIỀN TRƯỚC thì không được quyết ở bước này (backend trả
 * **403 `FORBIDDEN_SOD`**). `no_self_edit` (quy tắc "4 mắt", kb-faq-admin-restore
 * R-9) ⇒ người đã soạn/sửa nội dung FAQ không được tự gửi tiếp ở bước này (backend
 * trả **403 `FORBIDDEN_SELF_APPROVAL`**). Danh sách hợp lệ đi kèm dữ liệu
 * (`sod_modes` của `GET /kb/approval/stages`).
 */
export type KbApprovalSodMode = "off" | "no_prev_actor" | "no_self_edit";


/**
 * Một bước duyệt + quyền của CHÍNH người đang xem ở bước đó
 * (`GET /kb/approval/chain`, `GET /kb/approval/queue`).
 *
 * Màn **render từ dữ liệu này**: không đếm bước, không đặt tên bước, không gán vai
 * trong code FE. HR chuyển 3 cấp → 2 cấp là một lần sửa dữ liệu (`kb_approval_stage`),
 * nên mọi bản copy trong FE sẽ sai ngay hôm sau (rules.md §13.1.5 · D-2).
 */
export interface KbApprovalStage {
  id: number;
  /** Khoá máy đọc của bước (vd `hr_lead`) — dùng cho `?stage=`, KHÔNG hiển thị. */
  stage_key: string;
  /** Nhãn tiếng Việt do backend sở hữu — hiện NGUYÊN VĂN (một nguồn nhãn). */
  label: string;
  /** Vai được phép quyết ở bước này (`kb_approval_stage.role`). */
  role: string;
  granularity: KbApprovalGranularity;
  ord: number;
  /** Bước này có được SỬA nội dung FAQ hay chỉ soát (dữ liệu, không phải quyền API). */
  can_edit: boolean;
  /** `true` = hàng cấu hình dùng chung; `false` = tenant đã ghi đè bước này. */
  shared: boolean;
  /**
   * R-13 — danh mục bước này áp dụng; `null` = MỌI danh mục (chuỗi đáy). Bốn trường
   * R-13 để `?` như `pending_total`: backend LUÔN trả, nhưng kiểu optional giữ mọi
   * fixture/caller cũ hợp lệ (FE đọc đều có mặc định an toàn).
   */
  category_id?: number | null;
  /** Mã danh mục — nửa thứ hai của khoá tab `(stage_key, category_slug)`. */
  category_slug?: string;
  category_label?: string;
  sod_mode?: KbApprovalSodMode;
  /** Số FAQ đang chờ ở bước này — badge trên tab. Chỉ có ở `/chain`. */
  pending_total?: number;
  /** Người đang xem có vai của bước ⇒ hiện nút Duyệt/Từ chối. */
  can_act: boolean;
  /** `can_edit` ∧ `can_act` ⇒ hiện nút Sửa ở hàng chờ. */
  can_edit_here: boolean;
  /** Bước cuối: "đồng ý" ở đây mới PHÁT HÀNH (đường duy nhất vào T1). */
  is_final: boolean;
}

/**
 * `GET /kb/approval/chain` — nguồn DUY NHẤT của các bước duyệt.
 *
 * `stages: []` ⇒ tenant chưa cấu hình chuỗi: ẩn toàn bộ bề mặt duyệt, FAQ vẫn theo
 * đường phát hành trực tiếp như trước (degrade-to-resolvable, không fail-shut).
 */
export interface KbApprovalChain {
  stages: KbApprovalStage[];
  /** `stage_key` của bước cuối; `""` khi không có chuỗi. */
  final_stage_key: string;
  granularities: KbApprovalGranularity[];
  /** Danh mục đã hỏi (`?category=`); `""` = chuỗi dùng chung. */
  category_slug?: string;
  /**
   * Bước CHỈ cấu hình theo danh mục mà lời gọi không có danh mục — backend **không
   * chọn hộ** (đường quyết định trả 409 `STAGE_AMBIGUOUS` cho đúng trạng thái này).
   */
  ambiguous?: KbApprovalAmbiguity[];
  /**
   * D-A2 (R-12): bước mà vai của nó KHÔNG còn quyền `kb.faq.edit` ⇒ **không ai quyết
   * được**. Khác hẳn "hết việc": hàng chờ rỗng vì bị đóng băng, không phải vì xong.
   */
  warnings?: KbApprovalWarning[];
}

/** Một bước không phân giải được vì thiếu danh mục (R-13). */
export interface KbApprovalAmbiguity {
  stage_key: string;
  category_ids: number[];
  category_labels: string[];
  /** Luôn là `STAGE_AMBIGUOUS` — màn khoá theo MÃ, không theo câu tiếng Việt. */
  code: string;
  message_vi: string;
}

/**
 * Một cảnh báo D-A2 — một dòng `kb_approval_stage` hỏng (producer:
 * `knowledge/approval_consistency.py`, T-7). `pending` = THIỆT HẠI thật: số FAQ đang
 * đóng băng sau bước đó. `role` là vai đã MẤT quyền ⇒ không ai quyết được ở đây.
 */
export interface KbApprovalWarning {
  /** `APPROVAL_STAGE_UNACTIONABLE`. */
  code: string;
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
  stage_key: string;
  stage_id: number;
  role: string;
  pending: number;
  message_vi: string;
}

/**
 * `GET /kb/approval/stages` — chuỗi NHƯ ĐÃ CẤU HÌNH (không phải chuỗi đã phân giải).
 *
 * Màn quản trị phải thấy cả hàng dùng chung và hàng theo danh mục cạnh nhau: quyết
 * định "danh mục nào đi qua bước nào" chính là việc của bề mặt này. Từ vựng
 * (`granularities`/`statuses`/`sod_modes`) đi kèm dữ liệu nên FE không tự đánh lại.
 */
export interface KbApprovalStageRow {
  id: number;
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
  category_id: number | null;
  category_slug: string | null;
  category_label: string | null;
  stage_key: string;
  label: string;
  role: string;
  granularity: KbApprovalGranularity;
  can_edit: boolean;
  ord: number;
  status: string;
  sod_mode: KbApprovalSodMode;
}

export interface KbApprovalStageList {
  stages: KbApprovalStageRow[]; total: number;
  warnings: KbApprovalWarning[];
  granularities: KbApprovalGranularity[];
  statuses: string[];
  sod_modes: KbApprovalSodMode[];
}

/** Thân `POST /kb/approval/stages`. `category` rỗng = bước dùng chung. */
export interface KbApprovalStageInput {
  stage_key: string;
  label: string;
  role: string;
  category?: string;
  granularity?: KbApprovalGranularity;
  can_edit?: boolean;
  ord?: number;
  sod_mode?: KbApprovalSodMode;
  status?: string;
}

/** Thân `PATCH /kb/approval/stages/{id}`. `stage_key`/`category` KHÔNG sửa được. */
export type KbApprovalStagePatch = Partial<Omit<KbApprovalStageInput, "stage_key" | "category">>;

/**
 * `GET /kb/approval/queue?stage=<stage_key>` — FAQ đang chờ ở MỘT bước.
 *
 * Gồm cả `candidate` và `changes_requested`: hàng bị cấp trên gửi lại vẫn "đang chờ
 * ở đây", ẩn đi là mất việc. `stage_key` lạ ⇒ 409 `STAGE_NOT_FOUND` (danh sách rỗng
 * cho một khoá gõ sai bị đọc thành "không còn gì phải làm").
 */
export interface KbApprovalQueue {
  stage: KbApprovalStage;
  faq: KbFaq[];
  total: number;
}

/**
 * Kết quả `POST /kb/approval/documents/{id}/approve` — phát hành theo VĂN BẢN.
 *
 * Một giao dịch: không tồn tại trạng thái "nửa văn bản đã phát hành".
 * `next_stage === null` ⇒ quyết định này CHÍNH LÀ lần phát hành.
 */
export interface KbDocumentRelease {
  document_id: number;
  stage: KbApprovalStage;
  published_faq_ids: number[];
  advanced_faq_ids: number[];
  next_stage: KbApprovalStage | null;
}
