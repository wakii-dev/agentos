/**
 * Chuỗi của dashboard nền tảng "Tất cả phòng ban" (spec platform-overview-dashboard R-9, R-10): MỘT file cho mọi khối
 * trong `platform/` để id `misc.insights.platform.*` không trùng và bản EN (`i18n/en/misc.json`) tra một chỗ.
 * Thuật ngữ theo glossary: Nhân viên số = Digital worker, Quy trình = Workflow, lượt chạy = Shift, pháp nhân =
 * Legal entity (tenant). Không có số quy đổi làm tay, giờ tiết kiệm hay tiền (R-10).
 */
import { defineMessages } from "@/lib/i18n";

export const MSG = defineMessages({
  heading: { id: "misc.insights.platform.heading", defaultMessage: "Tổng quan nền tảng", description: "Tiêu đề ẩn (sr-only) của dashboard nền tảng khi chọn Tất cả phòng ban" },
  loading: { id: "misc.insights.platform.loading", defaultMessage: "Đang tải tổng quan nền tảng…", description: "Spinner khi tải dashboard nền tảng" },
  loadError: { id: "misc.insights.platform.load-error", defaultMessage: "Không tải được tổng quan nền tảng — vui lòng thử lại.", description: "Lỗi tải dashboard nền tảng" },
  periodLine: { id: "misc.insights.platform.period-line", defaultMessage: "Kỳ này: {current} · so với kỳ trước: {previous} · số lúc {asOf}", description: "Dòng mô tả kỳ của dashboard nền tảng; {current}/{previous} = khoảng ngày, {asOf} = thời điểm tính số" },
  // Lọc theo pháp nhân (tenant).
  tenantGroup: { id: "misc.insights.platform.tenant.group", defaultMessage: "Lọc theo pháp nhân", description: "Nhãn a11y nhóm nút lọc pháp nhân (tenant) của dashboard nền tảng" },
  tenantAll: { id: "misc.insights.platform.tenant.all", defaultMessage: "Tất cả", description: "Nút lọc pháp nhân: không lọc, mọi pháp nhân" },
  // Ô số đầu trang.
  kpiGroup: { id: "misc.insights.platform.kpi.group", defaultMessage: "Các số chính của nền tảng", description: "Nhãn a11y lưới sáu ô số đầu trang" },
  kpiWorkers: { id: "misc.insights.platform.kpi.workers", defaultMessage: "Nhân viên số đang chạy", description: "Ô số: nhân viên số có ít nhất một lượt trong kỳ" },
  kpiWorkersSub: { id: "misc.insights.platform.kpi.workers-sub", defaultMessage: "trên tổng {total} đang hoạt động", description: "Dưới ô nhân viên số đang chạy; {total} = số nhân viên số đang hoạt động" },
  kpiWorkflows: { id: "misc.insights.platform.kpi.workflows", defaultMessage: "Quy trình có chạy / đã phát hành", description: "Ô số: quy trình có lượt trong kỳ trên số quy trình đã phát hành" },
  kpiRuns: { id: "misc.insights.platform.kpi.runs", defaultMessage: "Lượt chạy", description: "Ô số: tổng số lượt chạy trong kỳ" },
  kpiFullAuto: { id: "misc.insights.platform.kpi.full-auto", defaultMessage: "Máy tự làm trọn luồng", description: "Ô số: tỉ lệ lượt chạy xong hoàn toàn không cần người duyệt" },
  kpiDuration: { id: "misc.insights.platform.kpi.duration", defaultMessage: "Thời gian mỗi lượt (p50)", description: "Ô số: thời gian xử lý trung vị của một lượt đã kết thúc" },
  kpiDurationSub: { id: "misc.insights.platform.kpi.duration-sub", defaultMessage: "máy {machine} + chờ {wait}", description: "Dưới ô thời gian mỗi lượt; {machine} = phần máy chạy, {wait} = phần chờ người duyệt" },
  kpiErrors: { id: "misc.insights.platform.kpi.errors", defaultMessage: "Tỷ lệ lỗi", description: "Ô số: tỉ lệ lượt chạy lỗi" },
  kpiTrend: { id: "misc.insights.platform.kpi.trend", defaultMessage: "{label}: đường xu hướng trong kỳ", description: "Nhãn a11y đường xu hướng của một ô số; {label} = tên ô" },
  deltaUp: { id: "misc.insights.platform.kpi.delta-up", defaultMessage: "Tăng {d} so với kỳ trước", description: "Dưới ô số: tăng so với kỳ trước; {d} = mức tăng đã kèm đơn vị" },
  deltaDown: { id: "misc.insights.platform.kpi.delta-down", defaultMessage: "Giảm {d} so với kỳ trước", description: "Dưới ô số: giảm so với kỳ trước; {d} = mức giảm đã kèm đơn vị" },
  deltaSame: { id: "misc.insights.platform.kpi.delta-same", defaultMessage: "Bằng kỳ trước", description: "Dưới ô số: không đổi so với kỳ trước" },
  unitPoints: { id: "misc.insights.platform.unit.points", defaultMessage: "{n} điểm", description: "Chênh lệch của một tỉ lệ, tính bằng điểm phần trăm; {n} = số điểm" },
  // Thời gian.
  durSeconds: { id: "misc.insights.platform.duration.seconds", defaultMessage: "{s}″", description: "Khoảng thời gian dưới một phút; {s} = số giây" },
  durMinutes: { id: "misc.insights.platform.duration.minutes", defaultMessage: "{m}′{s}″", description: "Khoảng thời gian dưới một giờ; {m} = số phút, {s} = số giây" },
  durHours: { id: "misc.insights.platform.duration.hours", defaultMessage: "{h} giờ {m}′", description: "Khoảng thời gian từ một giờ; {h} = số giờ, {m} = số phút" },
  // Lượt chạy theo mốc.
  runsTitleDay: { id: "misc.insights.platform.runs.title-day", defaultMessage: "Lượt chạy theo ngày", description: "Tiêu đề biểu đồ cột chồng lượt chạy theo ngày" },
  runsTitleHour: { id: "misc.insights.platform.runs.title-hour", defaultMessage: "Lượt chạy theo giờ", description: "Tiêu đề biểu đồ cột chồng lượt chạy theo giờ (kỳ Hôm nay)" },
  chartAria: { id: "misc.insights.platform.chart.aria", defaultMessage: "{title}: tổng {total}, cao nhất {peak} vào {when}", description: "Mô tả biểu đồ cho trình đọc màn hình; {title} = tên biểu đồ, {total} = tổng, {peak} = mốc cao nhất, {when} = mốc đó" },
  chartEmpty: { id: "misc.insights.platform.chart.empty", defaultMessage: "Chưa có lượt chạy trong kỳ này.", description: "Một khối biểu đồ khi kỳ không có lượt chạy nào" },
  noData: { id: "misc.insights.platform.chart.no-data", defaultMessage: "Chưa có số liệu.", description: "Một khối biểu đồ chưa có điểm dữ liệu nào" },
  barTip: { id: "misc.insights.platform.chart.bar-tip", defaultMessage: "{when}: {auto} trọn luồng, {human} có người, {running} đang chạy, {failed} lỗi", description: "Tooltip một cột của biểu đồ lượt chạy; {when} = mốc, còn lại là số lượt mỗi nhóm" },
  // Nhóm kết quả (R-4).
  outFullAuto: { id: "misc.insights.platform.outcome.full-auto", defaultMessage: "Máy tự làm hết", description: "Nhóm kết quả: lượt xong hoàn toàn, không có người duyệt" },
  outHuman: { id: "misc.insights.platform.outcome.human", defaultMessage: "Có người duyệt/sửa", description: "Nhóm kết quả: lượt xong sau khi có người duyệt hoặc sửa" },
  outRunning: { id: "misc.insights.platform.outcome.running", defaultMessage: "Đang chạy / chờ", description: "Nhóm kết quả: lượt chưa kết thúc hoặc đang chờ" },
  outFailed: { id: "misc.insights.platform.outcome.failed", defaultMessage: "Lỗi", description: "Nhóm kết quả: lượt lỗi, lỗi một phần hoặc bị huỷ" },
  outcomeLine: { id: "misc.insights.platform.outcome.line", defaultMessage: "{label}: {count} ({pct})", description: "Một nhóm kết quả trong mô tả vòng kết quả; {label} = tên nhóm, {count} = số lượt, {pct} = tỉ lệ" },
  donutTitle: { id: "misc.insights.platform.donut.title", defaultMessage: "Kết quả lượt chạy", description: "Tiêu đề vòng kết quả của các lượt chạy" },
  donutCenter: { id: "misc.insights.platform.donut.center", defaultMessage: "trọn luồng", description: "Chữ nhỏ dưới tỉ lệ ở giữa vòng kết quả" },
  // Thời gian xử lý.
  timingTitle: { id: "misc.insights.platform.timing.title", defaultMessage: "Thời gian xử lý mỗi lượt", description: "Tiêu đề biểu đồ thời gian xử lý của một lượt theo mốc" },
  timingSubDay: { id: "misc.insights.platform.timing.sub-day", defaultMessage: "p50 và p90, theo ngày", description: "Phụ đề biểu đồ thời gian khi mốc là ngày" },
  timingSubHour: { id: "misc.insights.platform.timing.sub-hour", defaultMessage: "p50 và p90, theo giờ", description: "Phụ đề biểu đồ thời gian khi mốc là giờ" },
  timingMachine: { id: "misc.insights.platform.timing.machine", defaultMessage: "Máy chạy (p50)", description: "Chú thích: thời gian máy chạy, trung vị" },
  timingWait: { id: "misc.insights.platform.timing.wait", defaultMessage: "Chờ người duyệt (p50)", description: "Chú thích: thời gian chờ người duyệt, trung vị" },
  timingTotal: { id: "misc.insights.platform.timing.total", defaultMessage: "Tổng p90", description: "Chú thích: tổng thời gian một lượt, phân vị 90" },
  timingAria: { id: "misc.insights.platform.timing.aria", defaultMessage: "{title}: mốc gần nhất có số, máy {machine}, chờ {wait}, tổng p90 {total}", description: "Mô tả biểu đồ thời gian cho trình đọc màn hình; {title} = tên biểu đồ, còn lại là số của mốc cuối cùng có số" },
  timingTip: { id: "misc.insights.platform.timing.tip", defaultMessage: "{when}: máy {machine}, chờ {wait}, tổng p90 {total}", description: "Tooltip một mốc của biểu đồ thời gian" },
  timingWfTitle: { id: "misc.insights.platform.timing-workflow.title", defaultMessage: "Thời gian theo quy trình", description: "Tiêu đề biểu đồ thời gian của từng quy trình" },
  timingWfSub: { id: "misc.insights.platform.timing-workflow.sub", defaultMessage: "máy chạy + chờ người, p50", description: "Phụ đề biểu đồ thời gian theo quy trình" },
  timingWfRow: { id: "misc.insights.platform.timing-workflow.row", defaultMessage: "{name}: máy {machine}, chờ {wait}", description: "Tooltip và mô tả một dòng thời gian của quy trình; {name} = tên quy trình" },
  // Theo phòng ban.
  deptTitle: { id: "misc.insights.platform.dept.title", defaultMessage: "Theo phòng ban", description: "Tiêu đề biểu đồ so sánh các phòng ban" },
  deptSub: { id: "misc.insights.platform.dept.sub", defaultMessage: "lượt chạy · tỷ lệ trọn luồng", description: "Phụ đề biểu đồ so sánh phòng ban: độ dài thanh = lượt chạy, số bên phải = tỉ lệ trọn luồng" },
  deptNotRun: { id: "misc.insights.platform.dept.not-run", defaultMessage: "chưa chạy", description: "Cạnh thanh của phòng ban chưa có lượt nào trong kỳ" },
  deptBarAria: { id: "misc.insights.platform.dept.bar-aria", defaultMessage: "{name}: {runs} lượt, trọn luồng {pct}", description: "Mô tả một thanh phòng ban; {name} = tên phòng, {runs} = số lượt, {pct} = tỉ lệ trọn luồng" },
  deptListAria: { id: "misc.insights.platform.dept.list-aria", defaultMessage: "So sánh các phòng ban", description: "Nhãn a11y danh sách thanh so sánh phòng ban" },
  cardsTitle: { id: "misc.insights.platform.cards.title", defaultMessage: "Từng phòng ban", description: "Tiêu đề lưới thẻ từng phòng ban" },
  cardsSub: { id: "misc.insights.platform.cards.sub", defaultMessage: "lượt chạy trong kỳ · kết quả · thời gian · bấm để mở dashboard phòng", description: "Phụ đề lưới thẻ phòng ban" },
  cardMeta: { id: "misc.insights.platform.card.meta", defaultMessage: "{dw} nhân viên số · {workflows} quy trình · {runs} lượt · p50 {p50}", description: "Dòng số liệu của thẻ phòng ban; p50 = thời gian trung vị mỗi lượt" },
  cardNoRuns: { id: "misc.insights.platform.card.no-runs", defaultMessage: "chưa có lượt chạy", description: "Trong thẻ phòng ban chưa chạy lượt nào trong kỳ" },
  cardRates: { id: "misc.insights.platform.card.rates", defaultMessage: "Trọn luồng {auto} · có người {human} · lỗi {failed}", description: "Dưới thanh kết quả của thẻ phòng ban; mỗi số là tỉ lệ" },
  cardOpen: { id: "misc.insights.platform.card.open", defaultMessage: "có dashboard riêng — bấm để mở", description: "Ghi chú thẻ phòng ban đã có dashboard riêng, bấm để mở" },
  cardNoDashboard: { id: "misc.insights.platform.card.no-dashboard", defaultMessage: "chưa có dashboard riêng", description: "Ghi chú thẻ phòng ban chưa có dashboard riêng" },
  cardAria: { id: "misc.insights.platform.card.aria", defaultMessage: "Mở dashboard của phòng {name}", description: "aria-label nút thẻ phòng ban có dashboard; {name} = tên phòng" },
  cardRunsAria: { id: "misc.insights.platform.card.runs-aria", defaultMessage: "Số lượt của {name} theo từng mốc trong kỳ", description: "Mô tả biểu đồ cột nhỏ trong thẻ phòng ban; {name} = tên phòng" },
  // Đà tăng.
  growthTitle: { id: "misc.insights.platform.growth.title", defaultMessage: "Nhân viên số & quy trình theo tháng", description: "Tiêu đề biểu đồ đà tăng nhân viên số và quy trình" },
  growthSub: { id: "misc.insights.platform.growth.sub", defaultMessage: "tích luỹ, 12 tháng", description: "Phụ đề biểu đồ đà tăng" },
  growthWorkers: { id: "misc.insights.platform.growth.workers", defaultMessage: "Nhân viên số", description: "Chú thích đường số nhân viên số tích luỹ" },
  growthWorkflows: { id: "misc.insights.platform.growth.workflows", defaultMessage: "Quy trình đã phát hành", description: "Chú thích đường số quy trình đã phát hành tích luỹ" },
  growthAria: { id: "misc.insights.platform.growth.aria", defaultMessage: "{title}: tháng {month} có {dw} nhân viên số và {workflows} quy trình", description: "Mô tả biểu đồ đà tăng cho trình đọc màn hình, đọc tháng cuối cùng; {title} = tên biểu đồ, {month} = tháng" },
  growthTip: { id: "misc.insights.platform.growth.tip", defaultMessage: "{month}: {dw} nhân viên số, {workflows} quy trình", description: "Tooltip một tháng của biểu đồ đà tăng" },
  // Top quy trình.
  topTitle: { id: "misc.insights.platform.top.title", defaultMessage: "Top quy trình", description: "Tiêu đề danh sách quy trình nhiều lượt nhất" },
  topSub: { id: "misc.insights.platform.top.sub", defaultMessage: "lượt chạy, màu = kết quả", description: "Phụ đề danh sách top quy trình" },
  topRowAria: { id: "misc.insights.platform.top.row-aria", defaultMessage: "{name}: {runs} lượt, {auto} trọn luồng, {human} có người duyệt, {failed} lỗi", description: "Mô tả một thanh của top quy trình; {name} = tên quy trình, còn lại là số lượt" },
  topListAria: { id: "misc.insights.platform.top.list-aria", defaultMessage: "Các quy trình nhiều lượt nhất", description: "Nhãn a11y danh sách top quy trình" },
  // Giờ cao điểm.
  heatTitle: { id: "misc.insights.platform.heat.title", defaultMessage: "Giờ cao điểm", description: "Tiêu đề bản đồ nhiệt giờ cao điểm" },
  heatSub: { id: "misc.insights.platform.heat.sub", defaultMessage: "thứ × giờ (giờ Việt Nam)", description: "Phụ đề bản đồ nhiệt: hàng là thứ, cột là giờ, theo giờ Việt Nam" },
  heatAria: { id: "misc.insights.platform.heat.aria", defaultMessage: "{title}: cao nhất {n} lượt vào {day}, {hour}", description: "Mô tả bản đồ nhiệt cho trình đọc màn hình; {title} = tên, {n} = số lượt cao nhất, {day}/{hour} = thứ và giờ đó" },
  heatCell: { id: "misc.insights.platform.heat.cell", defaultMessage: "{day}, {hour}: {n} lượt", description: "Tooltip một ô của bản đồ nhiệt; {day} = thứ, {hour} = giờ, {n} = số lượt" },
  hourLabel: { id: "misc.insights.platform.heat.hour", defaultMessage: "{h}h", description: "Nhãn giờ trong ngày; {h} = giờ 0-23" },
  dayMon: { id: "misc.insights.platform.day.mon", defaultMessage: "T2", description: "Thứ hai, viết tắt" },
  dayTue: { id: "misc.insights.platform.day.tue", defaultMessage: "T3", description: "Thứ ba, viết tắt" },
  dayWed: { id: "misc.insights.platform.day.wed", defaultMessage: "T4", description: "Thứ tư, viết tắt" },
  dayThu: { id: "misc.insights.platform.day.thu", defaultMessage: "T5", description: "Thứ năm, viết tắt" },
  dayFri: { id: "misc.insights.platform.day.fri", defaultMessage: "T6", description: "Thứ sáu, viết tắt" },
  daySat: { id: "misc.insights.platform.day.sat", defaultMessage: "T7", description: "Thứ bảy, viết tắt" },
  daySun: { id: "misc.insights.platform.day.sun", defaultMessage: "CN", description: "Chủ nhật, viết tắt" },
  // Cần chú ý.
  attentionTitle: { id: "misc.insights.platform.attention.title", defaultMessage: "Cần chú ý", description: "Tiêu đề khối các việc cần chú ý của nền tảng" },
  attentionNone: { id: "misc.insights.platform.attention.none", defaultMessage: "Không có gì cần chú ý trong kỳ này.", description: "Khối cần chú ý khi không có mục nào" },
  idleWorkflows: { id: "misc.insights.platform.attention.idle-workflows", defaultMessage: "{n} quy trình đã phát hành nhưng 0 lượt trong kỳ", description: "Cần chú ý: số quy trình đã phát hành mà không có lượt nào trong kỳ" },
  idleDepartment: { id: "misc.insights.platform.attention.idle-department", defaultMessage: "{name} chưa có lượt chạy nào trong kỳ", description: "Cần chú ý: phòng ban không có lượt nào trong kỳ; {name} = tên phòng" },
  highError: { id: "misc.insights.platform.attention.high-error", defaultMessage: "{name}: lỗi {rate}", description: "Cần chú ý: quy trình có tỉ lệ lỗi cao; {name} = tên quy trình, {rate} = tỉ lệ lỗi" },
});
