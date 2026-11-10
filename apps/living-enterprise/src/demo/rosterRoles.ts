/**
 * Demo roles beyond the 14 real workers (owner decision 2026-11-07, choice B): one job each, for FPT Shop,
 * Long Châu pharmacies, Long Châu vaccination and the back office (CNTT, kế toán, pháp chế). Built only from
 * the platform's registered skill types (checked by `castRole`). `source: "roster"`: they make no claim to
 * exist on the platform, and they carry no per-worker "minh hoạ" tag (owner).
 */
import type { RoleSpec } from "./rosterCast";
import { MORE_ROLES } from "./rosterRolesMore";

type Pair = [string, string];
const m = ([vi, en]: Pair) => ({ vi, en });
const r = (id: string, name: string, department: RoleSpec["department"], supervisorId: string, skillTypes: string[], delegationLevel: number, role: Pair, summary: Pair, skills: Pair[], volume: number): RoleSpec =>
  ({ id, name, department, supervisorId, skillTypes, delegationLevel, role: m(role), summary: m(summary), skills: skills.map(m), volume });

const BASE_ROLES: readonly RoleSpec[] = [
  // ── FPT Shop: bán hàng, đơn online, bảo hành, tồn kho ─────────────────────────────────────────
  r("w_fs_price", "An Kiểm Giá Khuyến Mãi", "fpt_shop", "h_fptshop_lead", ["fetch", "reconcile", "detect", "notify"], 1,
    ["Kiểm giá & khuyến mãi", "Price & promotion checks"], ["Đối chiếu giá bán và chương trình khuyến mãi đang chạy ở cửa hàng, báo ngay chỗ lệch cho người phụ trách.", "Compares shelf prices with the promotions running in store and flags any mismatch to the person responsible."],
    [["Đối chiếu giá bán", "Compares selling prices"], ["Báo lệch khuyến mãi", "Flags promotion mismatches"]], 620),
  r("w_fs_online", "An Xử Lý Đơn Online", "fpt_shop", "h_fptshop_care", ["fetch", "transform", "action", "notify"], 2,
    ["Xử lý đơn online", "Online order handling"], ["Nhận đơn online, chuẩn hoá thông tin, chuyển về cửa hàng gần nhất và báo khách khi đơn sẵn sàng.", "Takes online orders, normalises them, routes them to the nearest store and tells the customer when the order is ready."],
    [["Chuẩn hoá đơn online", "Normalises online orders"], ["Chuyển đơn về cửa hàng", "Routes orders to a store"]], 1_380),
  r("w_fs_stock", "An Kiểm Tồn Kho Cửa Hàng", "fpt_shop", "h_fptshop_lead", ["fetch", "reconcile", "detect", "report"], 1,
    ["Kiểm tồn kho cửa hàng", "Store stock checks"], ["Đối chiếu tồn kho hệ thống với số bán ra trong ngày, nêu mặt hàng sắp hết để đặt bổ sung.", "Reconciles system stock with the day's sales and lists items running low for reordering."],
    [["Đối chiếu tồn kho", "Reconciles stock"], ["Báo hàng sắp hết", "Reports low stock"]], 840),
  r("w_fs_warranty", "An Tiếp Nhận Bảo Hành", "fpt_shop", "h_fptshop_repair", ["form_upload", "extractor", "transform", "db_insert", "notify"], 2,
    ["Tiếp nhận bảo hành", "Warranty intake"], ["Đọc phiếu và ảnh máy khách gửi bảo hành, ghi nhận tình trạng và báo khách lịch hẹn trả máy.", "Reads the warranty slip and device photos, records the condition and tells the customer when to collect."],
    [["Đọc phiếu bảo hành", "Reads warranty slips"], ["Ghi nhận tình trạng máy", "Records device condition"]], 410),
  r("w_fs_delivery", "An Theo Dõi Giao Hàng", "fpt_shop", "h_fptshop_care", ["fetch", "sentinel", "notify"], 1,
    ["Theo dõi giao hàng", "Delivery tracking"], ["Theo dõi đơn đang giao, phát hiện đơn trễ hẹn và nhắc cửa hàng liên hệ khách.", "Watches orders out for delivery, spots late ones and reminds the store to contact the customer."],
    [["Phát hiện đơn trễ", "Spots late deliveries"], ["Nhắc cửa hàng", "Reminds the store"]], 960),
  r("w_fs_sales", "An Báo Cáo Doanh Số Ngày", "fpt_shop", "h_fptshop_lead", ["dataset_source", "transform", "narrative", "report"], 1,
    ["Báo cáo doanh số ngày", "Daily sales report"], ["Tổng hợp doanh số cuối ngày theo cửa hàng và viết vài dòng nhận xét điểm nổi bật cho trưởng nhóm.", "Compiles end-of-day sales by store and writes a short note on what stood out for the team lead."],
    [["Tổng hợp doanh số", "Compiles sales"], ["Viết nhận xét ngắn", "Writes a short note"]], 310),
  // ── Long Châu nhà thuốc: đơn thuốc, tồn kho thuốc, hạn dùng, khách hàng thân thiết ───────────────
  r("w_lc_rx", "An Đọc Đơn Thuốc", "pharmacy", "h_pharmacy_lead", ["form_upload", "extractor", "mapping", "evaluator", "approval"], 3,
    ["Đọc đơn thuốc", "Prescription reading"], ["Đọc đơn thuốc khách gửi, ánh xạ sang mã thuốc trong danh mục và trình dược sĩ duyệt trước khi soạn.", "Reads the prescription a customer sends, maps it to catalogue codes and submits it to a pharmacist before anything is prepared."],
    [["Đọc đơn thuốc", "Reads prescriptions"], ["Ánh xạ mã thuốc", "Maps medicine codes"], ["Trình dược sĩ duyệt", "Submits to a pharmacist"]], 720),
  r("w_lc_stock", "An Cân Đối Tồn Kho Thuốc", "pharmacy", "h_pharmacy_wh", ["dataset_source", "reconcile", "detect", "report"], 1,
    ["Cân đối tồn kho thuốc", "Medicine stock balancing"], ["Đối chiếu tồn kho thuốc giữa các nhà thuốc với nhu cầu tuần, nêu nơi thừa và nơi thiếu.", "Reconciles medicine stock across pharmacies with the week's demand and lists surpluses and shortages."],
    [["Đối chiếu tồn kho thuốc", "Reconciles medicine stock"], ["Nêu nơi thiếu thuốc", "Lists shortages"]], 540),
  r("w_lc_expiry", "An Cảnh Báo Hạn Dùng", "pharmacy", "h_pharmacy_lead", ["fetch", "sentinel", "detect", "notify"], 1,
    ["Cảnh báo hạn dùng", "Expiry alerts"], ["Theo dõi hạn dùng của từng lô thuốc, báo trước những lô sắp hết hạn để nhà thuốc xử lý.", "Tracks the expiry of every batch and warns ahead about batches close to expiry so the pharmacy can act."],
    [["Theo dõi hạn dùng lô thuốc", "Tracks batch expiry"], ["Báo lô sắp hết hạn", "Warns about expiring batches"]], 460),
  r("w_lc_loyalty", "An Chăm Sóc Khách Hàng Thân Thiết", "pharmacy", "h_pharmacy_care", ["dataset_source", "transform", "narrative", "notify"], 2,
    ["Chăm sóc khách hàng thân thiết", "Loyalty care"], ["Nhắc khách hàng thân thiết khi đến kỳ mua lại thuốc dùng thường xuyên, bằng lời nhắn ngắn và lịch sự.", "Reminds loyal customers when a regular medicine is due again, with a short, polite message."],
    [["Nhắc kỳ mua lại", "Reminds about refills"], ["Soạn lời nhắn", "Writes the message"]], 880),
  r("w_lc_transfer", "An Điều Chuyển Thuốc", "pharmacy", "h_pharmacy_wh", ["fetch", "reconcile", "approval", "action"], 3,
    ["Điều chuyển thuốc giữa nhà thuốc", "Medicine transfers"], ["Đề xuất điều chuyển thuốc từ nhà thuốc thừa sang nhà thuốc thiếu, chỉ thực hiện sau khi được duyệt.", "Proposes moving medicine from a pharmacy with surplus to one that is short, and only does it after approval."],
    [["Đề xuất điều chuyển", "Proposes transfers"], ["Thực hiện sau khi duyệt", "Acts after approval"]], 190),
  r("w_lc_price", "An Đối Chiếu Giá Thuốc", "pharmacy", "h_pharmacy_lead", ["fetch", "mapping", "reconcile", "report"], 1,
    ["Đối chiếu giá thuốc", "Medicine price checks"], ["Đối chiếu giá thuốc niêm yết ở nhà thuốc với bảng giá chung của chuỗi, báo chỗ lệch.", "Compares the medicine prices shown in a pharmacy with the chain's price list and reports differences."],
    [["Đối chiếu bảng giá", "Compares price lists"], ["Báo giá lệch", "Reports differences"]], 380),
  // ── Long Châu tiêm chủng: lịch hẹn, nhắc mũi, kho vaccine, phản ứng sau tiêm ────────────────────
  r("w_vx_booking", "An Xếp Lịch Hẹn Tiêm", "vaccination", "h_vaccine_lead", ["form_upload", "transform", "db_insert", "notify"], 2,
    ["Xếp lịch hẹn tiêm", "Vaccination booking"], ["Nhận đăng ký tiêm, xếp lịch theo trung tâm còn chỗ và xác nhận với khách.", "Takes vaccination sign-ups, books a slot at a centre with room and confirms with the customer."],
    [["Xếp lịch theo trung tâm", "Books by centre"], ["Xác nhận lịch hẹn", "Confirms bookings"]], 1_120),
  r("w_vx_reminder", "An Nhắc Mũi Tiêm", "vaccination", "h_vaccine_lead", ["dataset_source", "detect", "notify"], 1,
    ["Nhắc mũi tiêm tiếp theo", "Next-dose reminders"], ["Tìm khách đến hạn mũi tiếp theo trong phác đồ và gửi lời nhắc kèm lịch còn trống.", "Finds customers due for their next dose in the schedule and sends a reminder with open slots."],
    [["Tìm khách đến hạn", "Finds who is due"], ["Gửi lời nhắc", "Sends reminders"]], 1_460),
  r("w_vx_stock", "An Kiểm Kho Vaccine", "vaccination", "h_vaccine_lead", ["fetch", "sentinel", "reconcile", "report"], 1,
    ["Kiểm kho vaccine", "Vaccine stock checks"], ["Theo dõi số liều vaccine từng trung tâm so với lịch hẹn, báo sớm nơi sắp thiếu.", "Tracks vaccine doses at each centre against bookings and warns early where stock will run short."],
    [["Đối chiếu liều với lịch hẹn", "Matches doses to bookings"], ["Báo sắp thiếu", "Warns about shortages"]], 520),
  r("w_vx_reaction", "An Theo Dõi Phản Ứng Sau Tiêm", "vaccination", "h_vaccine_lead", ["form_upload", "extractor", "evaluator", "approval", "notify"], 3,
    ["Theo dõi phản ứng sau tiêm", "Post-vaccination follow-up"], ["Đọc phiếu theo dõi sau tiêm, phân loại mức độ và chuyển ngay trường hợp cần bác sĩ xem cho người duyệt.", "Reads post-vaccination follow-up forms, grades them and passes any case a doctor should see straight to the approver."],
    [["Đọc phiếu theo dõi", "Reads follow-up forms"], ["Phân loại mức độ", "Grades severity"], ["Chuyển bác sĩ xem", "Escalates to a doctor"]], 260),
  r("w_vx_report", "An Tổng Hợp Báo Cáo Tiêm Chủng", "vaccination", "h_vaccine_lead", ["dataset_source", "transform", "report", "dataset_sink"], 1,
    ["Tổng hợp báo cáo tiêm chủng", "Vaccination reporting"], ["Tổng hợp số mũi tiêm theo trung tâm và loại vaccine, lưu vào kho dữ liệu kỳ cho báo cáo tuần.", "Totals doses by centre and vaccine and stores them in the period dataset for the weekly report."],
    [["Tổng hợp số mũi tiêm", "Totals doses"], ["Lưu kho dữ liệu kỳ", "Stores the period dataset"]], 140),
  // ── Back office: CNTT, kế toán, pháp chế ─────────────────────────────────────────────────────
  r("w_it_monitor", "An Giám Sát Hệ Thống", "it_ops", "h_ams_lead", ["sentinel", "detect", "notify"], 1,
    ["Giám sát hệ thống", "System monitoring"], ["Giám sát liên tục các dịch vụ cửa hàng, phát hiện bất thường và báo nhóm AMS kèm thời điểm bắt đầu.", "Watches the store services continuously, detects anomalies and alerts the AMS team with when they started."],
    [["Giám sát liên tục", "Monitors continuously"], ["Báo bất thường", "Alerts on anomalies"]], 1_240),
  r("w_it_backup", "An Kiểm Tra Sao Lưu", "it_ops", "h_ams_lead", ["fetch", "evaluator", "report"], 1,
    ["Kiểm tra sao lưu", "Backup checks"], ["Kiểm tra bản sao lưu mỗi đêm có đủ và đọc được không, báo cáo kết quả buổi sáng.", "Checks every night's backups are complete and readable, and reports in the morning."],
    [["Kiểm tra bản sao lưu", "Checks backups"], ["Báo cáo buổi sáng", "Morning report"]], 300),
  r("w_fi_invoice", "An Đối Chiếu Hoá Đơn Đầu Vào", "finance", "h_cfo", ["form_upload", "extractor", "reconcile", "approval"], 2,
    ["Đối chiếu hoá đơn đầu vào", "Supplier invoice matching"], ["Đọc hoá đơn nhà cung cấp, đối chiếu với đơn mua và phiếu nhập, trình duyệt chỗ chênh lệch.", "Reads supplier invoices, matches them to purchase orders and receipts, and submits differences for approval."],
    [["Đọc hoá đơn", "Reads invoices"], ["Đối chiếu đơn mua", "Matches purchase orders"]], 640),
  r("w_fi_close", "An Khoá Sổ Cuối Ngày", "finance", "h_cfo", ["dataset_source", "reconcile", "report", "dataset_sink"], 1,
    ["Khoá sổ cuối ngày", "Daily close"], ["Đối soát doanh thu và tiền thu cuối ngày của các cửa hàng, lưu kết quả vào kho dữ liệu kỳ.", "Reconciles each store's end-of-day revenue and takings and stores the result in the period dataset."],
    [["Đối soát cuối ngày", "Daily reconciliation"], ["Lưu kết quả kỳ", "Stores the period result"]], 310),
  r("w_lg_contract", "An Rà Soát Hợp Đồng Nhà Cung Cấp", "legal", "h_labour", ["form_upload", "extractor", "evaluator", "approval"], 3,
    ["Rà soát hợp đồng nhà cung cấp", "Supplier contract review"], ["Đọc hợp đồng nhà cung cấp, đánh dấu điều khoản khác mẫu chuẩn và trình pháp chế duyệt.", "Reads supplier contracts, marks clauses that differ from the standard template and submits them to legal."],
    [["Đọc hợp đồng", "Reads contracts"], ["Đánh dấu điều khoản lệch mẫu", "Marks non-standard clauses"]], 120),
  r("w_lg_license", "An Theo Dõi Giấy Phép Cửa Hàng", "legal", "h_labour", ["dataset_source", "sentinel", "notify"], 1,
    ["Theo dõi giấy phép cửa hàng", "Store licence tracking"], ["Theo dõi hạn giấy phép của cửa hàng và nhà thuốc, nhắc trước ba tháng để gia hạn kịp.", "Tracks the licence dates of stores and pharmacies and reminds three months ahead so renewals are on time."],
    [["Theo dõi hạn giấy phép", "Tracks licence dates"], ["Nhắc gia hạn", "Reminds about renewals"]], 90),
];

/** The roles of the first roster, then those added for the floors' density (rosterRolesMore.ts). */
export const ROSTER_ROLES: readonly RoleSpec[] = [...BASE_ROLES, ...MORE_ROLES];
