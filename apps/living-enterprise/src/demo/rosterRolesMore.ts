/**
 * Demo roles added for the company's density (R3 DENSITY, owner: "nhìn 1 lượt 3 tầng thấy cty trống nhiều"): the
 * ground floor and floor 1 held two pods each beside six on the back-office floor. FPT Shop now runs three teams
 * (store operations, customer care, warranty & repair) and Long Châu pharmacies three (pharmacy, warehouse &
 * inventory, customer care). Same rules as rosterRoles.ts: one job each, built only from the platform's registered
 * skill types (`castRole` checks), `source: "roster"`, every operating number derived from one volume figure.
 * Kind follows the skill types, so each pod mixes people, AI workers (extractor / narrative) and automation.
 */
import type { RoleSpec } from "./rosterCast";

type Pair = [string, string];
const m = ([vi, en]: Pair) => ({ vi, en });
const r = (id: string, name: string, department: RoleSpec["department"], supervisorId: string, skillTypes: string[], delegationLevel: number, role: Pair, summary: Pair, skills: Pair[], volume: number): RoleSpec =>
  ({ id, name, department, supervisorId, skillTypes, delegationLevel, role: m(role), summary: m(summary), skills: skills.map(m), volume });

export const MORE_ROLES: readonly RoleSpec[] = [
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
