/**
 * Mission B: failed collection and top-up transactions (finance), the real workflow of An Đối Soát
 * Tài Chính, with data control and approval. Synthetic DEMO content.
 *
 * THE EXECUTION THAT TRULY FAILS, so Rewind can answer "why did this fail". After approval, the
 * re-check before processing finds that the data no longer matches what was approved: the step fails
 * with no retry, the reply never starts, and `mission.completed` says it stopped. No value is realised
 * (economics.ts: value needs every step to succeed); the cost of what ran still counts.
 *
 * Chain: coordinator scopes → An Đối Soát Tài Chính finds failed transactions → An Truy Vết Thao Tác
 * traces them → An Kiểm Soát Dữ Liệu Tiền Lương cross-checks the Excel files and asks for approval →
 * An Điều Tra Đơn Hàng Thanh Toán STOPS while processing → (reply stays pending). ≈ 9.3 min.
 */
import { H, Timeline, W, mission, msg, step } from "./_builder";

const ID = "m_finance";
const APPROVER = H.cfo;

const steps = [
  step("plan", W.coordinator, "Tiếp nhận & chia phạm vi", "Take in & scope the request"),
  step("detect", W.reconciler, "Tìm giao dịch lỗi", "Find failed transactions", ["plan"]),
  step("trace", W.tracer, "Truy vết theo mã giao dịch", "Trace by transaction code", ["detect"]),
  step("control", W.dataControl, "Kiểm soát số liệu đối chiếu", "Control the reconciliation data", ["detect", "trace"], true),
  step("settle", W.orderInvestigator, "Xử lý giao dịch đã duyệt", "Process approved transactions", ["control"]),
  step("reply", W.coordinator, "Phản hồi kết quả", "Reply with the result", ["settle"]),
];

const tl = new Timeline(ID);

// ── 10:15: coordinator scopes ────────────────────────────────────────────────────────────────
tl.at(1).started();
tl.at(1).handoff("plan", H.cfo, W.coordinator, "Có giao dịch thu hộ lỗi, đối soát giúp nhé.", "Some collections failed. Please reconcile.");
tl.at(3).stepStart("plan");
tl.at(15).tokens("plan", { input: 3_400, output: 520, cached: 1_400 }, 3_900);
tl.at(22).output("plan",
  "Phạm vi: giao dịch thu hộ và thẻ nạp đã thanh toán nhưng chưa hoàn tất trong hôm qua",
  "Scope: collection and top-up transactions paid but not completed yesterday");
tl.at(33).tokens("plan", { input: 3_700, output: 760, cached: 1_500 }, 4_600);
tl.at(40).output("plan",
  "Quy tắc: giao dịch có chênh lệch phải có người duyệt trước khi xử lý",
  "Rule: a transaction with a difference needs human approval before processing");
tl.at(46).complete("plan");

// ── 10:15:50: find the failed transactions ───────────────────────────────────────────────────
tl.at(50).handoff("detect", W.coordinator, W.reconciler, "Soát giúp giao dịch thu hộ, thẻ nạp lỗi.", "Please check failed collections and top-ups.");
tl.at(54).stepStart("detect");
tl.at(82).output("detect",
  "Tìm thấy 48 giao dịch lỗi: 31 thu hộ, 17 thẻ nạp",
  "Found 48 failed transactions: 31 collections, 17 top-ups");
tl.at(116).output("detect",
  "Tổng giá trị cần xử lý: 86,4 triệu VND (≈ 3 300 USD)",
  "Total to resolve: VND 86.4M (≈ USD 3,300)");
tl.at(128).complete("detect");

// ── 10:17:12: trace them ─────────────────────────────────────────────────────────────────────
tl.at(132).handoff("trace", W.reconciler, W.tracer, "Có 48 giao dịch lỗi, truy vết giúp nhé.", "48 failed. Can you trace them for me?");
tl.at(136).stepStart("trace");
tl.at(170).output("trace",
  "Truy vết 48 mã giao dịch trên Log Center",
  "Traced 48 transaction codes on Log Center");
tl.at(214).output("trace",
  "45 giao dịch đủ vết thanh toán; 3 giao dịch thiếu một bước",
  "45 transactions have a complete payment trail; 3 are missing a step");
tl.at(248).complete("trace");

// ── 10:19:12: data control, finance approves ─────────────────────────────────────────────────
tl.at(252).handoff("control", W.tracer, W.dataControl, "Đây là vết giao dịch, đối chiếu giúp nhé.", "Here are the traces. Please cross-check.");
tl.at(256).stepStart("control");
tl.at(286).output("control",
  "Nạp 2 file Excel và đối chiếu 48 dòng",
  "Loaded 2 Excel files and cross-checked 48 rows");
tl.at(320).output("control",
  "45 dòng khớp, 3 dòng chênh lệch tổng 5,2 triệu VND",
  "45 rows match, 3 rows differ by VND 5.2M in total");
tl.at(348).approvalRequested("control", "high",
  "Duyệt xử lý 45 giao dịch, giữ lại 3 giao dịch chênh lệch để kiểm tra",
  "Approve processing 45 transactions and holding 3 with differences for review",
  APPROVER);
tl.at(444).approvalDecided("control", APPROVER);
tl.at(450).complete("control");

// ── 10:22:34: process what was approved, and stop ────────────────────────────────────────────
tl.at(454).handoff("settle", W.dataControl, W.orderInvestigator, "Đã duyệt 45 giao dịch, xử lý giúp nhé.", "45 approved. Please process them.");
tl.at(458).stepStart("settle");
tl.at(478).output("settle",
  "Đối chiếu lại từng giao dịch với bản đã duyệt trước khi xử lý",
  "Re-checking each transaction against the approved list before processing");
tl.at(500).output("settle",
  "Đã xử lý 12/45 giao dịch",
  "Processed 12 of 45 transactions");
tl.at(522).fail("settle",
  "Dừng xử lý: 2 giao dịch đã được xử lý tay sau khi duyệt, số liệu không còn khớp bản đã duyệt",
  "Stopped: 2 transactions were processed by hand after approval, so the data no longer matches what was approved");
tl.at(530).handoff("settle", W.orderInvestigator, H.cfo, "Số liệu lệch nên em dừng, kiểm tra giúp.", "Data changed, so I stopped. Please check.");
tl.at(540).finish(
  "Đã dừng: còn 33 giao dịch chưa xử lý, cần duyệt lại với số liệu mới. Không ghi nhận giá trị",
  "Stopped: 33 transactions not processed; a new approval with fresh data is needed. No value recorded");

export const missionB = mission({
  id: ID,
  title: msg("Đối soát giao dịch thu hộ & thẻ nạp lỗi", "Failed Collection & Top-up Reconciliation"),
  prompt: msg(
    "Đối soát các giao dịch thu hộ và thẻ nạp đã thanh toán nhưng chưa hoàn tất, kiểm soát số liệu rồi trình phê duyệt hướng xử lý.",
    "Reconcile collection and top-up transactions that were paid but not completed, control the data, then submit the resolution for approval.",
  ),
  department: "finance",
  startedAt: "2026-11-06T10:15:00+07:00",
  durationMs: 620_000,
  estimatedValueUsd: 1_150,
  valueSplit: { savings: 0.7, revenue: 0.3 },
  manualEffortHours: 12,
  humanEffortHours: 0.5,
  infraCostUsd: 1.4,
  summary: msg(
    "Lượt chạy này đã dừng và không ghi nhận giá trị. Bốn nhân viên số đối soát 48 giao dịch thu hộ và thẻ nạp lỗi, truy vết trên Log Center, đối chiếu file Excel và được Giám đốc Tài chính duyệt, nhưng khi xử lý thì số liệu không còn khớp bản đã duyệt. Mọi số liệu là mô phỏng (DEMO).",
    "This run stopped and recorded no value. Four digital workers reconciled 48 failed collection and top-up transactions, traced them on Log Center, cross-checked Excel files and got the finance director's approval, but while processing the data no longer matched what was approved. All figures are simulated (DEMO).",
  ),
}, steps, tl);
