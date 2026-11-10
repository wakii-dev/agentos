/** Live Collaboration + shared transport/event copy (vi source, en overlay). */
import { defineMessages } from "@/i18n";
import type { MissionEventType } from "@/domain/types";

export const COLLAB = defineMessages({
  title: { vi: "Phối hợp trực tiếp", en: "Live Collaboration" },
  dag: { vi: "Sơ đồ luồng công việc", en: "Workflow graph" },
  timeline: { vi: "Dòng thời gian thực thi", en: "Execution timeline" },
  eventLog: { vi: "Nhật ký sự kiện", en: "Event log" },
  openMission: { vi: "Mở Điều hành nhiệm vụ", en: "Open Mission Control" },
  noMission: { vi: "Chưa có nhiệm vụ nào chạy.", en: "No mission is running yet." },
  approvalWait: { vi: "Chờ phê duyệt", en: "Approval wait" },
  failedSegment: { vi: "Lỗi", en: "Failed" },
  start: { vi: "Bắt đầu", en: "Start" },
  end: { vi: "Kết thúc", en: "End" },
  result: { vi: "Kết quả", en: "Result" },
  retries: { vi: "Thử lại", en: "Retries" },
  playhead: { vi: "Thời điểm hiện tại", en: "Current time" },
  handoffFlow: { vi: "Đang chuyển giao dữ liệu", en: "Data handoff in progress" },
});

export const TRANSPORT = defineMessages({
  prevEvent: { vi: "Sự kiện trước", en: "Previous event" },
  nextEvent: { vi: "Sự kiện sau", en: "Next event" },
  events: { vi: "Sự kiện", en: "Events" },
  jumpTo: { vi: "Nhảy tới {clock}", en: "Jump to {clock}" },
  idle: { vi: "Chưa chạy", en: "Idle" },
  running: { vi: "Đang chạy", en: "Running" },
  paused: { vi: "Tạm dừng", en: "Paused" },
  finished: { vi: "Hoàn tất", en: "Completed" },
  failed: { vi: "Thất bại", en: "Failed" },
});

export const EVENT_LABEL: Record<MissionEventType, { vi: string; en: string }> = defineMessages({
  "mission.started": { vi: "Nhiệm vụ bắt đầu", en: "Mission started" },
  "step.started": { vi: "{worker} bắt đầu: {step}", en: "{worker} started: {step}" },
  handoff: { vi: "{from} → {to}: {label}", en: "{from} → {to}: {label}" },
  tokens: { vi: "{worker} dùng {tokens} token ({model})", en: "{worker} used {tokens} tokens ({model})" },
  output: { vi: "{worker}: {text}", en: "{worker}: {text}" },
  "approval.requested": { vi: "Xin phê duyệt: {title} (rủi ro {risk})", en: "Approval requested: {title} (risk {risk})" },
  "approval.decided": { vi: "{by} đã {decision}: {step}", en: "{by} {decision}: {step}" },
  "step.failed": { vi: "Lỗi ở {step}: {error}", en: "Failed at {step}: {error}" },
  "step.retried": { vi: "Thử lại: {step}", en: "Retrying: {step}" },
  "step.completed": { vi: "Hoàn thành: {step}", en: "Completed: {step}" },
  "mission.completed": { vi: "{outcome}", en: "{outcome}" },
});

export const DECISION = defineMessages({
  approved: { vi: "phê duyệt", en: "approved" },
  rejected: { vi: "từ chối", en: "rejected" },
});

export const RISK = defineMessages({
  low: { vi: "thấp", en: "low" },
  med: { vi: "trung bình", en: "medium" },
  high: { vi: "cao", en: "high" },
});

export const INSIGHT = defineMessages({
  bottleneck: { vi: "Tắc nghẽn ở đâu", en: "Where was the bottleneck" },
  failure: { vi: "Vì sao thất bại", en: "Why it failed" },
  approval: { vi: "Chờ phê duyệt {duration} ở bước {step} ({worker}).", en: "Waited {duration} for approval at {step} ({worker})." },
  retry: { vi: "Chờ thử lại {duration} sau lỗi ở bước {step} ({worker}).", en: "Waited {duration} to retry after an error at {step} ({worker})." },
  step: { vi: "Bước lâu nhất: {step} ({worker}), {duration}.", en: "Longest step: {step} ({worker}), {duration}." },
  noBottleneck: { vi: "Chưa có đủ dữ liệu thời gian.", en: "Not enough timing data." },
  failedAt: { vi: "Bước {step} ({worker})", en: "Step {step} ({worker})" },
  pending: { vi: "Còn dang dở: {steps}", en: "Left unfinished: {steps}" },
  noFailure: { vi: "Không có bước nào thất bại trong lần thực thi này.", en: "No step failed in this execution." },
  outcomeFailed: { vi: "Thất bại", en: "Failed" },
  outcomeDone: { vi: "Hoàn tất", en: "Completed" },
  section: { vi: "Phân tích lần thực thi", en: "About this execution" },
});

export const PEOPLE = defineMessages({
  humanTag: { vi: "Nhân viên", en: "Employee" },
  title: { vi: "Người và nhân viên số", en: "People and digital workers" },
  none: { vi: "Chưa có lượt chuyển giao nào.", en: "No handoffs yet." },
  decides: { vi: "quyết định: {step}", en: "decides: {step}" },
  gateBy: { vi: "Duyệt: {who}", en: "Approver: {who}" },
  digital: { vi: "Nhân viên số", en: "Digital workers" },
  people: { vi: "Nhân viên", en: "Employees" },
  teamsTitle: { vi: "Đội trong nhiệm vụ này", en: "Teams on this mission" },
  flowsTitle: { vi: "Chuyển giao và quyết định", en: "Handoffs and decisions" },
  teamsMeta: { vi: "Phụ trách: {people} · Nhân viên số: {workers}", en: "Leads: {people} · Digital workers: {workers}" },
  teamSize: { vi: "Nhân viên số: {n}", en: "Digital workers: {n}" },
  noLead: { vi: "Chưa gán người phụ trách", en: "No lead assigned" },
});
