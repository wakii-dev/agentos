/**
 * Mission C: an HR batch for Long Châu pharmacies (hr). BHXH tickets and labour contracts, on all
 * four real AI workers plus the contract worker. Synthetic DEMO content.
 *
 * Chain: coordinator routes → An Xử Lý BHXH reads the BHXH files → An Sàng Lọc Ứng Viên screens
 * pharmacist CVs → An QHLĐ Hợp Đồng Đánh Giá prepares probation contracts and asks for approval →
 * An Hỗ Trợ CBNV notifies staff → coordinator replies. ≈ 12.4 min of mission time.
 * Screening only proposes: the approval gate is where a person decides.
 * The visible bottleneck: the contract approval waits far longer than any step takes to work.
 */
import { H, Timeline, W, mission, msg, step } from "./_builder";

const ID = "m_hr";
const APPROVER = H.hrDirector;

const steps = [
  step("plan", W.coordinator, "Chuyển hồ sơ đúng nhóm", "Route the files"),
  step("bhxh", W.bhxh, "Kiểm tra ticket BHXH", "Check the BHXH tickets", ["plan"]),
  step("screen", W.screener, "Sàng lọc hồ sơ dược sĩ", "Screen pharmacist CVs", ["plan"]),
  step("contract", W.contracts, "Chạy hợp đồng thử việc", "Run probation contracts", ["bhxh", "screen"], true),
  step("notify", W.employeeSupport, "Thông báo cán bộ nhân viên", "Notify employees", ["contract"]),
  step("reply", W.coordinator, "Phản hồi kết quả", "Reply with the result", ["notify"]),
];

const tl = new Timeline(ID);

// ── 14:00: coordinator routes ────────────────────────────────────────────────────────────────
tl.at(1).started();
tl.at(1).handoff("plan", H.hrDirector, W.coordinator, "Có đợt hồ sơ Long Châu, xử lý giúp nhé.", "New Long Châu HR batch. Can you handle it?");
tl.at(3).stepStart("plan");
tl.at(15).tokens("plan", { input: 3_200, output: 480, cached: 1_300 }, 3_600);
tl.at(21).output("plan",
  "Đợt hồ sơ nhà thuốc Long Châu: 12 ticket BHXH và 14 hồ sơ ứng viên dược sĩ",
  "Long Châu pharmacy batch: 12 BHXH tickets and 14 pharmacist candidate files");
tl.at(31).tokens("plan", { input: 3_500, output: 700, cached: 1_400 }, 4_300);
tl.at(38).output("plan",
  "Chuyển ticket BHXH và hồ sơ tuyển dụng về đúng nhóm nhân sự",
  "BHXH tickets and hiring files routed to the right HR teams");
tl.at(42).complete("plan");

// ── 14:00:46: BHXH tickets ───────────────────────────────────────────────────────────────────
tl.at(46).handoff("bhxh", W.coordinator, W.bhxh, "Đợt này 12 ticket BHXH, kiểm tra giúp nhé.", "12 BHXH tickets this round. Please check.");
tl.at(50).stepStart("bhxh");
tl.at(64).output("bhxh",
  "Che thông tin cá nhân trước khi đọc; mô hình chạy nội bộ, không gửi ra ngoài",
  "Personal details masked before reading; the model runs in-house, nothing is sent out");
tl.at(84).tokens("bhxh", { input: 14_200, output: 1_200, cached: 3_800 }, 9_200);
tl.at(110).output("bhxh",
  "Đọc 12 hồ sơ và đối chiếu với dữ liệu nhân sự",
  "Read 12 files and cross-checked them with HR data");
tl.at(136).tokens("bhxh", { input: 11_600, output: 1_500, cached: 4_600 }, 8_400);
tl.at(166).output("bhxh",
  "10 hồ sơ đủ chứng từ, 2 hồ sơ cần bổ sung",
  "10 files are complete, 2 need more documents");
tl.at(178).complete("bhxh");

// ── 14:03:02: pharmacist CVs ─────────────────────────────────────────────────────────────────
tl.at(182).handoff("screen", W.coordinator, W.screener, "Có 14 hồ sơ dược sĩ, lọc giúp mình nhé.", "14 pharmacist CVs. Can you screen them?");
tl.at(186).stepStart("screen");
tl.at(200).tokens("screen", { input: 16_400, output: 1_400, cached: 4_200 }, 9_800);
tl.at(222).output("screen",
  "Đọc 14 hồ sơ, gồm cả ảnh chụp, và sàng lọc CV",
  "Read 14 files, photos included, and screened the CVs");
tl.at(248).tokens("screen", { input: 9_800, output: 1_600, cached: 3_900 }, 7_200);
tl.at(270).output("screen",
  "Đề xuất 8 hồ sơ đạt, 6 chưa đạt; người phụ trách quyết định",
  "Proposes 8 pass and 6 do not; the person responsible decides");
tl.at(278).complete("screen");

// ── 14:04:42: contracts, HR approves ─────────────────────────────────────────────────────────
tl.at(282).handoff("contract", W.screener, W.contracts, "8 hồ sơ đạt, chuẩn bị hợp đồng giúp nhé.", "8 passed. Please prepare their contracts.");
tl.at(286).stepStart("contract");
tl.at(312).output("contract",
  "Dựng 8 hợp đồng thử việc từ danh sách đề xuất",
  "Prepared 8 probation contracts from the proposed list");
tl.at(340).output("contract",
  "Kiểm tra: 8/8 hợp đồng đủ trường bắt buộc",
  "Check: 8 of 8 contracts have every required field");
tl.at(352).approvalRequested("contract", "med",
  "Duyệt 8 hợp đồng thử việc và 10 hồ sơ BHXH",
  "Approve 8 probation contracts and 10 BHXH files",
  APPROVER);
tl.at(442).output("contract",
  "Hồ sơ vẫn chờ duyệt, đã gửi nhắc người duyệt",
  "Still waiting for approval; approver reminded");
tl.at(532).approvalDecided("contract", APPROVER);
tl.at(556).output("contract",
  "Đã chạy 8 hợp đồng thử việc; 10 hồ sơ BHXH chuyển xử lý tiếp",
  "8 probation contracts run; 10 BHXH files moved on for processing");
tl.at(560).handoff("contract", W.contracts, H.labour, "Hợp đồng chạy xong, kiểm tra giúp nhé.", "Contracts are done. Please check them.");
tl.at(564).complete("contract");

// ── 14:09:28: notify employees ───────────────────────────────────────────────────────────────
tl.at(568).handoff("notify", W.contracts, W.employeeSupport, "Đã duyệt, báo giúp cán bộ nhân viên nhé.", "Approved. Please let the staff know.");
tl.at(572).stepStart("notify");
tl.at(586).tokens("notify", { input: 5_400, output: 900, cached: 2_000 }, 4_400);
tl.at(602).output("notify",
  "Soạn thông báo kết quả cho từng nhóm",
  "Results notice drafted for each group");
tl.at(618).tokens("notify", { input: 3_600, output: 620, cached: 1_500 }, 3_400);
tl.at(634).output("notify",
  "Đã gửi thông báo; 2 hồ sơ thiếu chứng từ được nhắc bổ sung",
  "Notices sent; the 2 incomplete files were reminded to add documents");
tl.at(642).complete("notify");

// ── 14:10:46: reply ──────────────────────────────────────────────────────────────────────────
tl.at(646).handoff("reply", W.employeeSupport, W.coordinator, "Báo xong rồi, đóng ticket giúp nhé.", "Everyone's told. You can close the tickets.");
tl.at(650).stepStart("reply");
tl.at(664).tokens("reply", { input: 4_400, output: 980, cached: 1_800 }, 4_700);
tl.at(680).output("reply",
  "Tóm tắt đợt: 10 BHXH đã chuyển xử lý, 2 chờ bổ sung, 8 hợp đồng đã chạy",
  "Batch summary: 10 BHXH moved on, 2 awaiting documents, 8 contracts run");
tl.at(696).tokens("reply", { input: 3_100, output: 600, cached: 1_400 }, 3_500);
tl.at(708).output("reply",
  "Đã phản hồi người yêu cầu và đóng ticket đủ điều kiện",
  "Requester answered; eligible tickets closed");
tl.at(713).handoff("reply", W.coordinator, H.hrDirector, "Đợt hồ sơ xong rồi, kết quả đây nhé.", "The batch is done. Here are the results.");
tl.at(716).complete("reply");
tl.at(724).finish(
  "Hoàn tất: 8 hợp đồng thử việc đã chạy, 10 hồ sơ BHXH đã chuyển xử lý",
  "Done: 8 probation contracts run, 10 BHXH files moved on");

export const missionC = mission({
  id: ID,
  title: msg("Hồ sơ nhân sự nhà thuốc Long Châu", "Long Châu Pharmacy HR Batch"),
  prompt: msg(
    "Xử lý đợt hồ sơ nhân sự của nhà thuốc Long Châu: kiểm tra ticket BHXH, sàng lọc hồ sơ dược sĩ, chạy hợp đồng thử việc và thông báo cho cán bộ nhân viên.",
    "Handle the Long Châu pharmacy HR batch: check social insurance (BHXH) tickets, screen pharmacist CVs, run probation contracts and notify employees.",
  ),
  department: "hr",
  startedAt: "2026-11-06T14:00:00+07:00",
  durationMs: 780_000,
  estimatedValueUsd: 640,
  valueSplit: { savings: 1, revenue: 0 },
  manualEffortHours: 16,
  humanEffortHours: 0.6,
  infraCostUsd: 1.6,
  summary: msg(
    "Năm nhân viên số xử lý một đợt hồ sơ nhân sự của nhà thuốc Long Châu: đọc 12 ticket BHXH, sàng lọc 14 hồ sơ dược sĩ, một phê duyệt của Giám đốc Nhân sự, chạy 8 hợp đồng thử việc rồi thông báo. Mô hình chạy nội bộ và người phụ trách là người quyết định; điểm nghẽn của lượt này là bước chờ duyệt. Mọi số liệu là mô phỏng (DEMO).",
    "Five digital workers handle a Long Châu pharmacy HR batch: read 12 BHXH tickets, screen 14 pharmacist CVs, one approval by the HR director, run 8 probation contracts, then notify. The model runs in-house and a person makes the decision; the bottleneck of this run is the approval wait. All figures are simulated (DEMO).",
  ),
}, steps, tl);
