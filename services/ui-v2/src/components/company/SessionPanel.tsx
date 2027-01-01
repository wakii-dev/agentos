// Copy người dùng đi qua defineMessages; các chữ còn lại là label dữ liệu/tooltip.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  cancelTask,
  dispatchTask,
  fetchBotTasks,
  fetchChatHistory,
  forceDispatchTask,
  getChat,
  retryTask,
  sendChat,
  updateTask,
  type ChatInfo,
} from "@/lib/session";
import type { BotBubble, BotSession, BotTask, PendingGate } from "@/lib/companyTypes";
import { ChatMessage, MarkdownText, classify } from "@/components/company/ChatMessage";
import { GateApproveModal } from "@/components/company/GateApproveModal";
import {
  TASK_SPEC_OVERRIDES_EVENT,
  TaskProgressBar,
  appendMarkdownChecklistItem,
  computeTaskSubtaskProgress,
  extractMarkdownChecklist,
  extractNonChecklistSummary,
  loadTaskSpecOverrides,
  parseMarkdownChecklistItems,
  removeMarkdownChecklistItem,
  saveTaskSpecOverrides,
  toggleMarkdownChecklistItem,
} from "@/components/company/TaskProgressBar";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { isRiskyTerminalCommand, type RiskyCommandCheck } from "@/lib/devDesk";

const msgs = defineMessages({
  session: { id: "shell.session.title", defaultMessage: "Phiên làm việc", description: "Tiêu đề panel session" },
  chatHere: { id: "shell.session.chat-here", defaultMessage: "Nhắn cho worker hoặc gõ /task để xếp việc…", description: "Placeholder chat session" },
  send: { id: "shell.session.send", defaultMessage: "Gửi", description: "Nút gửi tin nhắn" },
  chatSoon: { id: "shell.session.chat-soon", defaultMessage: "Repo chưa nối orca — chat mở khi binding sẵn sàng", description: "Chú thích chat chưa nối" },
  terminal: { id: "shell.session.terminal", defaultMessage: "Worker terminal — chỉ xem. Nhắn tin qua captain trong Phase giao việc.", description: "Worker terminal chỉ xem qua portal" },
  transcript: { id: "shell.session.transcript", defaultMessage: "Transcript", description: "Nhãn transcript" },
  empty: { id: "shell.session.empty", defaultMessage: "Chưa có tin nhắn — nói chuyện với worker tại đây.", description: "Chat rỗng" },
  replying: { id: "shell.session.replying", defaultMessage: "đang trả lời", description: "Chỉ báo worker đang soạn trả lời" },
  tabChat: { id: "shell.session.tab-chat", defaultMessage: "Chat", description: "Tab chat trong panel" },
  tabTasks: { id: "shell.session.tab-tasks", defaultMessage: "Tasks", description: "Tab tasks trong panel" },
  tabInfo: { id: "shell.session.tab-info", defaultMessage: "Info", description: "Tab thông tin trong panel" },
  noTasks: { id: "shell.session.no-tasks", defaultMessage: "Chưa có task orca nào gắn với bot này", description: "Empty state tasks trong panel" },
  taskResult: { id: "shell.session.task-result", defaultMessage: "kết quả", description: "Nhãn kết quả task" },
  taskDeps: { id: "shell.session.task-deps", defaultMessage: "chờ", description: "Deps DAG của task trong panel" },
  taskRequestedBy: { id: "shell.session.task-requested-by", defaultMessage: "yêu cầu bởi", description: "Bot đã đề ra task" },
  tsCreated: { id: "shell.session.ts-created", defaultMessage: "tạo", description: "Mốc tạo task" },
  tsDispatched: { id: "shell.session.ts-dispatched", defaultMessage: "giao", description: "Mốc giao task" },
  tsDone: { id: "shell.session.ts-done", defaultMessage: "xong", description: "Mốc hoàn thành task" },
  dispatchPlaceholder: { id: "shell.session.dispatch-spec", defaultMessage: "Mô tả việc cần giao…", description: "Placeholder spec giao việc" },
  dispatchTitlePlaceholder: { id: "shell.session.dispatch-title", defaultMessage: "Tiêu đề (tuỳ chọn)", description: "Placeholder title giao việc" },
  dispatchCta: { id: "shell.session.dispatch-cta", defaultMessage: "Giao task", description: "Nút giao việc vào DAG" },
  infoKind: { id: "shell.session.info-kind", defaultMessage: "Loại", description: "Nhãn loại session" },
  infoState: { id: "shell.session.info-state", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  infoRepo: { id: "shell.session.info-repo", defaultMessage: "Repo/Workspace", description: "Nhãn repo" },
  infoLast: { id: "shell.session.info-last", defaultMessage: "Tin nhắn cuối", description: "Nhãn tin nhắn cuối" },
  activeRunning: { id: "shell.session.active-running", defaultMessage: "{n} đang chạy", description: "Số task đang chạy trên header panel" },
  queuedCount: { id: "shell.session.queued-count", defaultMessage: "{n} chờ", description: "Số task đang chờ trên header panel" },
  noActiveTask: { id: "shell.session.no-active-task", defaultMessage: "Không có task đang chạy", description: "Thanh ghim khi bot không chạy task" },
  queueToggle: { id: "shell.session.queue-toggle", defaultMessage: "Chờ: {n}", description: "Nút mở ngăn kéo hàng đợi trên khung chat" },
  openTasksTab: { id: "shell.session.open-tasks-tab", defaultMessage: "Mở bảng Tasks đầy đủ →", description: "Link chuyển sang tab Tasks từ ngăn kéo hàng đợi" },
  scopeAll: { id: "shell.session.scope-all", defaultMessage: "Tất cả", description: "Lọc toàn bộ tin nhắn trong khung chat" },
  scopeActive: { id: "shell.session.scope-active", defaultMessage: "Task hiện tại", description: "Lọc hội thoại thuộc task đang chạy" },
  scopeFocused: { id: "shell.session.scope-focused", defaultMessage: "Task: {title}", description: "Chip lọc chat theo task đang chọn" },
  modeChat: { id: "shell.session.mode-chat", defaultMessage: "Chat phiên", description: "Chế độ gửi tin nhắn chat trực tiếp" },
  modeTask: { id: "shell.session.mode-task", defaultMessage: "+ Giao task", description: "Chế độ giao và xếp hàng task từ khung chat" },
  taskSpecPh: { id: "shell.session.task-spec-ph", defaultMessage: "Nhập spec (hoặc Tiêu đề | Spec) để xếp hàng…", description: "Placeholder ô nhập spec task trong composer" },
  queueLabel: { id: "shell.session.queue-label", defaultMessage: "Khi đang bận:", description: "Nhãn chọn cách xếp hàng khi bot đang bận" },
  queueAfterActive: { id: "shell.session.queue-after-active", defaultMessage: "Chờ xong việc hiện tại", description: "Tùy chọn xếp hàng tuần tự theo task đang chạy" },
  queueReady: { id: "shell.session.queue-ready", defaultMessage: "Xếp hàng ready", description: "Tùy chọn đưa task vào hàng đợi ready" },
  queueAfterShort: { id: "shell.session.queue-after-short", defaultMessage: "↳ Chờ task hiện tại xong", description: "Nhãn ngắn xếp hàng tuần tự trong chat composer" },
  queueReadyShort: { id: "shell.session.queue-ready-short", defaultMessage: "⚡ Xếp hàng ready", description: "Nhãn ngắn xếp hàng ready trong chat composer" },
  queueHint: { id: "shell.session.queue-hint", defaultMessage: "Chuyển cách xếp hàng khi bot đang bận", description: "Tooltip nút đổi chiến lược xếp hàng" },
  routeIdle: { id: "shell.session.route-idle", defaultMessage: "↳ Sang phiên rảnh #{id}", description: "Chọn giao task tới session rảnh khác của cùng bot" },
  routeCurrent: { id: "shell.session.route-current", defaultMessage: "Giữ phiên #{id}", description: "Giữ giao task trong session đang mở" },
  sectionActive: { id: "shell.session.section-active", defaultMessage: "Đang chạy", description: "Nhóm task đang chạy trong tab Tasks" },
  sectionQueued: { id: "shell.session.section-queued", defaultMessage: "Hàng đợi ({n})", description: "Nhóm task chờ trong tab Tasks" },
  sectionHistory: { id: "shell.session.section-history", defaultMessage: "Lịch sử ({n})", description: "Nhóm task đã xong/lỗi trong tab Tasks" },
  queuedEvent: { id: "shell.session.queued-event", defaultMessage: "Đã xếp hàng task \"{title}\" ({mode}).", description: "Thông báo hệ thống trong chat khi xếp hàng task" },
  dispatchedEvent: { id: "shell.session.dispatched-event", defaultMessage: "Đã giao task \"{title}\" tới phiên #{id}.", description: "Thông báo hệ thống trong chat khi giao task ngay" },
  sendError: { id: "shell.session.send-error", defaultMessage: "(gửi lỗi — thử lại; nếu lặp lại xem log api)", description: "Thông báo lỗi khi gửi chat thất bại" },
  taskRetry: { id: "shell.session.task-retry", defaultMessage: "Thử lại", description: "Nút thử lại task bị lỗi" },
  taskDispatchNow: { id: "shell.session.task-dispatch-now", defaultMessage: "Chạy ngay", description: "Nút đẩy chạy ngay task đang chờ" },
  taskEdit: { id: "shell.session.task-edit", defaultMessage: "Sửa", description: "Nút sửa tiêu đề hoặc đặc tả task đang chờ" },
  taskCancel: { id: "shell.session.task-cancel", defaultMessage: "Huỷ", description: "Nút huỷ task đang chạy hoặc đang chờ" },
  taskSave: { id: "shell.session.task-save", defaultMessage: "Lưu", description: "Nút lưu chỉnh sửa task" },
  taskJumpChat: { id: "shell.session.task-jump-chat", defaultMessage: "Xem trong chat", description: "Nút lọc và cuộn tới mốc task trong chat" },
  taskTitlePh: { id: "shell.session.task-title-ph", defaultMessage: "Tiêu đề task", description: "Placeholder tiêu đề khi sửa task" },
  taskSpecEditPh: { id: "shell.session.task-spec-edit-ph", defaultMessage: "Đặc tả task…", description: "Placeholder đặc tả khi sửa task" },
  taskRetriedEvent: { id: "shell.session.task-retried-event", defaultMessage: "Đã xếp thử lại task \"{title}\".", description: "Thông báo hệ thống khi thử lại task" },
  taskDispatchedEvent: { id: "shell.session.task-dispatched-event", defaultMessage: "Đã đẩy chạy ngay task \"{title}\".", description: "Thông báo hệ thống khi đẩy chạy ngay task" },
  taskCancelledEvent: { id: "shell.session.task-cancelled-event", defaultMessage: "Đã huỷ task \"{title}\".", description: "Thông báo hệ thống khi huỷ task" },
  presetsBtn: { id: "shell.session.presets-btn", defaultMessage: "Mẫu lệnh", description: "Nút mở danh sách mẫu task nhanh trong khung soạn" },
  presetsBuiltin: { id: "shell.session.presets-builtin", defaultMessage: "Mẫu sẵn dùng", description: "Nhóm mẫu task dựng sẵn" },
  presetsCustom: { id: "shell.session.presets-custom", defaultMessage: "Mẫu đã lưu", description: "Nhóm mẫu task do người dùng lưu" },
  presetsSave: { id: "shell.session.presets-save", defaultMessage: "+ Lưu nháp làm mẫu", description: "Nút lưu nội dung nháp hiện tại thành mẫu task" },
  presetsDelete: { id: "shell.session.presets-delete", defaultMessage: "Xoá mẫu", description: "Nút xoá mẫu task tự lưu" },
  presetsNamePh: { id: "shell.session.presets-name-ph", defaultMessage: "Tên mẫu…", description: "Placeholder nhập tên mẫu task" },
  presetReviewTitle: { id: "shell.session.preset-review-title", defaultMessage: "Rà soát PR", description: "Tiêu đề mẫu task rà soát PR" },
  presetReviewSpec: { id: "shell.session.preset-review-spec", defaultMessage: "Kiểm tra diff hiện tại, rà lỗi bảo mật và xác minh test.", description: "Đặc tả mẫu task rà soát PR" },
  presetTestsTitle: { id: "shell.session.preset-tests-title", defaultMessage: "Sửa bộ test", description: "Tiêu đề mẫu task sửa test" },
  presetTestsSpec: { id: "shell.session.preset-tests-spec", defaultMessage: "Tái hiện test đang lỗi, xác định nguyên nhân gốc và sửa dứt điểm.", description: "Đặc tả mẫu task sửa test" },
  presetPlanTitle: { id: "shell.session.preset-plan-title", defaultMessage: "Lập kế hoạch kỹ thuật", description: "Tiêu đề mẫu task lập kế hoạch" },
  presetPlanSpec: { id: "shell.session.preset-plan-spec", defaultMessage: "Phân tích kiến trúc và trình bày kế hoạch triển khai trước khi sửa code.", description: "Đặc tả mẫu task lập kế hoạch" },
  presetAuditTitle: { id: "shell.session.preset-audit-title", defaultMessage: "Kiểm tra invariant", description: "Tiêu đề mẫu task kiểm tra invariant" },
  presetAuditSpec: { id: "shell.session.preset-audit-spec", defaultMessage: "Đối chiếu linter, kiểm tra kiểu dữ liệu và biên an toàn trước khi chốt.", description: "Đặc tả mẫu task kiểm tra invariant" },
  openRelatedTicket: { id: "shell.session.open-ticket", defaultMessage: "Ticket {id}", description: "Nút mở ticket liên quan từ tiêu đề phiên" },
  gatesTitle: { id: "shell.gates.title", defaultMessage: "Cần bạn", description: "Hàng gate chờ duyệt" },
  gatesUnassigned: { id: "shell.gates.unassigned", defaultMessage: "Cần bạn — gate chưa gán bot", description: "Fallback bar cho gate chưa gán bot (tk_9dee3b2bac)" },
  gateApprove: { id: "shell.gates.approve", defaultMessage: "Duyệt", description: "Nút duyệt gate không options" },
  gateSent: { id: "shell.gates.sent", defaultMessage: "✓ đã gửi duyệt", description: "Gate đã gửi lệnh duyệt" },
  gateRelayedPending: { id: "shell.gates.relayed-pending", defaultMessage: "⏳ đã chuyển coordinator — chờ đóng", description: "Gate đã relay qua chat cho coordinator, đang chờ đóng" },
  gateRetryRelay: { id: "shell.gates.retry-relay", defaultMessage: "Gửi lại", description: "Nút gửi lại gate relay khi quá lâu chưa đóng" },
  gateNotePh: { id: "shell.gates.note-ph", defaultMessage: "Ghi chú lý do (tuỳ chọn)…", description: "Placeholder ghi chú tuỳ chọn khi từ chối gate" },
  gateNoteSend: { id: "shell.gates.note-send", defaultMessage: "Gửi", description: "Nút gửi quyết định gate kèm ghi chú" },
  gateNoteSkip: { id: "shell.gates.note-skip", defaultMessage: "Bỏ qua ghi chú", description: "Nút gửi quyết định gate không cần ghi chú" },
  gateNoteCancel: { id: "shell.gates.note-cancel", defaultMessage: "Huỷ", description: "Nút huỷ nhập ghi chú" },
  gateTagPhase: { id: "shell.gates.tag-phase", defaultMessage: "Phase", description: "Tag gate cấp phase ticket" },
  gateTagTask: { id: "shell.gates.tag-task", defaultMessage: "Task", description: "Tag gate cấp task runtime" },
  gateOpenTicket: { id: "shell.gates.open-ticket", defaultMessage: "Mở ticket {id}", description: "Mở ticket liên quan trên Ticket Board" },
  terminalLiveWarn: { id: "shell.session.terminal-live-warn", defaultMessage: "Terminal trực tiếp — lệnh sẽ gửi thẳng tới worker đang chạy.", description: "Cảnh báo khi mở ô nhập lệnh trực tiếp cho terminal worker" },
  terminalInputPh: { id: "shell.session.terminal-ph", defaultMessage: "Nhập lệnh hoặc câu hỏi cho terminal worker…", description: "Placeholder ô nhập lệnh terminal worker" },
  terminalSend: { id: "shell.session.terminal-send", defaultMessage: "Gửi lệnh", description: "Nút gửi lệnh vào terminal worker" },
  terminalConfirmTitle: { id: "shell.session.terminal-confirm-title", defaultMessage: "Xác nhận lệnh có rủi ro cao", description: "Tiêu đề hộp xác nhận trước khi gửi lệnh nguy hiểm" },
  terminalConfirmSend: { id: "shell.session.terminal-confirm-send", defaultMessage: "Vẫn gửi lệnh", description: "Nút xác nhận gửi lệnh nhạy cảm" },
  terminalConfirmCancel: { id: "shell.session.terminal-confirm-cancel", defaultMessage: "Huỷ", description: "Nút huỷ gửi lệnh nhạy cảm" },
  terminalRiskRm: { id: "shell.session.terminal-risk-rm", defaultMessage: "Lệnh xoá đệ quy hoặc ép xoá tệp/thư mục.", description: "Lý do cảnh báo rm -rf" },
  terminalRiskGit: { id: "shell.session.terminal-risk-git", defaultMessage: "Lệnh git có thể ghi đè lịch sử hoặc làm mất thay đổi cục bộ.", description: "Lý do cảnh báo git force/reset" },
  terminalRiskDb: { id: "shell.session.terminal-risk-db", defaultMessage: "Lệnh SQL có thể xoá hoặc làm mất dữ liệu bảng/CSDL.", description: "Lý do cảnh báo lệnh DB phá huỷ" },
  terminalRiskKill: { id: "shell.session.terminal-risk-kill", defaultMessage: "Lệnh có thể buộc dừng tiến trình đang chạy.", description: "Lý do cảnh báo kill -9" },
  terminalRiskSys: { id: "shell.session.terminal-risk-sys", defaultMessage: "Lệnh tác động trực tiếp đến hệ thống hoặc phân quyền diện rộng.", description: "Lý do cảnh báo lệnh hệ thống nguy hiểm" },
  terminalReadOnlyFallback: { id: "shell.session.terminal-readonly-fallback", defaultMessage: "Backend hiện tại chưa hỗ trợ gửi lệnh trực tiếp vào terminal worker (chế độ chỉ xem).", description: "Thông báo khi backend không hỗ trợ terminal.send" },
  livePausedHint: { id: "shell.session.live-paused", defaultMessage: "Đã tạm dừng làm mới live", description: "Nhãn báo panel đang tạm dừng cập nhật live" },
  subtaskAddBtn: { id: "shell.session.subtask-add-btn", defaultMessage: "+ Subtask", description: "Nút thêm subtask cho task card" },
  subtaskInputPh: { id: "shell.session.subtask-input-ph", defaultMessage: "Tên subtask mới…", description: "Placeholder nhập subtask mới trong task card" },
  subtaskSaveBtn: { id: "shell.session.subtask-save-btn", defaultMessage: "Thêm", description: "Nút lưu subtask mới trong task card" },
  subtaskDeleteAria: { id: "shell.session.subtask-delete-aria", defaultMessage: "Xoá subtask", description: "Aria label xoá subtask khỏi task card" },
  activeSubtasksToggle: { id: "shell.session.active-subtasks-toggle", defaultMessage: "Subtasks", description: "Nút mở checklist subtask của task đang chạy ngay trên khung chat" },
  quotedLabel: { id: "shell.session.quoted-label", defaultMessage: "Ngữ cảnh đính kèm từ Team", description: "Nhãn thẻ trích dẫn ngữ cảnh được chuyển tiếp sang khung chat AI" },
  quotedInsert: { id: "shell.session.quoted-insert", defaultMessage: "Chèn sửa", description: "Nút đưa nội dung trích dẫn vào ô nhập để chỉnh sửa" },
  quotedClear: { id: "shell.session.quoted-clear", defaultMessage: "Gỡ ngữ cảnh đính kèm", description: "Aria label gỡ thẻ trích dẫn ngữ cảnh" },
});

export type TaskMsgMeta = {
  taskId: string;
  title: string;
  status: string;
  spec?: string;
  requestedBy?: string | null;
  result?: string | null;
  lastFailure?: string | null;
};

export type Msg = {
  who: "me" | "worker" | "system";
  text: string;
  ts?: string | null;
  kind?: "text" | "gate" | "error" | "system" | "task-start" | "task-done" | "task-fail";
  task?: TaskMsgMeta;
};

const ACTIVE_TASK_STATUSES = new Set(["dispatched", "working"]);
const QUEUED_TASK_STATUSES = new Set(["ready", "pending", "blocked", "waiting"]);

function toMs(ts?: string | null): number | null {
  if (!ts) return null;
  const n = Date.parse(ts);
  return Number.isNaN(n) ? null : n;
}

function formatElapsed(ts?: string | null): string | null {
  const ms = toMs(ts);
  if (ms === null) return null;
  const mins = Math.max(0, Math.floor((Date.now() - ms) / 60_000));
  if (mins < 60) return `${mins}m`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return `${h}h${m > 0 ? `${m}m` : ""}`;
}

function pickDefaultSession(bot: BotBubble): string {
  const list = bot.sessions ?? [];
  if (list.length === 0) return bot.id;
  const working = list.find((s) => s.status === "working");
  return (working ?? list[0]).sessionId;
}

function matchGateForMsg(msgText: string, gates: PendingGate[]): PendingGate | null {
  if (gates.length === 0) return null;
  const lower = msgText.toLowerCase();
  const exact = gates.find((g) => {
    if (g.gateId && lower.includes(g.gateId.toLowerCase())) return true;
    if (g.taskId && lower.includes(g.taskId.toLowerCase())) return true;
    const q = g.question.trim().toLowerCase();
    return q.length >= 12 && lower.includes(q.slice(0, Math.min(28, q.length)));
  });
  if (exact) return exact;
  return gates.length === 1 ? gates[0] : null;
}

function parseTaskShorthand(raw: string): { title?: string; spec: string } {
  const sep = raw.indexOf("|");
  if (sep > 0 && sep < 80) {
    const tPart = raw.slice(0, sep).trim();
    const sPart = raw.slice(sep + 1).trim();
    if (tPart && sPart) return { title: tPart, spec: sPart };
  }
  return { spec: raw.trim() };
}

/**
 * Panel phiên — Phase 2B CHAT THẬT + Multi-Task & Multi-Session:
 * - Chọn đúng Session Worker (orcaSessionId) khi 1 Bot có nhiều session.
 * - Ghim Active Task + Queue Drawer ngay trên khung Chat.
 * - Trộn mốc Task Start / Done / Fail vào dòng Chat + lọc theo Task hiện tại.
 * - Composer 2 chế độ: Chat trực tiếp hoặc /task xếp hàng vào DAG.
 */
const PRESETS_STORAGE_KEY = "agentos.task_presets.v1";

type SavedTaskPreset = {
  id: string;
  title: string;
  spec: string;
};

function loadSavedPresets(): SavedTaskPreset[] {
  try {
    const raw = window.localStorage.getItem(PRESETS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (item): item is SavedTaskPreset =>
        Boolean(item && typeof item.id === "string" && typeof item.title === "string" && typeof item.spec === "string"),
    );
  } catch {
    return [];
  }
}

function saveCustomPresets(list: SavedTaskPreset[]) {
  try {
    window.localStorage.setItem(PRESETS_STORAGE_KEY, JSON.stringify(list));
  } catch {
    /* ignore storage quota failures */
  }
}

function loadChatMsgCheckOverrides(sessionId: string): Record<string, string> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(`agentos.chat_msg_checks.${sessionId}`);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (typeof v === "string") out[k] = v;
    }
    return out;
  } catch {
    return {};
  }
}

function saveChatMsgCheckOverrides(sessionId: string, next: Record<string, string>): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(`agentos.chat_msg_checks.${sessionId}`, JSON.stringify(next));
  } catch {
    /* ignore storage quota failures */
  }
}

function chatChecklistKey(msg: Msg, idx: number): string {
  return `${msg.who}:${msg.ts ?? "na"}:${idx}`;
}

export type ForwardAiMessagePayload = {
  kind: "chat" | "question";
  body: string;
  severity?: "blocker" | "non_blocker";
  optionA?: string;
  optionB?: string;
  suggestedTitle?: string;
};

function formatAiMessageForTeam(msg: Msg, botName: string): ForwardAiMessagePayload {
  const cleanText = msg.text.trim();
  if (msg.kind === "task-fail" || msg.kind === "error") {
    const taskTitle = msg.task?.title ? `Task "${msg.task.title}"` : `Bot ${botName}`;
    const bodyText = msg.task?.lastFailure || cleanText;
    return {
      kind: "question",
      severity: "blocker",
      body: `[AI ${botName} · ${taskTitle} gặp lỗi]\n${bodyText}\n\nNhờ BA/Team xem hướng xử lý:`,
      optionA: "Sửa theo spec cũ",
      optionB: "Điều chỉnh yêu cầu",
      suggestedTitle: msg.task?.title ?? `${botName} issue`,
    };
  }
  if (msg.kind === "gate") {
    return {
      kind: "question",
      severity: "blocker",
      body: `[Gate từ AI ${botName}]\n${cleanText}`,
      optionA: "approve",
      optionB: "reject",
      suggestedTitle: `Gate · ${botName}`,
    };
  }
  if (msg.kind === "task-done" && msg.task) {
    const detail = msg.task.result ? `\nKết quả: ${msg.task.result}` : "";
    return {
      kind: "chat",
      body: `[AI ${botName} hoàn thành task "${msg.task.title}"]${detail}`,
      suggestedTitle: msg.task.title,
    };
  }
  const speaker = msg.who === "me" ? "Dev" : `AI ${botName}`;
  return {
    kind: "chat",
    body: `[${speaker}]\n${cleanText}`,
  };
}

export function SessionPanel({
  bot,
  onClose,
  orgId,
  gates = [],
  unassignedGates = [],
  sentGateIds,
  gateDeliveries,
  onResolveGate,
  initialComposerMode,
  initialFocusTaskId,
  panelIntentKey,
  onOpenTicket,
  panelMode = false,
  headerActions,
  activeSessionIdOverride,
  onActiveSessionChange,
  paused = false,
  refreshTrigger = 0,
  externalDraft,
  onExternalDraftChange,
  prefillText,
  prefillVersion,
  initialScrollTop,
  onScrollTopChange,
  onForwardToTeam,
  onForwardGateToBa,
  onTasksUpdated,
}: {
  bot: BotBubble;
  onClose: () => void;
  orgId?: string;
  gates?: PendingGate[];
  unassignedGates?: PendingGate[];
  sentGateIds?: Set<string>;
  gateDeliveries?: Record<string, GateDeliveryState>;
  onResolveGate?: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  initialComposerMode?: "chat" | "task" | null;
  initialFocusTaskId?: string | null;
  panelIntentKey?: number;
  onOpenTicket?: (ticketId: string) => void;
  panelMode?: boolean;
  headerActions?: React.ReactNode;
  activeSessionIdOverride?: string | null;
  onActiveSessionChange?: (sessionId: string) => void;
  paused?: boolean;
  refreshTrigger?: number;
  externalDraft?: string;
  onExternalDraftChange?: (text: string) => void;
  prefillText?: string;
  prefillVersion?: number;
  initialScrollTop?: number;
  onScrollTopChange?: (scrollTop: number) => void;
  onForwardToTeam?: (payload: ForwardAiMessagePayload) => void;
  onForwardGateToBa?: (gate: PendingGate) => void;
  onTasksUpdated?: (tasks: BotTask[]) => void;
}) {
  const sessions: BotSession[] = useMemo(
    () =>
      bot.sessions && bot.sessions.length > 0
        ? bot.sessions
        : [{ sessionId: bot.id, status: bot.status, repo: bot.repo, kind: bot.kind }],
    [bot.id, bot.kind, bot.repo, bot.sessions, bot.status],
  );

  const [internalSessionId, setInternalSessionId] = useState<string>(() => {
    if (activeSessionIdOverride && sessions.some((s) => s.sessionId === activeSessionIdOverride)) {
      return activeSessionIdOverride;
    }
    return pickDefaultSession(bot);
  });

  useEffect(() => {
    if (activeSessionIdOverride && sessions.some((s) => s.sessionId === activeSessionIdOverride)) {
      setInternalSessionId(activeSessionIdOverride);
      return;
    }
    setInternalSessionId((prev) => {
      if (sessions.some((s) => s.sessionId === prev)) return prev;
      return pickDefaultSession(bot);
    });
  }, [activeSessionIdOverride, bot, sessions]);

  const activeSessionId =
    activeSessionIdOverride && sessions.some((s) => s.sessionId === activeSessionIdOverride)
      ? activeSessionIdOverride
      : internalSessionId;

  const selectSessionId = useCallback(
    (sid: string) => {
      setInternalSessionId(sid);
      onActiveSessionChange?.(sid);
    },
    [onActiveSessionChange],
  );

  const activeSession = sessions.find((s) => s.sessionId === activeSessionId) ?? sessions[0];

  const [chatMsgs, setMsgs] = useState<Msg[]>([]);
  const [localEvents, setLocalEvents] = useState<Msg[]>([]);
  const [internalDraft, setInternalDraft] = useState("");
  const draft = externalDraft !== undefined ? externalDraft : internalDraft;
  const setDraft = useCallback(
    (next: string) => {
      if (onExternalDraftChange) {
        onExternalDraftChange(next);
      } else {
        setInternalDraft(next);
      }
    },
    [onExternalDraftChange],
  );
  const [pendingTerminalConfirm, setPendingTerminalConfirm] = useState<{
    command: string;
    code: NonNullable<RiskyCommandCheck["code"]>;
  } | null>(null);
  const [terminalReadOnly, setTerminalReadOnly] = useState(false);
  const [composerMode, setComposerMode] = useState<"chat" | "task">("chat");
  const [queueStrategy, setQueueStrategy] = useState<"after_active" | "ready">("after_active");
  const [routeToIdle, setRouteToIdle] = useState(false);
  const [sending, setSending] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [live, setLive] = useState<ChatInfo | null>(null);
  const [tab, setTab] = useState<"chat" | "tasks" | "info">("chat");
  const [tasks, setTasks] = useState<BotTask[] | null>(null);
  const [queueOpen, setQueueOpen] = useState(false);
  const [chatScope, setChatScope] = useState<"all" | "active">("all");
  const [focusedTaskId, setFocusedTaskId] = useState<string | null>(null);
  const [scrollTargetTaskId, setScrollTargetTaskId] = useState<string | null>(null);
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);
  const [taskActionError, setTaskActionError] = useState<string | null>(null);
  const [editingQueueTaskId, setEditingQueueTaskId] = useState<string | null>(null);
  const [queueEditTitle, setQueueEditTitle] = useState("");
  const [queueEditSpec, setQueueEditSpec] = useState("");
  const [dispatchSpec, setDispatchSpec] = useState("");
  const [dispatchTitle, setDispatchTitle] = useState("");
  const [dispatching, setDispatching] = useState(false);
  const [dispatchError, setDispatchError] = useState<string | null>(null);
  const [presetsOpen, setPresetsOpen] = useState(false);
  const [customPresets, setCustomPresets] = useState<SavedTaskPreset[]>(() => loadSavedPresets());
  const [savingPresetName, setSavingPresetName] = useState("");
  const [specOverrides, setSpecOverrides] = useState<Record<string, string>>(() => loadTaskSpecOverrides());
  const [activeSubtasksOpen, setActiveSubtasksOpen] = useState(false);
  const [activeSubtaskDraft, setActiveSubtaskDraft] = useState("");
  const [chatMsgChecks, setChatMsgChecks] = useState<Record<string, string>>(() =>
    loadChatMsgCheckOverrides(activeSessionId),
  );
  const [width, setWidth] = useState(408);
  const resizing = useRef<{ px: number; startW: number } | null>(null);
  const lastSeen = useRef<string | null>(null);
  const lastSig = useRef<string>("");
  const pendingMe = useRef<string | null>(null);
  const prevStateRef = useRef<string | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const [quotedContext, setQuotedContext] = useState<string | null>(null);
  const bound = bot.bound !== false;
  const isTerminal = (live?.kind ?? activeSession?.kind ?? bot.kind) === "terminal";

  useEffect(() => {
    if (initialComposerMode) {
      setTab("chat");
      setComposerMode(initialComposerMode);
      if (initialComposerMode === "task") {
        requestAnimationFrame(() => chatInputRef.current?.focus());
      }
    }
  }, [bot.id, initialComposerMode, panelIntentKey]);

  useEffect(() => {
    if (!initialFocusTaskId) return;
    setTab("chat");
    setFocusedTaskId(initialFocusTaskId);
    setScrollTargetTaskId(initialFocusTaskId);
  }, [bot.id, initialFocusTaskId, panelIntentKey]);

  const lastPrefillRef = useRef<number>(0);
  useEffect(() => {
    if (!prefillText || !prefillVersion || prefillVersion === lastPrefillRef.current) return;
    lastPrefillRef.current = prefillVersion;
    setTab("chat");
    setComposerMode("chat");
    setQuotedContext(prefillText);
    requestAnimationFrame(() => chatInputRef.current?.focus());
  }, [prefillText, prefillVersion]);

  useEffect(() => {
    setPendingTerminalConfirm(null);
    setTerminalReadOnly(false);
    setChatMsgChecks(loadChatMsgCheckOverrides(activeSessionId));
  }, [activeSessionId]);

  useEffect(() => {
    const onOverridesSync = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, string> | undefined>).detail;
      setSpecOverrides(detail ?? loadTaskSpecOverrides());
    };
    window.addEventListener(TASK_SPEC_OVERRIDES_EVENT, onOverridesSync);
    return () => window.removeEventListener(TASK_SPEC_OVERRIDES_EVENT, onOverridesSync);
  }, []);

  const builtinPresets = useMemo<SavedTaskPreset[]>(
    () => [
      { id: "builtin-review", title: t(msgs.presetReviewTitle), spec: t(msgs.presetReviewSpec) },
      { id: "builtin-tests", title: t(msgs.presetTestsTitle), spec: t(msgs.presetTestsSpec) },
      { id: "builtin-plan", title: t(msgs.presetPlanTitle), spec: t(msgs.presetPlanSpec) },
      { id: "builtin-audit", title: t(msgs.presetAuditTitle), spec: t(msgs.presetAuditSpec) },
    ],
    [],
  );

  const applyPreset = useCallback((preset: SavedTaskPreset) => {
    setTab("chat");
    setComposerMode("task");
    setDraft(`${preset.title} | ${preset.spec}`);
    setPresetsOpen(false);
    requestAnimationFrame(() => chatInputRef.current?.focus());
  }, [setDraft]);

  const handleSaveCustomPreset = useCallback(() => {
    const parsed = parseTaskShorthand(draft);
    const spec = parsed.spec || draft.trim();
    if (!spec) return;
    const title = savingPresetName.trim() || parsed.title || spec.slice(0, 32);
    const next: SavedTaskPreset[] = [
      { id: `custom-${Date.now()}`, title, spec },
      ...customPresets,
    ].slice(0, 12);
    setCustomPresets(next);
    saveCustomPresets(next);
    setSavingPresetName("");
  }, [customPresets, draft, savingPresetName]);

  const handleDeleteCustomPreset = useCallback((presetId: string) => {
    const next = customPresets.filter((p) => p.id !== presetId);
    setCustomPresets(next);
    saveCustomPresets(next);
  }, [customPresets]);

  const relatedTicketIds = useMemo(
    () => Array.from(new Set(gates.map((g) => g.ticketId).filter((x): x is string => Boolean(x)))),
    [gates],
  );

  const refreshTasks = useCallback(() => {
    fetchBotTasks(bot.id)
      .then(setTasks)
      .catch(() => setTasks((prev) => prev ?? []));
  }, [bot.id]);

  // History: nạp transcript gốc của đúng activeSessionId
  useEffect(() => {
    let alive = true;
    lastSig.current = "";
    lastSeen.current = null;
    pendingMe.current = null;
    setMsgs([]);
    setLocalEvents([]);
    setLive(null);
    fetchChatHistory(activeSessionId, 200)
      .then((hist) => {
        if (!alive || hist.length === 0) return;
        const mapped: Msg[] = hist.map((m) => ({
          who: m.who,
          text: m.text,
          ts: m.ts,
          kind: classify(m.text),
        }));
        lastSig.current = JSON.stringify(hist.map((m) => [m.who, m.text]));
        setMsgs(mapped);
        const lastWorker = [...hist].reverse().find((m) => m.who === "worker");
        if (lastWorker) lastSeen.current = lastWorker.text;
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [activeSessionId]);

  // Tasks của Bot: luôn đồng bộ mỗi 5s khi panel mở (không chỉ lúc mở tab Tasks)
  useEffect(() => {
    setTasks(null);
    refreshTasks();
    const iv = setInterval(refreshTasks, 5000);
    return () => clearInterval(iv);
  }, [refreshTasks]);

  // Poll phản hồi chat cho activeSessionId
  useEffect(() => {
    if (!bound) return;
    let alive = true;
    const tick = async () => {
      try {
        const info = await getChat(activeSessionId);
        if (!alive) return;
        if (prevStateRef.current && prevStateRef.current !== info.state) {
          refreshTasks();
        }
        prevStateRef.current = info.state;
        setLive(info);
        if (Array.isArray(info.messages) && info.messages.length > 0) {
          const hasPending = pendingMe.current
            ? info.messages.some((m) => m.who === "me" && m.text.trim() === pendingMe.current)
            : true;
          if (hasPending) {
            pendingMe.current = null;
            const sig = JSON.stringify(info.messages.map((m) => [m.who, m.text]));
            if (sig !== lastSig.current) {
              lastSig.current = sig;
              setMsgs(
                info.messages.map((m) => ({
                  who: m.who,
                  text: m.text,
                  ts: m.ts,
                  kind: classify(m.text),
                })),
              );
            }
          }
          const lastMsg = info.messages[info.messages.length - 1];
          const lastWorker = [...info.messages].reverse().find((m) => m.who === "worker");
          if (lastWorker) lastSeen.current = lastWorker.text;
          if (info.state !== "working" && lastMsg?.who === "worker" && !pendingMe.current) {
            setWaiting(false);
          } else if (info.state === "working") {
            setWaiting(true);
          }
          return;
        }
        const msg = info.lastAssistantMessage;
        if (msg && msg !== lastSeen.current) {
          lastSeen.current = msg;
          setWaiting(false);
          setMsgs((prev) => [
            ...prev,
            { who: "worker", text: msg, ts: new Date().toISOString(), kind: classify(msg) },
          ]);
        }
      } catch {
        /* poll lỗi: giữ phiên, thử tick sau */
      }
    };
    tick();
    if (paused) {
      return () => {
        alive = false;
      };
    }
    const iv = setInterval(tick, panelMode ? 3200 : 2500);
    return () => {
      alive = false;
      clearInterval(iv);
    };
  }, [activeSessionId, bound, panelMode, paused, refreshTasks, refreshTrigger]);

  const allBotTasks = useMemo(() => {
    const base = tasks ?? [];
    return base.map((tItem) =>
      specOverrides[tItem.taskId] !== undefined
        ? { ...tItem, spec: specOverrides[tItem.taskId] }
        : tItem,
    );
  }, [specOverrides, tasks]);

  const onTasksUpdatedRef = useRef(onTasksUpdated);
  useEffect(() => {
    onTasksUpdatedRef.current = onTasksUpdated;
  }, [onTasksUpdated]);

  useEffect(() => {
    if (tasks && onTasksUpdatedRef.current) {
      onTasksUpdatedRef.current(allBotTasks);
    }
  }, [allBotTasks, tasks]);
  const sessionTasks = useMemo(() => {
    if (sessions.length <= 1) return allBotTasks;
    const exact = allBotTasks.filter(
      (tItem) => !tItem.botId || tItem.botId === activeSessionId || tItem.botId === bot.id,
    );
    return exact.length > 0 ? exact : allBotTasks;
  }, [activeSessionId, allBotTasks, bot.id, sessions.length]);

  const activeTask = useMemo(
    () => sessionTasks.find((tItem) => ACTIVE_TASK_STATUSES.has(tItem.status)) ?? null,
    [sessionTasks],
  );
  const queuedTasks = useMemo(
    () => sessionTasks.filter((tItem) => QUEUED_TASK_STATUSES.has(tItem.status)),
    [sessionTasks],
  );
  const doneTasks = useMemo(
    () => sessionTasks.filter((tItem) => !ACTIVE_TASK_STATUSES.has(tItem.status) && !QUEUED_TASK_STATUSES.has(tItem.status)),
    [sessionTasks],
  );

  const focusedTask = useMemo(
    () => (focusedTaskId ? sessionTasks.find((tItem) => tItem.taskId === focusedTaskId) ?? null : null),
    [focusedTaskId, sessionTasks],
  );

  // Trộn chat messages + mốc Task start/done/fail thành timeline thống nhất
  const timelineMsgs = useMemo(() => {
    let baseMsgs = chatMsgs;
    let events = localEvents;
    if (focusedTask) {
      const startMs = toMs(focusedTask.dispatchedAt ?? focusedTask.createdAt);
      const endMs = toMs(focusedTask.completedAt);
      if (QUEUED_TASK_STATUSES.has(focusedTask.status) && !focusedTask.dispatchedAt) {
        baseMsgs = [];
        events = [];
      } else if (startMs !== null) {
        const withinTask = (m: Msg) => {
          const mMs = toMs(m.ts);
          if (mMs === null) return false;
          if (mMs < startMs - 60_000) return false;
          if (endMs !== null && mMs > endMs + 60_000) return false;
          return true;
        };
        baseMsgs = chatMsgs.filter(withinTask);
        events = localEvents.filter(withinTask);
      }
    } else if (chatScope === "active" && activeTask) {
      const startMs = toMs(activeTask.dispatchedAt ?? activeTask.createdAt);
      if (startMs !== null) {
        const filtered = chatMsgs.filter((m) => {
          const mMs = toMs(m.ts);
          return mMs === null || mMs >= startMs - 60_000;
        });
        if (filtered.length > 0) baseMsgs = filtered;
        events = localEvents.filter((m) => {
          const mMs = toMs(m.ts);
          return mMs === null || mMs >= startMs - 60_000;
        });
      }
    }

    const relevantTasks = focusedTask
      ? [focusedTask]
      : chatScope === "active" && activeTask
        ? [activeTask]
        : sessionTasks.slice(0, 12);

    const taskMarkers: Msg[] = [];
    for (const tk of relevantTasks) {
      const startTs = tk.dispatchedAt || tk.createdAt || null;
      const includeUnstartedFocused = focusedTask && tk.taskId === focusedTask.taskId;
      if (startTs && (ACTIVE_TASK_STATUSES.has(tk.status) || tk.status === "completed" || tk.status === "failed" || includeUnstartedFocused)) {
        taskMarkers.push({
          who: "system",
          text: tk.title,
          ts: startTs,
          kind: "task-start",
          task: {
            taskId: tk.taskId,
            title: tk.title,
            status: tk.status,
            spec: tk.spec,
            requestedBy: tk.requestedBy,
          },
        });
      }
      if ((tk.status === "completed" || tk.status === "failed") && tk.completedAt) {
        taskMarkers.push({
          who: "system",
          text: tk.title,
          ts: tk.completedAt,
          kind: tk.status === "failed" ? "task-fail" : "task-done",
          task: {
            taskId: tk.taskId,
            title: tk.title,
            status: tk.status,
            result: tk.result,
            lastFailure: tk.lastFailure,
          },
        });
      }
    }

    const combined = [...baseMsgs, ...taskMarkers, ...events].map((item, idx) => ({
      item,
      idx,
      ms: toMs(item.ts),
    }));
    const hasTimestamps = combined.some((x) => x.ms !== null);
    if (!hasTimestamps) return combined.map((x) => x.item);

    combined.sort((a, b) => {
      if (a.ms !== null && b.ms !== null) {
        if (a.ms !== b.ms) return a.ms - b.ms;
        // Task start đặt trước tin nhắn cùng giây; task end đặt sau
        const rank = (k?: Msg["kind"]) => (k === "task-start" ? 0 : k === "task-done" || k === "task-fail" ? 2 : 1);
        const diff = rank(a.item.kind) - rank(b.item.kind);
        if (diff !== 0) return diff;
      }
      return a.idx - b.idx;
    });
    return combined.map((x) => x.item);
  }, [activeTask, chatMsgs, chatScope, focusedTask, localEvents, sessionTasks]);

  const allRoomGatesList = useMemo(() => [...gates, ...unassignedGates], [gates, unassignedGates]);
  const allRoomGateCount = allRoomGatesList.length;

  const pinned = useRef(!(initialScrollTop && initialScrollTop > 0));
  const scrollRestoredRef = useRef(false);
  const scrollSaveTimerRef = useRef<number | null>(null);
  const handleListScroll = useCallback(
    (el: HTMLElement) => {
      pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
      if (!onScrollTopChange) return;
      const top = Math.max(0, Math.round(el.scrollTop));
      if (scrollSaveTimerRef.current !== null) window.clearTimeout(scrollSaveTimerRef.current);
      scrollSaveTimerRef.current = window.setTimeout(() => {
        onScrollTopChange(top);
      }, 250);
    },
    [onScrollTopChange],
  );
  useEffect(() => {
    return () => {
      if (scrollSaveTimerRef.current !== null) window.clearTimeout(scrollSaveTimerRef.current);
    };
  }, []);
  useEffect(() => {
    if (scrollRestoredRef.current || !initialScrollTop || initialScrollTop <= 0) return;
    if (timelineMsgs.length === 0) return;
    scrollRestoredRef.current = true;
    requestAnimationFrame(() => {
      const el = listRef.current;
      if (el) el.scrollTop = initialScrollTop;
    });
  }, [initialScrollTop, timelineMsgs.length]);
  useEffect(() => {
    if (!pinned.current || scrollTargetTaskId) return;
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const el = listRef.current;
        if (el) el.scrollTop = el.scrollHeight;
      });
    });
  }, [scrollTargetTaskId, timelineMsgs.length, allRoomGateCount, tab]);

  useEffect(() => {
    if (!scrollTargetTaskId || tab !== "chat") return;
    pinned.current = false;
    const raf = requestAnimationFrame(() => {
      const root = listRef.current;
      if (!root) return;
      const escaped = typeof CSS !== "undefined" && CSS.escape ? CSS.escape(scrollTargetTaskId) : scrollTargetTaskId;
      const target =
        root.querySelector(`[data-testid="chat-task-start-${escaped}"]`) ??
        root.querySelector(`[data-testid="chat-task-end-${escaped}"]`);
      if (target instanceof HTMLElement) {
        target.scrollIntoView({ behavior: "smooth", block: "center" });
        setScrollTargetTaskId(null);
      }
    });
    return () => cancelAnimationFrame(raf);
  }, [scrollTargetTaskId, tab, timelineMsgs.length]);

  const idleSiblingSession = useMemo(
    () =>
      sessions.length > 1
        ? sessions.find((s) => s.sessionId !== activeSessionId && s.status !== "working" && s.kind !== "terminal") ?? null
        : null,
    [activeSessionId, sessions],
  );
  const activeElapsed = activeTask ? formatElapsed(activeTask.dispatchedAt ?? activeTask.createdAt) : null;
  const isActiveStalled = useMemo(() => {
    const ms = toMs(activeTask?.dispatchedAt ?? activeTask?.createdAt);
    return ms !== null && Date.now() - ms >= 120 * 60_000;
  }, [activeTask]);

  const pushTaskEvent = useCallback((text: string) => {
    setLocalEvents((prev) => [...prev, { who: "system", text, ts: new Date().toISOString(), kind: "system" }]);
  }, []);

  const jumpToTaskInChat = useCallback((task: BotTask) => {
    setFocusedTaskId(task.taskId);
    setChatScope("all");
    setQueueOpen(false);
    setTab("chat");
    setScrollTargetTaskId(task.taskId);
  }, []);

  const handleRetryTask = useCallback(async (task: BotTask) => {
    setBusyTaskId(task.taskId);
    setTaskActionError(null);
    try {
      await retryTask(task.taskId, activeSessionId);
      pushTaskEvent(t(msgs.taskRetriedEvent, { title: task.title }));
      refreshTasks();
    } catch (err: unknown) {
      setTaskActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyTaskId(null);
    }
  }, [activeSessionId, pushTaskEvent, refreshTasks]);

  const handleForceDispatchTask = useCallback(async (task: BotTask) => {
    setBusyTaskId(task.taskId);
    setTaskActionError(null);
    try {
      await forceDispatchTask(task.taskId, activeSessionId);
      pushTaskEvent(t(msgs.taskDispatchedEvent, { title: task.title }));
      refreshTasks();
    } catch (err: unknown) {
      setTaskActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyTaskId(null);
    }
  }, [activeSessionId, pushTaskEvent, refreshTasks]);

  const handleSaveTaskEdit = useCallback(async (taskId: string, patch: { title?: string; spec?: string }) => {
    setBusyTaskId(taskId);
    setTaskActionError(null);
    try {
      await updateTask(taskId, patch);
      setEditingQueueTaskId((cur) => (cur === taskId ? null : cur));
      refreshTasks();
    } catch (err: unknown) {
      setTaskActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyTaskId(null);
    }
  }, [refreshTasks]);

  const applyTaskChecklistSpec = useCallback((task: BotTask, nextSpec: string) => {
    setSpecOverrides((prev) => {
      const updated = { ...prev, [task.taskId]: nextSpec };
      saveTaskSpecOverrides(updated);
      return updated;
    });
    setTasks((prev) =>
      prev
        ? prev.map((tk) => (tk.taskId === task.taskId ? { ...tk, spec: nextSpec } : tk))
        : prev,
    );
    if (QUEUED_TASK_STATUSES.has(task.status)) {
      void updateTask(task.taskId, { spec: nextSpec }).catch(() => {
        // Keep optimistic local override if task status transitioned mid-flight
      });
    }
  }, []);

  const handleToggleTaskChecklist = useCallback((task: BotTask, itemIndex: number) => {
    const nextSpec = toggleMarkdownChecklistItem(task.spec || "", itemIndex);
    applyTaskChecklistSpec(task, nextSpec);
  }, [applyTaskChecklistSpec]);

  const handleAddTaskChecklist = useCallback((task: BotTask, label: string) => {
    const nextSpec = appendMarkdownChecklistItem(task.spec || "", label);
    applyTaskChecklistSpec(task, nextSpec);
  }, [applyTaskChecklistSpec]);

  const handleRemoveTaskChecklist = useCallback((task: BotTask, itemIndex: number) => {
    const nextSpec = removeMarkdownChecklistItem(task.spec || "", itemIndex);
    applyTaskChecklistSpec(task, nextSpec);
  }, [applyTaskChecklistSpec]);

  const handleToggleChatMsgChecklist = useCallback(
    (msg: Msg, msgIdx: number, itemIndex: number) => {
      const key = chatChecklistKey(msg, msgIdx);
      const baseText = chatMsgChecks[key] ?? msg.text;
      const nextText = toggleMarkdownChecklistItem(baseText, itemIndex);
      setChatMsgChecks((prev) => {
        const updated = { ...prev, [key]: nextText };
        saveChatMsgCheckOverrides(activeSessionId, updated);
        return updated;
      });
    },
    [activeSessionId, chatMsgChecks],
  );

  const handleCancelTask = useCallback(async (task: BotTask) => {
    setBusyTaskId(task.taskId);
    setTaskActionError(null);
    try {
      await cancelTask(task.taskId);
      pushTaskEvent(t(msgs.taskCancelledEvent, { title: task.title }));
      refreshTasks();
    } catch (err: unknown) {
      setTaskActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyTaskId(null);
    }
  }, [pushTaskEvent, refreshTasks]);

  async function submitTaskFromChat(rawInput: string, titleText?: string) {
    const parsed = parseTaskShorthand(rawInput);
    const cleanSpec = parsed.spec;
    const cleanTitle = titleText?.trim() || parsed.title;
    if (!cleanSpec || dispatching) return;
    setDispatching(true);
    setDispatchError(null);
    const useDeps = Boolean(activeTask && queueStrategy === "after_active" && !(routeToIdle && idleSiblingSession));
    const targetSession = routeToIdle && idleSiblingSession ? idleSiblingSession.sessionId : activeSessionId;
    try {
      const res = await dispatchTask({
        spec: cleanSpec,
        title: cleanTitle || undefined,
        deps: useDeps && activeTask ? [activeTask.taskId] : undefined,
        botId: targetSession,
        orgId,
      });
      setDraft("");
      setComposerMode("chat");
      const modeLabel = useDeps ? t(msgs.queueAfterActive) : t(msgs.queueReady);
      const note = res.queued
        ? t(msgs.queuedEvent, { title: res.title, mode: modeLabel })
        : t(msgs.dispatchedEvent, { title: res.title, id: targetSession.slice(-6) });
      setLocalEvents((prev) => [
        ...prev,
        { who: "system", text: note, ts: new Date().toISOString(), kind: "system" },
      ]);
      refreshTasks();
    } catch (err: unknown) {
      setDispatchError(err instanceof Error ? err.message : String(err));
    } finally {
      setDispatching(false);
    }
  }

  const terminalRiskLabel = (code: NonNullable<RiskyCommandCheck["code"]>) => {
    if (code === "rm") return t(msgs.terminalRiskRm);
    if (code === "git_force") return t(msgs.terminalRiskGit);
    if (code === "db_destructive") return t(msgs.terminalRiskDb);
    if (code === "process_kill") return t(msgs.terminalRiskKill);
    return t(msgs.terminalRiskSys);
  };

  async function sendDirectMessage(text: string, isTerminalSend: boolean) {
    setSending(true);
    setPendingTerminalConfirm(null);
    pendingMe.current = text;
    setMsgs((prev) => [...prev, { who: "me", text, ts: new Date().toISOString() }]);
    setDraft("");
    setQuotedContext(null);
    try {
      await sendChat(activeSessionId, text);
      setWaiting(true);
      if (isTerminalSend) {
        window.setTimeout(() => {
          getChat(activeSessionId)
            .then((info) => {
              setLive(info);
              if (info.lastAssistantMessage && info.lastAssistantMessage !== lastSeen.current) {
                lastSeen.current = info.lastAssistantMessage;
                setMsgs((prev) => [
                  ...prev,
                  {
                    who: "worker",
                    text: info.lastAssistantMessage!,
                    ts: new Date().toISOString(),
                    kind: classify(info.lastAssistantMessage!),
                  },
                ]);
              }
            })
            .catch(() => undefined);
        }, 800);
      }
    } catch (err: unknown) {
      pendingMe.current = null;
      const errMsg = err instanceof Error ? err.message : String(err);
      if (isTerminalSend && /\b(403|405|501)\b|unsupported|read[- ]?only/i.test(errMsg)) {
        setTerminalReadOnly(true);
        setMsgs((prev) => [
          ...prev,
          { who: "system", text: t(msgs.terminalReadOnlyFallback), kind: "error", ts: new Date().toISOString() },
        ]);
      } else {
        setMsgs((prev) => [
          ...prev,
          { who: "worker", text: t(msgs.sendError), kind: "error", ts: new Date().toISOString() },
        ]);
      }
    } finally {
      setSending(false);
    }
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const rawDraft = draft.trim();
    const combined = [quotedContext?.trim(), rawDraft].filter(Boolean).join("\n\n");
    if (!combined || sending || !bound) return;

    if (!isTerminal && (composerMode === "task" || rawDraft.startsWith("/task "))) {
      const cleanRaw = rawDraft.startsWith("/task ") ? rawDraft.slice(6).trim() : rawDraft;
      const taskInput = [quotedContext?.trim(), cleanRaw].filter(Boolean).join("\n\n");
      if (!taskInput) return;
      await submitTaskFromChat(taskInput);
      setQuotedContext(null);
      return;
    }

    if (isTerminal) {
      if (terminalReadOnly) return;
      const check = isRiskyTerminalCommand(combined);
      if (check.risky && check.code) {
        setPendingTerminalConfirm({ command: combined, code: check.code });
        return;
      }
      await sendDirectMessage(combined, true);
      return;
    }

    await sendDirectMessage(combined, false);
  }

  return (
    <aside
      className={
        panelMode
          ? "bbgo-desk-session relative flex h-full min-h-0 w-full min-w-0 flex-1 flex-col p-3"
          : "bbgo-card relative flex min-h-0 flex-1 shrink-0 flex-col p-4"
      }
      style={panelMode ? undefined : { width }}
      data-testid="session-panel"
    >
      {/* tay cầm resize mép trái */}
      {!panelMode && (
        <div
          role="separator"
          aria-orientation="vertical"
          className="absolute inset-y-0 -left-1 w-2 cursor-col-resize touch-none"
          onPointerDown={(e) => {
            e.stopPropagation();
            (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
            resizing.current = { px: e.clientX, startW: width };
          }}
          onPointerMove={(e) => {
            const r = resizing.current;
            if (!r) return;
            setWidth(Math.min(680, Math.max(320, r.startW + (r.px - e.clientX))));
          }}
          onPointerUp={() => {
            resizing.current = null;
          }}
        />
      )}
      {panelMode ? (
        <div className="flex flex-wrap items-center justify-between gap-1.5 border-b border-white/[0.06] pb-1.5">
          <div className="flex items-center gap-1" role="tablist">
            {(["chat", "tasks", "info"] as const).map((k) => {
              const roomGateCount = gates.length + unassignedGates.length;
              return (
                <button
                  key={k}
                  role="tab"
                  aria-selected={tab === k}
                  data-testid={`panel-tab-${k}`}
                  className={`bbgo-chip ${tab === k ? "is-active" : ""}`}
                  onClick={() => setTab(k)}
                >
                  {k === "chat"
                    ? `${t(msgs.tabChat)}${roomGateCount > 0 ? ` (${roomGateCount})` : ""}`
                    : k === "tasks"
                      ? `${t(msgs.tabTasks)}${sessionTasks.length > 0 ? ` (${sessionTasks.length})` : ""}`
                      : t(msgs.tabInfo)}
                </button>
              );
            })}
          </div>
          <div className="flex min-w-0 items-center gap-1.5 text-[10.5px]">
            <span className="font-mono text-hud-amber whitespace-nowrap">
              {live?.state ?? activeSession?.status ?? bot.status}
            </span>
            {paused && <span className="text-amber-300 whitespace-nowrap">· {t(msgs.livePausedHint)}</span>}
            {sessionTasks.length > 0 && (
              <span className="font-mono tabular-nums bbgo-muted whitespace-nowrap">
                · {t(msgs.activeRunning, { n: activeTask ? 1 : 0 })} · {t(msgs.queuedCount, { n: queuedTasks.length })}
              </span>
            )}
            {onOpenTicket && relatedTicketIds.map((tid) => (
              <button
                key={tid}
                type="button"
                onClick={() => onOpenTicket(tid)}
                className="bbgo-task-mini-btn font-mono tabular-nums"
                data-testid={`session-ticket-${tid}`}
              >
                {t(msgs.openRelatedTicket, { id: tid })}
              </button>
            ))}
            {headerActions}
          </div>
        </div>
      ) : (
        <>
          <div className="flex items-center gap-2">
            <h2 className="min-w-0 truncate text-sm font-semibold bbgo-text">
              {bot.name} <span className="bbgo-muted font-normal">· {isTerminal ? "Terminal" : t(msgs.session)}</span>
            </h2>
            <div className="ml-auto flex shrink-0 items-center gap-1">
              {headerActions}
              <button onClick={onClose} aria-label="close" className="bbgo-muted ml-1 text-lg hover:text-white">×</button>
            </div>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
            <span className="font-mono text-hud-amber">{live?.state ?? activeSession?.status ?? bot.status}</span>
            {paused && <span className="text-amber-300">· {t(msgs.livePausedHint)}</span>}
            {activeSession?.repo && <span className="truncate bbgo-muted">· {activeSession.repo}</span>}
            {onOpenTicket && relatedTicketIds.map((tid) => (
              <button
                key={tid}
                type="button"
                onClick={() => onOpenTicket(tid)}
                className="bbgo-task-mini-btn font-mono tabular-nums"
                data-testid={`session-ticket-${tid}`}
              >
                {t(msgs.openRelatedTicket, { id: tid })}
              </button>
            ))}
            {sessionTasks.length > 0 && (
              <span className="ml-auto font-mono text-[11px] tabular-nums bbgo-muted">
                {t(msgs.activeRunning, { n: activeTask ? 1 : 0 })} · {t(msgs.queuedCount, { n: queuedTasks.length })}
              </span>
            )}
          </div>
        </>
      )}

      {/* Session Worker Switcher — khi 1 Bot có nhiều phiên chạy song song */}
      {sessions.length > 1 && (
        <div className={`bbgo-session-tabs ${panelMode ? "mt-1.5" : "mt-2"} flex gap-1.5 overflow-x-auto pb-1`} data-testid="session-switcher">
          {sessions.map((s) => {
            const isSel = s.sessionId === activeSessionId;
            const sessTaskCount = allBotTasks.filter(
              (tk) => tk.botId === s.sessionId && (ACTIVE_TASK_STATUSES.has(tk.status) || QUEUED_TASK_STATUSES.has(tk.status)),
            ).length;
            return (
              <button
                key={s.sessionId}
                type="button"
                onClick={() => selectSessionId(s.sessionId)}
                className={`bbgo-session-tab ${isSel ? "is-active" : ""}`}
                title={`${s.sessionId} · ${s.repo || bot.repo} (${s.status})`}
                data-testid={`session-tab-${s.sessionId}`}
              >
                <span className={`bbgo-session-dot-inline st-${s.status}`} aria-hidden />
                <span className="font-mono">#{s.sessionId.slice(-6)}</span>
                {s.repo && <span className="max-w-[96px] truncate opacity-75">{s.repo.split("·").pop()?.trim()}</span>}
                {sessTaskCount > 0 && <span className="bbgo-session-tab-count">{sessTaskCount}</span>}
              </button>
            );
          })}
        </div>
      )}

      {/* Tab kiểu app orca: Chat / Tasks / Info */}
      {!panelMode && (
        <div className="mt-2 flex items-center gap-1" role="tablist">
          {(["chat", "tasks", "info"] as const).map((k) => {
            const roomGateCount = gates.length + unassignedGates.length;
            return (
              <button
                key={k}
                role="tab"
                aria-selected={tab === k}
                data-testid={`panel-tab-${k}`}
                className={`bbgo-chip ${tab === k ? "is-active" : ""}`}
                onClick={() => setTab(k)}
              >
                {k === "chat"
                  ? `${t(msgs.tabChat)}${roomGateCount > 0 ? ` (${roomGateCount})` : ""}`
                  : k === "tasks"
                    ? `${t(msgs.tabTasks)}${sessionTasks.length > 0 ? ` (${sessionTasks.length})` : ""}`
                    : t(msgs.tabInfo)}
              </button>
            );
          })}
        </div>
      )}

      {tab === "info" ? (
        <dl className="mt-3 flex flex-col gap-2 text-sm">
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.infoKind)}</dt>
            <dd className="bbgo-text font-mono text-xs">{live?.kind ?? activeSession?.kind ?? bot.kind}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.infoState)}</dt>
            <dd className="bbgo-text font-mono text-xs">{live?.state ?? activeSession?.status ?? bot.status}</dd>
          </div>
          {(activeSession?.repo || bot.repo) && (
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.infoRepo)}</dt>
              <dd className="bbgo-text font-mono text-xs">{activeSession?.repo || bot.repo}</dd>
            </div>
          )}
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">Session ID</dt>
            <dd className="bbgo-text font-mono text-xs">{activeSessionId}</dd>
          </div>
          {live?.lastAssistantMessage && (
            <div className="flex flex-col gap-1">
              <dt className="bbgo-muted">{t(msgs.infoLast)}</dt>
              <dd className="bbgo-card-row px-2 py-1.5 text-xs bbgo-text">
                <MarkdownText text={live.lastAssistantMessage} />
              </dd>
            </div>
          )}
        </dl>
      ) : tab === "tasks" ? (
        <>
          <form
            className="mt-3 flex flex-col gap-2"
            data-testid="dispatch-form"
            onSubmit={(e) => {
              e.preventDefault();
              const spec = dispatchSpec.trim();
              if (!spec || dispatching) return;
              setDispatching(true);
              setDispatchError(null);
              dispatchTask({
                spec,
                title: dispatchTitle.trim() || undefined,
                deps: activeTask && queueStrategy === "after_active" ? [activeTask.taskId] : undefined,
                botId: activeSessionId,
                orgId,
              })
                .then(() => {
                  setDispatchSpec("");
                  setDispatchTitle("");
                  refreshTasks();
                })
                .catch((err: unknown) => {
                  setDispatchError(err instanceof Error ? err.message : String(err));
                })
                .finally(() => setDispatching(false));
            }}
          >
            <textarea
              value={dispatchSpec}
              onChange={(e) => setDispatchSpec(e.target.value)}
              placeholder={t(msgs.dispatchPlaceholder)}
              rows={2}
              className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              data-testid="dispatch-spec"
            />
            {activeTask && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] bbgo-muted">
                <span>{t(msgs.queueLabel)}</span>
                <button
                  type="button"
                  onClick={() => setQueueStrategy("after_active")}
                  className={`bbgo-chip ${queueStrategy === "after_active" ? "is-active" : ""}`}
                >
                  {t(msgs.queueAfterActive)}
                </button>
                <button
                  type="button"
                  onClick={() => setQueueStrategy("ready")}
                  className={`bbgo-chip ${queueStrategy === "ready" ? "is-active" : ""}`}
                >
                  {t(msgs.queueReady)}
                </button>
              </div>
            )}
            <div className="flex gap-2">
              <input
                value={dispatchTitle}
                onChange={(e) => setDispatchTitle(e.target.value)}
                placeholder={t(msgs.dispatchTitlePlaceholder)}
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              />
              <button type="submit" disabled={dispatching || !dispatchSpec.trim()} className="bbgo-chip">
                {t(msgs.dispatchCta)}
              </button>
            </div>
            {dispatchError && (
              <p className="text-xs" role="alert" data-testid="dispatch-error" style={{ color: "#fb7185" }}>
                {dispatchError}
              </p>
            )}
          </form>

          <div className="bbgo-botd-list mt-3" data-testid="panel-tasks">
            {taskActionError && (
              <p className="text-xs text-rose-300" role="alert">{taskActionError}</p>
            )}
            {tasks === null && <p className="bbgo-muted text-xs">…</p>}
            {tasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noTasks)}</p>}
            {activeTask && (
              <p className="text-[10px] font-bold uppercase tracking-wider text-cyan-300/90">{t(msgs.sectionActive)}</p>
            )}
            {activeTask && (
              <TaskCardItem
                task={activeTask}
                allTasks={allBotTasks}
                busy={busyTaskId === activeTask.taskId}
                onJumpToChat={jumpToTaskInChat}
                onRetry={handleRetryTask}
                onForceDispatch={handleForceDispatchTask}
                onSaveEdit={handleSaveTaskEdit}
                onToggleChecklist={handleToggleTaskChecklist}
                onAddChecklist={handleAddTaskChecklist}
                onRemoveChecklist={handleRemoveTaskChecklist}
                onCancel={handleCancelTask}
              />
            )}
            {queuedTasks.length > 0 && (
              <p className="mt-1 text-[10px] font-bold uppercase tracking-wider text-amber-300/90">
                {t(msgs.sectionQueued, { n: queuedTasks.length })}
              </p>
            )}
            {queuedTasks.map((task) => (
              <TaskCardItem
                key={task.taskId}
                task={task}
                allTasks={allBotTasks}
                busy={busyTaskId === task.taskId}
                onJumpToChat={jumpToTaskInChat}
                onRetry={handleRetryTask}
                onForceDispatch={handleForceDispatchTask}
                onSaveEdit={handleSaveTaskEdit}
                onToggleChecklist={handleToggleTaskChecklist}
                onAddChecklist={handleAddTaskChecklist}
                onRemoveChecklist={handleRemoveTaskChecklist}
                onCancel={handleCancelTask}
              />
            ))}
            {doneTasks.length > 0 && (
              <p className="mt-1 text-[10px] font-bold uppercase tracking-wider bbgo-muted">
                {t(msgs.sectionHistory, { n: doneTasks.length })}
              </p>
            )}
            {doneTasks.map((task) => (
              <TaskCardItem
                key={task.taskId}
                task={task}
                allTasks={allBotTasks}
                busy={busyTaskId === task.taskId}
                onJumpToChat={jumpToTaskInChat}
                onRetry={handleRetryTask}
                onForceDispatch={handleForceDispatchTask}
                onSaveEdit={handleSaveTaskEdit}
                onToggleChecklist={handleToggleTaskChecklist}
                onAddChecklist={handleAddTaskChecklist}
                onRemoveChecklist={handleRemoveTaskChecklist}
                onCancel={handleCancelTask}
              />
            ))}
          </div>
        </>
      ) : bound && isTerminal ? (
        <>
          <h3 className="mt-2 text-xs font-semibold bbgo-muted">{t(msgs.transcript)}</h3>
          <p className="mt-1 text-[11px] text-amber-200/90" data-testid="terminal-live-warning">
            {terminalReadOnly ? t(msgs.terminalReadOnlyFallback) : t(msgs.terminalLiveWarn)}
          </p>
          {timelineMsgs.length === 0 && allRoomGateCount === 0 ? (
            live?.lastAssistantMessage ? (
              <div className="bbgo-card-row mt-2 min-h-0 flex-1 overflow-auto px-2 py-1.5 text-sm">
                <span className="mr-2 font-mono text-xs text-hud-amber">{bot.name}</span>
                <div className="bbgo-text"><MarkdownText text={live.lastAssistantMessage} /></div>
              </div>
            ) : (
              <p className="mt-2 flex-1 text-sm bbgo-muted">{t(msgs.empty)}</p>
            )
          ) : (
            <ul
              ref={listRef}
              className="bbgo-chat-list mt-2 flex min-h-0 flex-1 flex-col gap-2 overflow-auto text-sm"
              onScroll={(e) => handleListScroll(e.currentTarget)}
            >
              {timelineMsgs.length === 0 && live?.lastAssistantMessage && (
                <li className="bbgo-card-row px-2 py-1.5 text-sm">
                  <span className="mr-2 font-mono text-xs text-hud-amber">{bot.name}</span>
                  <div className="bbgo-text"><MarkdownText text={live.lastAssistantMessage} /></div>
                </li>
              )}
              {timelineMsgs.map((m, i) => {
                const key = chatChecklistKey(m, i);
                const effText = chatMsgChecks[key] ?? m.text;
                const effMsg = effText === m.text ? m : { ...m, text: effText };
                const hasMsgChecklist = extractMarkdownChecklist(effMsg.text).total > 0;
                const matchedGate = effMsg.kind === "gate" ? matchGateForMsg(effMsg.text, allRoomGatesList) : null;
                return (
                  <ChatMessage
                    key={i}
                    msg={effMsg}
                    botName={bot.name}
                    pendingGate={matchedGate}
                    gateSent={matchedGate ? sentGateIds?.has(matchedGate.gateId) : false}
                    gateDelivery={matchedGate ? gateDeliveries?.[matchedGate.gateId] ?? null : null}
                    onForwardToTeam={onForwardToTeam ? (item) => onForwardToTeam(formatAiMessageForTeam(item, bot.name)) : undefined}
                    onForwardGateToBa={onForwardGateToBa}
                    onToggleChecklist={
                      hasMsgChecklist
                        ? (itemIdx) => handleToggleChatMsgChecklist(m, i, itemIdx)
                        : undefined
                    }
                    checklistTestIdPrefix={`chat-msg-${i}`}
                    onResolveGate={
                      matchedGate && onResolveGate
                        ? (resolution, note) => {
                            void onResolveGate(matchedGate, resolution, note);
                          }
                        : undefined
                    }
                  />
                );
              })}
              {allRoomGateCount > 0 && (
                <li className="list-none">
                  <ChatRoomGates
                    gates={gates}
                    unassignedGates={unassignedGates}
                    sentIds={sentGateIds}
                    gateDeliveries={gateDeliveries}
                    onResolveGate={onResolveGate}
                    onOpenTicket={onOpenTicket}
                    onForwardToBa={onForwardGateToBa}
                  />
                </li>
              )}
            </ul>
          )}
          {pendingTerminalConfirm && (
            <div
              className="mt-2 rounded-lg border border-rose-400/45 bg-rose-500/12 p-2.5 text-xs"
              data-testid="terminal-confirm-box"
              role="alert"
            >
              <p className="font-semibold text-rose-200">{t(msgs.terminalConfirmTitle)}</p>
              <p className="mt-0.5 text-rose-100/90">{terminalRiskLabel(pendingTerminalConfirm.code)}</p>
              <code className="mt-1.5 block overflow-x-auto rounded bg-black/40 px-2 py-1 font-mono text-[11px] text-rose-100">
                {pendingTerminalConfirm.command}
              </code>
              <div className="mt-2 flex items-center gap-2">
                <button
                  type="button"
                  disabled={sending}
                  onClick={() => void sendDirectMessage(pendingTerminalConfirm.command, true)}
                  className="bbgo-gates-btn"
                  data-testid="terminal-confirm-send"
                >
                  {t(msgs.terminalConfirmSend)}
                </button>
                <button
                  type="button"
                  onClick={() => setPendingTerminalConfirm(null)}
                  className="bbgo-task-mini-btn"
                  data-testid="terminal-confirm-cancel"
                >
                  {t(msgs.terminalConfirmCancel)}
                </button>
              </div>
            </div>
          )}
          <form onSubmit={onSubmit} className="mt-2 flex flex-col gap-1.5">
            {quotedContext && (
              <div
                data-testid="ai-quoted-context"
                className="flex items-start justify-between gap-2 rounded-lg border border-sky-400/35 bg-sky-500/10 px-2.5 py-1.5 text-[11px]"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="text-[10px] font-semibold text-sky-200">{t(msgs.quotedLabel)}</div>
                  <p className="line-clamp-2 whitespace-pre-wrap text-[11px] leading-snug text-slate-200">
                    {quotedContext}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid="ai-quoted-insert"
                    onClick={() => {
                      setDraft(draft.trim() ? `${quotedContext}\n\n${draft}` : quotedContext);
                      setQuotedContext(null);
                      requestAnimationFrame(() => chatInputRef.current?.focus());
                    }}
                    className="rounded border border-white/12 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-white/10 hover:text-white whitespace-nowrap"
                  >
                    {t(msgs.quotedInsert)}
                  </button>
                  <button
                    type="button"
                    data-testid="ai-quoted-clear"
                    aria-label={t(msgs.quotedClear)}
                    title={t(msgs.quotedClear)}
                    onClick={() => setQuotedContext(null)}
                    className="rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                  >
                    {"×"}
                  </button>
                </div>
              </div>
            )}
            <div className="flex items-end gap-2">
              <textarea
                ref={chatInputRef}
                rows={Math.min(5, Math.max(1, draft.split("\n").length, draft.length > 80 ? 2 : 1))}
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value);
                  if (pendingTerminalConfirm) setPendingTerminalConfirm(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    e.currentTarget.form?.requestSubmit();
                  }
                }}
                disabled={terminalReadOnly}
                placeholder={t(msgs.terminalInputPh)}
                className="min-w-0 max-h-32 flex-1 resize-none rounded-lg border border-amber-400/25 bg-white/5 px-3 py-1.5 font-mono text-xs leading-relaxed bbgo-text outline-none focus:border-amber-300/60 disabled:opacity-50"
                data-testid="terminal-input"
              />
              <button
                type="submit"
                disabled={terminalReadOnly || sending || (!draft.trim() && !quotedContext)}
                className="bbgo-chip whitespace-nowrap shrink-0"
                data-testid="terminal-send-btn"
              >
                {t(msgs.terminalSend)}
              </button>
            </div>
          </form>
        </>
      ) : bound ? (
        <>
          {/* Pinned Now-Running + Queue Context Strip */}
          {sessionTasks.length > 0 && (() => {
            const activeProgress = activeTask ? computeTaskSubtaskProgress(activeTask, allBotTasks) : null;
            const activeChecklist = activeTask ? parseMarkdownChecklistItems(activeTask.spec) : [];
            return (
              <div className="bbgo-task-strip mt-2" data-testid="chat-task-strip">
                <div className="flex items-center gap-2">
                  <span className={`bbgo-task-strip-dot ${activeTask ? "is-live" : "is-idle"}`} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate text-xs font-semibold bbgo-text">
                        {activeTask ? activeTask.title : t(msgs.noActiveTask)}
                      </span>
                      {activeElapsed && (
                        <span className={`font-mono text-[10px] tabular-nums ${isActiveStalled ? "text-rose-300" : "text-cyan-300"}`}>
                          {activeElapsed}{isActiveStalled ? " · stall" : ""}
                        </span>
                      )}
                    </div>
                  </div>
                  {activeProgress && (
                    <TaskProgressBar
                      completed={activeProgress.completed}
                      total={activeProgress.total}
                      percent={activeProgress.percent}
                      hasFailure={activeProgress.hasFailure}
                      compact
                      testId="chat-active-task-progress"
                    />
                  )}
                  {activeTask && (
                    <button
                      type="button"
                      onClick={() => setActiveSubtasksOpen((prev) => !prev)}
                      className={`bbgo-task-queue-btn ${activeSubtasksOpen ? "is-open" : ""}`}
                      data-testid="chat-active-subtasks-toggle"
                    >
                      {t(msgs.activeSubtasksToggle)}
                      {activeChecklist.length > 0
                        ? ` (${activeChecklist.filter((i) => i.checked).length}/${activeChecklist.length})`
                        : ""}
                    </button>
                  )}
                  {queuedTasks.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setQueueOpen((prev) => !prev)}
                      className={`bbgo-task-queue-btn ${queueOpen ? "is-open" : ""}`}
                      data-testid="chat-queue-toggle"
                    >
                      {t(msgs.queueToggle, { n: queuedTasks.length })} {queueOpen ? "▴" : "▾"}
                    </button>
                  )}
                </div>
                {activeTask && activeSubtasksOpen && (
                  <div
                    className="mt-2 space-y-1.5 rounded-md border border-white/10 bg-black/25 p-2"
                    data-testid="chat-active-subtasks-drawer"
                  >
                    {activeProgress && (
                      <div className="flex items-center justify-between gap-2 pb-1">
                        <span className="truncate text-[10.5px] font-medium text-slate-300">
                          {activeTask.title}
                        </span>
                        <TaskProgressBar
                          completed={activeProgress.completed}
                          total={activeProgress.total}
                          percent={activeProgress.percent}
                          hasFailure={activeProgress.hasFailure}
                          testId="chat-active-subtasks-drawer-progress"
                        />
                      </div>
                    )}
                    {activeChecklist.length > 0 && (
                      <div className="space-y-1">
                        {activeChecklist.map((item) => (
                          <div
                            key={item.index}
                            className="flex items-center justify-between gap-1.5 rounded px-1 py-0.5 text-[11px] hover:bg-white/[0.05]"
                          >
                            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5">
                              <input
                                type="checkbox"
                                checked={item.checked}
                                onChange={() => handleToggleTaskChecklist(activeTask, item.index)}
                                data-testid={`chat-active-subtask-check-${item.index}`}
                                className="h-3.5 w-3.5 shrink-0 cursor-pointer accent-sky-400"
                              />
                              <span className={item.checked ? "text-slate-500 line-through" : "text-slate-200"}>
                                {item.text}
                              </span>
                            </label>
                            <button
                              type="button"
                              aria-label={t(msgs.subtaskDeleteAria)}
                              onClick={() => handleRemoveTaskChecklist(activeTask, item.index)}
                              data-testid={`chat-active-subtask-del-${item.index}`}
                              className="shrink-0 rounded px-1 text-[11px] text-slate-500 hover:bg-rose-500/20 hover:text-rose-200"
                            >
                              {"×"}
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        const clean = activeSubtaskDraft.trim();
                        if (!clean) return;
                        handleAddTaskChecklist(activeTask, clean);
                        setActiveSubtaskDraft("");
                      }}
                      className="flex items-center gap-1.5"
                    >
                      <input
                        value={activeSubtaskDraft}
                        onChange={(e) => setActiveSubtaskDraft(e.target.value)}
                        placeholder={t(msgs.subtaskInputPh)}
                        data-testid="chat-active-subtask-input"
                        className="min-w-0 flex-1 rounded border border-white/15 bg-black/30 px-2 py-0.5 text-[11px] text-slate-100 outline-none focus:border-sky-400/60"
                      />
                      <button
                        type="submit"
                        disabled={!activeSubtaskDraft.trim()}
                        data-testid="chat-active-subtask-save"
                        className="bbgo-task-mini-btn is-accent"
                      >
                        {t(msgs.subtaskSaveBtn)}
                      </button>
                    </form>
                  </div>
                )}
                {queueOpen && queuedTasks.length > 0 && (
                <div className="bbgo-task-queue-drawer mt-2 space-y-1.5" data-testid="chat-queue-drawer">
                  {taskActionError && (
                    <p className="text-[11px] text-rose-300" role="alert">{taskActionError}</p>
                  )}
                  {queuedTasks.map((qt) => {
                    const isEditing = editingQueueTaskId === qt.taskId;
                    const isBusy = busyTaskId === qt.taskId;
                    return (
                      <div key={qt.taskId} className="bbgo-task-queue-row" data-testid={`queue-row-${qt.taskId}`}>
                        {isEditing ? (
                          <form
                            className="flex flex-col gap-1.5"
                            onSubmit={(e) => {
                              e.preventDefault();
                              void handleSaveTaskEdit(qt.taskId, {
                                title: queueEditTitle.trim() || undefined,
                                spec: queueEditSpec.trim() || undefined,
                              });
                            }}
                          >
                            <input
                              value={queueEditTitle}
                              onChange={(e) => setQueueEditTitle(e.target.value)}
                              placeholder={t(msgs.taskTitlePh)}
                              className="w-full rounded border border-white/15 bg-white/5 px-2 py-1 text-xs bbgo-text"
                            />
                            <textarea
                              value={queueEditSpec}
                              onChange={(e) => setQueueEditSpec(e.target.value)}
                              placeholder={t(msgs.taskSpecEditPh)}
                              rows={2}
                              className="w-full rounded border border-white/15 bg-white/5 px-2 py-1 text-xs bbgo-text"
                            />
                            <div className="flex justify-end gap-1.5">
                              <button
                                type="button"
                                onClick={() => setEditingQueueTaskId(null)}
                                className="bbgo-task-mini-btn"
                              >
                                {t(msgs.taskCancel)}
                              </button>
                              <button
                                type="submit"
                                disabled={isBusy}
                                className="bbgo-task-mini-btn is-accent"
                              >
                                {t(msgs.taskSave)}
                              </button>
                            </div>
                          </form>
                        ) : (
                          <>
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => jumpToTaskInChat(qt)}
                                className="flex min-w-0 flex-1 items-center gap-1.5 text-left hover:opacity-90"
                                title={t(msgs.taskJumpChat)}
                              >
                                <span className={`bbgo-task-pill st-${qt.status}`}>{qt.status}</span>
                                <span className="truncate text-xs font-medium bbgo-text">{qt.title}</span>
                              </button>
                              <div className="flex shrink-0 items-center gap-1">
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => void handleForceDispatchTask(qt)}
                                  className="bbgo-task-mini-btn is-accent"
                                  data-testid={`queue-dispatch-${qt.taskId}`}
                                >
                                  {t(msgs.taskDispatchNow)}
                                </button>
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => {
                                    setEditingQueueTaskId(qt.taskId);
                                    setQueueEditTitle(qt.title);
                                    setQueueEditSpec(qt.spec || "");
                                  }}
                                  className="bbgo-task-mini-btn"
                                  data-testid={`queue-edit-${qt.taskId}`}
                                >
                                  {t(msgs.taskEdit)}
                                </button>
                                <button
                                  type="button"
                                  disabled={isBusy}
                                  onClick={() => void handleCancelTask(qt)}
                                  className="bbgo-task-mini-btn is-danger"
                                  data-testid={`queue-cancel-${qt.taskId}`}
                                >
                                  {t(msgs.taskCancel)}
                                </button>
                              </div>
                            </div>
                            {qt.depTitles && qt.depTitles.length > 0 && (
                              <p className="mt-0.5 truncate text-[10.5px] bbgo-muted">
                                {t(msgs.taskDeps)}: {qt.depTitles.join(" → ")}
                              </p>
                            )}
                          </>
                        )}
                      </div>
                    );
                  })}
                  <button
                    type="button"
                    onClick={() => {
                      setQueueOpen(false);
                      setTab("tasks");
                    }}
                    className="text-[11px] font-medium text-cyan-300 hover:underline"
                  >
                    {t(msgs.openTasksTab)}
                  </button>
                </div>
              )}
              </div>
            );
          })()}

          {(!panelMode || activeTask || focusedTask) && (
            <div className={`${panelMode ? "mt-1.5" : "mt-2.5"} flex flex-wrap items-center justify-between gap-2`}>
              {!panelMode && (
                <h3 className="text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
              )}
              {(activeTask || focusedTask) && (
                <div className="flex flex-wrap items-center gap-1" data-testid="chat-scope-filter">
                  <button
                    type="button"
                    onClick={() => {
                      setFocusedTaskId(null);
                      setChatScope("all");
                    }}
                    className={`bbgo-chip ${!focusedTask && chatScope === "all" ? "is-active" : ""}`}
                  >
                    {t(msgs.scopeAll)}
                  </button>
                  {activeTask && (
                    <button
                      type="button"
                      onClick={() => {
                        setFocusedTaskId(null);
                        setChatScope("active");
                      }}
                      className={`bbgo-chip ${!focusedTask && chatScope === "active" ? "is-active" : ""}`}
                    >
                      {t(msgs.scopeActive)}
                    </button>
                  )}
                  {focusedTask && (
                    <button
                      type="button"
                      onClick={() => setFocusedTaskId(null)}
                      className="bbgo-chip is-active max-w-[160px] truncate"
                      data-testid="scope-focused-task"
                      title={focusedTask.title}
                    >
                      {t(msgs.scopeFocused, { title: focusedTask.title })} ×
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {timelineMsgs.length === 0 && allRoomGateCount === 0 ? (
            <p className="mt-2 text-sm bbgo-muted">{t(msgs.empty)}</p>
          ) : (
            <ul
              ref={listRef}
              className="bbgo-chat-list mt-2 flex flex-col gap-2 overflow-auto text-sm"
              onScroll={(e) => handleListScroll(e.currentTarget)}
            >
              {timelineMsgs.map((m, i) => {
                const key = chatChecklistKey(m, i);
                const effText = chatMsgChecks[key] ?? m.text;
                const effMsg = effText === m.text ? m : { ...m, text: effText };
                const hasMsgChecklist = extractMarkdownChecklist(effMsg.text).total > 0;
                const matchedGate = effMsg.kind === "gate" ? matchGateForMsg(effMsg.text, allRoomGatesList) : null;
                return (
                  <ChatMessage
                    key={i}
                    msg={effMsg}
                    botName={bot.name}
                    pendingGate={matchedGate}
                    gateSent={matchedGate ? sentGateIds?.has(matchedGate.gateId) : false}
                    gateDelivery={matchedGate ? gateDeliveries?.[matchedGate.gateId] ?? null : null}
                    isTaskFocused={Boolean(effMsg.task && focusedTaskId === effMsg.task.taskId)}
                    onFocusTask={(taskId) => {
                      pinned.current = false;
                      setFocusedTaskId((prev) => (prev === taskId ? null : taskId));
                    }}
                    onRetryTask={(taskId) => {
                      const tk = sessionTasks.find((x) => x.taskId === taskId);
                      if (tk) void handleRetryTask(tk);
                    }}
                    onForwardToTeam={onForwardToTeam ? (item) => onForwardToTeam(formatAiMessageForTeam(item, bot.name)) : undefined}
                    onForwardGateToBa={onForwardGateToBa}
                    onToggleChecklist={
                      hasMsgChecklist
                        ? (itemIdx) => handleToggleChatMsgChecklist(m, i, itemIdx)
                        : undefined
                    }
                    checklistTestIdPrefix={`chat-msg-${i}`}
                    onResolveGate={
                      matchedGate && onResolveGate
                        ? (resolution, note) => {
                            void onResolveGate(matchedGate, resolution, note);
                          }
                        : undefined
                    }
                  />
                );
              })}
              {allRoomGateCount > 0 && (
                <li className="list-none">
                  <ChatRoomGates
                    gates={gates}
                    unassignedGates={unassignedGates}
                    sentIds={sentGateIds}
                    gateDeliveries={gateDeliveries}
                    onResolveGate={onResolveGate}
                    onOpenTicket={onOpenTicket}
                    onForwardToBa={onForwardGateToBa}
                  />
                </li>
              )}
            </ul>
          )}

          {waiting && (
            <p className="mt-2 flex items-center gap-2 text-sm bbgo-muted" data-testid="replying">
              <span className="bbgo-typing" aria-hidden><i /><i /><i /></span>
              {t(msgs.replying)}…
            </p>
          )}

          {/* Smart Composer: Chat trực tiếp hoặc /task xếp hàng vào DAG + Mẫu lệnh */}
          <form onSubmit={onSubmit} className="mt-3 flex flex-col gap-1.5">
            {presetsOpen && (
              <div className="bbgo-preset-popover flex flex-col gap-2" data-testid="composer-presets-popover">
                <div>
                  <p className="text-[10px] font-bold uppercase tracking-wider text-cyan-300/90">
                    {t(msgs.presetsBuiltin)}
                  </p>
                  <div className="mt-1 grid gap-1 sm:grid-cols-2">
                    {builtinPresets.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => applyPreset(p)}
                        className="bbgo-preset-item text-left"
                        data-testid={`preset-item-${p.id}`}
                      >
                        <span className="block truncate text-xs font-semibold text-white">{p.title}</span>
                        <span className="block truncate text-[10.5px] bbgo-muted">{p.spec}</span>
                      </button>
                    ))}
                  </div>
                </div>
                {customPresets.length > 0 && (
                  <div>
                    <p className="text-[10px] font-bold uppercase tracking-wider text-amber-300/90">
                      {t(msgs.presetsCustom)}
                    </p>
                    <div className="mt-1 flex flex-col gap-1">
                      {customPresets.map((p) => (
                        <div key={p.id} className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => applyPreset(p)}
                            className="bbgo-preset-item min-w-0 flex-1 text-left"
                            data-testid={`preset-item-${p.id}`}
                          >
                            <span className="block truncate text-xs font-semibold text-white">{p.title}</span>
                            <span className="block truncate text-[10.5px] bbgo-muted">{p.spec}</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteCustomPreset(p.id)}
                            aria-label={t(msgs.presetsDelete)}
                            title={t(msgs.presetsDelete)}
                            className="bbgo-task-mini-btn is-danger"
                          >
                            ×
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                {draft.trim() && (
                  <div className="flex items-center gap-1.5 border-t border-white/10 pt-2">
                    <input
                      value={savingPresetName}
                      onChange={(e) => setSavingPresetName(e.target.value)}
                      placeholder={t(msgs.presetsNamePh)}
                      className="min-w-0 flex-1 rounded border border-white/15 bg-black/30 px-2 py-1 text-xs bbgo-text"
                      data-testid="preset-name-input"
                    />
                    <button
                      type="button"
                      onClick={handleSaveCustomPreset}
                      className="bbgo-task-mini-btn is-accent"
                      data-testid="preset-save-btn"
                    >
                      {t(msgs.presetsSave)}
                    </button>
                  </div>
                )}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <button
                type="button"
                onClick={() => setComposerMode("chat")}
                className={`bbgo-chip ${composerMode === "chat" ? "is-active" : ""}`}
                data-testid="composer-mode-chat"
              >
                {t(msgs.modeChat)}
              </button>
              <button
                type="button"
                onClick={() => setComposerMode("task")}
                className={`bbgo-chip ${composerMode === "task" ? "is-active" : ""}`}
                data-testid="composer-mode-task"
              >
                {t(msgs.modeTask)}
              </button>
              <button
                type="button"
                onClick={() => setPresetsOpen((prev) => !prev)}
                className={`bbgo-chip ${presetsOpen ? "is-active" : ""}`}
                data-testid="composer-presets-toggle"
              >
                {t(msgs.presetsBtn)}
              </button>
              {composerMode === "task" && idleSiblingSession && (
                <button
                  type="button"
                  onClick={() => setRouteToIdle((v) => !v)}
                  className={`bbgo-chip ${routeToIdle ? "is-active" : ""}`}
                  data-testid="composer-route-idle"
                >
                  {routeToIdle
                    ? t(msgs.routeIdle, { id: idleSiblingSession.sessionId.slice(-6) })
                    : t(msgs.routeCurrent, { id: activeSessionId.slice(-6) })}
                </button>
              )}
              {composerMode === "task" && activeTask && !(routeToIdle && idleSiblingSession) && (
                <button
                  type="button"
                  onClick={() => setQueueStrategy((s) => (s === "after_active" ? "ready" : "after_active"))}
                  className="ml-auto text-[11px] text-amber-300 hover:underline"
                  title={t(msgs.queueHint)}
                >
                  {queueStrategy === "after_active" ? t(msgs.queueAfterShort) : t(msgs.queueReadyShort)}
                </button>
              )}
            </div>
            {dispatchError && composerMode === "task" && (
              <p className="text-xs text-rose-300" role="alert">{dispatchError}</p>
            )}
            {quotedContext && (
              <div
                data-testid="ai-quoted-context"
                className="flex items-start justify-between gap-2 rounded-lg border border-sky-400/35 bg-sky-500/10 px-2.5 py-1.5 text-[11px]"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="text-[10px] font-semibold text-sky-200">{t(msgs.quotedLabel)}</div>
                  <p className="line-clamp-2 whitespace-pre-wrap text-[11px] leading-snug text-slate-200">
                    {quotedContext}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid="ai-quoted-insert"
                    onClick={() => {
                      setDraft(draft.trim() ? `${quotedContext}\n\n${draft}` : quotedContext);
                      setQuotedContext(null);
                      requestAnimationFrame(() => chatInputRef.current?.focus());
                    }}
                    className="rounded border border-white/12 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-white/10 hover:text-white whitespace-nowrap"
                  >
                    {t(msgs.quotedInsert)}
                  </button>
                  <button
                    type="button"
                    data-testid="ai-quoted-clear"
                    aria-label={t(msgs.quotedClear)}
                    title={t(msgs.quotedClear)}
                    onClick={() => setQuotedContext(null)}
                    className="rounded px-1.5 py-0.5 text-xs text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                  >
                    {"×"}
                  </button>
                </div>
              </div>
            )}
            <div className="flex items-end gap-2">
              <textarea
                ref={chatInputRef}
                rows={Math.min(5, Math.max(1, draft.split("\n").length, draft.length > 80 ? 2 : 1))}
                value={draft}
                onChange={(e) => {
                  const val = e.target.value;
                  if (val.startsWith("/task ") && composerMode === "chat") {
                    setComposerMode("task");
                    setDraft(val.slice(6));
                    return;
                  }
                  setDraft(val);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    e.currentTarget.form?.requestSubmit();
                  }
                }}
                placeholder={
                  composerMode === "task"
                    ? t(msgs.taskSpecPh)
                    : t(msgs.chatHere)
                }
                className="min-w-0 max-h-32 flex-1 resize-none rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 text-sm leading-relaxed bbgo-text outline-none focus:border-sky-400/50"
                data-testid="chat-input"
              />
              <button
                type="submit"
                disabled={sending || dispatching || (!draft.trim() && !quotedContext)}
                className="bbgo-chip whitespace-nowrap shrink-0"
                data-testid="chat-send-btn"
              >
                {composerMode === "task" ? t(msgs.dispatchCta) : t(msgs.send)}
              </button>
            </div>
          </form>
        </>
      ) : (
        <>
          <h3 className="mt-3 text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
          <p className="mt-2 text-sm bbgo-muted">{t(msgs.chatSoon)}</p>
          {allRoomGateCount > 0 && (
            <ul className="bbgo-chat-list mt-2 flex flex-col gap-2 overflow-auto text-sm">
              <li className="list-none">
                <ChatRoomGates
                  gates={gates}
                  unassignedGates={unassignedGates}
                  sentIds={sentGateIds}
                  gateDeliveries={gateDeliveries}
                  onResolveGate={onResolveGate}
                  onOpenTicket={onOpenTicket}
                />
              </li>
            </ul>
          )}
        </>
      )}
    </aside>
  );
}

function TaskCardItem({
  task,
  allTasks,
  busy,
  onJumpToChat,
  onRetry,
  onForceDispatch,
  onSaveEdit,
  onToggleChecklist,
  onAddChecklist,
  onRemoveChecklist,
  onCancel,
}: {
  task: BotTask;
  allTasks?: BotTask[];
  busy: boolean;
  onJumpToChat: (task: BotTask) => void;
  onRetry: (task: BotTask) => Promise<void>;
  onForceDispatch: (task: BotTask) => Promise<void>;
  onSaveEdit: (taskId: string, patch: { title?: string; spec?: string }) => Promise<void>;
  onToggleChecklist?: (task: BotTask, index: number) => void;
  onAddChecklist?: (task: BotTask, label: string) => void;
  onRemoveChecklist?: (task: BotTask, index: number) => void;
  onCancel: (task: BotTask) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [editTitle, setEditTitle] = useState(task.title);
  const [editSpec, setEditSpec] = useState(task.spec || "");
  const [addingSubtask, setAddingSubtask] = useState(false);
  const [subtaskDraft, setSubtaskDraft] = useState("");
  const isActive = ACTIVE_TASK_STATUSES.has(task.status);
  const isQueued = QUEUED_TASK_STATUSES.has(task.status);
  const isFailed = task.status === "failed";
  const checklistItems = useMemo(() => parseMarkdownChecklistItems(task.spec), [task.spec]);
  const summarySpec = useMemo(() => extractNonChecklistSummary(task.spec), [task.spec]);
  const subtaskProgress = useMemo(() => computeTaskSubtaskProgress(task, allTasks), [allTasks, task]);

  const handleSubmitSubtask = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = subtaskDraft.trim();
    if (!clean) return;
    onAddChecklist?.(task, clean);
    setSubtaskDraft("");
    setAddingSubtask(false);
  };

  return (
    <div className="bbgo-botd-task" data-status={task.status} data-testid={`task-card-${task.taskId}`}>
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => onJumpToChat(task)}
          className="flex min-w-0 flex-1 items-center gap-2 text-left hover:opacity-90"
          title={t(msgs.taskJumpChat)}
          data-testid={`task-jump-${task.taskId}`}
        >
          <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
          <span className="bbgo-text truncate text-xs font-semibold">{task.title}</span>
        </button>
        {subtaskProgress && (
          <TaskProgressBar
            completed={subtaskProgress.completed}
            total={subtaskProgress.total}
            percent={subtaskProgress.percent}
            hasFailure={subtaskProgress.hasFailure}
            compact
            testId={`task-progress-${task.taskId}`}
          />
        )}
      </div>
      {editing ? (
        <form
          className="mt-2 flex flex-col gap-1.5"
          onSubmit={(e) => {
            e.preventDefault();
            void onSaveEdit(task.taskId, {
              title: editTitle.trim() || undefined,
              spec: editSpec.trim() || undefined,
            }).then(() => setEditing(false));
          }}
        >
          <input
            value={editTitle}
            onChange={(e) => setEditTitle(e.target.value)}
            placeholder={t(msgs.taskTitlePh)}
            className="w-full rounded border border-white/15 bg-white/5 px-2 py-1 text-xs bbgo-text"
          />
          <textarea
            value={editSpec}
            onChange={(e) => setEditSpec(e.target.value)}
            placeholder={t(msgs.taskSpecEditPh)}
            rows={2}
            className="w-full rounded border border-white/15 bg-white/5 px-2 py-1 text-xs bbgo-text"
          />
          <div className="flex justify-end gap-1.5">
            <button type="button" onClick={() => setEditing(false)} className="bbgo-task-mini-btn">
              {t(msgs.taskCancel)}
            </button>
            <button type="submit" disabled={busy} className="bbgo-task-mini-btn is-accent">
              {t(msgs.taskSave)}
            </button>
          </div>
        </form>
      ) : (
        <>
          {summarySpec && summarySpec !== task.title && (
            <p className="bbgo-muted mt-1 text-xs">
              {summarySpec.length > 200 ? `${summarySpec.slice(0, 200)}…` : summarySpec}
            </p>
          )}
          {checklistItems.length > 0 && (
            <div className="mt-1.5 space-y-1 rounded-md border border-white/10 bg-black/20 p-1.5" data-testid={`task-subtasks-${task.taskId}`}>
              {checklistItems.map((item) => (
                <div
                  key={item.index}
                  className="flex items-center justify-between gap-1.5 rounded px-1 py-0.5 text-[11px] hover:bg-white/[0.05]"
                >
                  <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={item.checked}
                      onChange={() => onToggleChecklist?.(task, item.index)}
                      data-testid={`task-subtask-check-${task.taskId}-${item.index}`}
                      className="h-3.5 w-3.5 shrink-0 cursor-pointer accent-sky-400"
                    />
                    <span className={item.checked ? "text-slate-500 line-through" : "text-slate-200"}>
                      {item.text}
                    </span>
                  </label>
                  {onRemoveChecklist && (
                    <button
                      type="button"
                      aria-label={t(msgs.subtaskDeleteAria)}
                      onClick={() => onRemoveChecklist(task, item.index)}
                      data-testid={`task-subtask-del-${task.taskId}-${item.index}`}
                      className="shrink-0 rounded px-1 text-[11px] text-slate-500 hover:bg-rose-500/20 hover:text-rose-200"
                    >
                      {"×"}
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
          {addingSubtask && (
            <form onSubmit={handleSubmitSubtask} className="mt-1.5 flex items-center gap-1">
              <input
                value={subtaskDraft}
                onChange={(e) => setSubtaskDraft(e.target.value)}
                placeholder={t(msgs.subtaskInputPh)}
                data-testid={`task-subtask-input-${task.taskId}`}
                className="min-w-0 flex-1 rounded border border-white/15 bg-black/30 px-2 py-0.5 text-[11px] text-slate-100 outline-none focus:border-sky-400/60"
              />
              <button
                type="submit"
                disabled={!subtaskDraft.trim()}
                data-testid={`task-subtask-save-${task.taskId}`}
                className="bbgo-task-mini-btn is-accent"
              >
                {t(msgs.subtaskSaveBtn)}
              </button>
              <button
                type="button"
                onClick={() => {
                  setAddingSubtask(false);
                  setSubtaskDraft("");
                }}
                className="bbgo-task-mini-btn"
              >
                {"×"}
              </button>
            </form>
          )}
          {task.depTitles && task.depTitles.length > 0 && (
            <p className="bbgo-muted mt-1 text-xs">
              {t(msgs.taskDeps)}: {task.depTitles.join(" → ")}
            </p>
          )}
          {task.requestedBy && (
            <p className="bbgo-muted mt-1 text-xs">
              {t(msgs.taskRequestedBy)}: {task.requestedBy}
            </p>
          )}
          {(task.createdAt || task.dispatchedAt || task.completedAt) && (
            <p className="bbgo-muted mt-1 text-xs font-mono">
              {[
                task.createdAt ? `${t(msgs.tsCreated)} ${task.createdAt.slice(0, 16).replace("T", " ")}` : null,
                task.dispatchedAt ? `${t(msgs.tsDispatched)} ${task.dispatchedAt.slice(5, 16).replace("T", " ")}` : null,
                task.completedAt ? `${t(msgs.tsDone)} ${task.completedAt.slice(5, 16).replace("T", " ")}` : null,
              ].filter(Boolean).join(" · ")}
            </p>
          )}
          {(task.lastFailure || task.result) && (
            <p className="bbgo-muted mt-1 text-xs">
              {t(msgs.taskResult)}: {task.lastFailure || task.result}
            </p>
          )}
          <div className="bbgo-task-actions mt-1.5 flex flex-wrap items-center gap-1.5">
            {onAddChecklist && !addingSubtask && (
              <button
                type="button"
                onClick={() => setAddingSubtask(true)}
                data-testid={`task-subtask-add-btn-${task.taskId}`}
                className="bbgo-task-mini-btn"
              >
                {t(msgs.subtaskAddBtn)}
              </button>
            )}
            {isFailed && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void onRetry(task)}
                className="bbgo-task-mini-btn is-accent"
                data-testid={`task-retry-${task.taskId}`}
              >
                {t(msgs.taskRetry)}
              </button>
            )}
            {isQueued && (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void onForceDispatch(task)}
                  className="bbgo-task-mini-btn is-accent"
                  data-testid={`task-dispatch-${task.taskId}`}
                >
                  {t(msgs.taskDispatchNow)}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setEditTitle(task.title);
                    setEditSpec(task.spec || "");
                    setEditing(true);
                  }}
                  className="bbgo-task-mini-btn"
                  data-testid={`task-edit-${task.taskId}`}
                >
                  {t(msgs.taskEdit)}
                </button>
              </>
            )}
            {(isQueued || isActive) && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void onCancel(task)}
                className="bbgo-task-mini-btn is-danger"
                data-testid={`task-cancel-${task.taskId}`}
              >
                {t(msgs.taskCancel)}
              </button>
            )}
            <button
              type="button"
              onClick={() => onJumpToChat(task)}
              className="bbgo-task-mini-btn ml-auto"
            >
              {t(msgs.taskJumpChat)}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function ChatRoomGates({
  gates,
  unassignedGates,
  sentIds,
  gateDeliveries,
  onResolveGate,
  onOpenTicket,
  onForwardToBa,
}: {
  gates: PendingGate[];
  unassignedGates: PendingGate[];
  sentIds?: Set<string>;
  gateDeliveries?: Record<string, GateDeliveryState>;
  onResolveGate?: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onOpenTicket?: (ticketId: string) => void;
  onForwardToBa?: (gate: PendingGate) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [pendingConfirm, setPendingConfirm] = useState<{ gate: PendingGate; resolution: string } | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const allRoomGates = useMemo(
    () => [
      ...gates.map((g) => ({ gate: g, unassigned: false })),
      ...unassignedGates.map((g) => ({ gate: g, unassigned: true })),
    ],
    [gates, unassignedGates],
  );

  const hasWaitingRelay = allRoomGates.some(({ gate }) => {
    const d = gateDeliveries?.[gate.gateId];
    return Boolean(sentIds?.has(gate.gateId) && d?.mode === "relayed" && nowMs - d.sentAt <= 15_000);
  });

  useEffect(() => {
    if (!hasWaitingRelay) return undefined;
    const iv = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(iv);
  }, [hasWaitingRelay]);

  if (allRoomGates.length === 0) return null;

  const submitResolution = async (gate: PendingGate, resolution: string, note?: string) => {
    if (!onResolveGate) return;
    setError(null);
    try {
      await onResolveGate(gate, resolution, note);
      setPendingConfirm(null);
      setNowMs(Date.now());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      throw e;
    }
  };

  return (
    <div
      className="flex flex-col gap-2 rounded-xl border border-rose-400/40 bg-rose-500/12 p-3 shadow-sm"
      data-testid="chat-room-gates"
      role="list"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-rose-300" data-testid="gates-count">
          {gates.length > 0 ? `${t(msgs.gatesTitle)} (${allRoomGates.length})` : `${t(msgs.gatesUnassigned)} (${allRoomGates.length})`}
        </span>
      </div>
      {allRoomGates.map(({ gate, unassigned }) => {
        const delivery = gateDeliveries?.[gate.gateId];
        const isRelayed = delivery?.mode === "relayed";
        const canRetryRelay = Boolean(isRelayed && delivery && nowMs - delivery.sentAt > 15_000);
        const isSent = Boolean(sentIds?.has(gate.gateId));
        return (
          <div
            key={gate.gateId}
            role="listitem"
            className="flex flex-col gap-1.5 rounded-lg border border-rose-300/25 bg-black/25 px-2.5 py-2"
            data-testid={`chat-gate-card-${gate.gateId}`}
          >
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="bbgo-gates-tag">
                {gate.ticketId || gate.phase ? t(msgs.gateTagPhase) : t(msgs.gateTagTask)}
              </span>
              {unassigned && (
                <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[9.5px] font-semibold text-amber-200">
                  unassigned
                </span>
              )}
              {gate.ticketId && onOpenTicket && (
                <button
                  type="button"
                  className="bbgo-task-mini-btn font-mono tabular-nums"
                  onClick={() => onOpenTicket(gate.ticketId!)}
                  title={t(msgs.gateOpenTicket, { id: gate.ticketId })}
                  data-testid={`gate-ticket-${gate.gateId}`}
                >
                  {gate.ticketId}
                </button>
              )}
            </div>
            <p className="text-xs leading-snug text-rose-100">{gate.question}</p>
            <div className="flex flex-wrap items-center gap-1.5">
              {isSent ? (
                <>
                  <span className={`bbgo-gates-opt ${isRelayed ? "is-relayed" : ""}`}>
                    {isRelayed ? t(msgs.gateRelayedPending) : t(msgs.gateSent)}
                  </span>
                  {canRetryRelay && delivery && (
                    <button
                      type="button"
                      className="bbgo-gates-btn"
                      onClick={() => void submitResolution(gate, delivery.resolution)}
                    >
                      {t(msgs.gateRetryRelay)}
                    </button>
                  )}
                </>
              ) : gate.options.length > 0 ? (
                gate.options.slice(0, 4).map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    className="bbgo-gates-btn"
                    data-testid={`gate-btn-${gate.gateId}`}
                    onClick={() => setPendingConfirm({ gate, resolution: opt })}
                  >
                    {opt}
                  </button>
                ))
              ) : (
                <button
                  type="button"
                  className="bbgo-gates-btn"
                  data-testid={`gate-btn-${gate.gateId}`}
                  onClick={() => setPendingConfirm({ gate, resolution: "approve" })}
                >
                  {t(msgs.gateApprove)}
                </button>
              )}
              {onForwardToBa && (
                <button
                  type="button"
                  className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
                  data-testid={`chat-room-gate-ask-ba-${gate.gateId}`}
                  onClick={() => onForwardToBa(gate)}
                >
                  Hỏi BA
                </button>
              )}
            </div>
          </div>
        );
      })}
      {pendingConfirm && (
        <GateApproveModal
          gate={pendingConfirm.gate}
          resolution={pendingConfirm.resolution}
          onOpenTicket={onOpenTicket}
          onCancel={() => setPendingConfirm(null)}
          onConfirm={(gate, resolution, note) => submitResolution(gate, resolution, note)}
        />
      )}
      {error && <span className="bbgo-gates-error" role="alert">{error}</span>}
    </div>
  );
}
