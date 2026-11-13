/** Chữ hiển thị của `DomainGovernancePanel.tsx` (spec ui-i18n-en). */
import { defineMessages } from "@/lib/i18n";

export const MSG = defineMessages({
  colFeature: { id: "admin.domains.governance.col-feature", defaultMessage: "Tính năng", description: "Cột tính năng của bảng policy che dữ liệu" },
  colIdentity: { id: "admin.domains.governance.col-identity", defaultMessage: "Che danh tính", description: "Cột che danh tính" },
  colSample: { id: "admin.domains.governance.col-sample", defaultMessage: "Che giá trị mẫu", description: "Cột che giá trị mẫu" },
  colAmounts: { id: "admin.domains.governance.col-amounts", defaultMessage: "Giữ số tiền ẩn danh", description: "Cột giữ số tiền ẩn danh" },
  colVersion: { id: "admin.domains.governance.col-version", defaultMessage: "Phiên bản", description: "Cột phiên bản" },
  nistSaved: { id: "admin.domains.governance.nist-saved", defaultMessage: "Đã lưu hồ sơ NIST — phiên bản {version}.", description: "Thông báo sau khi lưu hồ sơ NIST; {version} = số phiên bản" },
  nistSaveError: { id: "admin.domains.governance.nist-save-error", defaultMessage: "Không lưu được hồ sơ NIST.", description: "Lỗi lưu hồ sơ NIST" },
  redactionSaved: { id: "admin.domains.governance.redaction-saved", defaultMessage: "Đã lưu policy che dữ liệu “{feature}” — phiên bản {version}.", description: "Thông báo sau khi lưu policy; {feature} = mã tính năng" },
  redactionSaveError: { id: "admin.domains.governance.redaction-save-error", defaultMessage: "Không lưu được policy che dữ liệu.", description: "Lỗi lưu policy che dữ liệu" },
  heading: { id: "admin.domains.governance.heading", defaultMessage: "Tuân thủ của lĩnh vực <code>{slug}</code>", description: "Tiêu đề; {slug} = mã lĩnh vực (thẻ <code> = chữ đơn cách)" },
  intro: { id: "admin.domains.governance.intro", defaultMessage: "Mỗi lần sửa ở đây được ghi kiểm toán và lưu phiên bản cũ vào lịch sử. Hồ sơ NIST áp theo<strong> nhóm nghiệp vụ</strong>, nên mọi lĩnh vực cùng nhóm sẽ dùng chung bản vừa sửa.", description: "Ghi chú kiểm toán + phạm vi hồ sơ NIST (thẻ <strong>; giữ dấu cách đầu trong thẻ)" },
  nistLoading: { id: "admin.domains.governance.nist-loading", defaultMessage: "Đang tải hồ sơ NIST…", description: "Spinner tải hồ sơ NIST" },
  nistLoadError: { id: "admin.domains.governance.nist-load-error", defaultMessage: "Không tải được hồ sơ NIST.", description: "Lỗi tải hồ sơ NIST" },
  nistForm: { id: "admin.domains.governance.nist-form", defaultMessage: "Hồ sơ NIST của nhóm {vertical}", description: "aria-label form; {vertical} = mã nhóm nghiệp vụ" },
  badge: { id: "admin.domains.governance.badge", defaultMessage: "Nhóm {vertical} · phiên bản {version}", description: "Huy hiệu nhóm + phiên bản hồ sơ NIST" },
  editedBy: { id: "admin.domains.governance.edited-by", defaultMessage: " · sửa bởi {who}", description: "Hậu tố người sửa cuối (giữ dấu cách + chấm giữa ở đầu); {who} = tên đăng nhập" },
  controls: { id: "admin.domains.governance.controls", defaultMessage: "Control bắt buộc (mỗi dòng một mã)", description: "Nhãn ô control bắt buộc" },
  controlsHint: { id: "admin.domains.governance.controls-hint", defaultMessage: "Ví dụ: AC-2, AU-6. Để trống nghĩa là không có control bắt buộc.", description: "Gợi ý ô control" },
  delegation: { id: "admin.domains.governance.delegation", defaultMessage: "Mức uỷ quyền tối đa", description: "Nhãn ô cấp uỷ quyền tối đa" },
  delegationHint: { id: "admin.domains.governance.delegation-hint", defaultMessage: "L1 thấp nhất → L5 cao nhất.", description: "Gợi ý ô cấp uỷ quyền" },
  confidence: { id: "admin.domains.governance.confidence", defaultMessage: "Ngưỡng tin cậy", description: "Nhãn ô ngưỡng tin cậy" },
  confidenceHint: { id: "admin.domains.governance.confidence-hint", defaultMessage: "0–1. Để trống = không đặt.", description: "Gợi ý ô ngưỡng tin cậy" },
  amount: { id: "admin.domains.governance.amount", defaultMessage: "Ngưỡng số tiền (VND)", description: "Nhãn ô ngưỡng số tiền" },
  amountHint: { id: "admin.domains.governance.amount-hint", defaultMessage: "Số nguyên. Để trống = không đặt.", description: "Gợi ý ô ngưỡng số tiền" },
  saving: { id: "admin.domains.governance.saving", defaultMessage: "Đang lưu…", description: "Nút khi đang lưu" },
  saveNist: { id: "admin.domains.governance.save-nist", defaultMessage: "Lưu hồ sơ NIST", description: "Nút lưu hồ sơ NIST" },
  redactionTitle: { id: "admin.domains.governance.redaction-title", defaultMessage: "Policy che dữ liệu (PII)", description: "Tiêu đề mục policy che dữ liệu" },
  redactionLoading: { id: "admin.domains.governance.redaction-loading", defaultMessage: "Đang tải policy che dữ liệu…", description: "Spinner tải policy" },
  redactionLoadError: { id: "admin.domains.governance.redaction-load-error", defaultMessage: "Không tải được policy che dữ liệu.", description: "Lỗi tải policy" },
  redactionEmpty: { id: "admin.domains.governance.redaction-empty", defaultMessage: "Lĩnh vực này chưa có policy che dữ liệu riêng.", description: "Trạng thái rỗng của policy" },
  redactionCaption: { id: "admin.domains.governance.redaction-caption", defaultMessage: "Policy che dữ liệu theo tính năng của lĩnh vực", description: "Caption a11y bảng policy" },
  save: { id: "admin.domains.governance.save", defaultMessage: "Lưu", description: "Nút lưu một dòng policy" },
});

export const REDACTION_COLUMNS = [MSG.colFeature, MSG.colIdentity, MSG.colSample, MSG.colAmounts, MSG.colVersion, null] as const;
