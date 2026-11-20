/**
 * Chữ của thẻ "Tự duyệt" (`/admin/auto-approval`, spec approval-policy-admin R-9, #2290). Một file
 * cho panel + bảng bước của quy trình + dòng bước để mỗi `.tsx` dưới ngưỡng 300 dòng. Bản EN ở
 * `i18n/en/admin.json`.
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
  flowHeading: { id: "admin.auto-approval.flow-heading", defaultMessage: "Quy trình {name}", description: "Nút mở/đóng bảng bước duyệt của một quy trình; {name} = tên quy trình" },
  flowStepCount: { id: "admin.auto-approval.flow-step-count", defaultMessage: "{count} bước duyệt", description: "Số bước duyệt của một quy trình, cạnh tên quy trình" },
  flowTableAria: { id: "admin.auto-approval.flow-table-aria", defaultMessage: "Bước duyệt của quy trình {name}", description: "aria-label vùng bảng bước duyệt của một quy trình" },
  tableCaption: { id: "admin.auto-approval.table-caption", defaultMessage: "Bước duyệt và chế độ theo từng chuỗi của quy trình {name}", description: "Caption (sr-only) bảng bước duyệt" },
  colStep: { id: "admin.auto-approval.col-step", defaultMessage: "Bước duyệt", description: "Cột tên + ý nghĩa của bước" },
  colTool: { id: "admin.auto-approval.col-tool", defaultMessage: "Tool / tác động", description: "Cột lệnh ghi do bước mở: hệ thống, kỹ năng, mức L" },
  colWritesAs: { id: "admin.auto-approval.col-writes-as", defaultMessage: "Ghi bằng tài khoản", description: "Cột lệnh ghi đứng tên ai, theo từng chuỗi" },
  colActions: { id: "admin.auto-approval.col-actions", defaultMessage: "Thao tác", description: "Cột nút Lưu / Huỷ của dòng" },
  stepLocked: { id: "admin.auto-approval.step-locked", defaultMessage: "Khoá", description: "Badge bước không đặt tự duyệt được" },
  badgeReview: { id: "admin.auto-approval.badge-review", defaultMessage: "Cần xem lại", description: "Badge: bước đã đổi từ lúc đặt luật, đang cần người duyệt" },
  badgeAttention: { id: "admin.auto-approval.badge-attention", defaultMessage: "Cần chú ý", description: "Badge: luật không dùng được lúc chạy (vd PAT hết hạn), đang cần người duyệt" },
  badgeAdminPat: { id: "admin.auto-approval.badge-admin-pat", defaultMessage: "Dùng PAT của bạn", description: "Badge: lệnh ghi sau bước này dùng PAT của người đặt luật khi tự duyệt" },
  writeRow: { id: "admin.auto-approval.write-row", defaultMessage: "{title} — {server} · kỹ năng {skill} · mức {level}", description: "Một lệnh ghi; {server} = hệ thống, {skill} = mã kỹ năng, {level} = mức L" },
  noWrites: { id: "admin.auto-approval.no-writes", defaultMessage: "Bước này không mở lệnh ghi nào ra hệ thống ngoài.", description: "Bước không gác lệnh ghi nào" },
  refusalNotAllowed: { id: "admin.auto-approval.refusal-not-allowed", defaultMessage: "Quy trình chưa cho phép tự duyệt bước này.", description: "Lý do khoá: thiếu cờ cho phép" },
  refusalEditable: { id: "admin.auto-approval.refusal-editable", defaultMessage: "Người duyệt phải sửa nội dung trên phiếu.", description: "Lý do khoá: bước có ô sửa" },
  refusalGone: { id: "admin.auto-approval.refusal-gone", defaultMessage: "Bước không còn trong quy trình hiện hành.", description: "Lý do khoá: bước đã bị xoá" },
  notInstalled: { id: "admin.auto-approval.not-installed", defaultMessage: "Chưa cài ở chuỗi này", description: "Ô của chuỗi chưa cài quy trình có bước này" },
  setBy: { id: "admin.auto-approval.set-by", defaultMessage: "Bật bởi {who}, {when}", description: "Ai đặt luật, ngày nào" },
  modeRequire: { id: "admin.auto-approval.mode-require", defaultMessage: "Luôn cần người duyệt", description: "Chế độ require" },
  modeAuto: { id: "admin.auto-approval.mode-auto", defaultMessage: "Tự duyệt (thay mặt bạn)", description: "Chế độ auto" },
  modeInherit: { id: "admin.auto-approval.mode-inherit", defaultMessage: "Theo người đã duyệt quy trình cha", description: "Chế độ inherit_parent" },
  cellModeAria: { id: "admin.auto-approval.cell-mode-aria", defaultMessage: "Chế độ của bước {step} ở chuỗi {entity}", description: "aria-label ô chọn chế độ; {step} = tên bước, {entity} = chuỗi" },
  fallbackLabel: { id: "admin.auto-approval.fallback-label", defaultMessage: "Khi quy trình cha không có người duyệt", description: "Nhãn hiện trên ô chọn dự phòng" },
  cellFallbackAria: { id: "admin.auto-approval.cell-fallback-aria", defaultMessage: "Khi quy trình cha không có người duyệt, bước {step} ở chuỗi {entity}", description: "aria-label ô chọn dự phòng; {step} = tên bước, {entity} = chuỗi" },
  fallbackRequire: { id: "admin.auto-approval.fallback-require", defaultMessage: "Cần người duyệt", description: "Dự phòng require" },
  fallbackAuto: { id: "admin.auto-approval.fallback-auto", defaultMessage: "Tự duyệt thay mặt bạn", description: "Dự phòng auto" },
  reconfirm: { id: "admin.auto-approval.reconfirm", defaultMessage: "Lưu lại chế độ này", description: "Nút đưa luật cần xem lại / cần chú ý vào danh sách lưu lại, giữ nguyên chế độ" },
  reconfirmAria: { id: "admin.auto-approval.reconfirm-aria", defaultMessage: "Lưu lại chế độ của bước {step} ở chuỗi {entity}", description: "aria-label nút Lưu lại chế độ này" },
  cellError: { id: "admin.auto-approval.cell-error", defaultMessage: "Không lưu được: {reason}", description: "Lý do máy chủ từ chối ở một chuỗi; {reason} = mã lý do" },
  cellSelfAria: { id: "admin.auto-approval.cell-self-aria", defaultMessage: "{step} ở {entity}: cho người khởi chạy tự quyết", description: "Nhãn đọc của checkbox người khởi tự quyết; {step} tên bước, {entity} tên chuỗi" },
  selfDecision: { id: "admin.auto-approval.self-decision", defaultMessage: "Cho người khởi chạy tự quyết", description: "Checkbox ở ô chế độ của một chuỗi: người khởi lượt chạy được tự duyệt/từ chối phiếu của bước này (ngoại lệ tách vai)" },
  selfDecisionHint: { id: "admin.auto-approval.self-decision-hint", defaultMessage: "Người khởi vẫn phải có vai trò của bước. Mọi lần quyết đều ghi nhật ký \"approval.self_decided\". Mặc định tắt.", description: "Giải thích checkbox người khởi tự quyết" },
  confirmPat: { id: "admin.auto-approval.confirm-pat", defaultMessage: "Ghi bằng PAT của bạn", description: "Checkbox xác nhận lệnh ghi dùng PAT của người đặt" },
  confirmPatHint: { id: "admin.auto-approval.confirm-pat-hint", defaultMessage: "Ở các chuỗi có nhãn \"Dùng PAT của bạn\", lệnh ghi sau bước này dùng mã truy cập (PAT) của chính bạn.", description: "Giải thích checkbox PAT" },
  save: { id: "admin.auto-approval.save", defaultMessage: "Lưu", description: "Nút lưu thay đổi của một dòng" },
  saveAria: { id: "admin.auto-approval.save-aria", defaultMessage: "Lưu bước {step}", description: "aria-label nút Lưu của dòng" },
  cancel: { id: "admin.auto-approval.cancel", defaultMessage: "Huỷ", description: "Nút bỏ thay đổi chưa lưu của dòng" },
  cancelAria: { id: "admin.auto-approval.cancel-aria", defaultMessage: "Huỷ thay đổi của bước {step}", description: "aria-label nút Huỷ của dòng" },
  saved: { id: "admin.auto-approval.saved", defaultMessage: "Đã lưu bước {step} cho: {entities}.", description: "Thông báo đã lưu; {step} = tên bước, {entities} = các chuỗi" },
  saveError: { id: "admin.auto-approval.save-error", defaultMessage: "Không lưu được chế độ tự duyệt.", description: "Lỗi lưu" },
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
