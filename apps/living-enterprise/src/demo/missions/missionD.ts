/**
 * Mission D: vaccine cold chain (business_ops). NO real worker owns this today: it is an ILLUSTRATIVE
 * scenario for a future capability, built from the nearest existing workers, and its summary says so.
 * It replaces the marketing mission on the owner's instruction: the real roster has no marketing worker.
 *
 * Chain: coordinator plans → An Truy Vết Thao Tác pulls temperature logs → An Kiểm Tra KênhTíchHợp
 * flags fridges over the limit → An Kiểm Soát Dữ Liệu Tiền Lương cross-checks stock and asks for
 * approval → An Hỗ Trợ CBNV notifies centres and plans reminders → coordinator tracks SLA.
 * ≈ 10.5 min of mission time.
 */
import { H, Timeline, W, mission, msg, step } from "./_builder";

const ID = "m_vaccine";
const APPROVER = H.opsDirector;

const steps = [
  step("plan", W.coordinator, "Lập kế hoạch kiểm tra", "Plan the check"),
  step("collect", W.tracer, "Kéo nhật ký nhiệt độ", "Pull temperature logs", ["plan"]),
  step("detect", W.channelChecker, "Tìm tủ vượt ngưỡng", "Find fridges over the limit", ["collect"]),
  step("stock", W.dataControl, "Đối chiếu tồn kho theo lô", "Cross-check stock by batch", ["detect"], true),
  step("remind", W.employeeSupport, "Báo trung tâm & nhắc lịch", "Notify centres & plan reminders", ["stock"]),
  step("reply", W.coordinator, "Báo cáo & theo dõi SLA", "Report & track SLA", ["remind"]),
];

const tl = new Timeline(ID);

// ── 07:30, before the centres open: coordinator plans ────────────────────────────────────────
tl.at(1).started();
tl.at(1).handoff("plan", H.opsDirector, W.coordinator, "Rà giúp nhiệt độ tủ vắc-xin sáng nay nhé.", "Please check the vaccine fridges today.");
tl.at(3).stepStart("plan");
tl.at(15).tokens("plan", { input: 3_500, output: 560, cached: 1_400 }, 4_000);
tl.at(22).output("plan",
  "Kịch bản minh hoạ: rà nhiệt độ 86 tủ bảo quản tại 12 trung tâm mẫu, 24 giờ qua",
  "Illustrative scenario: check 86 storage fridges at 12 sample centres, last 24 hours");
tl.at(33).tokens("plan", { input: 3_800, output: 820, cached: 1_500 }, 4_900);
tl.at(41).output("plan",
  "Ngưỡng bảo quản vắc-xin: +2 °C đến +8 °C",
  "Vaccine storage limits: +2 °C to +8 °C");
tl.at(47).complete("plan");

// ── 07:30:51: pull the logs ──────────────────────────────────────────────────────────────────
tl.at(51).handoff("collect", W.coordinator, W.tracer, "Kéo giúp nhật ký nhiệt độ 24 giờ qua.", "Please pull the last 24 hours of temps.");
tl.at(55).stepStart("collect");
tl.at(84).output("collect",
  "Kéo nhật ký cảm biến: 86 tủ, 41 280 số đọc",
  "Sensor logs pulled: 86 fridges, 41,280 readings");
tl.at(120).output("collect",
  "Ghép tồn kho theo lô và 1 120 lịch hẹn trong 7 ngày tới",
  "Joined stock by batch and 1,120 appointments for the next 7 days");
tl.at(138).complete("collect");

// ── 07:32:22: flag what went over ────────────────────────────────────────────────────────────
tl.at(142).handoff("detect", W.tracer, W.channelChecker, "Nhật ký đây, soát giúp tủ vượt ngưỡng.", "Logs here. Which fridges went over?");
tl.at(146).stepStart("detect");
tl.at(178).output("detect",
  "3 tủ ngoài ngưỡng: TL-07 (+9,4 °C, 52 phút), TL-31 (+8,6 °C, 18 phút), TL-52 (+1,2 °C, 11 phút)",
  "3 fridges out of range: TL-07 (+9.4 °C, 52 min), TL-31 (+8.6 °C, 18 min), TL-52 (+1.2 °C, 11 min)");
tl.at(214).output("detect",
  "Nghi vấn: TL-07 mất điện, TL-31 mở cửa lâu, TL-52 cảm biến lệch",
  "Suspected: TL-07 power loss, TL-31 door left open, TL-52 sensor drift");
tl.at(236).complete("detect");

// ── 07:34: stock check, specialist approves ──────────────────────────────────────────────────
tl.at(240).handoff("stock", W.channelChecker, W.dataControl, "3 tủ vượt ngưỡng, đối chiếu tồn kho nhé.", "3 fridges flagged. Please check stock.");
tl.at(244).stepStart("stock");
tl.at(276).output("stock",
  "640 liều thuộc 2 lô trong TL-07 cần cách ly chờ đánh giá chuyên môn",
  "640 doses from 2 batches in TL-07 need quarantine pending specialist review");
tl.at(308).output("stock",
  "Phương án: điều chuyển 420 liều từ 2 trung tâm lân cận, đặt bổ sung 220 liều",
  "Plan: transfer 420 doses from 2 nearby centres, order 220 more");
tl.at(334).output("stock",
  "146 lịch hẹn bị ảnh hưởng: 98 dời trong 72 giờ, 48 chuyển trung tâm lân cận",
  "146 appointments affected: 98 moved within 72 hours, 48 to a nearby centre");
tl.at(346).approvalRequested("stock", "high",
  "Duyệt cách ly 2 lô vắc-xin, điều chuyển 420 liều và dời 146 lịch hẹn",
  "Approve quarantining 2 vaccine batches, transferring 420 doses and moving 146 appointments",
  APPROVER);
tl.at(430).approvalDecided("stock", APPROVER);
tl.at(436).complete("stock");

// ── 07:37:20: notify centres, plan reminders ─────────────────────────────────────────────────
tl.at(440).handoff("remind", W.dataControl, W.employeeSupport, "Đã duyệt, báo trung tâm và lịch hẹn nhé.", "Approved. Please tell the centres.");
tl.at(444).stepStart("remind");
tl.at(458).tokens("remind", { input: 6_400, output: 1_100, cached: 2_200 }, 5_200);
tl.at(476).output("remind",
  "Soạn thông báo cho 3 trung tâm và 2 mẫu nhắc lịch; danh sách chỉ dùng mã khách hàng",
  "Drafted notices for 3 centres and 2 reminder templates; the list uses customer codes only");
tl.at(494).tokens("remind", { input: 5_200, output: 1_300, cached: 2_000 }, 5_800);
tl.at(514).output("remind",
  "Đã báo 3 trung tâm; 146 lời nhắc vào hàng đợi",
  "3 centres told; 146 reminders queued");
tl.at(522).complete("remind");

// ── 07:38:46: report and track ───────────────────────────────────────────────────────────────
tl.at(526).handoff("reply", W.employeeSupport, W.coordinator, "Đã báo trung tâm, theo dõi SLA giúp nhé.", "Centres told. Can you track the SLA?");
tl.at(530).stepStart("reply");
tl.at(546).tokens("reply", { input: 7_100, output: 1_500, cached: 2_500 }, 7_200);
tl.at(566).output("reply",
  "Báo cáo 1 trang: 3 tủ ngoài ngưỡng, 2 lô cách ly, kế hoạch điều chuyển và nhắc lịch",
  "One-page report: 3 fridges out of range, 2 batches quarantined, transfer and reminder plan");
tl.at(584).tokens("reply", { input: 4_500, output: 1_200, cached: 1_800 }, 5_500);
tl.at(598).output("reply",
  "Theo dõi SLA xử lý 3 tủ; nhắc người phụ trách hiệu chuẩn TL-52",
  "Tracking the SLA on the 3 fridges; assignee reminded to calibrate TL-52");
tl.at(603).handoff("reply", W.coordinator, H.opsDirector, "Đã báo trung tâm, báo cáo đây nhé.", "Centres are told. Here is the report.");
tl.at(606).complete("reply");
tl.at(614).finish(
  "Hoàn tất kịch bản minh hoạ: 2 lô được cách ly chờ đánh giá, 420 liều được điều chuyển, 146 lời nhắc đã vào hàng đợi",
  "Illustrative scenario done: 2 batches quarantined pending review, 420 doses transferred, 146 reminders queued");

export const missionD = mission({
  id: ID,
  title: msg("Chuỗi lạnh vắc-xin (minh hoạ)", "Vaccine Cold Chain (illustrative)"),
  prompt: msg(
    "Rà nhật ký nhiệt độ tủ bảo quản vắc-xin tại các trung tâm tiêm chủng Long Châu trong 24 giờ qua, đánh giá tác động đến tồn kho và lịch hẹn, rồi lập kế hoạch điều chuyển và nhắc lịch.",
    "Review the last 24 hours of vaccine storage temperature logs at the Long Châu vaccination centres, assess the impact on stock and appointments, then plan transfers and reminders.",
  ),
  department: "business_ops",
  startedAt: "2026-11-06T07:30:00+07:00",
  durationMs: 700_000,
  estimatedValueUsd: 2_900,
  valueSplit: { savings: 0.85, revenue: 0.15 },
  manualEffortHours: 10,
  humanEffortHours: 0.5,
  infraCostUsd: 1.5,
  summary: msg(
    "Kịch bản minh hoạ cho năng lực tương lai: hiện chưa có nhân viên số nào phụ trách chuỗi lạnh vắc-xin, nên kịch bản được ghép từ các nhân viên số gần nhất. Năm nhân viên số rà nhật ký nhiệt độ, tìm 3 tủ ngoài ngưỡng, đối chiếu tồn kho, xin phê duyệt rủi ro cao rồi báo trung tâm và nhắc lịch. Mọi số liệu là mô phỏng (DEMO).",
    "Illustrative scenario for a future capability: no digital worker owns the vaccine cold chain today, so this is built from the nearest existing workers. Five digital workers review temperature logs, find 3 fridges out of range, cross-check stock, get a high-risk approval, then notify centres and plan reminders. All figures are simulated (DEMO).",
  ),
}, steps, tl);
