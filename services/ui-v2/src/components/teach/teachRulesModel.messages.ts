/**
 * Chữ của `teachRulesModel.ts` (quy tắc xử lý file đọc bằng lời) — message descriptor, dịch lúc
 * gọi qua `t()` (spec ui-i18n-en T-8). Tách file riêng để mô hình gọn và dưới ngân sách.
 */
import { defineMessages } from "@/lib/i18n";

export const RULE_MSG = defineMessages({
  noColumns: { id: "teach.rules-model.no-columns", defaultMessage: "(chưa chọn cột)", description: "Chỗ trống khi quy tắc chưa chọn cột" },
  noCondition: { id: "teach.rules-model.no-condition", defaultMessage: "(chưa có điều kiện)", description: "Chỗ trống khi quy tắc chưa có điều kiện" },
  or: { id: "teach.rules-model.joiner.or", defaultMessage: "hoặc", description: "Từ nối hai điều kiện: hoặc" },
  and: { id: "teach.rules-model.joiner.and", defaultMessage: "và", description: "Từ nối hai điều kiện: và" },
  dropRows: { id: "teach.rules-model.transform.drop-rows", defaultMessage: "Bỏ các dòng khi {condition}.", description: "Quy tắc: bỏ dòng thoả điều kiện" },
  keepRows: { id: "teach.rules-model.transform.keep-rows", defaultMessage: "Chỉ giữ các dòng khi {condition}.", description: "Quy tắc: chỉ giữ dòng thoả điều kiện" },
  rename: { id: "teach.rules-model.transform.rename", defaultMessage: "Đổi tên cột: {pairs}.", description: "Quy tắc: đổi tên cột; {pairs} = danh sách “cũ” → “mới”" },
  renameNone: { id: "teach.rules-model.transform.rename-none", defaultMessage: "(chưa có)", description: "Chỗ trống khi chưa có cột nào được đổi tên" },
  cast: { id: "teach.rules-model.transform.cast", defaultMessage: "Đổi kiểu cột “{field}” sang {type}.", description: "Quy tắc: đổi kiểu dữ liệu cột; {type} = tên kiểu kỹ thuật" },
  derive: { id: "teach.rules-model.transform.derive", defaultMessage: "Tính cột “{field}” = {expr}.", description: "Quy tắc: tính cột theo biểu thức" },
  fill: { id: "teach.rules-model.transform.fill", defaultMessage: "Điền giá trị trống ở cột “{field}”.", description: "Quy tắc: điền giá trị trống" },
  dedupe: { id: "teach.rules-model.transform.dedupe", defaultMessage: "Bỏ các dòng trùng lặp.", description: "Quy tắc: bỏ dòng trùng" },
  normalize: { id: "teach.rules-model.transform.normalize", defaultMessage: "Chuẩn hoá cột “{field}”: {ops}.", description: "Quy tắc: chuẩn hoá giá trị cột; {ops} = các phép chuẩn hoá" },
  unknown: { id: "teach.rules-model.transform.unknown", defaultMessage: "Quy tắc “{type}” — chưa diễn đạt được bằng lời.", description: "Quy tắc loại lạ, chưa diễn đạt được" },
  mergeJoin: { id: "teach.rules-model.merge.join", defaultMessage: "Ghép các bảng theo khoá {columns}.", description: "Quy tắc: ghép bảng theo khoá" },
  mergeConcat: { id: "teach.rules-model.merge.concat", defaultMessage: "Gộp {parts}bảng đầu vào thành một bảng.", description: "Quy tắc: gộp các bảng; {parts} = “<số> ” hoặc rỗng" },
  dedupeKey: { id: "teach.rules-model.merge.dedupe-key", defaultMessage: "Bỏ dòng trùng theo {columns}.", description: "Quy tắc: bỏ dòng trùng theo cột" },
  mergeNormalize: { id: "teach.rules-model.merge.normalize", defaultMessage: "Chuẩn hoá khoá trước khi ghép: {ops}.", description: "Quy tắc: chuẩn hoá khoá trước khi ghép bảng" },
  reconcile: { id: "teach.rules-model.reconcile.key", defaultMessage: "Đối soát hai bảng theo khoá {columns}.", description: "Quy tắc: đối soát hai bảng theo khoá" },
  tolerance: { id: "teach.rules-model.reconcile.tolerance", defaultMessage: "(lệch tối đa {tolerance})", description: "Dung sai cho phép khi so sánh; chèn sau danh sách cột" },
  compare: { id: "teach.rules-model.reconcile.compare", defaultMessage: "So sánh {columns}{tolerance}; dòng khác nhau là “lệch”.", description: "Quy tắc: so sánh cột; {tolerance} = phần dung sai (có thể rỗng)" },
  reconcileNormalize: { id: "teach.rules-model.reconcile.normalize", defaultMessage: "Chuẩn hoá khoá trước khi so: {ops}.", description: "Quy tắc: chuẩn hoá khoá trước khi đối soát" },
  onlyOneSide: { id: "teach.rules-model.reconcile.only-one-side", defaultMessage: "Dòng chỉ có ở một bên được liệt kê riêng.", description: "Quy tắc đối soát: dòng chỉ có ở một bên" },
  aggregate: { id: "teach.rules-model.aggregate", defaultMessage: "Cộng gộp theo {columns}: {what}.", description: "Quy tắc: tổng hợp theo nhóm; {what} = các phép tổng hợp" },
  noneChosen: { id: "teach.rules-model.aggregate.none", defaultMessage: "(chưa chọn)", description: "Chỗ trống khi chưa chọn phép tổng hợp" },
  detect: { id: "teach.rules-model.detect", defaultMessage: "Đánh dấu dòng khi {condition}{reason}.", description: "Quy tắc: đánh dấu dòng; {reason} = “ — <lý do>” hoặc rỗng" },
});

export const COMPARATOR_MSG = defineMessages({
  eq: { id: "teach.rules-model.op.eq", defaultMessage: "bằng", description: "Phép so sánh ==" },
  ne: { id: "teach.rules-model.op.ne", defaultMessage: "khác", description: "Phép so sánh !=" },
  gt: { id: "teach.rules-model.op.gt", defaultMessage: "lớn hơn", description: "Phép so sánh >" },
  gte: { id: "teach.rules-model.op.gte", defaultMessage: "từ", description: "Phép so sánh >= (từ … trở lên)" },
  lt: { id: "teach.rules-model.op.lt", defaultMessage: "nhỏ hơn", description: "Phép so sánh <" },
  lte: { id: "teach.rules-model.op.lte", defaultMessage: "tới", description: "Phép so sánh <= (tới … trở xuống)" },
  contains: { id: "teach.rules-model.op.contains", defaultMessage: "có chứa", description: "Phép so sánh: có chứa" },
  notContains: { id: "teach.rules-model.op.not-contains", defaultMessage: "không chứa", description: "Phép so sánh: không chứa" },
  startsWith: { id: "teach.rules-model.op.starts-with", defaultMessage: "bắt đầu bằng", description: "Phép so sánh: bắt đầu bằng" },
  in: { id: "teach.rules-model.op.in", defaultMessage: "thuộc", description: "Phép so sánh: thuộc danh sách" },
});

export const NORMALIZE_MSG = defineMessages({
  trim: { id: "teach.rules-model.normalize.trim", defaultMessage: "bỏ khoảng trắng thừa", description: "Phép chuẩn hoá: bỏ khoảng trắng thừa" },
  upper: { id: "teach.rules-model.normalize.upper", defaultMessage: "viết hoa", description: "Phép chuẩn hoá: viết hoa" },
  lower: { id: "teach.rules-model.normalize.lower", defaultMessage: "viết thường", description: "Phép chuẩn hoá: viết thường" },
  leadingZeros: { id: "teach.rules-model.normalize.leading-zeros", defaultMessage: "bỏ số 0 ở đầu", description: "Phép chuẩn hoá: bỏ số 0 ở đầu" },
  digitsOnly: { id: "teach.rules-model.normalize.digits-only", defaultMessage: "chỉ giữ chữ số", description: "Phép chuẩn hoá: chỉ giữ chữ số" },
  apostrophe: { id: "teach.rules-model.normalize.apostrophe", defaultMessage: "bỏ dấu nháy đơn", description: "Phép chuẩn hoá: bỏ dấu nháy đơn" },
  alnum: { id: "teach.rules-model.normalize.alnum", defaultMessage: "chỉ giữ chữ và số", description: "Phép chuẩn hoá: chỉ giữ chữ và số" },
  date: { id: "teach.rules-model.normalize.date", defaultMessage: "đổi về ngày", description: "Phép chuẩn hoá: đổi về kiểu ngày" },
});

export const AGG_MSG = defineMessages({
  sum: { id: "teach.rules-model.agg.sum", defaultMessage: "tổng", description: "Phép tổng hợp: tổng" },
  count: { id: "teach.rules-model.agg.count", defaultMessage: "số dòng", description: "Phép tổng hợp: đếm dòng" },
  mean: { id: "teach.rules-model.agg.mean", defaultMessage: "trung bình", description: "Phép tổng hợp: trung bình" },
  min: { id: "teach.rules-model.agg.min", defaultMessage: "nhỏ nhất", description: "Phép tổng hợp: nhỏ nhất" },
  max: { id: "teach.rules-model.agg.max", defaultMessage: "lớn nhất", description: "Phép tổng hợp: lớn nhất" },
  nunique: { id: "teach.rules-model.agg.nunique", defaultMessage: "số giá trị khác nhau", description: "Phép tổng hợp: số giá trị khác nhau" },
  first: { id: "teach.rules-model.agg.first", defaultMessage: "giá trị đầu", description: "Phép tổng hợp: giá trị đầu" },
  last: { id: "teach.rules-model.agg.last", defaultMessage: "giá trị cuối", description: "Phép tổng hợp: giá trị cuối" },
});
