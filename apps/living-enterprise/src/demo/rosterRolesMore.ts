/**
 * Demo roles added for the company's density (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): the
 * ground floor and floor 1 held two pods each beside six on the back-office floor. FPT Shop now runs three teams
 * (store operations, customer care, warranty & repair) and Long Châu pharmacies three (pharmacy, warehouse &
 * inventory, customer care). Same rules as rosterRoles.ts: one job each, built only from the platform's registered
 * skill types (`castRole` checks), `source: "roster"`, every operating number derived from one volume figure.
 * Kind follows the skill types, so each pod mixes people, AI workers (extractor / narrative) and automation.
 * A second pass (`FULL_PODS`) grows the pods of those two floors as far as the cameras and the day's flows allow.
 */
import type { RoleSpec } from "./rosterCast";

type Pair = [string, string];
const m = ([vi, en]: Pair) => ({ vi, en });
const r = (id: string, name: string, department: RoleSpec["department"], supervisorId: string, skillTypes: string[], delegationLevel: number, role: Pair, summary: Pair, skills: Pair[], volume: number): RoleSpec =>
  ({ id, name, department, supervisorId, skillTypes, delegationLevel, role: m(role), summary: m(summary), skills: skills.map(m), volume });

const THIRD_TEAMS: readonly RoleSpec[] = [
  // ── FPT Shop, store operations (led by h_fptshop_lead) ──────────────────────────────────────────
  r("w_fs_shift", "An Xếp Ca Cửa Hàng", "fpt_shop", "h_fptshop_lead", ["dataset_source", "transform", "notify"], 1,
    ["Xếp ca cửa hàng", "Store shift planning"], ["Xếp ca nhân viên cửa hàng theo lượng khách dự kiến và báo ca cho từng người.", "Plans store staff shifts against the expected footfall and tells each person their shift."],
    [["Xếp ca theo lượng khách", "Plans shifts by footfall"], ["Báo ca cho nhân viên", "Tells staff their shift"]], 280),
  r("w_fs_till", "An Đối Soát Quỹ Cuối Ca", "fpt_shop", "h_fptshop_lead", ["dataset_source", "reconcile", "report", "dataset_sink"], 1,
    ["Đối soát quỹ cuối ca", "End-of-shift till check"], ["Đối chiếu tiền mặt trong quỹ với doanh thu của ca, nêu khoản chênh để cửa hàng kiểm lại.", "Matches the cash in the till with the shift's sales and lists any difference for the store to recheck."],
    [["Đối chiếu quỹ với doanh thu", "Matches the till with sales"], ["Lưu kết quả ca", "Stores the shift result"]], 450),
  // ── FPT Shop, customer care (h_fptshop_care) ───────────────────────────────────────────────────
  r("w_fs_chat", "An Trả Lời Khách Hỏi Đáp", "fpt_shop", "h_fptshop_care", ["fetch", "narrative", "notify"], 2,
    ["Trả lời khách hỏi đáp", "Customer questions"], ["Trả lời câu hỏi về giá, tồn kho và thời gian giao hàng bằng dữ liệu cửa hàng, chuyển người khi khách cần.", "Answers questions on price, stock and delivery time from store data, and hands over to a person when the customer needs one."],
    [["Trả lời về giá và tồn kho", "Answers on price and stock"], ["Chuyển người khi cần", "Hands over to a person"]], 2_100),
  r("w_fs_review", "An Phản Hồi Đánh Giá", "fpt_shop", "h_fptshop_care", ["dataset_source", "narrative", "notify"], 2,
    ["Phản hồi đánh giá", "Review replies"], ["Soạn lời cảm ơn hoặc xin lỗi cho từng đánh giá của khách, trưởng nhóm xem rồi mới gửi.", "Drafts a thank-you or an apology for each customer review, which the lead reads before it is sent."],
    [["Soạn phản hồi đánh giá", "Drafts review replies"], ["Gửi sau khi xem", "Sends after review"]], 520),
  r("w_fs_returns", "An Xử Lý Đổi Trả", "fpt_shop", "h_fptshop_care", ["form_upload", "extractor", "evaluator", "approval"], 3,
    ["Xử lý đổi trả", "Returns handling"], ["Đọc phiếu và hoá đơn của khách đổi trả, kiểm điều kiện đổi và chuyển trưởng nhóm duyệt hoàn tiền.", "Reads the customer's return slip and invoice, checks the return conditions and sends the refund to the lead for approval."],
    [["Đọc phiếu đổi trả", "Reads return slips"], ["Kiểm điều kiện đổi", "Checks return conditions"], ["Trình duyệt hoàn tiền", "Submits refunds for approval"]], 330),
  // ── FPT Shop, warranty & repair (h_fptshop_repair) ─────────────────────────────────────────────
  r("w_fs_repair", "An Theo Dõi Tiến Độ Sửa", "fpt_shop", "h_fptshop_repair", ["fetch", "sentinel", "notify"], 1,
    ["Theo dõi tiến độ sửa", "Repair progress tracking"], ["Theo dõi từng máy đang sửa, phát hiện máy quá hạn hẹn và nhắc kỹ thuật viên.", "Follows every device in repair, spots the ones past their promised date and reminds the technician."],
    [["Phát hiện máy quá hẹn", "Spots overdue repairs"], ["Nhắc kỹ thuật viên", "Reminds the technician"]], 760),
  r("w_fs_parts", "An Đặt Linh Kiện Thay Thế", "fpt_shop", "h_fptshop_repair", ["fetch", "reconcile", "approval", "action"], 3,
    ["Đặt linh kiện thay thế", "Spare-part orders"], ["Đề xuất đặt linh kiện cho các máy chờ sửa, chỉ gửi đơn sau khi trưởng nhóm duyệt.", "Proposes spare-part orders for devices waiting for repair and sends the order only after the lead approves."],
    [["Đề xuất đặt linh kiện", "Proposes part orders"], ["Gửi đơn sau khi duyệt", "Sends after approval"]], 210),
  r("w_fs_diag", "An Phân Loại Lỗi Máy", "fpt_shop", "h_fptshop_repair", ["extractor", "evaluator", "report"], 2,
    ["Phân loại lỗi máy", "Fault triage"], ["Đọc mô tả lỗi và ảnh máy, xếp vào nhóm lỗi để chuyển đúng kỹ thuật viên.", "Reads the fault description and device photos and sorts the fault so the right technician gets it."],
    [["Đọc mô tả lỗi", "Reads fault descriptions"], ["Xếp nhóm lỗi", "Sorts faults into groups"]], 350),
  // ── Long Châu pharmacies, pharmacy operations (h_pharmacy_lead) ────────────────────────────────
  r("w_lc_dispense", "An Soạn Thuốc Theo Đơn", "pharmacy", "h_pharmacy_lead", ["fetch", "mapping", "action", "notify"], 2,
    ["Soạn thuốc theo đơn", "Prescription picking"], ["Lập phiếu lấy thuốc theo đơn đã được dược sĩ duyệt và báo khách khi thuốc sẵn sàng.", "Makes the pick list for a prescription a pharmacist has approved and tells the customer when it is ready."],
    [["Lập phiếu lấy thuốc", "Makes pick lists"], ["Báo khách đến lấy", "Tells the customer to collect"]], 960),
  // ── Long Châu pharmacies, warehouse & inventory (h_pharmacy_wh) ────────────────────────────────
  r("w_lc_receiving", "An Nhận Hàng Nhập Kho", "pharmacy", "h_pharmacy_wh", ["form_upload", "extractor", "db_insert", "notify"], 2,
    ["Nhận hàng nhập kho", "Goods receiving"], ["Đọc phiếu giao hàng của nhà cung cấp, ghi số lô và hạn dùng vào kho và báo chỗ thiếu so với đơn đặt.", "Reads the supplier's delivery note, records batch numbers and expiry dates in stock and flags any shortfall against the order."],
    [["Đọc phiếu giao hàng", "Reads delivery notes"], ["Ghi số lô và hạn dùng", "Records batch and expiry"]], 430),
  r("w_lc_cold", "An Giám Sát Kho Lạnh", "pharmacy", "h_pharmacy_wh", ["sentinel", "detect", "notify"], 1,
    ["Giám sát kho lạnh", "Cold-store monitoring"], ["Theo dõi nhiệt độ kho lạnh vaccine và thuốc cần bảo quản mát, báo ngay khi vượt ngưỡng.", "Watches the temperature of the cold store for vaccines and chilled medicine and alerts at once when it passes the limit."],
    [["Theo dõi nhiệt độ", "Tracks temperature"], ["Báo khi vượt ngưỡng", "Alerts above the limit"]], 1_050),
  r("w_lc_count", "An Kiểm Kê Định Kỳ", "pharmacy", "h_pharmacy_wh", ["dataset_source", "reconcile", "report"], 1,
    ["Kiểm kê định kỳ", "Periodic stock counts"], ["Đối chiếu số đếm thực tế của kho với sổ tồn, lập bảng chênh lệch cho thủ kho.", "Matches the warehouse's physical count with the stock ledger and prepares the difference table for the storekeeper."],
    [["Đối chiếu số đếm với sổ", "Matches counts with the ledger"], ["Lập bảng chênh lệch", "Prepares the difference table"]], 160),
  // ── Long Châu pharmacies, customer care (h_pharmacy_care) ──────────────────────────────────────
  r("w_lc_advice", "An Tư Vấn Dùng Thuốc", "pharmacy", "h_pharmacy_care", ["fetch", "narrative", "evaluator", "approval"], 3,
    ["Tư vấn dùng thuốc", "Medicine-use advice"], ["Soạn lời tư vấn cách dùng và lưu ý cho thuốc khách mua, dược sĩ duyệt từng lời tư vấn trước khi gửi.", "Drafts advice on how to take the medicine a customer bought and what to watch for, and a pharmacist approves each message before it goes."],
    [["Soạn lời tư vấn", "Drafts advice"], ["Trình dược sĩ duyệt", "Submits to a pharmacist"]], 640),
  r("w_lc_hotline", "An Trả Lời Tổng Đài", "pharmacy", "h_pharmacy_care", ["fetch", "narrative", "notify"], 2,
    ["Trả lời tổng đài", "Hotline replies"], ["Trả lời câu hỏi thường gặp của khách về giờ mở cửa, nhà thuốc gần nhất và tình trạng đơn, chuyển dược sĩ khi cần.", "Answers common customer questions on opening hours, the nearest pharmacy and order status, and passes to a pharmacist when needed."],
    [["Trả lời câu hỏi thường gặp", "Answers common questions"], ["Chuyển dược sĩ", "Passes to a pharmacist"]], 1_540),
  r("w_lc_feedback", "An Tổng Hợp Phản Hồi Khách", "pharmacy", "h_pharmacy_care", ["dataset_source", "transform", "report"], 1,
    ["Tổng hợp phản hồi khách", "Customer feedback summary"], ["Gom phản hồi của khách theo nhà thuốc và theo chủ đề, lập bảng tuần cho trưởng nhóm.", "Groups customer feedback by pharmacy and by topic and prepares the weekly table for the lead."],
    [["Gom phản hồi theo chủ đề", "Groups feedback by topic"], ["Lập bảng tuần", "Prepares the weekly table"]], 240),
  // ── Long Châu vaccination ──────────────────────────────────────────────────────────────────────
  r("w_vx_screening", "An Sàng Lọc Trước Tiêm", "vaccination", "h_vaccine_lead", ["form_upload", "extractor", "evaluator", "approval"], 3,
    ["Sàng lọc trước tiêm", "Pre-vaccination screening"], ["Đọc phiếu khai sức khoẻ trước tiêm, đánh dấu trường hợp cần bác sĩ khám lại và chuyển người duyệt.", "Reads the pre-vaccination health form, marks cases a doctor should see first and sends them to the approver."],
    [["Đọc phiếu khai sức khoẻ", "Reads health forms"], ["Đánh dấu ca cần bác sĩ", "Marks cases for a doctor"]], 590),
];

/**
 * R3 DENSITY, second pass (2026-11-08): the ground floor and floor 1 still held 25 and 23 people against 44 on the
 * back-office floor, their pods 4–6 desks against 6–8 upstairs. These roles grow those two floors to 29 and 28 people.
 * How far a pod may grow is set by what the cameras frame and by the data the day's flows are derived from:
 *   - Width. A pod of 7–8 seats four across, 5–6 three across, 4 two across (src/demo/layout.ts `rowsFor`). The floor
 *     presets keep every figure in frame (src/scene/defaultFrame.test.ts) with four across in the inner pod columns
 *     (x = ±5), three across at x = +15 in the middle row, and only two across for the pharmacy lead's pod (x = −15,
 *     middle row) and FPT Shop's warranty pod (x = +15, front row): those two stay at 4.
 *   - A department's spread. The What-If split camera frames a whole department from inside the walls
 *     (src/scene/parallel/frame.test.ts); the pharmacies' three pods hold that with 8 + 6 + 4, not 8 + 8 + 4.
 *   - Volumes and approvals. src/demo/backlog.ts derives each department's arrivals and approval share from them. Every
 *     department with an overnight queue stays under 60 items an hour (its queue is all in before 07:59), and the
 *     pharmacies' approver gets no new approvals, so the scripted day keeps its one risk, Finance.
 */
const FULL_PODS: readonly RoleSpec[] = [
  // ── FPT Shop, store operations (h_fptshop_lead, x = +5: 5 → 8) ─────────────────────────────────
  r("w_fs_display", "An Kiểm Trưng Bày Cửa Hàng", "fpt_shop", "h_fptshop_lead", ["form_upload", "extractor", "evaluator", "report"], 2,
    ["Kiểm trưng bày cửa hàng", "Store display checks"], ["Đọc ảnh quầy kệ cửa hàng gửi lên, so với sơ đồ trưng bày chuẩn và lập danh sách cửa hàng cần chỉnh.", "Reads the shelf photos stores send in, compares them with the standard display plan and lists the stores that need to fix theirs."],
    [["Đọc ảnh quầy kệ", "Reads shelf photos"], ["So với sơ đồ chuẩn", "Compares with the standard plan"]], 120),
  r("w_fs_tradein", "An Định Giá Thu Cũ Đổi Mới", "fpt_shop", "h_fptshop_lead", ["form_upload", "extractor", "evaluator", "approval"], 3,
    ["Định giá thu cũ đổi mới", "Trade-in pricing"], ["Đọc ảnh và mô tả máy cũ khách gửi, đề xuất giá thu lại theo dòng máy và tình trạng, trưởng nhóm duyệt trước khi báo khách.", "Reads the photos and description of the old device a customer sends and proposes a trade-in price from its model and condition; the lead approves before the customer hears it."],
    [["Đọc ảnh máy cũ", "Reads device photos"], ["Đề xuất giá thu lại", "Proposes trade-in prices"], ["Trình trưởng nhóm duyệt", "Submits to the lead"]], 100),
  r("w_fs_instalment", "An Đối Chiếu Hồ Sơ Trả Góp", "fpt_shop", "h_fptshop_lead", ["fetch", "reconcile", "detect", "notify"], 1,
    ["Đối chiếu hồ sơ trả góp", "Instalment file checks"], ["Đối chiếu hồ sơ trả góp của cửa hàng với kết quả duyệt của đơn vị tài chính, nhắc cửa hàng những hồ sơ còn treo.", "Matches each store's instalment files with the finance partner's decisions and reminds the store about files still pending."],
    [["Đối chiếu kết quả duyệt", "Matches approval results"], ["Nhắc hồ sơ còn treo", "Reminds about pending files"]], 140),
  // ── FPT Shop, customer care (h_fptshop_care, x = +15 middle row: 5 → 6) ────────────────────────
  r("w_fs_callback", "An Nhắc Gọi Lại Khách", "fpt_shop", "h_fptshop_care", ["dataset_source", "detect", "notify"], 1,
    ["Nhắc gọi lại khách", "Callback reminders"], ["Tìm khách đã hẹn gọi lại mà quá giờ hẹn, nhắc người chăm sóc gọi ngay.", "Finds customers promised a callback who are past the promised time and reminds the care team to call now."],
    [["Tìm cuộc gọi quá hẹn", "Finds overdue callbacks"], ["Nhắc người chăm sóc", "Reminds the care team"]], 90),
  // ── Long Châu pharmacies, warehouse & inventory (h_pharmacy_wh, x = −5: 5 → 8) ─────────────────
  r("w_lc_supplier_return", "An Xử Lý Thuốc Trả Nhà Cung Cấp", "pharmacy", "h_pharmacy_wh", ["form_upload", "extractor", "db_insert", "notify"], 2,
    ["Xử lý thuốc trả nhà cung cấp", "Supplier returns"], ["Đọc phiếu trả hàng cho các lô thuốc hỏng hoặc cận hạn, ghi vào kho và báo nhà cung cấp đến nhận.", "Reads the return notes for damaged or near-expiry batches, records them in stock and tells the supplier to collect."],
    [["Đọc phiếu trả hàng", "Reads return notes"], ["Báo nhà cung cấp", "Tells the supplier"]], 120),
  r("w_lc_route", "An Lập Lộ Trình Giao Thuốc", "pharmacy", "h_pharmacy_wh", ["fetch", "transform", "action", "notify"], 2,
    ["Lập lộ trình giao thuốc", "Delivery route planning"], ["Lập lộ trình xe giao thuốc từ kho tới các nhà thuốc trong ngày và báo từng nhà thuốc giờ nhận hàng.", "Plans the day's van routes from the warehouse to the pharmacies and tells each pharmacy when its delivery arrives."],
    [["Lập lộ trình xe", "Plans van routes"], ["Báo giờ nhận hàng", "Tells pharmacies the delivery time"]], 300),
  r("w_lc_recall", "An Theo Dõi Thu Hồi Lô Thuốc", "pharmacy", "h_pharmacy_wh", ["fetch", "extractor", "detect", "notify"], 1,
    ["Theo dõi thu hồi lô thuốc", "Batch recall watch"], ["Đọc thông báo thu hồi lô thuốc, lấy số lô cần thu hồi, tìm nhà thuốc còn giữ lô đó và báo ngay để ngừng bán.", "Reads batch recall notices, takes out the batch numbers, finds the pharmacies still holding them and tells them at once to stop selling."],
    [["Đọc thông báo thu hồi", "Reads recall notices"], ["Báo nhà thuốc ngừng bán", "Tells pharmacies to stop selling"]], 40),
  // ── Long Châu pharmacies, customer care (h_pharmacy_care, back row: 4 → 6) ─────────────────────
  r("w_lc_online", "An Xử Lý Đơn Thuốc Online", "pharmacy", "h_pharmacy_care", ["fetch", "transform", "action", "notify"], 2,
    ["Xử lý đơn thuốc online", "Online medicine orders"], ["Nhận đơn thuốc đặt online, chuyển về nhà thuốc gần khách nhất và báo khách khi đơn sẵn sàng.", "Takes medicine orders placed online, routes them to the pharmacy nearest the customer and tells the customer when the order is ready."],
    [["Chuyển đơn về nhà thuốc", "Routes orders to a pharmacy"], ["Báo khách đơn sẵn sàng", "Tells the customer it is ready"]], 450),
  r("w_lc_delivery", "An Theo Dõi Giao Thuốc Tận Nhà", "pharmacy", "h_pharmacy_care", ["fetch", "sentinel", "notify"], 1,
    ["Theo dõi giao thuốc tận nhà", "Home delivery tracking"], ["Theo dõi đơn thuốc đang giao tận nhà, phát hiện đơn trễ hẹn và nhắc nhà thuốc gọi cho khách.", "Watches medicine orders out for home delivery, spots late ones and reminds the pharmacy to call the customer."],
    [["Phát hiện đơn giao trễ", "Spots late deliveries"], ["Nhắc nhà thuốc gọi khách", "Reminds the pharmacy to call"]], 300),
];

/** Every role added for the floors' density, after the first roster's (rosterRoles.ts). */
export const MORE_ROLES: readonly RoleSpec[] = [...THIRD_TEAMS, ...FULL_PODS];
