/**
 * Chữ của thẻ "Tự duyệt" (`/admin/auto-approval`, spec approval-policy-admin R-9). Một file cho
 * panel + editor + hàng chuỗi để mỗi `.tsx` dưới ngưỡng 300 dòng. Bản EN ở `i18n/en/admin.json`.
 */
import { defineMessages, t } from "@/lib/i18n";

export const AUTO_APPROVAL_MSG = defineMessages({
  desc: { id: "admin.auto-approval.desc", defaultMessage: "Chọn bước duyệt nào được duyệt tự động, ở chuỗi nào. Mặc định mọi bước cần người duyệt. Bạn là người chịu trách nhiệm cho các bước đặt tự duyệt; mọi thay đổi được ghi nhật ký.", description: "Mô tả dưới tiêu đề thẻ Tự duyệt" },
  title: { id: "admin.auto-approval.title", defaultMessage: "Bước duyệt theo nhân viên số và quy trình", description: "Tiêu đề vùng cây bước duyệt" },
  loading: { id: "admin.auto-approval.loading", defaultMessage: "Đang tải danh mục bước duyệt…", description: "Spinner tải danh mục" },
  loadError: { id: "admin.auto-approval.load-error", defaultMessage: "Không tải được danh mục bước duyệt.", description: "Lỗi tải danh mục" },
  emptyTitle: { id: "admin.auto-approval.empty-title", defaultMessage: "Chưa có quy trình đã phát hành nào có bước duyệt", description: "Trạng thái rỗng" },
  emptyHint: { id: "admin.auto-approval.empty-hint", defaultMessage: "Danh mục tự sinh từ các quy trình đã phát hành; quy trình mới hiện ở đây với chế độ cần người duyệt.", description: "Gợi ý trạng thái rỗng" },
  workerOpen: { id: "admin.auto-approval.worker-open", defaultMessage: "▸ {name} ({count} quy trình)", description: "Nút mở nhóm nhân viên số; {name} = tên, {count} = số quy trình" },
  workerClose: { id: "admin.auto-approval.worker-close", defaultMessage: "▾ {name} ({count} quy trình)", description: "Nút đóng nhóm nhân viên số" },
  flowHeading: { id: "admin.auto-approval.flow-heading", defaultMessage: "Quy trình {name}", description: "Tiêu đề một quy trình trong cây; {name} = tên quy trình" },
  stepOpenAria: { id: "admin.auto-approval.step-open-aria", defaultMessage: "Mở bước duyệt {title}", description: "aria-label nút mở một bước duyệt" },
  stepLocked: { id: "admin.auto-approval.step-locked", defaultMessage: "Khoá", description: "Badge bước không đặt tự duyệt được" },
  badgeReview: { id: "admin.auto-approval.badge-review", defaultMessage: "Cần xem lại", description: "Badge: bước đã đổi từ lúc đặt luật, đang cần người duyệt" },
  badgeAttention: { id: "admin.auto-approval.badge-attention", defaultMessage: "Cần chú ý", description: "Badge: luật không dùng được lúc chạy (vd PAT hết hạn), đang cần người duyệt" },
  badgeAdminPat: { id: "admin.auto-approval.badge-admin-pat", defaultMessage: "Dùng PAT của bạn", description: "Badge: lệnh ghi sau bước này dùng PAT của người đặt luật khi tự duyệt" },
  editorAria: { id: "admin.auto-approval.editor-aria", defaultMessage: "Bước duyệt {title}", description: "aria-label vùng sửa một bước duyệt" },
  meaning: { id: "admin.auto-approval.meaning", defaultMessage: "Ý nghĩa: {text}", description: "Gợi ý cho người duyệt của bước" },
  writesTitle: { id: "admin.auto-approval.writes-title", defaultMessage: "Duyệt bước này cho phép chạy", description: "Tiêu đề danh sách lệnh ghi do bước mở" },
  writeRow: { id: "admin.auto-approval.write-row", defaultMessage: "{title} — {server} · kỹ năng {skill} · mức {level}", description: "Một lệnh ghi; {server} = hệ thống, {skill} = mã kỹ năng, {level} = mức L" },
  noWrites: { id: "admin.auto-approval.no-writes", defaultMessage: "Bước này không mở lệnh ghi nào ra hệ thống ngoài.", description: "Bước không gác lệnh ghi nào" },
  locked: { id: "admin.auto-approval.locked", defaultMessage: "Không đặt tự duyệt được: {reason}", description: "Bước không eligible; {reason} = lý do" },
  refusalNotAllowed: { id: "admin.auto-approval.refusal-not-allowed", defaultMessage: "quy trình không đánh dấu bước này được phép tự duyệt.", description: "Lý do khoá: thiếu cờ cho phép" },
  refusalEditable: { id: "admin.auto-approval.refusal-editable", defaultMessage: "người duyệt sửa được dữ liệu ở bước này nên luôn cần người.", description: "Lý do khoá: bước có ô sửa" },
  refusalGone: { id: "admin.auto-approval.refusal-gone", defaultMessage: "bước không còn trong quy trình hiện hành.", description: "Lý do khoá: bước đã bị xoá" },
  tenantsCaption: { id: "admin.auto-approval.tenants-caption", defaultMessage: "Chế độ theo từng chuỗi", description: "Caption bảng chuỗi" },
  colTenant: { id: "admin.auto-approval.col-tenant", defaultMessage: "Chuỗi", description: "Cột chuỗi" },
  colMode: { id: "admin.auto-approval.col-mode", defaultMessage: "Chế độ hiện tại", description: "Cột chế độ" },
  colWritesAs: { id: "admin.auto-approval.col-writes-as", defaultMessage: "Ghi bằng tài khoản", description: "Cột lệnh ghi đứng tên ai" },
  setBy: { id: "admin.auto-approval.set-by", defaultMessage: "Đặt bởi {who} lúc {when}", description: "Ai đặt luật, lúc nào" },
  modeLegend: { id: "admin.auto-approval.mode-legend", defaultMessage: "Chế độ cho các chuỗi đã chọn", description: "Legend nhóm radio chế độ" },
  modeRequire: { id: "admin.auto-approval.mode-require", defaultMessage: "Luôn cần người duyệt", description: "Chế độ require" },
  modeAuto: { id: "admin.auto-approval.mode-auto", defaultMessage: "Tự duyệt (thay mặt bạn)", description: "Chế độ auto" },
  modeInherit: { id: "admin.auto-approval.mode-inherit", defaultMessage: "Theo người đã duyệt quy trình cha", description: "Chế độ inherit_parent" },
  fallbackLabel: { id: "admin.auto-approval.fallback-label", defaultMessage: "Khi quy trình cha không có người duyệt", description: "Nhãn ô chọn dự phòng" },
  fallbackRequire: { id: "admin.auto-approval.fallback-require", defaultMessage: "Cần người duyệt", description: "Dự phòng require" },
  fallbackAuto: { id: "admin.auto-approval.fallback-auto", defaultMessage: "Tự duyệt thay mặt bạn", description: "Dự phòng auto" },
  confirmPat: { id: "admin.auto-approval.confirm-pat", defaultMessage: "Ghi bằng PAT của bạn", description: "Checkbox xác nhận lệnh ghi dùng PAT của người đặt" },
  confirmPatHint: { id: "admin.auto-approval.confirm-pat-hint", defaultMessage: "Ở các chuỗi có nhãn \"Dùng PAT của bạn\", lệnh ghi sau bước này dùng mã truy cập (PAT) của chính bạn.", description: "Giải thích checkbox PAT" },
  pickOne: { id: "admin.auto-approval.pick-one", defaultMessage: "Chọn ít nhất một chuỗi để lưu.", description: "Gợi ý khi chưa tick chuỗi nào" },
  save: { id: "admin.auto-approval.save", defaultMessage: "Lưu cho các chuỗi đã chọn", description: "Nút lưu" },
  saved: { id: "admin.auto-approval.saved", defaultMessage: "Đã lưu chế độ cho: {entities}.", description: "Thông báo đã lưu; {entities} = các chuỗi" },
  saveError: { id: "admin.auto-approval.save-error", defaultMessage: "Không lưu được chế độ tự duyệt.", description: "Lỗi lưu" },
  tenantReason: { id: "admin.auto-approval.tenant-reason", defaultMessage: "{entity}: {reason}", description: "Lý do từ chối theo chuỗi" },
  actorOwner: { id: "admin.auto-approval.actor-owner", defaultMessage: "chủ kỹ năng", description: "Lệnh ghi dùng tài khoản chủ kỹ năng" },
  actorApprover: { id: "admin.auto-approval.actor-approver", defaultMessage: "người duyệt", description: "Lệnh ghi dùng PAT người duyệt" },
  actorRunner: { id: "admin.auto-approval.actor-runner", defaultMessage: "người chạy", description: "Lệnh ghi dùng tài khoản người chạy" },
  actorService: { id: "admin.auto-approval.actor-service", defaultMessage: "tài khoản dịch vụ", description: "Lệnh ghi dùng tài khoản dịch vụ" },
  actorItem: { id: "admin.auto-approval.actor-item", defaultMessage: "người phụ trách từng mục", description: "Lệnh ghi đứng tên người của từng mục (vd người theo dõi ticket)" },
  actorUnknown: { id: "admin.auto-approval.actor-unknown", defaultMessage: "chưa rõ", description: "Không biết tài khoản ghi" },
});

const M = AUTO_APPROVAL_MSG;

const ACTOR = {
  owner: M.actorOwner, approver: M.actorApprover, runner: M.actorRunner,
  service: M.actorService, item: M.actorItem,
} as const;

/** Nhãn tài khoản ghi (`actor_kind`); mã lạ ⇒ "chưa rõ". */
export function actorLabel(kind: string): string {
  return t(ACTOR[kind as keyof typeof ACTOR] ?? M.actorUnknown);
}

const MODE = { require: M.modeRequire, auto: M.modeAuto, inherit_parent: M.modeInherit } as const;

export function modeLabel(mode: string): string {
  const desc = MODE[mode as keyof typeof MODE];
  return desc ? t(desc) : mode;
}

/** Lý do bước bị khoá (`refusal` của server). */
export function refusalLabel(refusal: string | null): string {
  if (refusal === "editable_inputs") return t(M.refusalEditable);
  if (refusal === "not_an_approval_step") return t(M.refusalGone);
  return t(M.refusalNotAllowed);
}
