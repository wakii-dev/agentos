/**
 * Chữ hiển thị của `lib/adminApi.ts` (nhãn cờ, nguồn giá trị, trạng thái, lỗi) dưới
 * dạng message descriptor (spec ui-i18n-en). Tách file riêng để `adminApi.ts` không
 * vượt ngân sách kích thước; các hàm ở `adminApi.ts` gọi `t()` lúc hiển thị.
 */
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

/**
 * Nhãn cờ theo **key cờ** (không theo i18n key): backend trả `label` là id
 * message của v2 mà ui-v2 không có bảng i18n. Chép từ `services/ui/src/i18n/vi.json`
 * @54d9eed để giữ đúng chữ người dùng đã quen; cờ chưa có nhãn thì hiện key.
 */
export const FLAG_LABELS: Record<string, MessageDescriptor> = defineMessages({
  "validation.strict_output_schema": { id: "admin.api.flag.validation-strict-output-schema", defaultMessage: "Ràng buộc schema đầu ra", description: "Nhãn cờ tính năng validation.strict_output_schema" },
  "orchestration.cross_domain_enabled": { id: "admin.api.flag.orchestration-cross-domain", defaultMessage: "Điều phối liên miền", description: "Nhãn cờ tính năng orchestration.cross_domain_enabled" },
  "frtai.resubmit_live": { id: "admin.api.flag.frtai-resubmit-live", defaultMessage: "FRTAI · nộp lại thật", description: "Nhãn cờ tính năng frtai.resubmit_live" },
  "frtai.cancel_live": { id: "admin.api.flag.frtai-cancel-live", defaultMessage: "FRTAI · hủy thật", description: "Nhãn cờ tính năng frtai.cancel_live" },
  "redaction.enabled": { id: "admin.api.flag.redaction-enabled", defaultMessage: "Bật che PII", description: "Nhãn cờ tính năng redaction.enabled" },
  "redaction.strict": { id: "admin.api.flag.redaction-strict", defaultMessage: "Chế độ che PII nghiêm ngặt", description: "Nhãn cờ tính năng redaction.strict" },
  "memory.runtime_enabled": { id: "admin.api.flag.memory-runtime", defaultMessage: "Bộ nhớ nhân viên số lúc chạy", description: "Nhãn cờ tính năng memory.runtime_enabled" },
  "integrations.fptchat_enabled": { id: "admin.api.flag.integrations-fptchat", defaultMessage: "Tích hợp FPT Chat", description: "Nhãn cờ tính năng integrations.fptchat_enabled" },
  "ff.rerun_worker": { id: "admin.api.flag.rerun-worker", defaultMessage: "Chạy lại theo nhân viên số", description: "Nhãn cờ tính năng ff.rerun_worker" },
  "ai.synthetic_only": { id: "admin.api.flag.ai-synthetic-only", defaultMessage: "Chế độ chỉ dữ liệu tổng hợp", description: "Nhãn cờ tính năng ai.synthetic_only" },
  "price.crawler_live": { id: "admin.api.flag.price-crawler-live", defaultMessage: "Dò giá · crawl thật", description: "Nhãn cờ tính năng price.crawler_live" },
  "social.publish_live": { id: "admin.api.flag.social-publish-live", defaultMessage: "Đăng bài · đăng thật", description: "Nhãn cờ tính năng social.publish_live" },
  "intake.structured": { id: "admin.api.flag.intake-structured", defaultMessage: "Cổng vào · nhập liệu có cấu trúc", description: "Nhãn cờ tính năng intake.structured" },
  "teams.publish_gate": { id: "admin.api.flag.teams-publish-gate", defaultMessage: "Cổng xuất bản (chạy thử thật)", description: "Nhãn cờ tính năng teams.publish_gate" },
  "intake.mask_open": { id: "admin.api.flag.intake-mask-open", defaultMessage: "Cổng vào · giữ nguyên định danh", description: "Nhãn cờ tính năng intake.mask_open" },
  "devices.standing_approval_enabled": { id: "admin.api.flag.devices-standing-approval", defaultMessage: "Cho phép tự duyệt gửi biểu mẫu trên máy", description: "Nhãn cờ tính năng devices.standing_approval_enabled" },
  "teach.compose_v2": { id: "admin.api.flag.teach-compose-v2", defaultMessage: "Dạy việc · bộ soạn quy trình mới (v2)", description: "Nhãn cờ tính năng teach.compose_v2" },
  "kb.faq_autogen": { id: "admin.api.flag.kb-faq-autogen", defaultMessage: "Tự sinh FAQ khi tải văn bản lên", description: "Nhãn cờ tính năng kb.faq_autogen" },
});

/** Mô tả cờ theo key cờ — chỉ cờ có mô tả ở đây mới hiện mô tả dưới công tắc. */
export const FLAG_DESCRIPTIONS: Record<string, MessageDescriptor> = defineMessages({
  "devices.standing_approval_enabled": {
    id: "admin.api.flag-desc.devices-standing-approval",
    defaultMessage:
      "Cho người dùng chọn “Tự duyệt các lần sau” khi xác nhận gửi biểu mẫu trên máy (spec mcp-enablement R-13). Tắt cờ thì mọi lần gửi biểu mẫu trên máy đều dừng hỏi lại, và các tự duyệt đang có thôi được áp dụng.",
    description: "Mô tả cờ devices.standing_approval_enabled",
  },
  "teach.compose_v2": {
    id: "admin.api.flag-desc.teach-compose-v2",
    defaultMessage:
      "Phiên Dạy việc MỚI của chuỗi dùng bộ soạn quy trình v2 (spec teach-compose-v2). Bản nháp đã mở giữ nguyên bộ soạn của nó; tắt cờ thì phiên mới quay về bộ soạn cũ ngay.",
    description: "Mô tả cờ teach.compose_v2",
  },
  "kb.faq_autogen": {
    id: "admin.api.flag-desc.kb-faq-autogen",
    defaultMessage:
      "Tắt để FAQ chỉ do quy trình biên soạn (hybrid) tạo; văn bản mới không được tự sinh FAQ.",
    description: "Mô tả cờ kb.faq_autogen",
  },
});

/** Nguồn giá trị đang có hiệu lực của một cờ / một dòng RBAC. */
export const SOURCE_LABELS: Record<string, MessageDescriptor> = defineMessages({
  tenant: { id: "admin.api.source.tenant", defaultMessage: "Riêng tenant", description: "Nguồn giá trị: đặt riêng cho pháp nhân" },
  env: { id: "admin.api.source.env", defaultMessage: "Biến môi trường", description: "Nguồn giá trị: biến môi trường" },
  default: { id: "admin.api.source.default", defaultMessage: "Mặc định nền tảng", description: "Nguồn giá trị: mặc định nền tảng" },
  db: { id: "admin.api.source.db", defaultMessage: "Đã tuỳ chỉnh", description: "Nguồn giá trị: đã tuỳ chỉnh trong DB" },
  open_all: { id: "admin.api.source.open-all", defaultMessage: "Mọi vai trò", description: "Nguồn quyền: mở cho mọi vai trò" },
});

/** Nhãn ba công tắc của policy che dữ liệu (dùng ở DomainGovernancePanel). */
export const REDACTION_FIELD_LABELS = defineMessages({
  mask_identity: { id: "admin.api.redaction.mask-identity", defaultMessage: "Che danh tính (tên, MST, số hóa đơn)", description: "Công tắc che danh tính trong policy che dữ liệu" },
  mask_sample_values: { id: "admin.api.redaction.mask-sample-values", defaultMessage: "Che giá trị mẫu", description: "Công tắc che giá trị mẫu" },
  preserve_deidentified_amounts: { id: "admin.api.redaction.preserve-amounts", defaultMessage: "Giữ lại số tiền đã ẩn danh", description: "Công tắc giữ số tiền đã ẩn danh" },
});

export const ADMIN_API_MSG = defineMessages({
  statusActive: { id: "admin.api.status.active", defaultMessage: "Đang dùng", description: "Trạng thái pháp nhân/lĩnh vực: active" },
  statusInactive: { id: "admin.api.status.inactive", defaultMessage: "Đã tắt", description: "Trạng thái pháp nhân/lĩnh vực: inactive" },
  errorFallback: { id: "admin.api.error.fallback", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung khi gọi API quản trị thất bại" },
  error403: { id: "admin.api.error.forbidden", defaultMessage: "Bạn chưa được cấp quyền cho thao tác này. Liên hệ quản trị nền tảng.", description: "Lỗi 403 khi gọi API quản trị" },
  error422: { id: "admin.api.error.invalid", defaultMessage: "Dữ liệu chưa hợp lệ — kiểm tra lại các trường rồi thử lại.", description: "Lỗi 422 khi gọi API quản trị" },
  error409: { id: "admin.api.error.conflict", defaultMessage: "Dữ liệu đã tồn tại hoặc vừa được người khác thay đổi — tải lại rồi thử lại.", description: "Lỗi 409 khi gọi API quản trị" },
  error503: { id: "admin.api.error.unavailable", defaultMessage: "Dịch vụ phụ thuộc tạm thời không khả dụng. Thử lại sau ít phút.", description: "Lỗi 503 khi gọi API quản trị" },
});
