/** Chữ hiển thị của `SsoProvidersPanel.tsx` + `SsoProviderCreateForm.tsx` (spec ui-i18n-en). */
import { defineMessages } from "@/lib/i18n";

export const MSG = defineMessages({
  saved: { id: "admin.sso.saved", defaultMessage: "Đã lưu “{label}” ({alias}).", description: "Thông báo sau khi lưu IdP; {label} = nhãn nút, {alias} = alias" },
  saveError: { id: "admin.sso.save-error", defaultMessage: "Không lưu được nhà cung cấp SSO.", description: "Lỗi lưu IdP" },
  added: { id: "admin.sso.added", defaultMessage: "Đã thêm “{label}” ({alias}).", description: "Thông báo sau khi thêm IdP" },
  heading: { id: "admin.sso.heading", defaultMessage: "Đăng nhập SSO", description: "Tiêu đề mục SSO" },
  intro: { id: "admin.sso.intro", defaultMessage: "Mỗi nhà cung cấp đang bật là một nút “Đăng nhập …” trên trang đăng nhập, theo thứ tự tăng dần. Thay đổi có hiệu lực ngay và được ghi kiểm toán. Muốn gỡ một nhà cung cấp thì tắt nó.", description: "Giải thích danh sách IdP" },
  envNote: { id: "admin.sso.env-note", defaultMessage: "Chưa lưu trên Portal — đang dùng giá trị môi trường. Lần lưu đầu tiên sẽ chép danh sách này vào cấu hình nền tảng.", description: "Ghi chú khi danh sách đang lấy từ biến môi trường" },
  loading: { id: "admin.sso.loading", defaultMessage: "Đang tải nhà cung cấp SSO…", description: "Spinner tải IdP" },
  loadError: { id: "admin.sso.load-error", defaultMessage: "Không tải được nhà cung cấp SSO.", description: "Lỗi tải IdP" },
  empty: { id: "admin.sso.empty", defaultMessage: "Chưa có nhà cung cấp nào — trang đăng nhập chỉ có form mật khẩu.", description: "Trạng thái rỗng" },
  caption: { id: "admin.sso.caption", defaultMessage: "Nhà cung cấp SSO", description: "Caption a11y bảng IdP" },
  colAlias: { id: "admin.sso.col-alias", defaultMessage: "Alias", description: "Cột alias" },
  colLabel: { id: "admin.sso.col-label", defaultMessage: "Nhãn", description: "Cột nhãn" },
  colOrder: { id: "admin.sso.col-order", defaultMessage: "Thứ tự", description: "Cột thứ tự + nhãn ô thứ tự trong form thêm" },
  colStatus: { id: "admin.sso.col-status", defaultMessage: "Trạng thái", description: "Cột trạng thái" },
  labelOf: { id: "admin.sso.label-of", defaultMessage: "Nhãn của {alias}", description: "aria-label ô nhãn" },
  orderOf: { id: "admin.sso.order-of", defaultMessage: "Thứ tự của {alias}", description: "aria-label ô thứ tự" },
  enable: { id: "admin.sso.enable", defaultMessage: "Bật", description: "Nhãn ô bật/tắt IdP" },
  shown: { id: "admin.sso.shown", defaultMessage: "Đang hiện", description: "Huy hiệu: nút đang hiện" },
  off: { id: "admin.sso.off", defaultMessage: "Đã tắt", description: "Huy hiệu: đã tắt" },
  saveOf: { id: "admin.sso.save-of", defaultMessage: "Lưu {alias}", description: "aria-label nút lưu dòng" },
  save: { id: "admin.sso.save", defaultMessage: "Lưu", description: "Nút lưu dòng" },
  addError: { id: "admin.sso.create.add-error", defaultMessage: "Không thêm được nhà cung cấp SSO.", description: "Lỗi thêm IdP" },
  createHeading: { id: "admin.sso.create.heading", defaultMessage: "Thêm nhà cung cấp", description: "Tiêu đề form thêm + nút gửi" },
  aliasLabel: { id: "admin.sso.create.alias", defaultMessage: "Alias trên realm", description: "Nhãn ô alias" },
  aliasHint: { id: "admin.sso.create.alias-hint", defaultMessage: "Đúng alias của Identity provider trên Keycloak.", description: "Gợi ý ô alias" },
  btnLabel: { id: "admin.sso.create.label", defaultMessage: "Nhãn trên nút", description: "Nhãn ô nhãn nút" },
  btnLabelHint: { id: "admin.sso.create.label-hint", defaultMessage: "Nút hiện là “Đăng nhập '<nhãn>'”.", description: "Gợi ý ô nhãn; <nhãn> là chữ hiển thị nguyên văn (escape ICU bằng dấu nháy đơn)" },
  orderHint: { id: "admin.sso.create.order-hint", defaultMessage: "Bỏ trống = xếp cuối.", description: "Gợi ý ô thứ tự" },
  enableNow: { id: "admin.sso.create.enable-now", defaultMessage: "Bật ngay (hiện nút trên trang đăng nhập)", description: "Ô chọn bật ngay" },
  checking: { id: "admin.sso.create.checking", defaultMessage: "Đang kiểm tra alias…", description: "Nút gửi khi đang kiểm tra" },
});

export const COLUMNS = [MSG.colAlias, MSG.colLabel, MSG.colOrder, MSG.colStatus, null] as const;
