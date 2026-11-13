/**
 * Copy of the answers (vi source, en alongside). Plain words for an executive: no internal names. Numbers are
 * filled in per language by format.ts; a missing input reads N/A with its reason, never a made-up number.
 */
import { defineMessages } from "@/i18n";

export const ASK = defineMessages({
  // ── shared ──
  unknown: { vi: "Chưa trả lời được câu này. Thử một trong các câu hỏi dưới đây.", en: "I can't answer that one yet. Try one of the questions below." },
  liveAskOnly: { vi: "Ở chế độ dữ liệu thật chỉ hỏi được, không giao việc.", en: "With real data you can only ask, not give work." },
  approver: { vi: "Người duyệt", en: "Approver" },
  unknownWorker: { vi: "một nhân viên số chưa rõ", en: "an unidentified digital worker" },
  workRun: { vi: "một lần chạy", en: "a run" },
  deptUnknown: { vi: "chưa rõ khối", en: "department not known" },
  workOfDept: { vi: "việc của khối {dept}", en: "{dept} work" },
  items: { vi: "việc", en: "tasks" },
  atLeast: { vi: "≥ {value}", en: "≥ {value}" },
  naRuns: { vi: "N/A: chưa đọc được danh sách lần chạy từ nền tảng.", en: "N/A: the list of runs could not be read from the platform." },
  naApprovals: { vi: "N/A: chưa đọc được danh sách chờ duyệt từ nền tảng.", en: "N/A: the approvals list could not be read from the platform." },
  naSummary: { vi: "N/A: chưa đọc được số liệu giá trị từ nền tảng.", en: "N/A: the value summary could not be read from the platform." },
  // ── sources ──
  srcDemoSignals: { vi: "Kịch bản mô phỏng · công việc 10 phút gần nhất", en: "Simulated script · work in the last 10 minutes" },
  srcDemoNow: { vi: "Kịch bản mô phỏng · công việc lúc này", en: "Simulated script · work right now" },
  srcDemoDay: { vi: "Kịch bản mô phỏng · trung bình một ngày của kỳ {from} → {to}, trải theo giờ trong ngày", en: "Simulated script · daily average of {from} → {to}, spread over the working day" },
  srcDemoCost: { vi: "Kịch bản mô phỏng · chi phí kỳ {from} → {to}", en: "Simulated script · costs of {from} → {to}" },
  srcDemoBacklog: { vi: "Kịch bản mô phỏng · hàng chờ, hạn chốt và đơn giá chờ của từng khối", en: "Simulated script · each department's queue, deadline and waiting rate" },
  srcLiveRuns: { vi: "Nền tảng · danh sách lần chạy", en: "Platform · list of runs" },
  srcLiveApprovals: { vi: "Nền tảng · danh sách chờ duyệt", en: "Platform · approvals list" },
  srcLiveSummary: { vi: "Nền tảng · số liệu giá trị, {from} → {to}", en: "Platform · value summary, {from} → {to}" },
  srcLiveStates: { vi: "Nền tảng · trạng thái nhân viên số", en: "Platform · digital worker status" },
  // ── slow ──
  slowLabel: { vi: "so với thời gian thường lệ", en: "of the usual time" },
  slow: { vi: "{worker} đang làm {work} được {elapsed}, gấp {ratio} lần thời gian thường lệ ({median}).", en: "{worker} has been on {work} for {elapsed}, {ratio}× its usual time ({median})." },
  notSlow: { vi: "Không có việc nào chậm hơn thường lệ. Lâu nhất là {worker} với {work}: {elapsed}, bằng {ratio} lần thời gian thường lệ ({median}).", en: "Nothing is slower than usual. The longest is {worker} on {work}: {elapsed}, {ratio}× its usual time ({median})." },
  slowNone: { vi: "Chưa so được: chưa có việc nào đã xong của cùng quy trình để làm mốc.", en: "Nothing to compare yet: no finished work of the same process to measure against." },
  // ── longest-approval ──
  approvalLabel: { vi: "chờ duyệt lâu nhất", en: "longest approval wait" },
  approval: { vi: "{worker} đang chờ {role} duyệt {work} từ {since}. Có {n} việc đang chờ duyệt. Đang chờ người duyệt · bước kiểm soát, không phải lỗi.", en: "{worker} has been waiting for the {role} to approve {work} since {since}. {n} tasks are waiting for approval. Waiting for an approver · a control step, not an error." },
  approvalNone: { vi: "Không có việc nào đang chờ duyệt.", en: "Nothing is waiting for approval." },
  approvalUnknownSince: { vi: "{n} việc chưa rõ lúc bắt đầu chờ.", en: "{n} tasks have no known wait start." },
  // ── busiest ──
  busiestLabel: { vi: "việc đang làm và đang chờ", en: "tasks in progress and queued" },
  busiest: { vi: "{dept} bận nhất: {wip} việc đang làm, {queue} việc chờ tới lượt, cho {capacity} nhân viên số (tải {overload}).", en: "{dept} is the busiest: {wip} tasks in progress and {queue} queued, for {capacity} digital workers (load {overload})." },
  overloadTimes: { vi: "gấp {x} lần sức chứa", en: "{x}× capacity" },
  busiestNone: { vi: "Lúc này không đội nào có việc.", en: "No team has work right now." },
  // ── done-today ──
  doneLabel: { vi: "việc đã xong hôm nay", en: "tasks done today" },
  doneDemo: { vi: "Đến {clock}, khoảng {tasks} việc đã xong hôm nay, theo mức trung bình một ngày của kỳ báo cáo.", en: "By {clock}, about {tasks} tasks are done today, at the reporting period's daily average." },
  doneLive: { vi: "Từ 00:00 đến {clock}, {tasks} lần chạy đã xong.", en: "From 00:00 to {clock}, {tasks} runs finished." },
  doneLivePartial: { vi: "Nền tảng mới cho đọc từ {from}, nên đây là số tối thiểu.", en: "The platform was read back to {from} only, so this is a minimum." },
  // ── hours-saved ──
  hoursLabel: { vi: "giờ công tiết kiệm", en: "work hours saved" },
  hoursDemo: { vi: "Đến {clock}, đội ngũ đã tiết kiệm khoảng {h} giờ công hôm nay, tương đương {usd}.", en: "By {clock}, the team has saved about {h} work hours today, worth {usd}." },
  hoursLive: { vi: "Từ {from} đến {to}, nền tảng ghi {h} giờ công tiết kiệm.", en: "From {from} to {to}, the platform records {h} work hours saved." },
  hoursLiveNa: { vi: "Từ {from} đến {to}, nền tảng chưa tính được giờ công tiết kiệm (N/A).", en: "From {from} to {to}, the platform has no hours-saved figure yet (N/A)." },
  // ── failures ──
  failLabel: { vi: "việc bị lỗi", en: "failed tasks" },
  fail: { vi: "{worker} lỗi ở {work} lúc {at}. Lý do: {reason}", en: "{worker} failed on {work} at {at}. Reason: {reason}" },
  failMore: { vi: "Tổng cộng {n} việc lỗi trong dữ liệu đang xem.", en: "{n} failed tasks in the data shown." },
  failReasonNa: { vi: "N/A, nền tảng chưa trả lý do lỗi.", en: "N/A, the platform does not return a reason." },
  failNone: { vi: "Không có việc nào lỗi trong dữ liệu đang xem.", en: "Nothing has failed in the data shown." },
  // ── cost ──
  costLabel: { vi: "chi phí vận hành", en: "running cost" },
  costDemo: { vi: "Chi phí vận hành kỳ {from} → {to}: {total} cho {n} nhân viên số. Chi phí AI {llm}, vì mô hình chạy trên hạ tầng của công ty.", en: "Running cost for {from} → {to}: {total} for {n} digital workers. AI cost {llm}, as the models run on the company's own servers." },
  costLive: { vi: "Từ {from} đến {to}, chi phí vận hành nền tảng ghi nhận là {total}.", en: "From {from} to {to}, the platform records a running cost of {total}." },
  // ── sla-risk ──
  slaLabel: { vi: "dự kiến xong", en: "expected to finish" },
  slaNever: { vi: "không xử lý hết", en: "never clears" },
  slaRisk: { vi: "{dept} có nguy cơ trễ hạn {sla}: còn {backlog} {unit}, xử lý {x} mỗi giờ trong khi {lambda} mỗi giờ mới đến, dự kiến xong lúc {at}.", en: "{dept} may miss its {sla} deadline: {backlog} {unit} left, {x} handled an hour while {lambda} arrive an hour, expected to finish at {at}." },
  slaExtra: { vi: "Cần thêm {extra} nhân viên số.", en: "It needs {extra} more digital workers." },
  slaDonor: { vi: "Có thể chuyển {k} từ {donor}.", en: "{k} can move over from {donor}." },
  slaApproval: { vi: "Nghẽn ở khâu duyệt: thêm nhân viên số không đủ.", en: "The approval step is the bottleneck: more digital workers will not be enough." },
  slaOthers: { vi: "Còn {n} khối khác có nguy cơ.", en: "{n} more departments are at risk." },
  slaNone: { vi: "Không khối nào có nguy cơ trễ hạn hôm nay ({ok} khối đã kiểm).", en: "No department is at risk of missing today's deadline ({ok} checked)." },
  slaNa: { vi: "{n} khối chưa đủ dữ liệu để kiểm (N/A).", en: "{n} departments lack the data to check (N/A)." },
  slaNoTargets: { vi: "Chưa có mục tiêu SLA nào trong bảng giả định, nên chưa kiểm được rủi ro trễ hạn (N/A).", en: "The assumption table has no SLA target yet, so deadline risk cannot be checked (N/A)." },
  // ── waiting-cost ──
  waitLabel: { vi: "giá của chờ đợi", en: "cost of waiting" },
  wait: { vi: "Chờ đợi đang tốn {usd}: {n} việc đang chờ, tổng {hours}. Nhiều nhất ở {dept}: {deptUsd} cho {deptHours} chờ.", en: "Waiting is costing {usd}: {n} tasks waiting, {hours} in all. Most of it in {dept}: {deptUsd} for {deptHours} of waiting." },
  waitControl: { vi: "Chờ người duyệt là bước kiểm soát.", en: "Waiting for an approver is a control step." },
  waitNa: { vi: "{n} việc chưa tính được (N/A).", en: "{n} tasks cannot be priced (N/A)." },
  waitNoRate: { vi: "{n} việc đang chờ, tổng {hours}, nhưng chưa có đơn giá chờ trong bảng giả định nên giá của chờ đợi là N/A.", en: "{n} tasks are waiting, {hours} in all, but the assumption table has no waiting rate, so the cost of waiting is N/A." },
  waitNone: { vi: "Không có việc nào đang chờ.", en: "Nothing is waiting." },
  // ── worker-status ──
  workerLine: { vi: "{name} · {dept}: {state}.", en: "{name} · {dept}: {state}." },
  workerCounts: { vi: "{wip} việc đang làm, {queue} việc chờ tới lượt, {waiting} việc đang chờ.", en: "{wip} in progress, {queue} queued, {waiting} waiting." },
  workerNow: { vi: "Đang làm {work}.", en: "Working on {work}." },
});

/** A digital worker's state, in words. */
export const STATE_WORDS = defineMessages({
  IDLE: { vi: "đang rảnh", en: "free" },
  WORKING: { vi: "đang làm việc", en: "working" },
  COLLABORATING: { vi: "đang phối hợp với đồng nghiệp", en: "working with a colleague" },
  WAITING_APPROVAL: { vi: "đang chờ duyệt", en: "waiting for approval" },
  COMPLETED: { vi: "vừa xong việc", en: "just finished" },
  FAILED: { vi: "vừa gặp lỗi", en: "just hit an error" },
  OFFLINE: { vi: "ngoại tuyến", en: "offline" },
});
