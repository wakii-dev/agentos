/**
 * Mission A: an AMS ticket from an FPT Shop order/payment failure (it_ops). Synthetic DEMO content
 * on the real workers and their real workflows.
 *
 * Chain: coordinator triages → An Truy Vết Thao Tác traces the order (Log Center times out once,
 * retried 20 s later) → An Điều Tra Đơn Hàng Thanh Toán finds the cause and asks for approval →
 * An Quản Trị Truy Cập Cấu Hình fixes the store's region setting → An Kiểm Tra KênhTíchHợp confirms
 * RSA and POS now agree → coordinator replies to the requester. ≈ 10 min of mission time.
 */
import { H, Timeline, W, mission, msg, step } from "./_builder";

const ID = "m_incident";
const APPROVER = H.opsDirector;

const steps = [
  step("plan", W.coordinator, "Phân loại ticket & chuyển nhóm", "Triage & route the ticket"),
  step("collect", W.tracer, "Truy vết thao tác theo mã đơn", "Trace operations by order code", ["plan"]),
  step("analyze", W.orderInvestigator, "Điều tra đơn hàng & thanh toán", "Investigate order & payment", ["collect"], true),
  step("action", W.configAdmin, "Sửa cấu hình khu vực", "Fix the region setting", ["analyze"]),
  step("verify", W.channelChecker, "Đối chiếu trạng thái RSA & POS", "Compare RSA & POS status", ["action"]),
  step("reply", W.coordinator, "Phản hồi người yêu cầu", "Reply to the requester", ["verify"]),
];

const tl = new Timeline(ID);

// ── 09:00: coordinator triages ───────────────────────────────────────────────────────────────
tl.at(1).started();
tl.at(1).handoff("plan", H.amsLead, W.coordinator, "Cửa hàng báo lỗi thanh toán, xử lý giúp nhé.", "A store has a payment error. Can you help?");
tl.at(3).stepStart("plan");
tl.at(14).tokens("plan", { input: 3_600, output: 540, cached: 1_500 }, 4_100);
tl.at(22).output("plan",
  "Ticket AMS-4821: đơn FPT Shop đã hoàn tất nhưng báo lỗi ghi nhận thanh toán",
  "Ticket AMS-4821: a completed FPT Shop order reports a payment-recording error");
tl.at(34).tokens("plan", { input: 3_900, output: 880, cached: 1_500 }, 5_300);
tl.at(44).output("plan",
  "Gắn trường theo dõi, chuyển nhóm xử lý đơn hàng; SLA phản hồi 4 giờ",
  "Monitoring field set, routed to the order team; 4-hour reply SLA");
tl.at(50).complete("plan");

// ── 09:00:54: trace the order, Log Center times out once ─────────────────────────────────────
tl.at(54).handoff("collect", W.coordinator, W.tracer, "Truy vết giúp mình mã đơn này nhé.", "Can you trace this order for me?");
tl.at(58).stepStart("collect");
tl.at(85).output("collect",
  "Tra Log Center theo mã đơn, cửa sổ 24 giờ",
  "Searching Log Center by order code, 24-hour window");
tl.at(118).fail("collect",
  "Log Center quá thời gian phản hồi (30 s), chưa lấy đủ thao tác",
  "Log Center timed out (30 s), operations not fully retrieved");
tl.at(138).retry("collect");
tl.at(165).output("collect",
  "Truy vết 38 thao tác của đơn, từ tạo đơn đến thu tiền",
  "Traced 38 operations on the order, from creation to payment");
tl.at(180).output("collect",
  "Tiền đã thu một lần; lỗi xuất hiện ở bước hoàn tất đơn",
  "Payment was taken once; the error appears when the order completes");
tl.at(188).complete("collect");

// ── 09:03:12: investigate, ask for approval ──────────────────────────────────────────────────
tl.at(192).handoff("analyze", W.tracer, W.orderInvestigator, "Log đủ rồi, xem giúp đoạn thanh toán.", "Logs are in. Please check the payment part.");
tl.at(196).stepStart("analyze");
tl.at(225).output("analyze",
  "Kiểm tra đơn: thanh toán đã ghi nhận đúng, không thu trùng",
  "Order check: payment recorded correctly, no double charge");
tl.at(258).output("analyze",
  "Nguyên nhân: cấu hình khu vực của cửa hàng bị lệch sau lần đổi khu vực gần nhất",
  "Cause: the store's region setting has been wrong since its last region change");
tl.at(286).output("analyze",
  "Rủi ro TRUNG BÌNH: 6 đơn cùng cửa hàng đang bị ảnh hưởng",
  "MEDIUM risk: 6 orders at the same store are affected");
tl.at(300).approvalRequested("analyze", "med",
  "Duyệt sửa cấu hình khu vực của cửa hàng",
  "Approve fixing the store's region setting",
  APPROVER);
tl.at(380).approvalDecided("analyze", APPROVER);
tl.at(386).complete("analyze");

// ── 09:06:30: apply the approved change ──────────────────────────────────────────────────────
tl.at(390).handoff("action", W.orderInvestigator, W.configAdmin, "Đã duyệt, sửa giúp khu vực cửa hàng nhé.", "Approved. Please fix the store's region.");
tl.at(394).stepStart("action");
tl.at(418).output("action",
  "Đổi cấu hình khu vực của cửa hàng về đúng giá trị",
  "Region setting of the store corrected");
tl.at(442).output("action",
  "Ghi nhật ký thay đổi vào ticket AMS-4821",
  "Change logged on ticket AMS-4821");
tl.at(450).complete("action");

// ── 09:07:34: confirm the channels agree ─────────────────────────────────────────────────────
tl.at(454).handoff("verify", W.configAdmin, W.channelChecker, "Sửa xong, kiểm tra lại RSA và POS nhé.", "Done. Can you recheck RSA and POS?");
tl.at(458).stepStart("verify");
tl.at(482).output("verify",
  "Đối chiếu 6 đơn giữa RSA và POS: 6/6 đã khớp trạng thái",
  "Compared 6 orders between RSA and POS: 6 of 6 now match");
tl.at(500).complete("verify");

// ── 09:08:24: reply to the requester ─────────────────────────────────────────────────────────
tl.at(504).handoff("reply", W.channelChecker, W.coordinator, "Trạng thái khớp rồi, báo requester nhé.", "Statuses match. You can tell the requester.");
tl.at(508).stepStart("reply");
tl.at(526).tokens("reply", { input: 4_800, output: 1_100, cached: 2_000 }, 5_200);
tl.at(540).output("reply",
  "Soạn phản hồi: nguyên nhân, việc đã làm, cách kiểm tra lại",
  "Reply drafted: the cause, what was done, how to recheck");
tl.at(556).tokens("reply", { input: 3_200, output: 640, cached: 1_600 }, 3_800);
tl.at(568).output("reply",
  "Đã phản hồi người yêu cầu, ticket chờ xác nhận đóng",
  "Requester answered; the ticket is waiting to be confirmed closed");
tl.at(571).handoff("reply", W.coordinator, H.amsLead, "Xong rồi, cửa hàng đã nhận phản hồi.", "All done. The store has its answer.");
tl.at(574).complete("reply");
tl.at(582).finish(
  "Hoàn tất: ticket xử lý trong SLA, 6 đơn đã khớp trạng thái",
  "Done: ticket handled within SLA, 6 orders back in step");

export const missionA = mission({
  id: ID,
  title: msg("Ticket AMS: lỗi thanh toán đơn FPT Shop", "AMS Ticket: FPT Shop Order Payment Error"),
  prompt: msg(
    "Xử lý ticket AMS: một cửa hàng FPT Shop báo đơn đã hoàn tất nhưng vẫn lỗi ghi nhận thanh toán. Tìm nguyên nhân, xử lý và phản hồi người yêu cầu.",
    "Handle an AMS ticket: an FPT Shop store reports a completed order that still shows a payment-recording error. Find the cause, fix it and reply to the requester.",
  ),
  department: "it_ops",
  startedAt: "2026-11-06T09:00:00+07:00",
  durationMs: 660_000,
  estimatedValueUsd: 420,
  valueSplit: { savings: 1, revenue: 0 },
  manualEffortHours: 6,
  humanEffortHours: 0.3,
  infraCostUsd: 0.9,
  summary: msg(
    "Năm nhân viên số xử lý một ticket AMS của FPT Shop: truy vết đơn trên Log Center (một lần thử lại sau khi quá thời gian), tìm ra cấu hình khu vực bị lệch, một phê duyệt rủi ro trung bình, sửa cấu hình, đối chiếu RSA và POS rồi phản hồi người yêu cầu. Mọi số liệu là mô phỏng (DEMO).",
    "Five digital workers handle an FPT Shop AMS ticket: trace the order on Log Center (one retry after a timeout), find a wrong region setting, one medium-risk approval, fix the setting, compare RSA and POS, then reply to the requester. All figures are simulated (DEMO).",
  ),
}, steps, tl);
