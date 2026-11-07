/**
 * The hero mission: the executive's own question, word for word (owner's vision document). Synthetic
 * DEMO content on the real workers. First in `DEMO_MISSIONS`.
 *
 * Chain: coordinator splits the question into five areas → An Xuất Dữ Liệu exports today's data after
 * approval (L3: it may not export without one) → An Điều Tra Đơn Hàng Thanh Toán, An Kiểm Tra
 * KênhTíchHợp, An Đối Soát Tài Chính, An Phân Tích Nhân Sự HRBP and An Xử Lý BHXH each read their own
 * area → coordinator writes the short list of decisions. ≈ 11.5 min of mission time.
 * Its outcome is not a report but concrete choices for one person, as the last step's outputs.
 */
import { H, Timeline, W, mission, msg, step } from "./_builder";

const ID = "m_today";
const APPROVER = H.opsDirector;

const steps = [
  step("plan", W.coordinator, "Tách yêu cầu thành phần việc", "Split the request into work"),
  step("export", W.dataExport, "Xuất dữ liệu hôm nay", "Export today's data", ["plan"], true),
  step("orders", W.orderInvestigator, "Rà đơn hàng & thanh toán", "Review orders & payments", ["export"]),
  step("channels", W.channelChecker, "Rà kênh tích hợp", "Review integration channels", ["export", "orders"]),
  step("finance", W.reconciler, "Rà giao dịch lỗi", "Review failed transactions", ["export", "channels"]),
  step("people", W.hrAnalyst, "Rà báo cáo nhân sự", "Review HR reports", ["plan", "finance"]),
  step("bhxh", W.bhxh, "Rà ticket BHXH tồn", "Review the BHXH backlog", ["plan", "people"]),
  step("decisions", W.coordinator, "Tổng hợp việc cần quyết định", "Sum up what needs a decision", ["orders", "channels", "finance", "people", "bhxh"]),
];

const tl = new Timeline(ID);

// ── 16:30: coordinator splits the question ───────────────────────────────────────────────────
tl.at(1).started();
tl.at(1).handoff("plan", H.opsDirector, W.coordinator, "Hôm nay có việc gì cần tôi quyết định không?", "Anything today that needs my decision?");
tl.at(3).stepStart("plan");
tl.at(14).tokens("plan", { input: 3_800, output: 620, cached: 1_500 }, 4_300);
tl.at(24).output("plan",
  "Tách thành 5 phần việc: đơn hàng và thanh toán, kênh tích hợp, giao dịch tài chính, nhân sự, ticket BHXH",
  "Split into 5 areas: orders and payments, integration channels, financial transactions, HR, BHXH tickets");
tl.at(36).tokens("plan", { input: 4_100, output: 900, cached: 1_700 }, 5_400);
tl.at(46).output("plan",
  "Huy động 6 đồng nghiệp; lần này chỉ đọc dữ liệu, không thay đổi hệ thống nào",
  "Mobilising 6 colleagues; this run only reads data and changes no system");
tl.at(52).complete("plan");

// ── 16:30:56: export needs approval ──────────────────────────────────────────────────────────
tl.at(56).handoff("export", W.coordinator, W.dataExport, "Xuất giúp dữ liệu vận hành hôm nay nhé.", "Please export today's operations data.");
tl.at(60).stepStart("export");
tl.at(78).output("export",
  "Chuẩn bị xuất dữ liệu vận hành hôm nay",
  "Preparing today's operations data for export");
tl.at(90).approvalRequested("export", "low",
  "Duyệt xuất dữ liệu vận hành hôm nay để phân tích",
  "Approve exporting today's operations data for analysis",
  APPROVER);
tl.at(160).approvalDecided("export", APPROVER);
tl.at(182).output("export",
  "Đã xuất 5 bộ dữ liệu, chỉ dùng cho lần phân tích này",
  "Exported 5 data sets, for this analysis only");
tl.at(190).complete("export");

// ── 16:33:14: each colleague reads their own area ────────────────────────────────────────────
tl.at(194).handoff("orders", W.dataExport, W.orderInvestigator, "Dữ liệu đây, soát giúp đơn và thanh toán.", "Here's the data. Check orders and payments?");
tl.at(198).stepStart("orders");
tl.at(226).output("orders",
  "Hôm nay 214 ticket đơn hàng và thanh toán: 186 đã xong, 28 đang mở",
  "214 order and payment tickets today: 186 done, 28 open");
tl.at(256).output("orders",
  "14 ticket sắp quá SLA trong 2 giờ tới, tập trung ở 1 nhóm xử lý",
  "14 tickets breach SLA within 2 hours, mostly in one team");
tl.at(270).complete("orders");

tl.at(274).handoff("channels", W.orderInvestigator, W.channelChecker, "Đơn xong rồi, soát giúp các kênh tích hợp.", "Orders done. Can you check the channels?");
tl.at(278).stepStart("channels");
tl.at(304).output("channels",
  "37 đơn lệch trạng thái giữa RSA và POS, gấp đôi hôm qua",
  "37 orders differ between RSA and POS, twice yesterday's count");
tl.at(330).output("channels",
  "1 lỗi đồng bộ về Omni vẫn đang mở",
  "1 sync error to Omni is still open");
tl.at(342).complete("channels");

tl.at(346).handoff("finance", W.channelChecker, W.reconciler, "Kênh xong rồi, soát giúp giao dịch lỗi nhé.", "Channels done. Can you check transactions?");
tl.at(350).stepStart("finance");
tl.at(376).output("finance",
  "23 giao dịch thu hộ và thẻ nạp lỗi",
  "23 failed collection and top-up transactions");
tl.at(396).output("finance",
  "4 giao dịch chênh lệch, tổng 7,8 triệu VND",
  "4 transactions differ, VND 7.8M in total");
tl.at(402).complete("finance");

tl.at(406).handoff("people", W.reconciler, W.hrAnalyst, "Tài chính xong, xem giúp báo cáo nhân sự.", "Finance done. Can you check the HR reports?");
tl.at(410).stepStart("people");
tl.at(438).output("people",
  "Khối Dược: 9 trường hợp nghỉ việc trong tuần, tăng 3 so với tuần trước",
  "Pharmacy division: 9 resignations this week, up 3 on last week");
tl.at(462).output("people",
  "Khối Dược: 5 đề nghị luân chuyển chờ xác nhận",
  "Pharmacy division: 5 transfer requests awaiting confirmation");
tl.at(470).complete("people");

tl.at(474).handoff("bhxh", W.hrAnalyst, W.bhxh, "Còn ticket BHXH, rà giúp phần tồn nhé.", "BHXH next. Please check the backlog.");
tl.at(478).stepStart("bhxh");
tl.at(492).tokens("bhxh", { input: 9_400, output: 800, cached: 2_600 }, 7_100);
tl.at(510).output("bhxh",
  "12 ticket BHXH đang mở; đã che thông tin cá nhân trước khi đọc",
  "12 BHXH tickets open; personal details masked before reading");
tl.at(526).tokens("bhxh", { input: 7_200, output: 900, cached: 2_800 }, 6_200);
tl.at(544).output("bhxh",
  "2 ticket quá hạn vì thiếu chứng từ",
  "2 tickets overdue for missing documents");
tl.at(552).complete("bhxh");

// ── 16:39:16: the short list of decisions ────────────────────────────────────────────────────
tl.at(556).handoff("decisions", W.bhxh, W.coordinator, "Đủ phần của mình, tổng hợp giúp nhé.", "That's everything. Over to you to sum up.");
tl.at(560).stepStart("decisions");
tl.at(576).tokens("decisions", { input: 11_800, output: 1_400, cached: 4_200 }, 8_600);
tl.at(594).output("decisions",
  "Hôm nay phần lớn việc đúng hạn; có 3 vấn đề cần quyết định",
  "Most work is on time today; 3 issues need a decision");
tl.at(608).tokens("decisions", { input: 8_400, output: 1_600, cached: 3_600 }, 7_400);
tl.at(622).output("decisions",
  "Quyết định 1: tăng người trực nhóm xử lý đơn hàng tối nay? 14 ticket sắp quá SLA",
  "Decision 1: add on-call staff to the order team tonight? 14 tickets are about to breach SLA");
tl.at(634).output("decisions",
  "Quyết định 2: xử lý ngay 4 giao dịch chênh lệch 7,8 triệu VND, hay chờ đối chiếu xong?",
  "Decision 2: process the 4 transactions that differ by VND 7.8M now, or wait for the cross-check?");
tl.at(646).output("decisions",
  "Quyết định 3: 9 vị trí nghỉ việc khối Dược, tuyển thay thế hay điều chuyển nội bộ trước?",
  "Decision 3: for the 9 pharmacy vacancies, hire replacements or transfer internally first?");
tl.at(650).handoff("decisions", W.coordinator, H.opsDirector, "Đây là 3 việc cần anh chị quyết định.", "Here are 3 issues for you to decide.");
tl.at(654).complete("decisions");
tl.at(662).finish(
  "Hoàn tất: 3 vấn đề cần quyết định đã sẵn sàng",
  "Done: 3 issues are ready for your decision");

export const missionToday = mission({
  id: ID,
  title: msg("Tình hình công việc hôm nay", "Today's Work Status"),
  prompt: msg(
    "Hãy phân tích tình hình xử lý công việc hôm nay và tổng hợp những vấn đề cần tôi quyết định.",
    "Analyse how today's work is going and pull together the issues that need my decision.",
  ),
  department: "executive",
  startedAt: "2026-11-06T16:30:00+07:00",
  durationMs: 750_000,
  estimatedValueUsd: 680,
  valueSplit: { savings: 1, revenue: 0 },
  manualEffortHours: 8,
  humanEffortHours: 0.3,
  infraCostUsd: 1.3,
  summary: msg(
    "Bảy nhân viên số tách câu hỏi của lãnh đạo thành 5 phần việc, xuất dữ liệu sau khi được duyệt, rà đơn hàng, kênh tích hợp, giao dịch, nhân sự và ticket BHXH, rồi rút gọn thành 3 vấn đề cần quyết định. Mọi số liệu là mô phỏng (DEMO).",
    "Seven digital workers split the executive's question into 5 areas, export data once approved, review orders, integration channels, transactions, HR and BHXH tickets, then narrow it down to 3 issues to decide. All figures are simulated (DEMO).",
  ),
}, steps, tl);
