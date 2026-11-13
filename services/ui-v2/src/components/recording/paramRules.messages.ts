/**
 * Chữ hiển thị của `paramRules.ts` (spec ui-i18n-en) — mốc tương đối, tên kiểu tham số,
 * lý do lỗi của server và câu báo lỗi tại ô. Dịch lúc đọc/gọi, không lúc nạp module.
 */
import { defineMessages } from "@/lib/i18n";

export const PRESET_MSG = defineMessages({
  lastMonthStart: { id: "teach.param-rules.preset-last-month-start", defaultMessage: "Đầu tháng trước", description: "Mốc ngày tương đối: ngày đầu tháng trước" },
  lastMonthEnd: { id: "teach.param-rules.preset-last-month-end", defaultMessage: "Cuối tháng trước", description: "Mốc ngày tương đối: ngày cuối tháng trước" },
  thisMonthStart: { id: "teach.param-rules.preset-this-month-start", defaultMessage: "Đầu tháng này", description: "Mốc ngày tương đối: ngày đầu tháng này" },
  today: { id: "teach.param-rules.preset-today", defaultMessage: "Hôm nay", description: "Mốc ngày tương đối: hôm nay" },
  yesterday: { id: "teach.param-rules.preset-yesterday", defaultMessage: "Hôm qua", description: "Mốc ngày tương đối: hôm qua" },
  lastWeekStart: { id: "teach.param-rules.preset-last-week-start", defaultMessage: "Đầu tuần trước", description: "Mốc ngày tương đối: ngày đầu tuần trước" },
  lastWeekEnd: { id: "teach.param-rules.preset-last-week-end", defaultMessage: "Cuối tuần trước", description: "Mốc ngày tương đối: ngày cuối tuần trước" },
});

export const REASON_MSG = defineMessages({
  required: { id: "teach.param-rules.reason-required", defaultMessage: "Bắt buộc nhập.", description: "Lỗi tham số: ô bắt buộc để trống" },
  type: { id: "teach.param-rules.reason-type", defaultMessage: "Sai kiểu dữ liệu.", description: "Lỗi tham số: sai kiểu dữ liệu" },
  enum: { id: "teach.param-rules.reason-enum", defaultMessage: "Giá trị không nằm trong danh sách cho phép.", description: "Lỗi tham số: giá trị ngoài danh sách chọn" },
  min: { id: "teach.param-rules.reason-min", defaultMessage: "Nhỏ hơn giá trị nhỏ nhất cho phép.", description: "Lỗi tham số: nhỏ hơn mức tối thiểu" },
  max: { id: "teach.param-rules.reason-max", defaultMessage: "Vượt giá trị / độ dài lớn nhất cho phép.", description: "Lỗi tham số: vượt mức tối đa (giá trị hoặc độ dài)" },
  format: { id: "teach.param-rules.reason-format", defaultMessage: "Sai định dạng.", description: "Lỗi tham số: sai định dạng" },
  relative: { id: "teach.param-rules.reason-relative", defaultMessage: "Ngày tương đối không hợp lệ.", description: "Lỗi tham số: mốc ngày tương đối không hợp lệ" },
  duplicate: { id: "teach.param-rules.reason-duplicate", defaultMessage: "Trùng khoá tham số.", description: "Lỗi tham số: trùng khoá" },
  bind: { id: "teach.param-rules.reason-bind", defaultMessage: "Gắn vào một bước không còn trong bản ghi.", description: "Lỗi tham số: gắn vào bước đã bị xoá khỏi thao tác đã dạy" },
  check: { id: "teach.param-rules.reason-check", defaultMessage: "Kiểm tài khoản trỏ vào một bước không còn trong bản ghi.", description: "Lỗi tham số: kiểm tài khoản trỏ vào bước đã bị xoá" },
});

export const TYPE_MSG = defineMessages({
  text: { id: "teach.param-rules.type-text", defaultMessage: "Chữ", description: "Kiểu tham số: chữ" },
  number: { id: "teach.param-rules.type-number", defaultMessage: "Số", description: "Kiểu tham số: số" },
  integer: { id: "teach.param-rules.type-integer", defaultMessage: "Số nguyên", description: "Kiểu tham số: số nguyên" },
  date: { id: "teach.param-rules.type-date", defaultMessage: "Ngày", description: "Kiểu tham số: ngày" },
  datetime: { id: "teach.param-rules.type-datetime", defaultMessage: "Ngày giờ", description: "Kiểu tham số: ngày giờ" },
  enum: { id: "teach.param-rules.type-enum", defaultMessage: "Danh sách chọn", description: "Kiểu tham số: danh sách chọn" },
  boolean: { id: "teach.param-rules.type-boolean", defaultMessage: "Có / không", description: "Kiểu tham số: có / không" },
});

export const RULE_MSG = defineMessages({
  invalid: { id: "teach.param-rules.invalid", defaultMessage: "Không hợp lệ.", description: "Lỗi tham số chung khi không có câu riêng" },
  minIs: { id: "teach.param-rules.min-is", defaultMessage: "Nhỏ nhất là {min}.", description: "Lỗi: giá trị dưới mức tối thiểu; {min} = mức tối thiểu" },
  maxIs: { id: "teach.param-rules.max-is", defaultMessage: "Lớn nhất là {max}.", description: "Lỗi: giá trị trên mức tối đa; {max} = mức tối đa" },
  chooseYesNo: { id: "teach.param-rules.choose-yes-no", defaultMessage: "Chọn có hoặc không.", description: "Lỗi ô có/không" },
  needInteger: { id: "teach.param-rules.need-integer", defaultMessage: "Cần là số nguyên.", description: "Lỗi ô số nguyên" },
  needNumber: { id: "teach.param-rules.need-number", defaultMessage: "Cần là một số.", description: "Lỗi ô số" },
  badDate: { id: "teach.param-rules.bad-date", defaultMessage: "Ngày không hợp lệ.", description: "Lỗi ô ngày" },
  badDatetime: { id: "teach.param-rules.bad-datetime", defaultMessage: "Ngày giờ không hợp lệ.", description: "Lỗi ô ngày giờ" },
  tooLong: { id: "teach.param-rules.too-long", defaultMessage: "Dài quá {max} ký tự.", description: "Lỗi ô chữ quá dài; {max} = số ký tự tối đa" },
  controlChar: { id: "teach.param-rules.control-char", defaultMessage: "Có ký tự điều khiển không hợp lệ.", description: "Lỗi ô chữ chứa ký tự điều khiển" },
  keyFormat: { id: "teach.param-rules.key-format", defaultMessage: "Khoá chỉ gồm chữ không dấu, số, gạch dưới; bắt đầu bằng chữ.", description: "Lỗi khoá tham số sai định dạng" },
  labelRequired: { id: "teach.param-rules.label-required", defaultMessage: "Cần nhãn (tối đa {max} ký tự).", description: "Lỗi nhãn tham số trống hoặc quá dài; {max} = số ký tự tối đa" },
  enumEmpty: { id: "teach.param-rules.enum-empty", defaultMessage: "Danh sách chọn cần ít nhất một giá trị.", description: "Lỗi danh sách chọn không có giá trị" },
  dateFormatUnsupported: { id: "teach.param-rules.date-format-unsupported", defaultMessage: "Định dạng ngày không được hỗ trợ.", description: "Lỗi định dạng ngày không hỗ trợ" },
  datetimeFormatUnsupported: { id: "teach.param-rules.datetime-format-unsupported", defaultMessage: "Định dạng ngày giờ không được hỗ trợ.", description: "Lỗi định dạng ngày giờ không hỗ trợ" },
  bindRequired: { id: "teach.param-rules.bind-required", defaultMessage: "Tham số phải gắn vào một bước (hoặc dùng để kiểm tài khoản).", description: "Lỗi tham số chưa gắn vào bước nào" },
  relativeType: { id: "teach.param-rules.relative-type", defaultMessage: "Chỉ ngày / ngày giờ mới tính tương đối được.", description: "Lỗi: chế độ tương đối chỉ cho kiểu ngày / ngày giờ" },
  relativeChoose: { id: "teach.param-rules.relative-choose", defaultMessage: "Chọn mốc tương đối (vd tháng trước).", description: "Lỗi: chưa chọn mốc ngày tương đối" },
  iterateNoDefault: { id: "teach.param-rules.iterate-no-default", defaultMessage: "Tham số lặp theo danh sách không có giá trị mặc định.", description: "Lỗi: tham số lặp không được có giá trị mặc định" },
  defaultPrefix: { id: "teach.param-rules.default-prefix", defaultMessage: "Giá trị mặc định: {message}", description: "Lỗi ở giá trị mặc định; {message} = câu lỗi chi tiết" },
  fixedNeedsDefault: { id: "teach.param-rules.fixed-needs-default", defaultMessage: "Tham số cố định cần giá trị mặc định.", description: "Lỗi: tham số cố định chưa có giá trị mặc định" },
});
