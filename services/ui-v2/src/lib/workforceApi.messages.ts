/**
 * Nhãn hiển thị của `lib/workforceApi.ts` (Nhân viên số, sơ đồ tổ chức, đề xuất loại
 * kỹ năng) — message descriptor, dịch lúc render qua `t()` (spec ui-i18n-en T-9).
 * Tách file riêng để `workforceApi.ts` không vượt ngân sách kích thước.
 */
import { defineMessages, type MessageDescriptor } from "@/lib/i18n";

export const WORKFORCE_API_MSG = defineMessages({
  visPersonal: { id: "work.workforce-api.visibility.personal", defaultMessage: "Riêng tôi", description: "Phạm vi thấy nhân viên số: chỉ người tạo" },
  visDepartment: { id: "work.workforce-api.visibility.department", defaultMessage: "Trong bộ phận", description: "Phạm vi thấy nhân viên số: trong bộ phận" },
  visTenant: { id: "work.workforce-api.visibility.tenant", defaultMessage: "Toàn chuỗi", description: "Phạm vi thấy nhân viên số: toàn chuỗi (pháp nhân)" },
  visHo: { id: "work.workforce-api.visibility.ho", defaultMessage: "Toàn tập đoàn", description: "Phạm vi thấy nhân viên số: toàn tập đoàn" },
  wpCluster: { id: "work.workforce-api.workplace.cluster", defaultMessage: "Máy chủ nền tảng", description: "Nơi làm việc của nhân viên số: máy chủ nền tảng" },
  wpWorkstation: { id: "work.workforce-api.workplace.workstation", defaultMessage: "Máy người dùng", description: "Nơi làm việc của nhân viên số: máy của người dùng" },
  wpAny: { id: "work.workforce-api.workplace.any", defaultMessage: "Nơi nào cũng được", description: "Nơi làm việc của nhân viên số: bất kỳ" },
  kindDivision: { id: "work.workforce-api.org-kind.division", defaultMessage: "Khối", description: "Loại đơn vị tổ chức: khối" },
  kindDepartment: { id: "work.workforce-api.org-kind.department", defaultMessage: "Phòng", description: "Loại đơn vị tổ chức: phòng" },
  kindUnit: { id: "work.workforce-api.org-kind.unit", defaultMessage: "Bộ phận", description: "Loại đơn vị tổ chức: bộ phận (cũng là mặc định)" },
  statusActive: { id: "work.workforce-api.worker-status.active", defaultMessage: "Đang làm", description: "Trạng thái nhân viên số: đang hoạt động" },
  statusDisabled: { id: "work.workforce-api.worker-status.disabled", defaultMessage: "Tạm dừng", description: "Trạng thái nhân viên số: tạm dừng" },
  statusDeprecated: { id: "work.workforce-api.worker-status.deprecated", defaultMessage: "Sắp ngừng", description: "Trạng thái nhân viên số: sắp ngừng" },
  statusArchived: { id: "work.workforce-api.worker-status.archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái nhân viên số: đã lưu trữ" },
  propPending: { id: "work.workforce-api.proposal-status.pending", defaultMessage: "Chờ duyệt", description: "Trạng thái đề xuất loại kỹ năng: chờ duyệt" },
  propApproved: { id: "work.workforce-api.proposal-status.approved", defaultMessage: "Đã duyệt", description: "Trạng thái đề xuất: đã duyệt" },
  propRejected: { id: "work.workforce-api.proposal-status.rejected", defaultMessage: "Bị từ chối", description: "Trạng thái đề xuất: bị từ chối" },
  propWithdrawn: { id: "work.workforce-api.proposal-status.withdrawn", defaultMessage: "Đã rút", description: "Trạng thái đề xuất: người đề xuất đã rút" },
  actProposed: { id: "work.workforce-api.proposal-action.proposed", defaultMessage: "Gửi đề xuất", description: "Hành động trong lịch sử đề xuất: gửi" },
  actEdited: { id: "work.workforce-api.proposal-action.edited", defaultMessage: "Sửa đề xuất", description: "Hành động trong lịch sử đề xuất: sửa" },
  actApproved: { id: "work.workforce-api.proposal-action.approved", defaultMessage: "Duyệt", description: "Hành động trong lịch sử đề xuất: duyệt" },
  actRejected: { id: "work.workforce-api.proposal-action.rejected", defaultMessage: "Từ chối", description: "Hành động trong lịch sử đề xuất: từ chối" },
  actWithdrawn: { id: "work.workforce-api.proposal-action.withdrawn", defaultMessage: "Rút lại", description: "Hành động trong lịch sử đề xuất: rút lại" },
  delegationApproval: { id: "work.workforce-api.delegation.needs-approval", defaultMessage: "L{n} · cần người duyệt", description: "Cấp uỷ quyền L3+ — cần người duyệt trước khi chạy; {n} = số cấp" },
  delegationAuto: { id: "work.workforce-api.delegation.auto", defaultMessage: "L{n} · tự chạy", description: "Cấp uỷ quyền L0–L2 — tự chạy; {n} = số cấp" },
  noShift: { id: "work.workforce-api.ok-rate.none", defaultMessage: "Chưa có ca", description: "Tỉ lệ đạt khi chưa có ca làm nào" },
  okRate: { id: "work.workforce-api.ok-rate.value", defaultMessage: "{pct}% đạt", description: "Tỉ lệ ca làm đạt; {pct} = phần trăm đã làm tròn" },
  errGeneric: { id: "work.workforce-api.error.generic", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung mặc định khi thao tác nhân viên số thất bại" },
  errForbidden: { id: "work.workforce-api.error.forbidden", defaultMessage: "Bạn chưa được cấp quyền cho thao tác này — liên hệ quản trị nền tảng.", description: "Lỗi 403 khi thao tác nhân viên số" },
  errNotFound: { id: "work.workforce-api.error.not-found", defaultMessage: "Không tìm thấy dữ liệu — có thể đã bị đổi hoặc bạn không có quyền xem.", description: "Lỗi 404 khi thao tác nhân viên số" },
});

const M = WORKFORCE_API_MSG;

/** `roster_store.VISIBILITIES` — descriptor, dịch lúc render bằng `t()`. */
export const VISIBILITY_LABELS: Record<string, MessageDescriptor> = {
  personal: M.visPersonal,
  department: M.visDepartment,
  tenant: M.visTenant,
  ho: M.visHo,
};

/** `roster_store.WORKPLACES` — descriptor, dịch lúc render bằng `t()`. */
export const WORKPLACE_LABELS: Record<string, MessageDescriptor> = {
  cluster: M.wpCluster,
  workstation: M.wpWorkstation,
  any: M.wpAny,
};

/** `org_units.kind` — `org_seed._KINDS` */
export const ORG_UNIT_KIND_LABELS: Record<string, MessageDescriptor> = {
  division: M.kindDivision,
  department: M.kindDepartment,
  unit: M.kindUnit,
};

export interface ChipDef {
  msg: MessageDescriptor;
  cls: string;
}

/** `roster_store.STATUSES` */
export const WORKER_STATUS: Record<string, ChipDef> = {
  active: { msg: M.statusActive, cls: "bg-status-ok-bg text-status-ok" },
  disabled: { msg: M.statusDisabled, cls: "bg-status-warn-bg text-status-warn" },
  deprecated: { msg: M.statusDeprecated, cls: "bg-status-warn-bg text-status-warn" },
  archived: { msg: M.statusArchived, cls: "bg-line-soft text-muted" },
};

/** Trạng thái đề xuất — `skill_types/proposals.py`. */
export const PROPOSAL_STATUS: Record<string, ChipDef> = {
  pending: { msg: M.propPending, cls: "bg-status-info-bg text-status-info" },
  approved: { msg: M.propApproved, cls: "bg-status-ok-bg text-status-ok" },
  rejected: { msg: M.propRejected, cls: "bg-status-err-bg text-status-err" },
  withdrawn: { msg: M.propWithdrawn, cls: "bg-line-soft text-muted" },
};

export const PROPOSAL_ACTION_LABELS: Record<string, MessageDescriptor> = {
  proposed: M.actProposed,
  edited: M.actEdited,
  approved: M.actApproved,
  rejected: M.actRejected,
  withdrawn: M.actWithdrawn,
};
