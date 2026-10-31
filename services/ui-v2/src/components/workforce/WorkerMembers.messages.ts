/** Chữ của `WorkerMembers.tsx` (người được giao của một nhân viên số) — tách riêng để giữ ngân sách kích thước. */
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";
import type { MemberKind, MemberRole } from "@/lib/workforceApi";

export const MEMBERS_MSG = defineMessages({
  roleOwner: { id: "work.worker.members.role.owner", defaultMessage: "Quản lý", description: "Vai trò thành viên: quản lý" },
  roleUser: { id: "work.worker.members.role.user", defaultMessage: "Người dùng", description: "Vai trò thành viên: người dùng" },
  roleApprover: { id: "work.worker.members.role.approver", defaultMessage: "Người duyệt", description: "Vai trò thành viên: người duyệt" },
  hintOwner: { id: "work.worker.members.role-hint.owner", defaultMessage: "Sửa được hồ sơ và danh sách thành viên.", description: "Giải thích vai trò quản lý" },
  hintUser: { id: "work.worker.members.role-hint.user", defaultMessage: "Chạy được các quy trình của nhân viên số này.", description: "Giải thích vai trò người dùng" },
  hintApprover: { id: "work.worker.members.role-hint.approver", defaultMessage: "Nhận phiếu duyệt của các bước cần duyệt.", description: "Giải thích vai trò người duyệt" },
  kindUser: { id: "work.worker.members.kind.user", defaultMessage: "Người", description: "Loại thành viên: một người" },
  kindOrgUnit: { id: "work.worker.members.kind.org-unit", defaultMessage: "Bộ phận", description: "Loại thành viên: cả một bộ phận" },
  title: { id: "work.worker.members.title", defaultMessage: "Người được giao", description: "Tiêu đề thẻ người được giao" },
  count: { id: "work.worker.members.count", defaultMessage: "{n, plural, other {# thành viên}}", description: "Số thành viên được giao" },
  intro: { id: "work.worker.members.intro", defaultMessage: "Chỉ người được giao mới thấy và chạy được quy trình của nhân viên số này.", description: "Giới thiệu thẻ người được giao" },
  loading: { id: "work.worker.members.loading", defaultMessage: "Đang tải danh sách người được giao…", description: "Spinner khi tải danh sách" },
  loadError: { id: "work.worker.members.load-error", defaultMessage: "Không đọc được danh sách người được giao.", description: "Lỗi đọc danh sách người được giao" },
  empty: { id: "work.worker.members.empty", defaultMessage: "Chưa giao cho ai. Thêm người hoặc bộ phận bên dưới.", description: "Khi chưa có người được giao" },
  grantedBy: { id: "work.worker.members.granted-by", defaultMessage: " · do {who} giao", description: "Người đã giao (giữ dấu cách và dấu chấm giữa ở đầu); {who} = tên đăng nhập" },
  revokeAria: { id: "work.worker.members.revoke-aria", defaultMessage: "Thu hồi {role} của {name}", description: "aria-label nút thu hồi; {role} = vai trò, {name} = tên thành viên" },
  revokeTitle: { id: "work.worker.members.revoke-title", defaultMessage: "Thu hồi quyền", description: "Tiêu đề hộp xác nhận thu hồi" },
  revoking: { id: "work.worker.members.revoking", defaultMessage: "Đang thu hồi…", description: "Spinner khi đang thu hồi" },
  cancel: { id: "work.worker.members.cancel", defaultMessage: "Huỷ", description: "Nút huỷ hộp thu hồi" },
  revoke: { id: "work.worker.members.revoke", defaultMessage: "Thu hồi", description: "Nút xác nhận thu hồi" },
  revokeText: { id: "work.worker.members.revoke-text", defaultMessage: "Thu hồi vai trò {role} của <b>{name}</b>? Quyền mất ngay; muốn cấp lại thì giao việc lần nữa.", description: "Câu hỏi xác nhận thu hồi; {role} = vai trò, {name} in đậm qua thẻ <b>" },
  revokeError: { id: "work.worker.members.revoke-error", defaultMessage: "Không thu hồi được quyền của thành viên này.", description: "Lỗi thu hồi quyền" },
  readOnly: { id: "work.worker.members.read-only", defaultMessage: "Bạn chỉ có quyền xem danh sách này. Liên hệ người quản lý nhân viên số để thay đổi.", description: "Khi chỉ có quyền xem danh sách thành viên" },
  assignTo: { id: "work.worker.members.assign-to", defaultMessage: "Giao cho", description: "Chú thích nhóm chọn loại thành viên" },
  userRefLabel: { id: "work.worker.members.user-ref-label", defaultMessage: "Tài khoản người dùng", description: "Nhãn ô tài khoản người dùng" },
  unitRefLabel: { id: "work.worker.members.unit-ref-label", defaultMessage: "Mã bộ phận", description: "Nhãn ô mã bộ phận" },
  userRefHint: { id: "work.worker.members.user-ref-hint", defaultMessage: "Tên đăng nhập trong hệ thống, ví dụ: finance.lead", description: "Gợi ý ô tài khoản; finance.lead là ví dụ" },
  unitRefHint: { id: "work.worker.members.unit-ref-hint", defaultMessage: "Mã bộ phận trong sơ đồ tổ chức, ví dụ: finance-reconciliation", description: "Gợi ý ô mã bộ phận; finance-reconciliation là ví dụ" },
  roleLabel: { id: "work.worker.members.role-label", defaultMessage: "Vai trò", description: "Nhãn ô chọn vai trò" },
  addError: { id: "work.worker.members.add-error", defaultMessage: "Không giao được cho thành viên này.", description: "Lỗi khi giao việc cho thành viên" },
  assign: { id: "work.worker.members.assign", defaultMessage: "Giao việc", description: "Nút giao việc cho thành viên" },
  assigning: { id: "work.worker.members.assigning", defaultMessage: "Đang giao…", description: "Spinner khi đang giao" },
});

const M = MEMBERS_MSG;

export const ROLE_LABELS: Record<MemberRole, MessageDescriptor> = {
  owner: M.roleOwner,
  user: M.roleUser,
  approver: M.roleApprover,
};

export const ROLE_HINTS: Record<MemberRole, MessageDescriptor> = {
  owner: M.hintOwner,
  user: M.hintUser,
  approver: M.hintApprover,
};

export const KIND_LABELS: Record<MemberKind, MessageDescriptor> = {
  user: M.kindUser,
  org_unit: M.kindOrgUnit,
};
