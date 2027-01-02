// Copy người dùng đi qua defineMessages; các chữ còn lại là label dữ liệu/tooltip.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { auth } from "@/lib/firebase";
import { syncBotChatToFirestore } from "@/lib/workspaceFirestoreSync";
import {
  cancelTask,
  dispatchTask,
  fetchBotTasks,
  fetchChatHistory,
  fetchTicketBoard,
  forceDispatchTask,
  getChat,
  retryTask,
  sendChat,
  sendChatStream,
  triggerPeerReview,
  updateTask,
  type ChatInfo,
} from "@/lib/session";
import type { BotBubble, BotSession, BotTask, PendingGate } from "@/lib/companyTypes";
import { subscribeLiveEvents } from "@/lib/liveEvents";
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
import { pickIndependentReviewerBot } from "@/lib/taskAutoAssign";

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
  stopStream: { id: "shell.session.stop-stream", defaultMessage: "Dừng", description: "Nút dừng luồng stream phản hồi hiện tại" },
  retrySend: { id: "shell.session.retry-send", defaultMessage: "Thử lại", description: "Nút gửi lại tin nhắn vừa lỗi" },
  dismissRetry: { id: "shell.session.dismiss-retry", defaultMessage: "Bỏ qua", description: "Nút ẩn thanh gửi lại tin nhắn lỗi" },
  streamStopped: { id: "shell.session.stream-stopped", defaultMessage: "Đã dừng stream phản hồi.", description: "Thông báo hệ thống khi người dùng dừng stream" },
  slashPopupTitle: { id: "shell.session.slash-title", defaultMessage: "Lệnh nhanh Slash", description: "Tiêu đề menu lệnh slash" },
  slashHint: { id: "shell.session.slash-hint", defaultMessage: "Phím tắt: ↑/↓ chọn · Tab/Enter áp dụng · Esc đóng", description: "Gợi ý phím tắt menu slash" },
  slashParamHint: { id: "shell.session.slash-param-hint", defaultMessage: "Cú pháp: {syntax}", description: "Gợi ý tham số chi tiết của lệnh slash" },
  chipGate: { id: "shell.session.chip-gate", defaultMessage: "Duyệt Gate", description: "Chip duyệt gate nhanh" },
  chipRetry: { id: "shell.session.chip-retry", defaultMessage: "Thử lại task", description: "Chip thử lại task lỗi" },
  chipStatus: { id: "shell.session.chip-status", defaultMessage: "Xem tiến độ", description: "Chip kiểm tra trạng thái" },
  chipReview: { id: "shell.session.chip-review", defaultMessage: "Peer Review", description: "Chip peer review" },
  chipPlan: { id: "shell.session.chip-plan", defaultMessage: "Lập kế hoạch", description: "Chip lập kế hoạch" },
  mentionTitle: { id: "shell.session.mention-title", defaultMessage: "Chuyển giao cho bot", description: "Tiêu đề menu @mention bot" },
  mentionForwardPrompt: { id: "shell.session.mention-forward-prompt", defaultMessage: "[Handoff từ {bot}]: {body}", description: "Tiền tố ngữ cảnh gửi tới bot đích khi chuyển tiếp qua @mention" },
  mentionHandoff: { id: "shell.session.mention-handoff", defaultMessage: "Đã chuyển tiếp tới @{target}: \"{preview}\"", description: "Thông báo hệ thống khi chuyển tiếp hội thoại qua @mention" },
  mentionTaskHandoff: { id: "shell.session.mention-task-handoff", defaultMessage: "Đã giao task \"{title}\" tới @{target}.", description: "Thông báo hệ thống khi giao task tới bot khác qua @mention" },
  reviewStatusPassed: { id: "shell.session.review-status-passed", defaultMessage: "Đạt", description: "Nhãn kết quả Peer Review đạt chuẩn" },
  reviewStatusNeedsWork: { id: "shell.session.review-status-needs-work", defaultMessage: "Cần sửa", description: "Nhãn kết quả Peer Review cần chỉnh sửa" },
  slashGateNone: { id: "shell.session.slash-gate-none", defaultMessage: "Không có Gate nào đang chờ duyệt trong phiên này.", description: "Thông báo hệ thống khi gọi /gate nhưng không có gate đang chờ" },
  slashGateUsage: { id: "shell.session.slash-gate-usage", defaultMessage: "Cú pháp /gate không hợp lệ. Dùng: /gate [approve|reject|changes] [ghi chú]", description: "Thông báo nhắc cú pháp khi gọi /gate sai đối số" },
  slashRetryNone: { id: "shell.session.slash-retry-none", defaultMessage: "Không có task lỗi hoặc bị chặn nào để thử lại.", description: "Thông báo hệ thống khi gọi /retry nhưng không có task phù hợp" },
  slashCancelNone: { id: "shell.session.slash-cancel-none", defaultMessage: "Không có task nào đang chạy hoặc đang chờ để huỷ.", description: "Thông báo hệ thống khi gọi /cancel nhưng không có task phù hợp" },
  slashReviewNoTicket: { id: "shell.session.slash-review-no-ticket", defaultMessage: "Chưa có ticket nào gắn với phiên này để chạy Peer Review. Hãy truyền mã ticket: /review [ticketId] [phase].", description: "Thông báo khi gọi /review nhưng không tìm thấy ticket liên quan" },
  slashReviewDone: { id: "shell.session.slash-review-done", defaultMessage: "Peer Review ({reviewer}) · {ticketId} [{phase}]: {score}/100 ({status}) — {summary}", description: "Thông báo kết quả chạy Peer Review từ lệnh /review" },
  slashUnknown: { id: "shell.session.slash-unknown", defaultMessage: "Lệnh không được hỗ trợ: {cmd}. Gõ / để chọn lệnh hợp lệ.", description: "Thông báo khi người dùng nhập lệnh slash không tồn tại" },
  clearedTranscript: { id: "shell.session.cleared-transcript", defaultMessage: "Đã dọn sạch nhật ký chat phiên.", description: "Thông báo xoá chat" },
  drainingBadge: { id: "shell.session.draining-badge", defaultMessage: "Draining", description: "Nhãn báo bot đang tạm ngưng nhận task mới" },
});

export type SlashCommandItem = {
  cmd: string;
  syntax: string;
  label: string;
  desc: string;
  template: string;
};

export const SLASH_COMMANDS: SlashCommandItem[] = [
  {
    cmd: "/task",
    syntax: "/task <tiêu đề> | <spec>",
    label: "Giao task vào DAG",
    desc: "Xếp hàng task mới trực tiếp vào Orca DAG scheduler",
    template: "/task ",
  },
  {
    cmd: "/review",
    syntax: "/review [phase] [reviewer]",
    label: "Chạy Peer Review",
    desc: "Kích hoạt thẩm định chất lượng và invariants đa agent",
    template: "/review shape orca.reviewer",
  },
  {
    cmd: "/gate",
    syntax: "/gate [approve|reject|changes] [ghi chú]",
    label: "Duyệt Gate",
    desc: "Chấp thuận hoặc yêu cầu làm lại cho Gate đang chờ",
    template: "/gate approve ",
  },
  {
    cmd: "/status",
    syntax: "/status",
    label: "Trạng thái daemon",
    desc: "Xem sức khỏe daemon Orca, worker và tiến độ DAG",
    template: "/status",
  },
  {
    cmd: "/retry",
    syntax: "/retry [taskId]",
    label: "Thử lại task",
    desc: "Chạy lại task đang bị lỗi hoặc bị chặn",
    template: "/retry ",
  },
  {
    cmd: "/cancel",
    syntax: "/cancel [taskId]",
    label: "Huỷ task",
    desc: "Huỷ bỏ một task đang chờ hoặc đang chạy",
    template: "/cancel ",
  },
  {
    cmd: "/preset",
    syntax: "/preset [review|tests|plan|audit]",
    label: "Mẫu tác vụ nhanh",
    desc: "Điền mẫu yêu cầu kỹ thuật chuẩn hóa",
    template: "/preset ",
  },
  {
    cmd: "/clear",
    syntax: "/clear",
    label: "Xoá transcript",
    desc: "Dọn dẹp nhật ký chat cục bộ của phiên hiện tại",
    template: "/clear",
  },
];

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
  availableBots,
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
  availableBots?: BotBubble[];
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
  const lastPersistedSig = useRef<string>("");
  const pendingMe = useRef<{ text: string; startedAt: number } | null>(null);
  const lastServerMsgsRef = useRef<Array<{ who: string; text: string }>>([]);
  const clearedWatermarkRef = useRef<Map<string, { count: number; tailWho: string; tailText: string }>>(new Map());
  const streamAbortRef = useRef<AbortController | null>(null);
  const streamSeqRef = useRef(0);
  const activeSessionRef = useRef(activeSessionId);
  const sendingRef = useRef(false);
  const draftRef = useRef(draft);
  const streamGraceUntilRef = useRef(0);
  const prevStateRef = useRef<string | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const focusChatInput = useCallback(() => {
    requestAnimationFrame(() => chatInputRef.current?.focus());
  }, []);
  const applyClearFilter = useCallback(
    <T extends { who: string; text: string }>(sessionId: string, remote: T[]): T[] => {
      lastServerMsgsRef.current = remote.map((m) => ({ who: m.who, text: m.text }));
      const wm = clearedWatermarkRef.current.get(sessionId);
      if (!wm || wm.count <= 0) return remote;
      const startScan = Math.min(wm.count - 1, remote.length - 1);
      for (let i = startScan; i >= 0; i -= 1) {
        if (remote[i].who === wm.tailWho && remote[i].text === wm.tailText) {
          return remote.slice(i + 1);
        }
      }
      if (remote.length <= wm.count) return [];
      return remote.slice(wm.count);
    },
    [],
  );
  const [quotedContext, setQuotedContext] = useState<string | null>(null);
  const [slashIndex, setSlashIndex] = useState(0);
  const [slashDismissed, setSlashDismissed] = useState(false);
  const [mentionIndex, setMentionIndex] = useState(0);
  const [mentionDismissed, setMentionDismissed] = useState(false);
  const [gateModalGate, setGateModalGate] = useState<PendingGate | null>(null);
  const [failedSend, setFailedSend] = useState<{
    text: string;
    isTerminal: boolean;
    error: string;
  } | null>(null);
  const bound = bot.bound !== false;
  const isTerminal = (live?.kind ?? activeSession?.kind ?? bot.kind) === "terminal";

  const matchedParamCmd = useMemo(() => {
    if (isTerminal) return null;
    const trimmed = draft.trim();
    return SLASH_COMMANDS.find((c) => trimmed === c.cmd || trimmed.startsWith(`${c.cmd} `)) ?? null;
  }, [draft, isTerminal]);

  const slashFiltered = useMemo(() => {
    if (isTerminal || slashDismissed || !draft.startsWith("/") || draft.includes(" ") || draft.includes("\n")) {
      return [];
    }
    const q = draft.toLowerCase();
    return SLASH_COMMANDS.filter((c) => c.cmd.toLowerCase().startsWith(q));
  }, [draft, isTerminal, slashDismissed]);

  const mentionBots = useMemo(() => {
    const items: Array<{ id: string; sessionId: string; name: string; desc: string }> = [
      { id: bot.id, sessionId: activeSessionId, name: bot.name, desc: "Worker đang mở" },
    ];
    const seenKeys = new Set<string>([bot.name.toLowerCase(), bot.id.toLowerCase(), activeSessionId.toLowerCase()]);

    for (const s of sessions) {
      if (s.sessionId !== activeSessionId && s.kind !== "terminal" && !seenKeys.has(s.sessionId.toLowerCase())) {
        seenKeys.add(s.sessionId.toLowerCase());
        items.push({
          id: s.sessionId,
          sessionId: s.sessionId,
          name: `${bot.name}#${s.sessionId.slice(-4)}`,
          desc: `Phiên #${s.sessionId.slice(-6)}`,
        });
      }
    }

    for (const ob of availableBots ?? []) {
      if (ob.id === bot.id || ob.kind === "terminal") continue;
      const targetSid = ob.sessions?.find((s) => s.kind !== "terminal")?.sessionId || ob.id;
      const nameKey = ob.name.toLowerCase();
      if (seenKeys.has(nameKey) || seenKeys.has(ob.id.toLowerCase())) continue;
      seenKeys.add(nameKey);
      seenKeys.add(ob.id.toLowerCase());
      const roleTag = ob.role ? `[${ob.role}] ` : "";
      const stateTag = ob.draining ? "draining" : ob.standby ? "standby" : ob.status;
      items.push({
        id: ob.id,
        sessionId: targetSid,
        name: ob.name,
        desc: `${roleTag}${ob.repo ? `${ob.repo} (${stateTag})` : stateTag}`,
      });
    }

    const defaults = [
      { id: "orca.worker", sessionId: "orca.worker", name: "orca.worker", desc: "Digital Worker runtime" },
      { id: "orca.reviewer", sessionId: "orca.reviewer", name: "orca.reviewer", desc: "Peer Reviewer bot" },
      { id: "mason", sessionId: "mason", name: "mason", desc: "Build & Release agent" },
    ];
    for (const d of defaults) {
      if (!seenKeys.has(d.name.toLowerCase()) && !seenKeys.has(d.id.toLowerCase())) {
        seenKeys.add(d.name.toLowerCase());
        items.push(d);
      }
    }
    return items;
  }, [activeSessionId, availableBots, bot.id, bot.name, sessions]);

  const mentionFiltered = useMemo(() => {
    if (isTerminal || mentionDismissed) return [];
    const mentionMatch = /(?:^|\s)@([a-zA-Z0-9_.-]*)$/.exec(draft);
    if (!mentionMatch) return [];
    const mentionQuery = mentionMatch[1].toLowerCase();
    return mentionBots.filter((b) => b.name.toLowerCase().includes(mentionQuery) || b.id.toLowerCase().includes(mentionQuery));
  }, [draft, isTerminal, mentionBots, mentionDismissed]);

  const handleQuoteMessage = useCallback((m: Msg) => {
    const author = m.who === "me" ? "Dev" : bot.name || "Worker";
    const snippet = m.text.length > 220 ? `${m.text.slice(0, 220)}…` : m.text;
    setQuotedContext(`[${author}]: ${snippet}`);
    requestAnimationFrame(() => chatInputRef.current?.focus());
  }, [bot.name]);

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

  // Keep live refs synced in effects so async stream/poll handlers never cross-contaminate sessions
  useEffect(() => {
    activeSessionRef.current = activeSessionId;
  }, [activeSessionId]);
  useEffect(() => {
    sendingRef.current = sending;
  }, [sending]);
  useEffect(() => {
    draftRef.current = draft;
  }, [draft]);

  const abortActiveStream = useCallback((showNotice = false) => {
    const controller = streamAbortRef.current;
    streamAbortRef.current = null;
    streamSeqRef.current += 1;
    if (controller) {
      controller.abort();
      setSending(false);
      setWaiting(false);
      pendingMe.current = null;
      if (showNotice) {
        setLocalEvents((prev) => [
          ...prev,
          {
            who: "system",
            text: t(msgs.streamStopped),
            ts: new Date().toISOString(),
            kind: "system",
          },
        ]);
      }
    }
  }, []);

  const persistSessionTranscript = useCallback(
    (sessionId: string, items: Msg[]) => {
      if (!auth.currentUser?.uid || !auth.currentUser.emailVerified) return;
      const historyItems = items
        .filter((m): m is Msg & { who: "me" | "worker" } => (m.who === "me" || m.who === "worker") && m.kind !== "error")
        .slice(-100)
        .map((m) => ({ who: m.who, text: m.text, ts: m.ts ?? null }));
      if (historyItems.length === 0) return;
      const sig = `${sessionId}:${JSON.stringify(historyItems.map((m) => [m.who, m.text]))}`;
      if (sig === lastPersistedSig.current) return;
      lastPersistedSig.current = sig;
      void syncBotChatToFirestore(auth.currentUser, sessionId, historyItems).catch(() => undefined);
    },
    [],
  );

  // Abort any in-flight stream on unmount
  useEffect(() => {
    return () => {
      streamAbortRef.current?.abort();
      streamAbortRef.current = null;
      streamSeqRef.current += 1;
    };
  }, []);

  // History: nạp transcript gốc của đúng activeSessionId
  useEffect(() => {
    let alive = true;
    // Cancel any previous session stream and reset transient states cleanly
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    streamSeqRef.current += 1;
    streamGraceUntilRef.current = 0;
    lastSig.current = "";
    lastPersistedSig.current = "";
    lastSeen.current = null;
    pendingMe.current = null;
    setSending(false);
    setWaiting(false);
    setFailedSend(null);
    setMsgs([]);
    setLocalEvents([]);
    setLive(null);
    lastServerMsgsRef.current = [];
    fetchChatHistory(activeSessionId, 200)
      .then((hist) => {
        if (!alive || hist.length === 0) return;
        const visible = applyClearFilter(activeSessionId, hist);
        if (visible.length === 0) {
          if (clearedWatermarkRef.current.has(activeSessionId)) {
            lastSig.current = "[]";
          }
          return;
        }
        const mapped: Msg[] = visible.map((m) => ({
          who: m.who,
          text: m.text,
          ts: m.ts,
          kind: classify(m.text),
        }));
        lastSig.current = JSON.stringify(visible.map((m) => [m.who, m.text]));
        setMsgs(mapped);
        const lastWorker = [...visible].reverse().find((m) => m.who === "worker");
        if (lastWorker) lastSeen.current = lastWorker.text;
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [activeSessionId, applyClearFilter]);

  // Tasks của Bot: đồng bộ tức thì qua Live SSE events, giữ fallback polling 30s
  useEffect(() => {
    setTasks(null);
    refreshTasks();
    const unsub = subscribeLiveEvents(["tasks:updated", "gates:updated"], () => {
      refreshTasks();
    });
    const iv = setInterval(refreshTasks, 30_000);
    return () => {
      unsub();
      clearInterval(iv);
    };
  }, [refreshTasks]);

  // Nhận phản hồi chat qua Live SSE events cho activeSessionId (kèm fallback 30s)
  useEffect(() => {
    if (!bound) return;
    let alive = true;
    const normalizeText = (s: string) => s.replace(/\s+/g, " ").trim();
    const matchesPending = (remoteMsgs: Array<{ who: string; text: string }>, pending: { text: string; startedAt: number }) => {
      const target = normalizeText(pending.text);
      if (!target) return true;
      const head = target.slice(0, Math.min(target.length, 48));
      if (
        remoteMsgs.some((m) => {
          if (m.who !== "me") return false;
          const candidate = normalizeText(m.text);
          return candidate === target || candidate.includes(head) || target.includes(candidate);
        })
      ) {
        return true;
      }
      // Prevent permanent polling stall if Orca transforms or drops user prompt echo
      return Date.now() - pending.startedAt > 12_000;
    };

    const tick = async () => {
      const polledSessionId = activeSessionId;
      try {
        const info = await getChat(polledSessionId);
        if (!alive || activeSessionRef.current !== polledSessionId) return;
        if (prevStateRef.current && prevStateRef.current !== info.state) {
          refreshTasks();
        }
        prevStateRef.current = info.state;
        setLive(info);

        // Do not overwrite actively streaming local bubbles mid-flight
        if (sendingRef.current) return;

        if (Array.isArray(info.messages) && info.messages.length > 0) {
          const pending = pendingMe.current;
          const hasPending = pending ? matchesPending(info.messages, pending) : true;
          const visible = applyClearFilter(polledSessionId, info.messages);
          if (visible.length === 0 && clearedWatermarkRef.current.has(polledSessionId)) {
            pendingMe.current = null;
            lastSig.current = "[]";
            setWaiting(info.state === "working");
            return;
          }
          if (hasPending) {
            pendingMe.current = null;
            const mapped: Msg[] = visible.map((m) => ({
              who: m.who,
              text: m.text,
              ts: m.ts,
              kind: classify(m.text),
            }));
            const sig = JSON.stringify(mapped.map((m) => [m.who, m.text]));
            const inStreamGrace = Date.now() < streamGraceUntilRef.current;
            const remoteHasLess = inStreamGrace && lastSig.current && mapped.length < (JSON.parse(lastSig.current) as unknown[]).length;
            if (!remoteHasLess && sig !== lastSig.current) {
              lastSig.current = sig;
              setMsgs(mapped);
              const lastRemoteMsg = mapped[mapped.length - 1];
              if (info.state !== "working" && lastRemoteMsg?.who === "worker") {
                persistSessionTranscript(polledSessionId, mapped);
              }
            }
          }
          const lastMsg = visible[visible.length - 1];
          const lastWorker = [...visible].reverse().find((m) => m.who === "worker");
          if (lastWorker) lastSeen.current = lastWorker.text;
          if (info.state !== "working" && lastMsg?.who === "worker" && !pendingMe.current) {
            setWaiting(false);
          } else if (info.state === "working") {
            setWaiting(true);
          }
          return;
        }
        const msg = info.lastAssistantMessage;
        const clearedTail = clearedWatermarkRef.current.get(polledSessionId)?.tailText;
        if (msg && msg !== lastSeen.current && msg !== clearedTail) {
          lastSeen.current = msg;
          setWaiting(false);
          setMsgs((prev) => {
            const next: Msg[] = [
              ...prev,
              { who: "worker", text: msg, ts: new Date().toISOString(), kind: classify(msg) },
            ];
            lastSig.current = JSON.stringify(next.map((m) => [m.who, m.text]));
            persistSessionTranscript(polledSessionId, next);
            return next;
          });
        }
      } catch {
        /* poll lỗi: giữ phiên, thử tick sau */
      }
    };
    tick();

    const unsub = subscribeLiveEvents(["chat:updated"], (ev) => {
      if (!alive || paused) return;
      const targetSid = typeof ev.data?.sessionId === "string" ? ev.data.sessionId : null;
      if (!targetSid || targetSid === activeSessionId) {
        void tick();
      }
    });

    if (paused) {
      return () => {
        alive = false;
        unsub();
      };
    }
    const iv = setInterval(tick, 30_000);
    return () => {
      alive = false;
      unsub();
      clearInterval(iv);
    };
  }, [activeSessionId, applyClearFilter, bound, panelMode, paused, refreshTasks, refreshTrigger, persistSessionTranscript]);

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
  const failedTask = useMemo(
    () => sessionTasks.find((tItem) => tItem.status === "failed" || tItem.status === "blocked") ?? null,
    [sessionTasks],
  );
  const pendingGateForBot = useMemo(
    () => gates.find((g) => g.botId === bot.id || g.botId === activeSessionId) || gates[0] || null,
    [gates, bot.id, activeSessionId],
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
    // Cancel any prior stream before launching a new send
    streamAbortRef.current?.abort();
    const controller = new AbortController();
    streamAbortRef.current = controller;
    const seq = (streamSeqRef.current += 1);
    const sessionAtSend = activeSessionId;
    const isCurrentSend = () =>
      seq === streamSeqRef.current && activeSessionRef.current === sessionAtSend;

    setSending(true);
    setFailedSend(null);
    setPendingTerminalConfirm(null);
    pendingMe.current = { text, startedAt: Date.now() };
    const meMsg: Msg = { who: "me", text, ts: new Date().toISOString() };
    setMsgs((prev) => {
      const next = [...prev, meMsg];
      lastSig.current = JSON.stringify(next.map((m) => [m.who, m.text]));
      return next;
    });
    setDraft("");
    setQuotedContext(null);

    const finalizeWithReply = (replyText: string, streamTs: string, insertedPlaceholder: boolean, pending: boolean) => {
      lastSeen.current = replyText;
      pendingMe.current = null;
      streamGraceUntilRef.current = Date.now() + 8_000;
      setWaiting(pending);
      const finalKind = classify(replyText);
      setMsgs((prev) => {
        let next: Msg[];
        if (insertedPlaceholder) {
          next = [...prev];
          for (let i = next.length - 1; i >= 0; i -= 1) {
            if (next[i].who === "worker" && next[i].ts === streamTs) {
              next[i] = { ...next[i], text: replyText, kind: finalKind };
              break;
            }
          }
        } else {
          next = [
            ...prev,
            { who: "worker", text: replyText, ts: streamTs, kind: finalKind },
          ];
        }
        lastSig.current = JSON.stringify(next.map((m) => [m.who, m.text]));
        persistSessionTranscript(sessionAtSend, next);
        return next;
      });
    };

    try {
      if (!isTerminalSend && typeof sendChatStream === "function") {
        const streamTs = new Date().toISOString();
        let accumulated = "";
        let insertedPlaceholder = false;

        const result = await sendChatStream(
          sessionAtSend,
          text,
          (delta) => {
            if (!isCurrentSend()) return;
            accumulated += delta;
            if (!insertedPlaceholder) {
              insertedPlaceholder = true;
              setWaiting(false);
              setMsgs((prev) => [
                ...prev,
                { who: "worker", text: accumulated, ts: streamTs, kind: "text" },
              ]);
            } else {
              const snapshotText = accumulated;
              setMsgs((prev) => {
                const next = [...prev];
                for (let i = next.length - 1; i >= 0; i -= 1) {
                  if (next[i].who === "worker" && next[i].ts === streamTs) {
                    next[i] = { ...next[i], text: snapshotText };
                    break;
                  }
                }
                return next;
              });
            }
          },
          { signal: controller.signal },
        );

        if (!isCurrentSend()) return;

        const finalReply =
          (result && typeof result.reply === "string" && result.reply.trim()) || accumulated.trim();
        if (finalReply) {
          finalizeWithReply(finalReply, streamTs, insertedPlaceholder, Boolean(result?.pending));
        } else {
          streamGraceUntilRef.current = Date.now() + 5_000;
          setWaiting(true);
        }
        return;
      }

      const result = await sendChat(sessionAtSend, text);
      if (!isCurrentSend()) return;
      if (result && typeof result.reply === "string" && result.reply.trim()) {
        finalizeWithReply(result.reply, new Date().toISOString(), false, false);
      } else {
        streamGraceUntilRef.current = Date.now() + 5_000;
        setWaiting(true);
        if (isTerminalSend) {
          window.setTimeout(() => {
            if (activeSessionRef.current !== sessionAtSend) return;
            getChat(sessionAtSend)
              .then((info) => {
                if (activeSessionRef.current !== sessionAtSend) return;
                setLive(info);
                if (info.lastAssistantMessage && info.lastAssistantMessage !== lastSeen.current) {
                  lastSeen.current = info.lastAssistantMessage;
                  setMsgs((prev) => {
                    const next: Msg[] = [
                      ...prev,
                      {
                        who: "worker",
                        text: info.lastAssistantMessage!,
                        ts: new Date().toISOString(),
                        kind: classify(info.lastAssistantMessage!),
                      },
                    ];
                    lastSig.current = JSON.stringify(next.map((m) => [m.who, m.text]));
                    persistSessionTranscript(sessionAtSend, next);
                    return next;
                  });
                }
              })
              .catch(() => undefined);
          }, 800);
        }
      }
    } catch (err: unknown) {
      const isAbort =
        controller.signal.aborted ||
        (err instanceof DOMException && err.name === "AbortError") ||
        (err instanceof Error && err.name === "AbortError");
      if (isAbort || !isCurrentSend()) return;

      pendingMe.current = null;
      setWaiting(false);
      const errMsg = err instanceof Error ? err.message : String(err);
      if (isTerminalSend && /\b(403|405|501)\b|unsupported|read[- ]?only/i.test(errMsg)) {
        setTerminalReadOnly(true);
        setMsgs((prev) => [
          ...prev,
          { who: "system", text: t(msgs.terminalReadOnlyFallback), kind: "error", ts: new Date().toISOString() },
        ]);
      } else {
        const displayErr =
          errMsg && !/^chat \d+$/.test(errMsg) ? errMsg : t(msgs.sendError);
        if (!draftRef.current.trim()) setDraft(text);
        setFailedSend({ text, isTerminal: isTerminalSend, error: displayErr });
        setMsgs((prev) => [
          ...prev,
          { who: "worker", text: displayErr, kind: "error", ts: new Date().toISOString() },
        ]);
      }
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null;
      }
      if (isCurrentSend()) {
        setSending(false);
      }
    }
  }

  async function sendHandoffMessage(
    targetBot: { id: string; sessionId: string; name: string },
    bodyText: string,
  ) {
    const combinedBody = [quotedContext?.trim(), bodyText].filter(Boolean).join("\n\n");
    if (!combinedBody || sending) return;
    const preview = bodyText.length > 72 ? `${bodyText.slice(0, 72)}…` : bodyText;
    setSending(true);
    setFailedSend(null);
    setDraft("");
    setQuotedContext(null);
    setMsgs((prev) => [
      ...prev,
      { who: "me", text: `@${targetBot.name} ${combinedBody}`, ts: new Date().toISOString() },
    ]);
    pushTaskEvent(t(msgs.mentionHandoff, { target: targetBot.name, preview }));

    const forwardedPrompt = t(msgs.mentionForwardPrompt, { bot: bot.name, body: combinedBody });
    try {
      let replyText = "";
      if (typeof sendChatStream === "function") {
        let acc = "";
        const res = await sendChatStream(
          targetBot.sessionId,
          forwardedPrompt,
          (delta) => {
            acc += delta;
          },
        );
        replyText = (res?.reply && res.reply.trim()) || acc.trim();
      } else {
        const res = await sendChat(targetBot.sessionId, forwardedPrompt);
        replyText = res?.reply?.trim() || "";
      }
      if (replyText) {
        setMsgs((prev) => [
          ...prev,
          {
            who: "worker",
            text: `[@${targetBot.name}]\n${replyText}`,
            ts: new Date().toISOString(),
            kind: classify(replyText),
          },
        ]);
      }
    } catch (err: unknown) {
      const errMsg = err instanceof Error ? err.message : String(err);
      setMsgs((prev) => [
        ...prev,
        { who: "system", text: `[@${targetBot.name}] ${errMsg}`, kind: "error", ts: new Date().toISOString() },
      ]);
    } finally {
      setSending(false);
    }
  }

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const rawDraft = draft.trim();
    if (!isTerminal && /^\/task$/.test(rawDraft)) {
      setComposerMode("task");
      setDraft("");
      focusChatInput();
      return;
    }

    // Xử lý các lệnh Slash Command trực tiếp (chặn gửi nhầm thành chat thường khi thiếu ngữ cảnh)
    if (!isTerminal && rawDraft.startsWith("/")) {
      if (rawDraft === "/clear") {
        const rawServer = lastServerMsgsRef.current;
        if (rawServer.length > 0) {
          const tail = rawServer[rawServer.length - 1];
          clearedWatermarkRef.current.set(activeSessionId, {
            count: rawServer.length,
            tailWho: tail.who,
            tailText: tail.text,
          });
        } else if (lastSeen.current) {
          clearedWatermarkRef.current.set(activeSessionId, {
            count: 1,
            tailWho: "worker",
            tailText: lastSeen.current,
          });
        }
        setMsgs([{ who: "system", text: t(msgs.clearedTranscript), ts: new Date().toISOString(), kind: "system" }]);
        setLocalEvents([]);
        setQuotedContext(null);
        setFailedSend(null);
        pendingMe.current = null;
        lastSig.current = "[]";
        setDraft("");
        return;
      }

      if (rawDraft === "/status") {
        if (!bound) {
          pushTaskEvent(t(msgs.chatSoon));
          setDraft("");
          return;
        }
        setDraft("");
        await sendDirectMessage("Báo cáo trạng thái daemon Orca, tiến độ các task và sức khỏe runtime.", false);
        return;
      }

      if (/^\/gate(?:\s|$)/i.test(rawDraft)) {
        const gateArgs = rawDraft.slice("/gate".length).trim();
        let action = "approve";
        let note = "";
        if (gateArgs) {
          const parts = gateArgs.match(/^(\S+)(?:\s+([\s\S]*))?$/);
          const candidate = parts?.[1]?.toLowerCase() || "";
          const validActions = new Set(["approve", "reject", "changes", "request_changes", "escalate"]);
          if (!validActions.has(candidate)) {
            pushTaskEvent(t(msgs.slashGateUsage));
            setDraft("");
            return;
          }
          action = candidate === "changes" ? "request_changes" : candidate;
          note = (parts?.[2] || "").trim();
        }
        const targetGate = pendingGateForBot || gates[0];
        if (!targetGate || !onResolveGate) {
          pushTaskEvent(t(msgs.slashGateNone));
          setDraft("");
          return;
        }
        try {
          await onResolveGate(targetGate, action, note || undefined);
          setDraft("");
        } catch (err: unknown) {
          pushTaskEvent(err instanceof Error ? err.message : String(err));
        }
        return;
      }

      if (/^\/retry(?:\s|$)/i.test(rawDraft)) {
        const retryArg = rawDraft.slice("/retry".length).trim().split(/\s+/)[0] || "";
        const targetId = retryArg || failedTask?.taskId;
        if (!targetId) {
          pushTaskEvent(t(msgs.slashRetryNone));
          setDraft("");
          return;
        }
        try {
          const tk = (tasks || []).find((tItem) => tItem.taskId === targetId);
          if (tk) {
            await handleRetryTask(tk);
          } else {
            await retryTask(targetId);
            pushTaskEvent(t(msgs.taskRetriedEvent, { title: targetId }));
            refreshTasks();
          }
          setDraft("");
        } catch (err: unknown) {
          pushTaskEvent(err instanceof Error ? err.message : String(err));
        }
        return;
      }

      if (/^\/cancel(?:\s|$)/i.test(rawDraft)) {
        const cancelArg = rawDraft.slice("/cancel".length).trim().split(/\s+/)[0] || "";
        const targetId = cancelArg || activeTask?.taskId || queuedTasks[0]?.taskId;
        if (!targetId) {
          pushTaskEvent(t(msgs.slashCancelNone));
          setDraft("");
          return;
        }
        try {
          const tk = (tasks || []).find((tItem) => tItem.taskId === targetId);
          await cancelTask(targetId);
          pushTaskEvent(t(msgs.taskCancelledEvent, { title: tk?.title || targetId }));
          refreshTasks();
          setDraft("");
        } catch (err: unknown) {
          pushTaskEvent(err instanceof Error ? err.message : String(err));
        }
        return;
      }

      if (/^\/preset(?:\s|$)/i.test(rawDraft)) {
        const pKey = rawDraft.slice("/preset".length).trim().toLowerCase() || "review";
        const allPresets = [...builtinPresets, ...customPresets];
        const found =
          allPresets.find((p) => p.id.toLowerCase().includes(pKey) || p.title.toLowerCase().includes(pKey)) ||
          builtinPresets[0];
        applyPreset(found);
        return;
      }

      if (/^\/review(?:\s|$)/i.test(rawDraft)) {
        const tokens = rawDraft.slice("/review".length).trim().split(/\s+/).filter(Boolean);
        const defaultReviewer = pickIndependentReviewerBot(availableBots ?? [], bot.id)?.id || "orca.reviewer";
        let explicitTicketId: string | null = null;
        let phase = "shape";
        let reviewer = defaultReviewer;
        if (tokens.length > 0) {
          const first = tokens[0];
          if (relatedTicketIds.includes(first) || /^(tk[-_]|ticket[-_])/i.test(first)) {
            explicitTicketId = first;
            phase = tokens[1] || "shape";
            reviewer = tokens[2] || defaultReviewer;
          } else {
            phase = first;
            reviewer = tokens[1] || defaultReviewer;
          }
        }
        let targetTicketId = explicitTicketId || relatedTicketIds[0] || null;
        if (!targetTicketId && typeof fetchTicketBoard === "function") {
          try {
            const boardRows = await fetchTicketBoard(orgId || "org-main");
            const botTicket =
              boardRows.find(
                (r) =>
                  r.botId === bot.id ||
                  r.botId === activeSessionId ||
                  (r.botName && r.botName.toLowerCase() === bot.name.toLowerCase()),
              ) || boardRows.find((r) => r.status === "running") || boardRows[0];
            if (botTicket) targetTicketId = botTicket.id;
          } catch {
            /* ignore lookup failure */
          }
        }
        if (!targetTicketId) {
          pushTaskEvent(t(msgs.slashReviewNoTicket));
          setDraft("");
          return;
        }
        setDraft("");
        try {
          const res = await triggerPeerReview(targetTicketId, { phase, reviewer });
          pushTaskEvent(
            t(msgs.slashReviewDone, {
              reviewer: res.reviewer,
              ticketId: res.ticketId,
              phase: res.phaseKey,
              score: res.score,
              status: res.status === "passed" ? t(msgs.reviewStatusPassed) : t(msgs.reviewStatusNeedsWork),
              summary: res.summary,
            }),
          );
          refreshTasks();
        } catch (err: unknown) {
          pushTaskEvent(err instanceof Error ? err.message : String(err));
        }
        return;
      }

      if (!/^\/task(?:\s|$)/i.test(rawDraft)) {
        const cmdToken = rawDraft.split(/\s+/)[0];
        pushTaskEvent(t(msgs.slashUnknown, { cmd: cmdToken }));
        return;
      }
    }

    const combined = [quotedContext?.trim(), rawDraft].filter(Boolean).join("\n\n");
    if (!combined || sending || !bound) return;

    const taskCmdMatch = rawDraft.match(/^\/task(?:\s+([\s\S]*))?$/);
    if (!isTerminal && (composerMode === "task" || taskCmdMatch)) {
      const cleanRaw = taskCmdMatch ? (taskCmdMatch[1] ?? "").trim() : rawDraft;
      const mentionTaskMatch = /^@([a-zA-Z0-9_.-]+)\s+([\s\S]+)$/.exec(cleanRaw);
      const targetMentionBot = mentionTaskMatch
        ? mentionBots.find(
            (b) =>
              b.name.toLowerCase() === mentionTaskMatch[1].toLowerCase() ||
              b.id.toLowerCase() === mentionTaskMatch[1].toLowerCase(),
          )
        : undefined;
      if (targetMentionBot && targetMentionBot.sessionId !== activeSessionId) {
        const cleanTaskBody = [quotedContext?.trim(), mentionTaskMatch?.[2] ?? ""].filter(Boolean).join("\n\n");
        const parsed = parseTaskShorthand(cleanTaskBody);
        if (parsed.spec && !dispatching) {
          setDispatching(true);
          setDispatchError(null);
          try {
            const res = await dispatchTask({
              spec: parsed.spec,
              title: parsed.title || undefined,
              botId: targetMentionBot.sessionId,
              orgId,
            });
            setDraft("");
            setComposerMode("chat");
            setQuotedContext(null);
            pushTaskEvent(t(msgs.mentionTaskHandoff, { title: res.title, target: targetMentionBot.name }));
            refreshTasks();
          } catch (err: unknown) {
            setDispatchError(err instanceof Error ? err.message : String(err));
          } finally {
            setDispatching(false);
          }
          return;
        }
      }

      const taskInput = [quotedContext?.trim(), cleanRaw].filter(Boolean).join("\n\n");
      if (!taskInput) {
        setComposerMode("task");
        setDraft("");
        return;
      }
      await submitTaskFromChat(taskInput);
      setQuotedContext(null);
      return;
    }

    if (!isTerminal) {
      const mentionHandoffMatch = /^@([a-zA-Z0-9_.-]+)\s+([\s\S]+)$/.exec(rawDraft);
      if (mentionHandoffMatch) {
        const handle = mentionHandoffMatch[1].toLowerCase();
        const bodyText = mentionHandoffMatch[2].trim();
        const targetBot = mentionBots.find(
          (b) =>
            b.name.toLowerCase() === handle ||
            b.id.toLowerCase() === handle ||
            b.sessionId.toLowerCase() === handle,
        );
        if (targetBot && targetBot.sessionId !== activeSessionId && bodyText) {
          await sendHandoffMessage(targetBot, bodyText);
          return;
        }
      }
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
            {bot.role && <span className="bbgo-chip py-0 px-1.5 text-[10px] uppercase">{bot.role}</span>}
            {bot.draining && <span className="bbgo-chip bbgo-chip-degraded py-0 px-1.5 text-[10px]">{t(msgs.drainingBadge)}</span>}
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
                    onQuoteMessage={handleQuoteMessage}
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
            {failedSend && failedSend.isTerminal && (
              <div
                data-testid="chat-retry-banner"
                className="flex items-center justify-between gap-2 rounded-lg border border-rose-400/35 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-100"
              >
                <span className="min-w-0 flex-1 truncate">{failedSend.error}</span>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid="chat-retry-send-btn"
                    onClick={() => void sendDirectMessage(failedSend.text, true)}
                    className="rounded border border-rose-300/40 bg-rose-500/20 px-2 py-0.5 text-[10px] font-semibold hover:bg-rose-500/35"
                  >
                    {t(msgs.retrySend)}
                  </button>
                  <button
                    type="button"
                    onClick={() => setFailedSend(null)}
                    className="rounded px-1.5 py-0.5 text-[10px] text-rose-200/80 hover:bg-white/10"
                  >
                    {t(msgs.dismissRetry)}
                  </button>
                </div>
              </div>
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
                    onQuoteMessage={handleQuoteMessage}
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
            {failedSend && !failedSend.isTerminal && (
              <div
                data-testid="chat-retry-banner"
                className="flex items-center justify-between gap-2 rounded-lg border border-rose-400/35 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-100"
              >
                <span className="min-w-0 flex-1 truncate">{failedSend.error}</span>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid="chat-retry-send-btn"
                    onClick={() => void sendDirectMessage(failedSend.text, false)}
                    className="rounded border border-rose-300/40 bg-rose-500/20 px-2 py-0.5 text-[10px] font-semibold hover:bg-rose-500/35"
                  >
                    {t(msgs.retrySend)}
                  </button>
                  <button
                    type="button"
                    onClick={() => setFailedSend(null)}
                    className="rounded px-1.5 py-0.5 text-[10px] text-rose-200/80 hover:bg-white/10"
                  >
                    {t(msgs.dismissRetry)}
                  </button>
                </div>
              </div>
            )}
            {/* Contextual Quick Prompt Chips */}
            <div className="flex items-center gap-1.5 overflow-x-auto py-1 text-xs" data-testid="chat-quick-chips">
              {pendingGateForBot && (
                <button
                  type="button"
                  data-testid="chat-chip-gate"
                  onClick={() => setGateModalGate(pendingGateForBot)}
                  className="bbgo-chip whitespace-nowrap text-amber-200 border-amber-400/40 hover:bg-amber-500/20"
                >
                  ⚡ {t(msgs.chipGate)}
                </button>
              )}
              {failedTask && (
                <button
                  type="button"
                  data-testid="chat-chip-retry"
                  onClick={() => void handleRetryTask(failedTask)}
                  className="bbgo-chip whitespace-nowrap text-rose-200 border-rose-400/40 hover:bg-rose-500/20"
                >
                  ↻ {t(msgs.chipRetry)}
                </button>
              )}
              {activeTask && (
                <button
                  type="button"
                  data-testid="chat-chip-status"
                  onClick={() => {
                    setDraft("/status");
                    focusChatInput();
                  }}
                  className="bbgo-chip whitespace-nowrap text-cyan-200 border-cyan-400/40 hover:bg-cyan-500/20"
                >
                  🔍 {t(msgs.chipStatus)}
                </button>
              )}
              <button
                type="button"
                data-testid="chat-chip-review"
                onClick={() => {
                  const defaultReviewer = pickIndependentReviewerBot(availableBots ?? [], bot.id)?.id || "orca.reviewer";
                  setDraft(`/review shape ${defaultReviewer}`);
                  focusChatInput();
                }}
                className="bbgo-chip whitespace-nowrap text-indigo-200 border-indigo-400/40 hover:bg-indigo-500/20"
              >
                🤖 {t(msgs.chipReview)}
              </button>
              <button
                type="button"
                data-testid="chat-chip-plan"
                onClick={() => applyPreset(builtinPresets[2])}
                className="bbgo-chip whitespace-nowrap text-slate-300 border-white/10 hover:bg-white/10"
              >
                📋 {t(msgs.chipPlan)}
              </button>
            </div>

            {/* Rich Parameter Hint Banner */}
            {matchedParamCmd && (
              <div
                data-testid="composer-param-hint"
                className="flex items-center justify-between rounded border border-sky-400/30 bg-sky-500/10 px-2.5 py-1 text-[11px] text-sky-200"
              >
                <span className="font-mono text-[11px] font-semibold">
                  {t(msgs.slashParamHint, { syntax: matchedParamCmd.syntax })}
                </span>
                <span className="text-[10px] text-slate-300 italic">{matchedParamCmd.desc}</span>
              </div>
            )}

            <div className="relative flex items-end gap-2">
              {/* Slash Command Autocomplete Popover */}
              {slashFiltered.length > 0 && (
                <div
                  data-testid="composer-slash-popover"
                  className="absolute bottom-full mb-2 left-0 right-0 z-40 max-h-60 overflow-y-auto rounded-lg border border-sky-400/40 bg-slate-900/95 p-1 shadow-2xl backdrop-blur-md"
                >
                  <div className="flex items-center justify-between border-b border-white/10 px-2 py-1 text-[10px] text-sky-300 font-semibold uppercase tracking-wider">
                    <span>{t(msgs.slashPopupTitle)}</span>
                    <span className="text-[9px] text-slate-400 lowercase">{t(msgs.slashHint)}</span>
                  </div>
                  <div className="mt-1 flex flex-col gap-0.5">
                    {slashFiltered.map((item, idx) => {
                      const isSelected = idx === slashIndex;
                      return (
                        <button
                          key={item.cmd}
                          type="button"
                          data-testid={`slash-cmd-${item.cmd.slice(1)}`}
                          className={`flex items-start gap-2.5 rounded px-2.5 py-1.5 text-left transition-colors ${
                            isSelected ? "bg-sky-500/25 border-l-2 border-sky-400" : "hover:bg-white/5"
                          }`}
                          onClick={() => {
                            setDraft(item.template);
                            setSlashDismissed(true);
                            focusChatInput();
                          }}
                        >
                          <span className="font-mono text-xs font-bold text-sky-300">{item.cmd}</span>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              <span className="text-xs text-white font-medium">{item.label}</span>
                              <span className="font-mono text-[10px] text-slate-400">{item.syntax}</span>
                            </div>
                            <p className="line-clamp-1 text-[11px] text-slate-400">{item.desc}</p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* @mention Autocomplete Popover */}
              {mentionFiltered.length > 0 && (
                <div
                  data-testid="composer-mention-popover"
                  className="absolute bottom-full mb-2 left-0 right-0 z-40 max-h-48 overflow-y-auto rounded-lg border border-sky-400/40 bg-slate-900/95 p-1 shadow-2xl backdrop-blur-md"
                >
                  <div className="border-b border-white/10 px-2 py-1 text-[10px] text-sky-300 font-semibold uppercase tracking-wider">
                    {t(msgs.mentionTitle)}
                  </div>
                  <div className="mt-1 flex flex-col gap-0.5">
                    {mentionFiltered.map((b, idx) => {
                      const isSelected = idx === mentionIndex;
                      return (
                        <button
                          key={b.id}
                          type="button"
                          data-testid={`mention-bot-${b.id}`}
                          className={`flex items-center justify-between rounded px-2.5 py-1.5 text-left transition-colors ${
                            isSelected ? "bg-sky-500/25 border-l-2 border-sky-400" : "hover:bg-white/5"
                          }`}
                          onClick={() => {
                            const replaced = draft.replace(/(?:^|\s)@([a-zA-Z0-9_.-]*)$/, (m) => m.startsWith(" ") ? ` @${b.name} ` : `@${b.name} `);
                            setDraft(replaced);
                            setMentionDismissed(true);
                            focusChatInput();
                          }}
                        >
                          <span className="font-mono text-xs text-sky-300 font-bold">@{b.name}</span>
                          <span className="text-[10.5px] text-slate-400">{b.desc}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              <textarea
                ref={chatInputRef}
                rows={Math.min(5, Math.max(1, draft.split("\n").length, draft.length > 80 ? 2 : 1))}
                value={draft}
                onChange={(e) => {
                  const val = e.target.value;
                  setSlashDismissed(false);
                  setMentionDismissed(false);
                  setSlashIndex(0);
                  setMentionIndex(0);
                  const match = val.match(/^\/task(?:\s+([\s\S]*))$/);
                  if (match && composerMode === "chat") {
                    setComposerMode("task");
                    setDraft(match[1] ?? "");
                    return;
                  }
                  setDraft(val);
                }}
                onKeyDown={(e) => {
                  if (slashFiltered.length > 0) {
                    if (e.key === "ArrowDown") {
                      e.preventDefault();
                      setSlashIndex((i) => (i + 1) % slashFiltered.length);
                      return;
                    }
                    if (e.key === "ArrowUp") {
                      e.preventDefault();
                      setSlashIndex((i) => (i - 1 + slashFiltered.length) % slashFiltered.length);
                      return;
                    }
                    if (e.key === "Tab") {
                      e.preventDefault();
                      const chosen = slashFiltered[slashIndex] || slashFiltered[0];
                      setDraft(chosen.template);
                      setSlashDismissed(true);
                      return;
                    }
                    if (e.key === "Enter" && !e.shiftKey) {
                      const exactMatch = slashFiltered.find((c) => c.cmd.toLowerCase() === draft.trim().toLowerCase());
                      if (exactMatch) {
                        setSlashDismissed(true);
                        // fall through to form submit below
                      } else {
                        e.preventDefault();
                        const chosen = slashFiltered[slashIndex] || slashFiltered[0];
                        setDraft(chosen.template);
                        setSlashDismissed(true);
                        return;
                      }
                    }
                    if (e.key === "Escape") {
                      e.preventDefault();
                      setSlashDismissed(true);
                      return;
                    }
                  }

                  if (mentionFiltered.length > 0) {
                    if (e.key === "ArrowDown") {
                      e.preventDefault();
                      setMentionIndex((i) => (i + 1) % mentionFiltered.length);
                      return;
                    }
                    if (e.key === "ArrowUp") {
                      e.preventDefault();
                      setMentionIndex((i) => (i - 1 + mentionFiltered.length) % mentionFiltered.length);
                      return;
                    }
                    if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
                      e.preventDefault();
                      const chosenBot = mentionFiltered[mentionIndex] || mentionFiltered[0];
                      const replaced = draft.replace(/(?:^|\s)@([a-zA-Z0-9_.-]*)$/, (m) => m.startsWith(" ") ? ` @${chosenBot.name} ` : `@${chosenBot.name} `);
                      setDraft(replaced);
                      setMentionDismissed(true);
                      return;
                    }
                    if (e.key === "Escape") {
                      e.preventDefault();
                      setMentionDismissed(true);
                      return;
                    }
                  }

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
              {sending && !isTerminal && composerMode === "chat" ? (
                <button
                  type="button"
                  onClick={() => abortActiveStream(true)}
                  className="bbgo-chip whitespace-nowrap shrink-0 border-rose-400/40 text-rose-200 hover:bg-rose-500/20"
                  data-testid="chat-stop-stream-btn"
                >
                  {t(msgs.stopStream)}
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={sending || dispatching || (!draft.trim() && !quotedContext)}
                  className="bbgo-chip whitespace-nowrap shrink-0"
                  data-testid="chat-send-btn"
                >
                  {composerMode === "task" ? t(msgs.dispatchCta) : t(msgs.send)}
                </button>
              )}
            </div>
          </form>
          {gateModalGate && onResolveGate && (
            <GateApproveModal
              gate={gateModalGate}
              resolution={gateModalGate.options?.[0] ?? "approve"}
              repoPath={bot.repo}
              onOpenTicket={onOpenTicket}
              onCancel={() => setGateModalGate(null)}
              onConfirm={async (gate, resolution, note) => {
                await onResolveGate(gate, resolution, note);
                setGateModalGate(null);
              }}
            />
          )}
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
              ) : (gate.options?.length ?? 0) > 0 ? (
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
