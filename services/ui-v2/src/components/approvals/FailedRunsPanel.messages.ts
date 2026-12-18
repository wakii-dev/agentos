/**
 * Chữ hiển thị của tab "Chạy lỗi" + nút «Cho quét lại» (spec approvals-rejected-block-failed-runs
 * R-2, R-4, R-5): `FailedRunsPanel`, `FailedRunDetailDialog`, `FailedRunEvidence`, `FailedRunResolveDialog`,
 * `TicketScanBlockAction`. Tách file vì budget 300 LOC của tsx.
 *
 * Backend chỉ trả MÃ lỗi; câu tóm tắt do `failedRunSummary` ghép từ bảng nhãn theo mã (không chép
 * câu của upstream, R-4). `actionErrorMessage` đổi lỗi của các nút ghi thành câu người đọc được:
 * ưu tiên lời canonical của backend (`problemMessageOf`), không thì câu theo mã trạng thái.
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { ApiError, isPermissionDenied, noPermissionMessage } from "@/lib/http";
import { problemMessageOf } from "@/lib/approvalsApi";
import type { FailedRunItem } from "@/lib/failedRunsApi";
import { fmtNumber, intlLocale } from "@/lib/format";

export const FAILED_MSG = defineMessages({
  tab: { id: "work.approvals.failed.tab", defaultMessage: "Cần xử lý", description: "Tên tab trên trang Phiếu duyệt: các lần chạy tự động của ticket cần người xem — bị lỗi hệ thống hoặc AI chưa chắc kết quả" },
  empty: { id: "work.approvals.failed.empty", defaultMessage: "Không có lượt chạy nào cần xử lý.", description: "Trống: tab Cần xử lý không có dòng nào" },
  emptyHint: { id: "work.approvals.failed.empty-hint", defaultMessage: "Khi một ticket tự động bị lỗi hệ thống hoặc AI chưa chắc kết quả, dòng đó hiện ở đây để anh chị xem và chạy lại.", description: "Gợi ý dưới thông báo trống của tab Cần xử lý" },
  emptyFiltered: { id: "work.approvals.failed.empty-filtered", defaultMessage: "Không có dòng nào khớp bộ lọc.", description: "Trống: bộ lọc loại hoặc ô tìm mã ticket ở tab Cần xử lý không còn dòng nào" },
  searchLabel: { id: "work.approvals.failed.search-label", defaultMessage: "Tìm theo mã ticket", description: "Nhãn ẩn (chỉ cho trình đọc màn hình) của ô tìm mã ticket ở tab Cần xử lý" },
  filterAria: { id: "work.approvals.failed.filter-aria", defaultMessage: "Lọc theo loại", description: "aria-label nhóm nút lọc loại dòng ở tab Cần xử lý" },
  filterAll: { id: "work.approvals.failed.filter-all", defaultMessage: "Tất cả", description: "Nút lọc: hiện mọi dòng ở tab Cần xử lý" },
  chipReview: { id: "work.approvals.failed.chip-review", defaultMessage: "AI chưa chắc", description: "Huy hiệu dòng mà quy trình tự dừng vì AI chưa chắc kết quả, cần người xem" },
  summaryReview: { id: "work.approvals.failed.summary-review", defaultMessage: "Quy trình dừng chờ người xem: {phrase}.", description: "Câu tóm tắt dòng AI chưa chắc; {phrase} = lý do viết sẵn theo mã ca dừng" },
  rvReadUnconfirmed: { id: "work.approvals.failed.rv-read-unconfirmed", defaultMessage: "chưa đọc chắc mã đơn hoặc số tiền trên ảnh", description: "Lý do của mã ca dừng read_unconfirmed" },
  rvNoImage: { id: "work.approvals.failed.rv-no-image", defaultMessage: "ticket chưa có ảnh đính kèm", description: "Lý do của mã ca dừng no_image" },
  rvTooManyImages: { id: "work.approvals.failed.rv-too-many-images", defaultMessage: "ticket có quá nhiều ảnh", description: "Lý do của mã ca dừng too_many_images" },
  rvTooManyCodes: { id: "work.approvals.failed.rv-too-many-codes", defaultMessage: "ticket có quá nhiều mã đơn", description: "Lý do của mã ca dừng too_many_codes" },
  rvTextTooLong: { id: "work.approvals.failed.rv-text-too-long", defaultMessage: "mô tả ticket quá dài", description: "Lý do của mã ca dừng text_too_long" },
  rvLookupError: { id: "work.approvals.failed.rv-lookup-error", defaultMessage: "chưa tra được đơn trên hệ thống", description: "Lý do của mã ca dừng lookup_error" },
  rvFetchFailed: { id: "work.approvals.failed.rv-fetch-failed", defaultMessage: "chưa tải hoặc đọc được ảnh đính kèm", description: "Lý do của mã ca dừng fetch_failed" },
  rvNoResult: { id: "work.approvals.failed.rv-no-result", defaultMessage: "chưa có kết quả kiểm tra", description: "Lý do của mã ca dừng no_result" },
  rvNoVoucher: { id: "work.approvals.failed.rv-no-voucher", defaultMessage: "chưa xác định được voucher của đơn", description: "Lý do của mã ca dừng no_voucher" },
  rvUnknown: { id: "work.approvals.failed.rv-unknown", defaultMessage: "AI chưa chắc kết quả (mã {code})", description: "Lý do khi mã ca dừng chưa có câu riêng; {code} = mã" },
  reviewHeading: { id: "work.approvals.failed.review-heading", defaultMessage: "Lý do AI chưa chắc", description: "Tiêu đề khối lý do trong hộp chi tiết của dòng AI chưa chắc" },
  listAria: { id: "work.approvals.failed.list-aria", defaultMessage: "Danh sách lần chạy lỗi", description: "aria-label danh sách các dòng ở tab Chạy lỗi" },
  loading: { id: "work.approvals.failed.loading", defaultMessage: "Đang tải các lượt chạy lỗi…", description: "Spinner khi tải tab Chạy lỗi" },
  ticketLink: { id: "work.approvals.failed.ticket-link", defaultMessage: "Mở ticket {key} trong tab mới", description: "aria-label liên kết mã ticket sang Jira; {key} = mã ticket" },
  workflow: { id: "work.approvals.failed.workflow", defaultMessage: "Quy trình: {name}", description: "Tên quy trình của dòng lỗi; {name} = tên quy trình" },
  chipSystem: { id: "work.approvals.failed.chip-system", defaultMessage: "Lỗi hệ thống", description: "Huy hiệu dòng lỗi do công cụ hoặc hệ thống hỏng" },
  chipPerson: { id: "work.approvals.failed.chip-person", defaultMessage: "Chờ người xử lý", description: "Huy hiệu dòng lỗi cần một người làm việc trước (thêm PAT hoặc đăng nhập lại)" },
  summaryStepTool: { id: "work.approvals.failed.summary-step-tool", defaultMessage: "Bước {step} gọi {tool}: {phrase}.", description: "Câu tóm tắt lỗi; {step} = mã bước, {tool} = server.tool, {phrase} = nguyên nhân viết sẵn theo mã lỗi" },
  summaryStep: { id: "work.approvals.failed.summary-step", defaultMessage: "Bước {step}: {phrase}.", description: "Câu tóm tắt lỗi khi chỉ biết bước; {step} = mã bước, {phrase} = nguyên nhân viết sẵn theo mã lỗi" },
  summaryBare: { id: "work.approvals.failed.summary-bare", defaultMessage: "Lỗi: {phrase}.", description: "Câu tóm tắt lỗi khi không biết bước; {phrase} = nguyên nhân viết sẵn theo mã lỗi" },
  summaryRunFailed: { id: "work.approvals.failed.summary-run-failed", defaultMessage: "Ca làm dừng vì lỗi hệ thống, chưa có kết quả tin cậy.", description: "Câu tóm tắt khi ca làm thất bại mà không có lỗi công cụ nào" },
  phBadResponse: { id: "work.approvals.failed.ph-bad-response", defaultMessage: "hệ thống trả về dữ liệu không đọc được", description: "Nguyên nhân của mã lỗi upstream_bad_response, chèn vào câu tóm tắt" },
  phBlocked: { id: "work.approvals.failed.ph-blocked", defaultMessage: "lời gọi bị chính sách chặn", description: "Nguyên nhân của mã lỗi ssrf / policy, chèn vào câu tóm tắt" },
  phEgressBlocked: { id: "work.approvals.failed.ph-egress-blocked", defaultMessage: "lệnh gửi ra ngoài bị chặn", description: "Nguyên nhân của mã lỗi egress_blocked, chèn vào câu tóm tắt" },
  phHttp: { id: "work.approvals.failed.ph-http", defaultMessage: "không kết nối được tới hệ thống đích", description: "Nguyên nhân của mã lỗi http, chèn vào câu tóm tắt" },
  phInternal: { id: "work.approvals.failed.ph-internal", defaultMessage: "hệ thống gặp lỗi nội bộ", description: "Nguyên nhân của mã lỗi internal, chèn vào câu tóm tắt" },
  phLogin: { id: "work.approvals.failed.ph-login", defaultMessage: "phiên đăng nhập không còn hiệu lực", description: "Nguyên nhân của mã lỗi session_expired / sso_required / sso_relogin, chèn vào câu tóm tắt" },
  phOutcomeUnknown: { id: "work.approvals.failed.ph-outcome-unknown", defaultMessage: "chưa biết lệnh ghi đã thành công hay chưa", description: "Nguyên nhân của mã lỗi outcome_unknown, chèn vào câu tóm tắt" },
  phPat: { id: "work.approvals.failed.ph-pat", defaultMessage: "chưa có PAT dùng được", description: "Nguyên nhân của mã lỗi pat_missing, chèn vào câu tóm tắt" },
  phRateLimited: { id: "work.approvals.failed.ph-rate-limited", defaultMessage: "hệ thống từ chối vì gọi quá nhiều lần", description: "Nguyên nhân của mã lỗi upstream_rate_limited, chèn vào câu tóm tắt" },
  phSchema: { id: "work.approvals.failed.ph-schema", defaultMessage: "dữ liệu trả về sai lược đồ", description: "Nguyên nhân của mã lỗi schema, chèn vào câu tóm tắt" },
  phTimeout: { id: "work.approvals.failed.ph-timeout", defaultMessage: "hệ thống trả lời quá chậm", description: "Nguyên nhân của mã lỗi timeout / upstream_timeout, chèn vào câu tóm tắt" },
  phUnauthorized: { id: "work.approvals.failed.ph-unauthorized", defaultMessage: "chưa đăng nhập hoặc PAT hết hiệu lực", description: "Nguyên nhân của mã lỗi upstream_unauthorized / unauthenticated / auth, chèn vào câu tóm tắt" },
  phUnavailable: { id: "work.approvals.failed.ph-unavailable", defaultMessage: "hệ thống tạm thời không dùng được", description: "Nguyên nhân của mã lỗi upstream_unavailable, chèn vào câu tóm tắt" },
  phUnknown: { id: "work.approvals.failed.ph-unknown", defaultMessage: "lỗi hệ thống (mã {code})", description: "Nguyên nhân khi mã lỗi chưa có câu riêng; {code} = mã lỗi" },
  hintPat: { id: "work.approvals.failed.hint-pat", defaultMessage: "Thêm hoặc cập nhật PAT cho {system} ở <link>Kết nối của tôi</link>.", description: "Hướng dẫn xử lý lỗi thiếu PAT; {system} = hệ thống; <link> = liên kết tới trang Kết nối của tôi" },
  hintPatPerson: { id: "work.approvals.failed.hint-pat-person", defaultMessage: "{person} thêm hoặc cập nhật PAT cho {system} ở <link>Kết nối của tôi</link>.", description: "Hướng dẫn xử lý lỗi thiếu PAT khi biết người cần làm; {person} = tài khoản người đó, {system} = hệ thống; <link> = liên kết tới trang Kết nối của tôi" },
  hintSso: { id: "work.approvals.failed.hint-sso", defaultMessage: "Đăng xuất rồi đăng nhập lại bằng tài khoản công ty.", description: "Hướng dẫn xử lý lỗi hết phiên đăng nhập công ty" },
  hintSsoPerson: { id: "work.approvals.failed.hint-sso-person", defaultMessage: "{person} đăng xuất rồi đăng nhập lại bằng tài khoản công ty.", description: "Hướng dẫn xử lý lỗi hết phiên đăng nhập công ty khi biết người cần làm; {person} = tài khoản người đó" },
  hintSystemFallback: { id: "work.approvals.failed.hint-system-fallback", defaultMessage: "hệ thống cần dùng", description: "Thay cho tên hệ thống trong hướng dẫn thêm PAT khi dòng lỗi không nêu hệ thống nào" },
  detail: { id: "work.approvals.failed.detail", defaultMessage: "Chi tiết", description: "Nút mở chi tiết một dòng ở tab Chạy lỗi" },
  detailAria: { id: "work.approvals.failed.detail-aria", defaultMessage: "Xem chi tiết lỗi của ticket {key}", description: "aria-label nút Chi tiết; {key} = mã ticket" },
  rerun: { id: "work.approvals.failed.rerun", defaultMessage: "Chạy lại", description: "Nút chạy lại ngay lần chạy lỗi của ticket" },
  rerunAria: { id: "work.approvals.failed.rerun-aria", defaultMessage: "Chạy lại ticket {key}", description: "aria-label nút Chạy lại; {key} = mã ticket" },
  rerunDone: { id: "work.approvals.failed.rerun-done", defaultMessage: "Đã yêu cầu chạy lại ticket {key}. Nếu chạy lại vẫn lỗi, một dòng mới sẽ hiện ở tab này.", description: "Thông báo sau khi bấm Chạy lại thành công; {key} = mã ticket" },
  rerunStillFailing: {
    id: "work.approvals.failed.rerun-still-failing",
    defaultMessage: "Đã chạy lại {count, plural, other {# lần}}{details, select, known { (gần nhất {at}, bởi {by})} other {}} — kết quả vẫn chưa qua",
    description: "Thông tin lần chạy lại chưa qua. {count} = số lần liên tiếp, {at} = thời gian, {by} = người bấm",
  },
  resolve: { id: "work.approvals.failed.resolve", defaultMessage: "Đã xử lý tay", description: "Nút đánh dấu một dòng lỗi đã được người xử lý ngoài hệ thống; cũng là nhãn trạng thái của dòng đã đóng kiểu này" },
  resolveAria: { id: "work.approvals.failed.resolve-aria", defaultMessage: "Đánh dấu ticket {key} đã xử lý tay", description: "aria-label nút Đã xử lý tay; {key} = mã ticket" },
  resolveConfirm: { id: "work.approvals.failed.resolve-confirm", defaultMessage: "Xác nhận đã xử lý", description: "Nút xác nhận trong hộp ghi chú Đã xử lý tay" },
  resolveDone: { id: "work.approvals.failed.resolve-done", defaultMessage: "Đã đánh dấu ticket {key} là đã xử lý tay.", description: "Thông báo sau khi lưu Đã xử lý tay; {key} = mã ticket" },
  resolveIntro: { id: "work.approvals.failed.resolve-intro", defaultMessage: "Ghi lại anh chị đã xử lý ticket này thế nào. Dòng lỗi sẽ ẩn khỏi danh sách, lịch sử vẫn được giữ.", description: "Lời dẫn trong hộp Đã xử lý tay" },
  resolveTitle: { id: "work.approvals.failed.resolve-title", defaultMessage: "Đã xử lý tay — {key}", description: "Tiêu đề hộp Đã xử lý tay; {key} = mã ticket" },
  noteLabel: { id: "work.approvals.failed.note-label", defaultMessage: "Ghi chú", description: "Nhãn ô ghi chú của hộp Đã xử lý tay (bắt buộc)" },
  noteRequired: { id: "work.approvals.failed.note-required", defaultMessage: "Cần ghi chú, tối đa {max} ký tự.", description: "Lỗi dưới ô ghi chú khi để trống; {max} = số ký tự tối đa" },
  cancel: { id: "work.approvals.failed.cancel", defaultMessage: "Huỷ", description: "Nút huỷ trong các hộp của tab Chạy lỗi và hộp Cho quét lại" },
  close: { id: "work.approvals.failed.close", defaultMessage: "Đóng", description: "Nút đóng hộp chi tiết lỗi" },
  sending: { id: "work.approvals.failed.sending", defaultMessage: "Đang gửi…", description: "Chữ nút khi đang gửi yêu cầu" },
  saving: { id: "work.approvals.failed.saving", defaultMessage: "Đang lưu…", description: "Chữ nút khi đang lưu ghi chú" },
  errRetry: { id: "work.approvals.failed.err-retry", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung của các nút ở tab Chạy lỗi và nút Cho quét lại" },
  errTicketBlocked: { id: "work.approvals.failed.err-ticket-blocked", defaultMessage: "Ticket này đang dừng quét vì một phiếu duyệt của nó đã bị từ chối. Bấm «Cho quét lại» ở phiếu bị từ chối trước, rồi chạy lại.", description: "Lỗi 409 khi bấm Chạy lại mà ticket đang bị chặn quét do có phiếu bị từ chối" },
  errNotFound: { id: "work.approvals.failed.err-not-found", defaultMessage: "Không tìm thấy mục này — có thể nó vừa được xử lý.", description: "Lỗi 404 khi bấm nút ở tab Chạy lỗi hoặc Cho quét lại" },
  errForbidden: { id: "work.approvals.failed.err-forbidden", defaultMessage: "Anh chị không có quyền làm thao tác này.", description: "Lỗi 403 khi bấm nút ở tab Chạy lỗi hoặc Cho quét lại" },
  errConflict: { id: "work.approvals.failed.err-conflict", defaultMessage: "Mục này đã được xử lý hoặc đã có lần mới thay thế — danh sách đã được tải lại.", description: "Lỗi 409 khi bấm nút ở tab Chạy lỗi hoặc Cho quét lại" },
  errUnavailable: { id: "work.approvals.failed.err-unavailable", defaultMessage: "Chưa gửi được yêu cầu chạy lại vì hệ thống điều phối chưa sẵn sàng — thử lại sau ít phút.", description: "Lỗi 503 khi bấm Chạy lại" },
  detailTitle: { id: "work.approvals.failed.detail-title", defaultMessage: "Chi tiết lỗi — {key}", description: "Tiêu đề hộp chi tiết lỗi; {key} = mã ticket" },
  faultsHeading: { id: "work.approvals.failed.faults-heading", defaultMessage: "Lỗi từng bước", description: "Tiêu đề bảng lỗi theo từng bước trong hộp chi tiết" },
  faultsEmpty: { id: "work.approvals.failed.faults-empty", defaultMessage: "Lần chạy này không ghi nhận lỗi công cụ nào.", description: "Hộp chi tiết khi dòng lỗi không có lỗi bước nào" },
  colStep: { id: "work.approvals.failed.col-step", defaultMessage: "Bước", description: "Tiêu đề cột mã bước trong bảng lỗi" },
  colCall: { id: "work.approvals.failed.col-call", defaultMessage: "Công cụ", description: "Tiêu đề cột server.tool trong bảng lỗi" },
  colGroup: { id: "work.approvals.failed.col-group", defaultMessage: "Nhóm lỗi", description: "Tiêu đề cột reason (nhóm lỗi) trong bảng lỗi" },
  colCode: { id: "work.approvals.failed.col-code", defaultMessage: "Mã lỗi", description: "Tiêu đề cột code (mã lỗi) trong bảng lỗi" },
  colTime: { id: "work.approvals.failed.col-time", defaultMessage: "Lúc", description: "Tiêu đề cột thời điểm trong bảng lỗi" },
  runErrorHeading: { id: "work.approvals.failed.run-error-heading", defaultMessage: "Thông báo của hệ thống", description: "Tiêu đề khối thông báo lỗi của ca làm khi không có lỗi bước nào" },
  viewRun: { id: "work.approvals.failed.view-run", defaultMessage: "Xem ca làm →", description: "Liên kết từ hộp chi tiết tới ca làm bị lỗi" },
  historyHeading: { id: "work.approvals.failed.history-heading", defaultMessage: "Lịch sử của ticket này", description: "Tiêu đề danh sách các lần lỗi trước của cùng ticket" },
  historyEmpty: { id: "work.approvals.failed.history-empty", defaultMessage: "Chưa có lần xử lý nào trước đó.", description: "Lịch sử trống trong hộp chi tiết lỗi" },
  historyBy: { id: "work.approvals.failed.history-by", defaultMessage: "bởi {name}", description: "Người đóng một dòng lịch sử; {name} = tài khoản" },
  stOpen: { id: "work.approvals.failed.st-open", defaultMessage: "Đang mở", description: "Trạng thái dòng lỗi: đang chờ xử lý" },
  stRerunRequested: { id: "work.approvals.failed.st-rerun-requested", defaultMessage: "Đã yêu cầu chạy lại", description: "Trạng thái dòng lỗi: đã bấm Chạy lại, đang chờ kết quả" },
  stResolvedRerun: { id: "work.approvals.failed.st-resolved-rerun", defaultMessage: "Chạy lại thành công", description: "Trạng thái dòng lỗi: lần chạy sau đã qua" },
  stSuperseded: { id: "work.approvals.failed.st-superseded", defaultMessage: "Đã có lần lỗi mới hơn thay thế", description: "Trạng thái dòng lỗi: ticket quét lại và lỗi lần nữa nên dòng này bị thay" },
  readsHeading: { id: "work.approvals.failed.reads-heading", defaultMessage: "Đã tra được", description: "Tiêu đề khối trong hộp chi tiết lỗi: kết quả các lời gọi công cụ đã thành công trước khi lỗi" },
  readsEmpty: { id: "work.approvals.failed.reads-empty", defaultMessage: "Ca làm chưa tra được kết quả nào.", description: "Khối Đã tra được trống" },
  readsListAria: { id: "work.approvals.failed.reads-list-aria", defaultMessage: "Kết quả các bước đã tra được", description: "aria-label danh sách trong khối Đã tra được" },
  readsWritten: { id: "work.approvals.failed.reads-written", defaultMessage: "Đã gửi ra ngoài", description: "Huy hiệu trên một lời gọi thành công của công cụ ghi: lệnh đó đã được gửi trước khi lỗi" },
  errorsHeading: { id: "work.approvals.failed.errors-heading", defaultMessage: "Lỗi", description: "Tiêu đề khối lỗi trong hộp chi tiết lỗi" },
  heldHeading: { id: "work.approvals.failed.held-heading", defaultMessage: "Hệ thống đã giữ lại (chưa gửi)", description: "Tiêu đề khối các lệnh ghi / chuyển giao bị giữ lại sau lỗi hệ thống; cũng là aria-label danh sách" },
  heldIntro: { id: "work.approvals.failed.held-intro", defaultMessage: "Ca làm gặp lỗi hệ thống nên các lệnh dưới đây chưa được gửi. Nội dung hiện nguyên văn (đã che dữ liệu nhạy cảm) để anh chị làm tay nếu cần.", description: "Lời dẫn khối Hệ thống đã giữ lại" },
  heldEmpty: { id: "work.approvals.failed.held-empty", defaultMessage: "Không có lệnh nào bị giữ lại.", description: "Khối Hệ thống đã giữ lại trống" },
  heldWrite: { id: "work.approvals.failed.held-write", defaultMessage: "Bước {step} — lệnh ghi {tool}", description: "Tên một lệnh ghi bị giữ; {step} = mã bước, {tool} = server.tool" },
  heldHandoff: { id: "work.approvals.failed.held-handoff", defaultMessage: "Bước {step} — chuyển giao sang quy trình {workflow}", description: "Tên một lần chuyển giao bị giữ; {step} = mã bước, {workflow} = mã quy trình lẽ ra nhận việc" },
  heldAt: { id: "work.approvals.failed.held-at", defaultMessage: "Giữ lúc {time}", description: "Thời điểm hệ thống giữ lại lệnh; {time} = thời điểm" },
  cutNote: { id: "work.approvals.failed.cut-note", defaultMessage: "Nội dung dài nên đã được cắt bớt (đánh dấu «…[đã cắt]»).", description: "Ghi chú dưới nội dung lệnh bị giữ đã bị cắt vì quá dài" },
  listCut: { id: "work.approvals.failed.list-cut", defaultMessage: "Chỉ hiện {max} mục đầu tiên.", description: "Ghi chú dưới khối khi có nhiều mục hơn giới hạn; {max} = số mục tối đa" },
});

export const SCAN_MSG = defineMessages({
  labelActive: { id: "work.approvals.scan-block.label-active", defaultMessage: "Đang dừng quét ticket", description: "Nhãn trên phiếu bị từ chối: ticket đang bị chặn quét lại" },
  labelReleased: { id: "work.approvals.scan-block.label-released", defaultMessage: "Đã cho quét lại bởi <b>{name}</b> lúc {time}", description: "Nhãn trên phiếu bị từ chối: chặn đã được mở; {name} = tài khoản người mở (in đậm qua <b>), {time} = thời điểm" },
  release: { id: "work.approvals.scan-block.release", defaultMessage: "Cho quét lại", description: "Nút mở chặn quét lại của ticket bị từ chối" },
  releaseTitle: { id: "work.approvals.scan-block.release-title", defaultMessage: "Cho quét lại ticket {key}", description: "Tiêu đề hộp Cho quét lại và aria-label nút; {key} = mã ticket" },
  dialogBody: { id: "work.approvals.scan-block.dialog-body", defaultMessage: "Ticket {key} đang bị dừng quét vì một phiếu duyệt của nó đã bị từ chối. Cho quét lại chỉ mở chặn: ticket được quét khi nó cập nhật trên Jira lần sau, không chạy ngay.", description: "Giải thích trong hộp Cho quét lại: chỉ mở chặn, không chạy ngay; {key} = mã ticket" },
  noteLabel: { id: "work.approvals.scan-block.note-label", defaultMessage: "Ghi chú (không bắt buộc)", description: "Nhãn ô ghi chú tuỳ chọn của hộp Cho quét lại" },
});

/** `summary_code` (mã `code`, không thì `reason`, của lỗi đầu tiên) → nguyên nhân viết sẵn. */
const PHRASE_BY_CODE: Record<string, MessageDescriptor> = {
  schema: FAILED_MSG.phSchema,
  http: FAILED_MSG.phHttp,
  timeout: FAILED_MSG.phTimeout,
  upstream_timeout: FAILED_MSG.phTimeout,
  upstream_unavailable: FAILED_MSG.phUnavailable,
  upstream_bad_response: FAILED_MSG.phBadResponse,
  upstream_rate_limited: FAILED_MSG.phRateLimited,
  internal: FAILED_MSG.phInternal,
  egress_blocked: FAILED_MSG.phEgressBlocked,
  outcome_unknown: FAILED_MSG.phOutcomeUnknown,
  ssrf: FAILED_MSG.phBlocked,
  policy: FAILED_MSG.phBlocked,
  pat_missing: FAILED_MSG.phPat,
  session_expired: FAILED_MSG.phLogin,
  sso_required: FAILED_MSG.phLogin,
  sso_relogin: FAILED_MSG.phLogin,
  upstream_unauthorized: FAILED_MSG.phUnauthorized,
  unauthenticated: FAILED_MSG.phUnauthorized,
  auth: FAILED_MSG.phUnauthorized,
};

/** Mã ca dừng của pack (`degrade_when_skipped` `review`, #2489) → lý do viết sẵn. */
const REVIEW_PHRASE: Record<string, MessageDescriptor> = {
  read_unconfirmed: FAILED_MSG.rvReadUnconfirmed,
  no_image: FAILED_MSG.rvNoImage,
  too_many_images: FAILED_MSG.rvTooManyImages,
  too_many_codes: FAILED_MSG.rvTooManyCodes,
  text_too_long: FAILED_MSG.rvTextTooLong,
  lookup_error: FAILED_MSG.rvLookupError,
  fetch_failed: FAILED_MSG.rvFetchFailed,
  no_result: FAILED_MSG.rvNoResult,
  no_voucher: FAILED_MSG.rvNoVoucher,
};

/** Mã của một lần chạy lỗi không do công cụ (`auto_run_failure.RUN_FAILED`). */
const RUN_FAILED = "run_failed";

export function failedRunRerunOutcome({
  rerun_count = 0, last_rerun_at, last_rerun_by,
}: FailedRunItem): string | null {
  if (rerun_count <= 0) return null;
  const date = last_rerun_at ? new Date(last_rerun_at) : null;
  let at = "";
  if (date && !Number.isNaN(date.getTime())) {
    const time = date.toLocaleTimeString(intlLocale(), { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    const twoDigits = { minimumIntegerDigits: 2 };
    at = `${time} ${fmtNumber(date.getDate(), twoDigits)}/${fmtNumber(date.getMonth() + 1, twoDigits)}`;
  }
  return t(FAILED_MSG.rerunStillFailing, {
    count: rerun_count, details: at && last_rerun_by ? "known" : "other", at, by: last_rerun_by ?? "",
  });
}

/** Câu tóm tắt 1 câu của một dòng lỗi, ghép từ MÃ (R-4: không chép câu của upstream). */
export function failedRunSummary(
  item: Pick<FailedRunItem, "summary_code" | "summary_step" | "summary_tool"> & Partial<Pick<FailedRunItem, "kind">>,
): string {
  if (item.kind === "needs_review") {
    const known = REVIEW_PHRASE[item.summary_code];
    const phrase = known ? t(known) : t(FAILED_MSG.rvUnknown, { code: item.summary_code });
    return t(FAILED_MSG.summaryReview, { phrase });
  }
  if (item.summary_code === RUN_FAILED) return t(FAILED_MSG.summaryRunFailed);
  const known = PHRASE_BY_CODE[item.summary_code];
  const phrase = known ? t(known) : t(FAILED_MSG.phUnknown, { code: item.summary_code });
  if (item.summary_step && item.summary_tool) {
    return t(FAILED_MSG.summaryStepTool, { step: item.summary_step, tool: item.summary_tool, phrase });
  }
  if (item.summary_step) return t(FAILED_MSG.summaryStep, { step: item.summary_step, phrase });
  return t(FAILED_MSG.summaryBare, { phrase });
}

/** Nguyên nhân lỗi MỘT cụm (không kèm bước/công cụ) từ `summary_code` — dùng ở tab Tổng quan, cùng bảng nhãn với dòng. */
export function failedReasonLabel(code: string): string {
  if (code === RUN_FAILED) return t(FAILED_MSG.summaryRunFailed);
  const known = REVIEW_PHRASE[code] ?? PHRASE_BY_CODE[code];
  const phrase = known ? t(known) : t(FAILED_MSG.phUnknown, { code });
  return phrase.charAt(0).toLocaleUpperCase() + phrase.slice(1);
}

/** `reason` (extension RFC 9457) của một problem, `""` khi thân lỗi không phải JSON. */
function reasonOf(error: ApiError): string {
  try {
    const body = JSON.parse(error.body) as { reason?: unknown };
    return typeof body?.reason === "string" ? body.reason : "";
  } catch {
    return "";
  }
}

/**
 * Lỗi của nút ghi (Chạy lại / Đã xử lý tay / Cho quét lại) → câu cho người dùng. Cổng quyền ⇒ câu
 * chung; ticket đang bị chặn quét (409 `ticket_scan_blocked`) ⇒ câu chỉ đường «Cho quét lại»;
 * problem canonical của backend (403/409/503 có `code`) ⇒ nguyên lời backend; còn lại theo mã.
 */
export function actionErrorMessage(error: unknown): string {
  if (isPermissionDenied(error)) return noPermissionMessage();
  if (!(error instanceof ApiError)) return t(FAILED_MSG.errRetry);
  if (error.status === 409 && reasonOf(error) === "ticket_scan_blocked") return t(FAILED_MSG.errTicketBlocked);
  const fromServer = problemMessageOf(error);
  if (fromServer) return fromServer;
  if (error.status === 404) return t(FAILED_MSG.errNotFound);
  if (error.status === 403) return t(FAILED_MSG.errForbidden);
  if (error.status === 409) return t(FAILED_MSG.errConflict);
  if (error.status === 503) return t(FAILED_MSG.errUnavailable);
  return t(FAILED_MSG.errRetry);
}
