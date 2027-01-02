import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import type { BotTask, PendingGate } from "@/lib/companyTypes";
import {
  classifyDiffFile,
  createDiffReviewComment,
  formatAskOnLinePrompt,
  formatCiFailurePrompt,
  formatDiffReviewPrompt,
  formatOpenThreadsPrompt,
  loadDiffComments,
  loadViewedFiles,
  parseGitLabMrRefFromUrl,
  sanitizeSafeHttpUrl,
  saveDiffComments,
  saveViewedFiles,
  type DiffCommentKind,
  type DiffCommentSide,
  type DiffFilePriority,
  type DiffReviewComment,
} from "@/lib/diffReview";
import { parseUnifiedDiff, type DiffFileBlock } from "@/lib/gitDiff";
import { codeTokenClass, tokenizeCodeLine } from "@/lib/codeHighlight";
import {
  commitAndPushGitChanges,
  createGitLabMr,
  fetchGitCommitDiff,
  fetchGitCommitFeed,
  fetchGitLabCurrentUser,
  fetchGitLabMergeRequests,
  fetchGitLabMrDetail,
  fetchGitLabStatus,
  fetchGitWorkingTree,
  fetchLocalRepoChecks,
  fetchReviewState,
  mergeGitLabMr,
  postGitLabMrComment,
  replyGitLabMrDiscussion,
  resolveGitLabMrDiscussion,
  retryGitLabPipelineJob,
  runLocalRepoCheck,
  saveReviewState,
  setGitLabMrApproval,
  syncGitBranch,
  type GitCommitDiff,
  type GitCommitItem,
  type GitLabCurrentUser,
  type GitLabMrDetail,
  type GitLabMrDiscussion,
  type GitLabMrListItem,
  type GitWorkingTree,
  type LocalCheckOption,
  type LocalCheckRunResult,
} from "@/lib/session";
import type { TaskChatPanelItem } from "./vrTaskChatGrid";

const wbMsgs = defineMessages({
  title: { id: "shell.workbench.title", defaultMessage: "Review Workbench", description: "Tiêu đề cửa sổ review code toàn màn hình" },
  close: { id: "shell.workbench.close", defaultMessage: "Đóng", description: "Nút đóng workbench" },
  refresh: { id: "shell.workbench.refresh", defaultMessage: "Làm mới", description: "Nút làm mới dữ liệu" },
  sourceGitlab: { id: "shell.workbench.source-gitlab", defaultMessage: "GitLab MR", description: "Nguồn diff: GitLab Merge Request" },
  sourceLocal: { id: "shell.workbench.source-local", defaultMessage: "Local / Gate", description: "Nguồn diff: commit local hoặc gate" },
  noTokenNotice: { id: "shell.workbench.no-token", defaultMessage: "Chưa cấu hình GITLAB_TOKEN trên máy chủ. Bạn vẫn có thể review Local / Gate hoặc thiết lập biến môi trường để làm việc trực tiếp với GitLab MR.", description: "Thông báo thiếu GitLab token" },
  openGitlab: { id: "shell.workbench.open-gitlab", defaultMessage: "Mở GitLab", description: "Nút mở MR trên GitLab" },
  mrPickerPh: { id: "shell.workbench.mr-picker-ph", defaultMessage: "Chọn Merge Request…", description: "Placeholder chọn MR" },
  mrIidPh: { id: "shell.workbench.mr-iid-ph", defaultMessage: "!123 hoặc URL GitLab MR", description: "Placeholder nhập IID hoặc URL GitLab MR" },
  mrLoadBtn: { id: "shell.workbench.mr-load-btn", defaultMessage: "Mở", description: "Nút mở MR theo IID" },
  mrLoadErrInvalid: { id: "shell.workbench.mr-load-invalid", defaultMessage: "Nhập số IID (vd: !42) hoặc URL GitLab Merge Request hợp lệ.", description: "Lỗi khi nhập IID hoặc URL MR không hợp lệ" },
  commitPushBtn: { id: "shell.workbench.commit-push-btn", defaultMessage: "Commit & Push", description: "Nút mở form Commit & Push thay đổi cục bộ" },
  commitPushTitle: { id: "shell.workbench.commit-push-title", defaultMessage: "Commit & Push thay đổi cục bộ trước khi tạo MR", description: "Tiêu đề form Commit & Push" },
  commitMsgPh: { id: "shell.workbench.commit-msg-ph", defaultMessage: "Thông điệp commit (vd: feat: hoàn thành task)…", description: "Placeholder thông điệp commit" },
  commitBranchPh: { id: "shell.workbench.commit-branch-ph", defaultMessage: "Nhánh Git (vd: agentos/TKT-12)", description: "Placeholder nhánh git khi commit" },
  commitCreateBranch: { id: "shell.workbench.commit-create-branch", defaultMessage: "Tạo / chuyển nhánh trước khi commit", description: "Checkbox tạo hoặc checkout nhánh" },
  commitAlsoPush: { id: "shell.workbench.commit-also-push", defaultMessage: "Push lên origin ngay", description: "Checkbox push lên origin" },
  commitSubmitLocal: { id: "shell.workbench.commit-submit-local", defaultMessage: "Xác nhận Commit", description: "Nút xác nhận commit cục bộ" },
  commitSubmitPush: { id: "shell.workbench.commit-submit-push", defaultMessage: "Commit & Push", description: "Nút xác nhận commit và push" },
  commitSuccessToast: { id: "shell.workbench.commit-success", defaultMessage: "Đã commit {hash} trên nhánh {branch}{pushed}.", description: "Thông báo commit thành công" },
  commitPushedSuffix: { id: "shell.workbench.commit-pushed-suffix", defaultMessage: " và push lên origin", description: "Hậu tố thông báo đã push" },
  localScopeWorking: { id: "shell.workbench.local-working", defaultMessage: "Working Tree ({n})", description: "Tab xem thay đổi chưa commit trong workbench" },
  localScopeCommits: { id: "shell.workbench.local-commits", defaultMessage: "Commits & Gate", description: "Tab xem commits và gate trong workbench" },
  worktreeBadge: { id: "shell.workbench.worktree-badge", defaultMessage: "Worktree", description: "Nhãn Orca worktree" },
  repoSelectAria: { id: "shell.workbench.repo-select-aria", defaultMessage: "Chọn repo hoặc Orca worktree", description: "Aria label chọn repo trong workbench" },
  createMrBtn: { id: "shell.workbench.create-mr-btn", defaultMessage: "Tạo MR", description: "Nút mở form tạo MR" },
  createMrTitle: { id: "shell.workbench.create-mr-title", defaultMessage: "Tạo Merge Request từ Ticket", description: "Tiêu đề form tạo MR" },
  createMrDirtyWarn: { id: "shell.workbench.create-mr-dirty-warn", defaultMessage: "Còn {n} thay đổi chưa commit trên {branch}. Nên Commit & Push trước khi tạo MR.", description: "Cảnh báo working tree còn thay đổi chưa commit" },
  createMrUnpushedWarn: { id: "shell.workbench.create-mr-unpushed-warn", defaultMessage: "Nhánh {branch} chưa có trên origin — hãy push trước để GitLab tìm thấy nhánh.", description: "Cảnh báo nhánh chưa được push lên origin" },
  switchToCommitBtn: { id: "shell.workbench.switch-to-commit", defaultMessage: "Commit & Push ngay", description: "Nút chuyển sang form Commit & Push" },
  createMrSourcePh: { id: "shell.workbench.create-mr-source-ph", defaultMessage: "Nhánh nguồn (vd: feat/ABC-12)", description: "Placeholder nhánh nguồn" },
  createMrTargetPh: { id: "shell.workbench.create-mr-target-ph", defaultMessage: "Nhánh đích (main)", description: "Placeholder nhánh đích" },
  createMrSubjectPh: { id: "shell.workbench.create-mr-subject-ph", defaultMessage: "Tiêu đề MR", description: "Placeholder tiêu đề MR" },
  createMrDescPh: { id: "shell.workbench.create-mr-desc-ph", defaultMessage: "Mô tả ngắn gọn thay đổi và tiêu chí nghiệm thu…", description: "Placeholder mô tả MR" },
  createMrDraft: { id: "shell.workbench.create-mr-draft", defaultMessage: "Tạo dạng Draft", description: "Checkbox tạo MR nháp" },
  createMrSubmit: { id: "shell.workbench.create-mr-submit", defaultMessage: "Xác nhận tạo MR", description: "Nút gửi tạo MR" },
  lightCi: { id: "shell.workbench.light-ci", defaultMessage: "CI", description: "Đèn trạng thái CI" },
  lightConflict: { id: "shell.workbench.light-conflict", defaultMessage: "Conflict", description: "Đèn trạng thái conflict" },
  lightThreads: { id: "shell.workbench.light-threads", defaultMessage: "Threads", description: "Đèn số thread chưa resolve" },
  lightApproval: { id: "shell.workbench.light-approval", defaultMessage: "Approve", description: "Đèn trạng thái phê duyệt" },
  ok: { id: "shell.workbench.ok", defaultMessage: "OK", description: "Trạng thái xanh" },
  fail: { id: "shell.workbench.fail", defaultMessage: "Lỗi", description: "Trạng thái đỏ" },
  pending: { id: "shell.workbench.pending", defaultMessage: "Chờ", description: "Trạng thái chờ" },
  clean: { id: "shell.workbench.clean", defaultMessage: "Sạch", description: "Không conflict" },
  hasConflict: { id: "shell.workbench.has-conflict", defaultMessage: "Có", description: "Có conflict" },
  approveBtn: { id: "shell.workbench.approve-btn", defaultMessage: "Approve", description: "Nút approve MR" },
  unapproveBtn: { id: "shell.workbench.unapprove-btn", defaultMessage: "Bỏ Approve", description: "Nút bỏ approve MR" },
  mergeBtn: { id: "shell.workbench.merge-btn", defaultMessage: "Merge MR", description: "Nút merge MR" },
  mergeConfirmTitle: { id: "shell.workbench.merge-confirm-title", defaultMessage: "Xác nhận Merge MR !{iid}", description: "Tiêu đề xác nhận merge" },
  mergeWarnBlocked: { id: "shell.workbench.merge-warn-blocked", defaultMessage: "Vẫn còn mục chưa xanh (CI/conflict/thread). Hãy cân nhắc kỹ trước khi merge.", description: "Cảnh báo merge khi chưa đủ điều kiện" },
  mergeSquash: { id: "shell.workbench.merge-squash", defaultMessage: "Squash commits", description: "Checkbox squash commits" },
  mergeRemoveBranch: { id: "shell.workbench.merge-remove-branch", defaultMessage: "Xoá nhánh nguồn", description: "Checkbox xoá nhánh nguồn" },
  mergeConfirm: { id: "shell.workbench.merge-confirm", defaultMessage: "Xác nhận Merge", description: "Nút xác nhận merge" },
  actingAs: { id: "shell.workbench.acting-as", defaultMessage: "Thao tác với PAT: @{user}", description: "Thông báo danh tính PAT đang thực hiện" },
  leftFiles: { id: "shell.workbench.left-files", defaultMessage: "Files ({n})", description: "Tab danh sách file" },
  leftTicket: { id: "shell.workbench.left-ticket", defaultMessage: "Ticket", description: "Tab bối cảnh ticket" },
  filterPh: { id: "shell.workbench.filter-ph", defaultMessage: "Lọc theo đường dẫn file…", description: "Placeholder lọc file" },
  groupCore: { id: "shell.workbench.group-core", defaultMessage: "Logic chính", description: "Nhóm file logic chính" },
  groupTest: { id: "shell.workbench.group-test", defaultMessage: "Kiểm thử", description: "Nhóm file test" },
  groupNoise: { id: "shell.workbench.group-noise", defaultMessage: "Lock / Generated / Noise", description: "Nhóm file ít quan trọng" },
  viewedLabel: { id: "shell.workbench.viewed", defaultMessage: "Đã xem", description: "Nhãn checkbox file đã xem" },
  modeUnified: { id: "shell.workbench.mode-unified", defaultMessage: "Unified", description: "Chế độ diff unified" },
  modeSplit: { id: "shell.workbench.mode-split", defaultMessage: "Split", description: "Chế độ diff split" },
  ignoreWs: { id: "shell.workbench.ignore-ws", defaultMessage: "Ẩn khoảng trắng", description: "Toggle bỏ qua thay đổi khoảng trắng" },
  allFiles: { id: "shell.workbench.all-files", defaultMessage: "Tất cả", description: "Hiển thị toàn bộ file" },
  focusedFile: { id: "shell.workbench.focused-file", defaultMessage: "Đang chọn", description: "Chỉ hiển thị file đang chọn" },
  overflowWarn: { id: "shell.workbench.overflow-warn", defaultMessage: "MR có quá nhiều file nên GitLab cắt bớt qua API. Mở GitLab để xem toàn bộ.", description: "Cảnh báo MR overflow" },
  rightThreads: { id: "shell.workbench.right-threads", defaultMessage: "Threads ({n})", description: "Tab threads" },
  rightCi: { id: "shell.workbench.right-ci", defaultMessage: "Lỗi CI ({n})", description: "Tab lỗi CI" },
  rightDrafts: { id: "shell.workbench.right-drafts", defaultMessage: "Nháp ({n})", description: "Tab khay nháp" },
  threadsAll: { id: "shell.workbench.threads-all", defaultMessage: "Tất cả", description: "Lọc tất cả thread" },
  threadsOpen: { id: "shell.workbench.threads-open", defaultMessage: "Đang mở", description: "Lọc thread đang mở" },
  sendOpenThreadsAi: { id: "shell.workbench.send-open-ai", defaultMessage: "Gom thread Open → Bot AI", description: "Nút gom thread chưa resolve gửi bot sửa" },
  replyPh: { id: "shell.workbench.reply-ph", defaultMessage: "Trả lời thread…", description: "Placeholder trả lời thread" },
  replySend: { id: "shell.workbench.reply-send", defaultMessage: "Trả lời", description: "Nút gửi reply" },
  resolveBtn: { id: "shell.workbench.resolve", defaultMessage: "Resolve", description: "Nút resolve thread" },
  unresolveBtn: { id: "shell.workbench.unresolve", defaultMessage: "Mở lại", description: "Nút mở lại thread" },
  resolvedTag: { id: "shell.workbench.resolved-tag", defaultMessage: "Đã resolve", description: "Nhãn thread đã resolve" },
  openTag: { id: "shell.workbench.open-tag", defaultMessage: "Đang mở", description: "Nhãn thread đang mở" },
  noThreads: { id: "shell.workbench.no-threads", defaultMessage: "Chưa có thread nào trên MR này.", description: "Trạng thái không có thread" },
  noCiFail: { id: "shell.workbench.no-ci-fail", defaultMessage: "Không có job CI nào bị lỗi.", description: "Trạng thái không có job lỗi" },
  sendCiAi: { id: "shell.workbench.send-ci-ai", defaultMessage: "Gửi lỗi CI → Bot AI", description: "Nút gửi log lỗi CI cho bot sửa" },
  retryJob: { id: "shell.workbench.retry-job", defaultMessage: "Retry Job", description: "Nút retry job lỗi" },
  addCommentTitle: { id: "shell.workbench.add-comment", defaultMessage: "Ghi chú review dòng {line}", description: "Aria thêm comment" },
  askAiTitle: { id: "shell.workbench.ask-ai", defaultMessage: "Hỏi riêng Bot AI về dòng {line}", description: "Aria hỏi nhanh AI về dòng code" },
  askAiPh: { id: "shell.workbench.ask-ai-ph", defaultMessage: "Hỏi nhanh Bot AI (riêng tư, không đăng lên GitLab)…", description: "Placeholder hỏi nhanh AI" },
  askAiSend: { id: "shell.workbench.ask-ai-send", defaultMessage: "Hỏi Bot AI", description: "Nút gửi câu hỏi AI" },
  kindFix: { id: "shell.workbench.kind-fix", defaultMessage: "Blocker", description: "Mức độ nhận xét bắt buộc sửa" },
  kindQuestion: { id: "shell.workbench.kind-question", defaultMessage: "Hỏi lại", description: "Mức độ nhận xét hỏi lại" },
  kindSuggestion: { id: "shell.workbench.kind-suggestion", defaultMessage: "Nit", description: "Mức độ nhận xét góp ý nhỏ" },
  saveDraft: { id: "shell.workbench.save-draft", defaultMessage: "Lưu nháp", description: "Nút lưu nháp nhận xét" },
  cancel: { id: "shell.workbench.cancel", defaultMessage: "Huỷ", description: "Nút huỷ" },
  commentPh: { id: "shell.workbench.comment-ph", defaultMessage: "Mô tả ngắn điều cần sửa, câu hỏi hoặc góp ý…", description: "Placeholder nhận xét inline" },
  draftEmpty: { id: "shell.workbench.draft-empty", defaultMessage: "Bấm + cạnh dòng code để gom nhận xét nháp trước khi gửi.", description: "Hướng dẫn khay nháp rỗng" },
  sendToAi: { id: "shell.workbench.send-ai", defaultMessage: "Gửi Bot AI", description: "Đích gửi 1: AI Bot" },
  sendToGitlab: { id: "shell.workbench.send-gitlab", defaultMessage: "Đăng GitLab", description: "Đích gửi 2: GitLab MR" },
  sendToBoth: { id: "shell.workbench.send-both", defaultMessage: "Cả hai", description: "Đích gửi 3: GitLab + AI Bot" },
  postedFallbackToast: { id: "shell.workbench.posted-fallback", defaultMessage: "Đã đăng {ok} nhận xét ({fb} ngoài vùng hunk được gắn file:line).", description: "Thông báo đăng GitLab kèm fallback" },
  postedOkToast: { id: "shell.workbench.posted-ok", defaultMessage: "Đã đăng {ok} nhận xét lên GitLab MR !{iid}.", description: "Thông báo đăng GitLab thành công" },
  deleteBtn: { id: "shell.workbench.delete", defaultMessage: "Xoá", description: "Nút xoá nháp" },
  loading: { id: "shell.workbench.loading", defaultMessage: "Đang tải dữ liệu review…", description: "Trạng thái đang tải" },
  emptyDiff: { id: "shell.workbench.empty-diff", defaultMessage: "Không có thay đổi diff để hiển thị.", description: "Không có file diff" },
  ticketBranch: { id: "shell.workbench.ticket-branch", defaultMessage: "Nhánh", description: "Nhãn nhánh ticket" },
  ticketRepo: { id: "shell.workbench.ticket-repo", defaultMessage: "Repo", description: "Nhãn repo ticket" },
  ticketTasks: { id: "shell.workbench.ticket-tasks", defaultMessage: "Task liên quan", description: "Nhãn task liên quan" },
  shortcutsHint: { id: "shell.workbench.shortcuts", defaultMessage: "Phím tắt: j/k chuyển file · Esc đóng", description: "Gợi ý phím tắt" },
  actionDoneApprove: { id: "shell.workbench.done-approve", defaultMessage: "Đã cập nhật trạng thái Approve.", description: "Thông báo approve xong" },
  actionDoneMerge: { id: "shell.workbench.done-merge", defaultMessage: "Đã merge MR !{iid}.", description: "Thông báo merge xong" },
  actionDoneRetry: { id: "shell.workbench.done-retry", defaultMessage: "Đã yêu cầu chạy lại job #{id}.", description: "Thông báo retry job xong" },
  actionDoneCreate: { id: "shell.workbench.done-create", defaultMessage: "Đã tạo MR !{iid}.", description: "Thông báo tạo MR xong" },
  viewedProgress: { id: "shell.workbench.viewed-progress", defaultMessage: "Đã xem {done}/{total} file", description: "Tiến độ review file" },
  unviewedOnly: { id: "shell.workbench.unviewed-only", defaultMessage: "Chưa xem", description: "Bộ lọc chỉ hiện file chưa xem" },
  editBtn: { id: "shell.workbench.edit", defaultMessage: "Sửa", description: "Nút sửa nháp nhận xét" },
  saveBtn: { id: "shell.workbench.save", defaultMessage: "Lưu", description: "Nút lưu chỉnh sửa nháp" },
  reopenBtn: { id: "shell.workbench.reopen-draft", defaultMessage: "Mở lại nháp", description: "Chuyển nhận xét đã gửi về nháp" },
  clearSentBtn: { id: "shell.workbench.clear-sent", defaultMessage: "Dọn đã gửi", description: "Xoá toàn bộ nhận xét đã gửi" },
  sentSection: { id: "shell.workbench.sent-section", defaultMessage: "Đã gửi ({n})", description: "Tiêu đề danh sách nhận xét đã gửi" },
  generalCommentPh: { id: "shell.workbench.general-comment-ph", defaultMessage: "Bình luận chung về MR…", description: "Placeholder bình luận chung trên MR" },
  generalCommentSend: { id: "shell.workbench.general-comment-send", defaultMessage: "Gửi bình luận", description: "Nút gửi bình luận chung trên MR" },
  generalCommentOk: { id: "shell.workbench.general-comment-ok", defaultMessage: "Đã đăng bình luận chung lên MR !{iid}.", description: "Thông báo đã đăng bình luận chung" },
  autoRefreshOn: { id: "shell.workbench.auto-refresh-on", defaultMessage: "Tự làm mới", description: "Bật tự động làm mới CI/MR trên localhost" },
  autoRefreshOff: { id: "shell.workbench.auto-refresh-off", defaultMessage: "Tạm dừng", description: "Tạm dừng tự động làm mới CI/MR" },
  lastSynced: { id: "shell.workbench.last-synced", defaultMessage: "Cập nhật {time}", description: "Thời điểm đồng bộ MR gần nhất" },
  syncBtn: { id: "shell.workbench.sync-btn", defaultMessage: "Sync origin", description: "Nút đồng bộ Git từ origin" },
  syncing: { id: "shell.workbench.syncing", defaultMessage: "Đang sync…", description: "Đang đồng bộ git" },
  aheadBadge: { id: "shell.workbench.ahead-badge", defaultMessage: "↑{n}", description: "Số commit vượt origin" },
  behindBadge: { id: "shell.workbench.behind-badge", defaultMessage: "↓{n}", description: "Số commit chậm hơn origin" },
  conflictBadge: { id: "shell.workbench.conflict-badge", defaultMessage: "Conflict ({n})", description: "Nhãn phát sinh conflict" },
  stageHeading: { id: "shell.workbench.stage-heading", defaultMessage: "Chọn file để commit", description: "Chọn file cần stage" },
  stageSelectAll: { id: "shell.workbench.stage-select-all", defaultMessage: "Chọn tất cả", description: "Chọn toàn bộ file" },
  stageClear: { id: "shell.workbench.stage-clear", defaultMessage: "Bỏ chọn", description: "Bỏ chọn tất cả file" },
  stageCount: { id: "shell.workbench.stage-count", defaultMessage: "Đã chọn {selected}/{total} file", description: "Đếm file được chọn" },
  checksHeading: { id: "shell.workbench.checks-heading", defaultMessage: "Kiểm tra cục bộ (Verify)", description: "Tiêu đề kiểm tra cục bộ" },
  checkSelectPh: { id: "shell.workbench.check-select-ph", defaultMessage: "Chọn script kiểm tra…", description: "Placeholder chọn script kiểm tra" },
  runCheckBtn: { id: "shell.workbench.run-check-btn", defaultMessage: "Chạy kiểm tra", description: "Nút chạy kiểm tra cục bộ" },
  runningCheck: { id: "shell.workbench.running-check", defaultMessage: "Đang chạy…", description: "Đang chạy kiểm tra" },
  checkPassed: { id: "shell.workbench.check-passed", defaultMessage: "Đạt", description: "Kiểm tra thành công" },
  checkFailed: { id: "shell.workbench.check-failed", defaultMessage: "Thất bại (mã {code})", description: "Kiểm tra thất bại" },
  checkDuration: { id: "shell.workbench.check-duration", defaultMessage: "{ms}ms", description: "Thời lượng kiểm tra" },
  checkSendAiBtn: { id: "shell.workbench.check-send-ai", defaultMessage: "Gửi lỗi -> Bot AI", description: "Gửi lỗi kiểm tra cho bot AI" },
  checkSentAiToast: { id: "shell.workbench.check-sent-ai-toast", defaultMessage: "Đã gửi log lỗi kiểm tra sang tab AI Bot.", description: "Thông báo gửi log lỗi cho bot AI" },
  checkSendAiPrompt: { id: "shell.workbench.check-send-ai-prompt", defaultMessage: "Hãy phân tích log lỗi kiểm tra trên và đề xuất code sửa chữa tương ứng trong worktree.", description: "Prompt gợi ý bot AI fix lỗi" },
  jiraSyncedToast: { id: "shell.workbench.jira-synced-toast", defaultMessage: "Đã đồng bộ trạng thái Jira qua RAI MCP.", description: "Thông báo đồng bộ Jira" },
});

type WorkbenchSource = "gitlab" | "local";
type DiffMode = "unified" | "split";
type ComposerMode = "comment" | "ask";

type NormalizedFile = {
  id: string;
  path: string;
  oldPath?: string;
  statusTag: "N" | "D" | "R" | "M";
  priority: DiffFilePriority;
  block: DiffFileBlock;
};

type ComposerTarget = {
  mode: ComposerMode;
  targetKey: string;
  filePath: string;
  oldPath?: string;
  side: DiffCommentSide;
  lineNo: number | null;
  codeLine: string;
};

export interface VRReviewWorkbenchModalProps {
  open: boolean;
  onClose: () => void;
  userKey?: string | null;
  panel: TaskChatPanelItem;
  linkedGate?: PendingGate | null;
  gatePatchExcerpt?: string;
  workingTree?: GitWorkingTree | null;
  commits?: GitCommitItem[];
  diffCache?: Record<string, GitCommitDiff>;
  linkedTasks?: BotTask[];
  standaloneMode?: boolean;
  initialMrRef?: string;
  onSendToAi?: (prompt: string, labelCount: number) => void;
  onNotify?: (msg: string) => void;
  onRefreshLocal?: () => void;
}

function kindText(kind: DiffCommentKind): string {
  if (kind === "question") return t(wbMsgs.kindQuestion);
  if (kind === "suggestion") return t(wbMsgs.kindSuggestion);
  return t(wbMsgs.kindFix);
}

function kindTone(kind: DiffCommentKind): string {
  if (kind === "question") return "text-hud-amber";
  if (kind === "suggestion") return "text-hud-cyan";
  return "text-hud-red";
}

function statusTagTone(tag: "N" | "D" | "R" | "M"): string {
  if (tag === "N") return "text-[#6ee7b7]";
  if (tag === "D") return "text-hud-red";
  if (tag === "R") return "text-hud-amber";
  return "text-hud-cyan";
}

function normalizeWhitespace(s: string): string {
  return s.replace(/\s+/g, " ").trim();
}

export function VRReviewWorkbenchModal({
  open,
  onClose,
  userKey,
  panel,
  linkedGate,
  gatePatchExcerpt,
  workingTree: workingTreeProp,
  commits = [],
  diffCache = {},
  linkedTasks = [],
  standaloneMode = false,
  initialMrRef,
  onSendToAi,
  onNotify,
  onRefreshLocal,
}: VRReviewWorkbenchModalProps) {
  useLocale();
  const [source, setSource] = useState<WorkbenchSource>(standaloneMode ? "gitlab" : "local");
  const [tokenSet, setTokenSet] = useState<boolean>(false);
  const [defaultProject, setDefaultProject] = useState<string>("");
  const [gitlabUser, setGitlabUser] = useState<GitLabCurrentUser | null>(null);
  const [mrList, setMrList] = useState<GitLabMrListItem[]>([]);
  const [selectedMrIid, setSelectedMrIid] = useState<number | null>(null);
  const [iidInput, setIidInput] = useState("");
  const [mrDetail, setMrDetail] = useState<GitLabMrDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  const [localRepoPath, setLocalRepoPath] = useState<string>(panel.repo || "");
  const [localWorkingTree, setLocalWorkingTree] = useState<GitWorkingTree | null>(
    workingTreeProp ?? null,
  );
  const [localCommits, setLocalCommits] = useState<GitCommitItem[]>(commits);
  const [localDiffCache, setLocalDiffCache] = useState<Record<string, GitCommitDiff>>(diffCache);
  const [localScope, setLocalScope] = useState<"working" | "commits">("working");

  const [leftTab, setLeftTab] = useState<"files" | "ticket">("files");
  const [rightTab, setRightTab] = useState<"threads" | "ci" | "drafts">("drafts");
  const [threadFilter, setThreadFilter] = useState<"all" | "open">("open");
  const [fileFilter, setFileFilter] = useState("");
  const [unviewedOnly, setUnviewedOnly] = useState(false);
  const [noiseOpen, setNoiseOpen] = useState(false);
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [focusSingleFile, setFocusSingleFile] = useState(false);
  const [collapsedFiles, setCollapsedFiles] = useState<Record<string, boolean>>({});
  const [diffMode, setDiffMode] = useState<DiffMode>("unified");
  const [ignoreWhitespace, setIgnoreWhitespace] = useState(false);

  const [autoRefresh, setAutoRefresh] = useState(true);
  const [lastSyncedAtMs, setLastSyncedAtMs] = useState<number | null>(null);
  const lastFocusRefreshRef = useRef(0);

  const [showMergeConfirm, setShowMergeConfirm] = useState(false);
  const [mergeSquash, setMergeSquash] = useState(true);
  const [mergeRemoveBranch, setMergeRemoveBranch] = useState(true);

  const [showCreateMr, setShowCreateMr] = useState(false);
  const [createSource, setCreateSource] = useState(panel.branch || "");
  const [createTarget, setCreateTarget] = useState("main");
  const [createTitle, setCreateTitle] = useState(
    panel.jiraKey ? `${panel.jiraKey}: ${panel.title}` : panel.title,
  );
  const [createDesc, setCreateDesc] = useState(panel.scratchpad || "");
  const [createDraft, setCreateDraft] = useState(true);

  const [showCommitPush, setShowCommitPush] = useState(false);
  const [commitMsg, setCommitMsg] = useState(
    panel.jiraKey ? `${panel.jiraKey}: ${panel.title}` : panel.title,
  );
  const [commitBranch, setCommitBranch] = useState(panel.branch || "");
  const [commitCreateBranch, setCommitCreateBranch] = useState(false);
  const [commitAlsoPush, setCommitAlsoPush] = useState(true);
  const [selectedCommitFiles, setSelectedCommitFiles] = useState<Set<string>>(new Set());
  const [syncingGit, setSyncingGit] = useState(false);

  const [availableChecks, setAvailableChecks] = useState<LocalCheckOption[]>([]);
  const [selectedCheckId, setSelectedCheckId] = useState<string>("");
  const [runningCheck, setRunningCheck] = useState(false);
  const [lastCheckResult, setLastCheckResult] = useState<LocalCheckRunResult | null>(null);
  const [showCheckLogs, setShowCheckLogs] = useState(false);

  const [composer, setComposer] = useState<ComposerTarget | null>(null);
  const [composerKind, setComposerKind] = useState<DiffCommentKind>("fix");
  const [composerBody, setComposerBody] = useState("");

  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [generalCommentBody, setGeneralCommentBody] = useState("");
  const [editingDraftId, setEditingDraftId] = useState<string | null>(null);
  const [editingDraftBody, setEditingDraftBody] = useState("");
  const [editingDraftKind, setEditingDraftKind] = useState<DiffCommentKind>("fix");
  const [allComments, setAllComments] = useState<DiffReviewComment[]>(() => loadDiffComments(userKey));

  const viewedScope = source === "gitlab" && mrDetail ? `gl_${mrDetail.project}_${mrDetail.iid}` : `local_${panel.id}`;
  const [viewedList, setViewedList] = useState<string[]>(() => loadViewedFiles(userKey, viewedScope));
  const [reviewSyncVersion, setReviewSyncVersion] = useState(0);

  useEffect(() => {
    setAllComments(loadDiffComments(userKey));
  }, [userKey]);

  useEffect(() => {
    setViewedList(loadViewedFiles(userKey, viewedScope));
    if (!open || typeof fetchReviewState !== "function") return;
    const ac = new AbortController();
    fetchReviewState(viewedScope, ac.signal)
      .then((res) => {
        if (res.viewedFiles.length > 0) {
          setViewedList((prev) => {
            const merged = Array.from(new Set([...prev, ...res.viewedFiles]));
            saveViewedFiles(userKey, viewedScope, merged);
            return merged;
          });
        }
        if (Array.isArray(res.drafts) && res.drafts.length > 0) {
          const incoming = res.drafts as DiffReviewComment[];
          setAllComments((prev) => {
            const existingIds = new Set(prev.map((c) => c.id));
            const extras = incoming.filter((c) => c && typeof c.id === "string" && !existingIds.has(c.id));
            if (extras.length === 0) return prev;
            const merged = [...prev, ...extras];
            saveDiffComments(userKey, merged);
            return merged;
          });
        }
      })
      .catch(() => {
        /* localStorage fallback remains active offline */
      });
    return () => ac.abort();
  }, [open, userKey, viewedScope]);

  // Persist combined latest viewedList + panel drafts after React commits state,
  // avoiding stale closures when toggling files and editing drafts rapidly.
  useEffect(() => {
    if (reviewSyncVersion === 0 || typeof saveReviewState !== "function") return;
    void saveReviewState(viewedScope, {
      viewedFiles: viewedList,
      drafts: allComments.filter((c) => c.panelId === panel.id),
    }).catch(() => {
      /* keep localStorage copy silently */
    });
  }, [allComments, panel.id, reviewSyncVersion, viewedList, viewedScope]);

  const persistComments = useCallback(
    (updater: (prev: DiffReviewComment[]) => DiffReviewComment[]) => {
      setAllComments((prev) => {
        const next = updater(prev);
        saveDiffComments(userKey, next);
        return next;
      });
      setReviewSyncVersion((v) => v + 1);
    },
    [userKey],
  );

  const toggleViewed = useCallback(
    (filePath: string) => {
      setViewedList((prev) => {
        const next = prev.includes(filePath)
          ? prev.filter((p) => p !== filePath)
          : [...prev, filePath];
        saveViewedFiles(userKey, viewedScope, next);
        return next;
      });
      setReviewSyncVersion((v) => v + 1);
    },
    [userKey, viewedScope],
  );

  const loadMrDetailByIid = useCallback(
    async (iid: number, project?: string, opts?: { silent?: boolean }) => {
      if (!opts?.silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const detail = await fetchGitLabMrDetail(iid, project);
        setMrDetail(detail);
        setSelectedMrIid(detail.iid);
        setIidInput(String(detail.iid));
        setLastSyncedAtMs(Date.now());
        if (!opts?.silent) {
          if (detail.discussions.some((d) => d.resolvable && !d.resolved)) {
            setRightTab("threads");
          } else if (detail.pipeline?.failedJobs.length) {
            setRightTab("ci");
          }
        }
      } catch (err) {
        if (!opts?.silent) {
          setError(err instanceof Error ? err.message : String(err));
        }
      } finally {
        if (!opts?.silent) setLoading(false);
      }
    },
    [],
  );

  const loadLocalGitContext = useCallback(
    async (repoOverride?: string) => {
      const targetRepo = (repoOverride ?? localRepoPath) || panel.repo || undefined;
      if (typeof fetchGitWorkingTree === "function") {
        try {
          const wt = await fetchGitWorkingTree(targetRepo ? { repoPath: targetRepo } : undefined);
          setLocalWorkingTree(wt);
          if (wt.available) {
            setCommitBranch((prev) => {
              if (prev.trim()) return prev;
              return panel.branch || (!wt.isDefaultBranch && !wt.detached ? wt.branch : "");
            });
            setCommitCreateBranch(Boolean(wt.isDefaultBranch || wt.detached));
            setSelectedCommitFiles((prev) => {
              if (prev.size === 0 && wt.files.length > 0) {
                return new Set(wt.files.map((f) => f.path));
              }
              return prev;
            });
          }
          if (wt.files.length > 0) {
            setLocalScope("working");
          } else if (gatePatchExcerpt || commits.length > 0) {
            setLocalScope("commits");
          }
        } catch {
          /* keep existing working tree state */
        }
      }
      if (typeof fetchLocalRepoChecks === "function") {
        try {
          const disc = await fetchLocalRepoChecks(targetRepo);
          const list = Array.isArray(disc?.checks) ? disc.checks : [];
          setAvailableChecks(list);
          if (list.length > 0) {
            setSelectedCheckId((prev) => (list.some((c) => c.id === prev) ? prev : list[0].id));
          } else {
            setSelectedCheckId("");
          }
        } catch {
          setAvailableChecks([]);
        }
      }
      if (typeof fetchGitCommitFeed === "function") {
        try {
          const feed = await fetchGitCommitFeed({
            ...(targetRepo ? { repoPath: targetRepo } : {}),
            limit: 12,
          });
          const list = Array.isArray(feed?.commits) ? feed.commits : [];
          setLocalCommits(list);
          if (list[0]?.hash && typeof fetchGitCommitDiff === "function") {
            const firstHash = list[0].hash;
            setLocalDiffCache((prev) => {
              if (prev[firstHash]) return prev;
              void fetchGitCommitDiff(
                firstHash,
                targetRepo ? { repoPath: targetRepo } : undefined,
              )
                .then((d) => setLocalDiffCache((cur) => ({ ...cur, [firstHash]: d })))
                .catch(() => {});
              return prev;
            });
          }
        } catch {
          /* ignore commit feed fallback error */
        }
      }
    },
    [commits.length, gatePatchExcerpt, localRepoPath, panel.branch, panel.repo],
  );

  // Sync passed-in local props into local workbench state
  useEffect(() => {
    setLocalCommits(commits);
  }, [commits]);

  useEffect(() => {
    setLocalDiffCache((prev) => ({ ...prev, ...diffCache }));
  }, [diffCache]);

  useEffect(() => {
    if (workingTreeProp !== undefined) {
      setLocalWorkingTree(workingTreeProp);
      if (workingTreeProp?.available) {
        setCommitBranch((prev) => {
          if (prev.trim()) return prev;
          return panel.branch || (!workingTreeProp.isDefaultBranch && !workingTreeProp.detached ? workingTreeProp.branch : "");
        });
        setCommitCreateBranch(Boolean(workingTreeProp.isDefaultBranch || workingTreeProp.detached));
      }
      if (workingTreeProp?.files.length) {
        setLocalScope("working");
      } else if (gatePatchExcerpt || commits.length > 0) {
        setLocalScope("commits");
      }
    }
  }, [commits.length, gatePatchExcerpt, panel.branch, workingTreeProp]);

  // Reset per-ticket transient state when opening or switching tickets
  useEffect(() => {
    if (!open) return;
    setMrDetail(null);
    setSelectedMrIid(null);
    setIidInput(initialMrRef || "");
    setMrList([]);
    setError(null);
    setLastSyncedAtMs(null);
    setComposer(null);
    setComposerBody("");
    setEditingDraftId(null);
    setShowMergeConfirm(false);
    setShowCreateMr(false);
    setShowCommitPush(false);
    setSelectedFilePath(null);
    setFocusSingleFile(false);
    setLocalRepoPath(panel.repo || "");
    setCreateSource(panel.branch || "");
    setCreateTarget("main");
    setCreateTitle(panel.jiraKey ? `${panel.jiraKey}: ${panel.title}` : panel.title);
    setCreateDesc(panel.scratchpad || "");
    setCommitMsg(panel.jiraKey ? `${panel.jiraKey}: ${panel.title}` : panel.title);
    setCommitBranch(panel.branch || "");
  }, [initialMrRef, open, panel.branch, panel.id, panel.jiraKey, panel.repo, panel.scratchpad, panel.title]);

  // Load local working tree if opened standalone or without prop
  useEffect(() => {
    if (!open) return;
    if (workingTreeProp === undefined) {
      void loadLocalGitContext(panel.repo || undefined);
    }
  }, [loadLocalGitContext, open, panel.repo, workingTreeProp]);

  // Bootstrap GitLab availability + matching MR when modal opens
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    (async () => {
      try {
        const refCandidate = initialMrRef || panel.prUrl;
        const urlRef = parseGitLabMrRefFromUrl(refCandidate);
        const iidOnlyMatch = !urlRef && refCandidate ? refCandidate.trim().match(/^!?(\d+)$/) : null;
        const st = await fetchGitLabStatus(undefined, panel.repo);
        if (cancelled) return;
        setTokenSet(Boolean(st.tokenSet));
        const proj = urlRef?.project || st.defaultProject || "";
        setDefaultProject(proj);
        if (st.tokenSet && (proj || standaloneMode)) {
          setSource("gitlab");
          fetchGitLabCurrentUser().then((u) => {
            if (!cancelled) setGitlabUser(u);
          }).catch(() => {});
          if (urlRef?.iid) {
            void loadMrDetailByIid(urlRef.iid, urlRef.project || proj);
          } else if (iidOnlyMatch) {
            void loadMrDetailByIid(Number(iidOnlyMatch[1]), proj || undefined);
          }
          if (proj) {
            const listRes = await fetchGitLabMergeRequests({
              project: proj,
              repoPath: panel.repo,
              state: "opened",
            });
            if (cancelled) return;
            setMrList(listRes.mergeRequests);
            if (!urlRef?.iid && !iidOnlyMatch) {
              const keyUpper = (panel.jiraKey || "").toUpperCase();
              const branchLower = (panel.branch || "").toLowerCase();
              const match = listRes.mergeRequests.find(
                (m) =>
                  (branchLower && m.sourceBranch.toLowerCase() === branchLower) ||
                  (keyUpper &&
                    (m.sourceBranch.toUpperCase().includes(keyUpper) ||
                      m.title.toUpperCase().includes(keyUpper))),
              );
              const targetIid = match?.iid ?? listRes.mergeRequests[0]?.iid ?? null;
              if (targetIid) {
                await loadMrDetailByIid(targetIid, proj);
              }
            }
          }
        }
      } catch {
        if (!cancelled) setTokenSet(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialMrRef, loadMrDetailByIid, open, panel.branch, panel.jiraKey, panel.prUrl, panel.repo, standaloneMode]);

  // Lightweight localhost auto-refresh while Workbench is open in GitLab mode
  // (12s when CI pipeline is running/pending, 45s otherwise, plus throttled window focus refresh)
  const mrPipelineStatus = mrDetail?.pipeline?.status ?? null;
  const activeMrIid = mrDetail?.iid ?? null;
  const activeMrProject = mrDetail?.project ?? undefined;
  useEffect(() => {
    if (!open || source !== "gitlab" || !tokenSet || !autoRefresh || !activeMrIid) {
      return undefined;
    }
    const intervalMs = mrPipelineStatus === "pending" ? 12_000 : 45_000;
    const iv = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      void loadMrDetailByIid(activeMrIid, activeMrProject, { silent: true });
    }, intervalMs);
    const onFocus = () => {
      const now = Date.now();
      if (now - lastFocusRefreshRef.current < 5_000) return;
      lastFocusRefreshRef.current = now;
      void loadMrDetailByIid(activeMrIid, activeMrProject, { silent: true });
    };
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearInterval(iv);
      window.removeEventListener("focus", onFocus);
    };
  }, [activeMrIid, activeMrProject, autoRefresh, loadMrDetailByIid, mrPipelineStatus, open, source, tokenSet]);

  // Build unified normalized file list from active source
  const files = useMemo<NormalizedFile[]>(() => {
    const out: NormalizedFile[] = [];
    if (source === "gitlab" && mrDetail) {
      for (const f of mrDetail.files) {
        const parsed = parseUnifiedDiff(f.diff);
        const block: DiffFileBlock = parsed[0] ?? {
          path: f.newPath || f.oldPath,
          oldPath: f.oldPath !== f.newPath ? f.oldPath : undefined,
          isBinary: false,
          insertions: 0,
          deletions: 0,
          hunks: [],
          lines: [],
          splitRows: [],
        };
        block.path = f.newPath || f.oldPath;
        const statusTag: "N" | "D" | "R" | "M" = f.newFile
          ? "N"
          : f.deletedFile
            ? "D"
            : f.renamedFile
              ? "R"
              : "M";
        out.push({
          id: `gl-${f.newPath || f.oldPath}`,
          path: block.path,
          oldPath: f.oldPath || undefined,
          statusTag,
          priority: classifyDiffFile(block.path),
          block,
        });
      }
      return out;
    }

    if (localScope === "working" && localWorkingTree?.patchExcerpt) {
      const wtMap = new Map(localWorkingTree.files.map((wf) => [wf.path, wf.status]));
      const seen = new Set<string>();
      for (const block of parseUnifiedDiff(localWorkingTree.patchExcerpt)) {
        const key = block.path || "changes";
        if (seen.has(key)) continue;
        seen.add(key);
        const rawSt = wtMap.get(key);
        const statusTag: "N" | "D" | "R" | "M" =
          rawSt === "A" || rawSt === "U"
            ? "N"
            : rawSt === "D"
              ? "D"
              : rawSt === "R"
                ? "R"
                : "M";
        out.push({
          id: `wt-${key}`,
          path: key,
          oldPath: block.oldPath,
          statusTag,
          priority: classifyDiffFile(key),
          block,
        });
      }
      if (out.length > 0) return out;
    }

    const localPatches: string[] = [];
    if (gatePatchExcerpt) localPatches.push(gatePatchExcerpt);
    for (const c of localCommits) {
      const cached = localDiffCache[c.hash];
      if (cached?.patchExcerpt) localPatches.push(cached.patchExcerpt);
    }
    const seen = new Set<string>();
    for (const patch of localPatches) {
      for (const block of parseUnifiedDiff(patch)) {
        const key = block.path || "changes";
        if (seen.has(key)) continue;
        seen.add(key);
        out.push({
          id: `local-${key}`,
          path: key,
          oldPath: block.oldPath,
          statusTag: "M",
          priority: classifyDiffFile(key),
          block,
        });
      }
    }
    return out;
  }, [gatePatchExcerpt, localCommits, localDiffCache, localScope, localWorkingTree, mrDetail, source]);

  const viewedCountInFiles = useMemo(
    () => files.filter((f) => viewedList.includes(f.path)).length,
    [files, viewedList],
  );

  const filteredFiles = useMemo(() => {
    const q = fileFilter.trim().toLowerCase();
    return files.filter((f) => {
      if (unviewedOnly && viewedList.includes(f.path)) return false;
      if (q && !f.path.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [files, fileFilter, unviewedOnly, viewedList]);

  const groupedFiles = useMemo(
    () => ({
      core: filteredFiles.filter((f) => f.priority === "core"),
      test: filteredFiles.filter((f) => f.priority === "test"),
      noise: filteredFiles.filter((f) => f.priority === "noise"),
    }),
    [filteredFiles],
  );

  const orderedFiles = useMemo(
    () => [...groupedFiles.core, ...groupedFiles.test, ...groupedFiles.noise],
    [groupedFiles],
  );

  // Keyboard navigation: Esc closes, j/k moves between files (outside inputs)
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName?.toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      if (e.key === "j" || e.key === "k") {
        if (orderedFiles.length === 0) return;
        const curIdx = orderedFiles.findIndex((f) => f.path === selectedFilePath);
        const delta = e.key === "j" ? 1 : -1;
        const nextIdx =
          curIdx < 0
            ? 0
            : (curIdx + delta + orderedFiles.length) % orderedFiles.length;
        const target = orderedFiles[nextIdx];
        setSelectedFilePath(target.path);
        const el = document.getElementById(`wb-file-${target.id}`);
        el?.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose, orderedFiles, selectedFilePath]);

  const panelComments = useMemo(
    () => allComments.filter((c) => c.panelId === panel.id),
    [allComments, panel.id],
  );
  const draftComments = useMemo(
    () => panelComments.filter((c) => c.status === "draft"),
    [panelComments],
  );
  const sentComments = useMemo(
    () => panelComments.filter((c) => c.status === "sent"),
    [panelComments],
  );

  const openThreads = useMemo<GitLabMrDiscussion[]>(
    () => (mrDetail?.discussions ?? []).filter((d) => d.resolvable && !d.resolved),
    [mrDetail],
  );
  const visibleThreads = useMemo<GitLabMrDiscussion[]>(() => {
    const all = mrDetail?.discussions ?? [];
    return threadFilter === "open" ? all.filter((d) => !d.resolved) : all;
  }, [mrDetail, threadFilter]);

  const threadCountByFile = useMemo(() => {
    const map = new Map<string, number>();
    for (const d of openThreads) {
      const p = d.position?.newPath || d.position?.oldPath;
      if (!p) continue;
      map.set(p, (map.get(p) ?? 0) + 1);
    }
    return map;
  }, [openThreads]);

  if (!open) return null;

  const ciStatus = mrDetail?.pipeline?.status ?? "unknown";
  const hasConflicts = Boolean(mrDetail?.hasConflicts);
  const openThreadCount = openThreads.length;
  const approved = Boolean(mrDetail?.approvals?.approved);
  const mergeReady = Boolean(
    mrDetail &&
      mrDetail.state === "open" &&
      !mrDetail.draft &&
      !hasConflicts &&
      ciStatus === "passing" &&
      openThreadCount === 0,
  );

  const displayedFiles = focusSingleFile && selectedFilePath
    ? orderedFiles.filter((f) => f.path === selectedFilePath)
    : orderedFiles;

  const handleSaveComposer = () => {
    if (!composer || !composerBody.trim()) return;
    if (composer.mode === "ask") {
      if (!onSendToAi) return;
      const prompt = formatAskOnLinePrompt({
        jiraKey: panel.jiraKey,
        mrIid: mrDetail?.iid,
        filePath: composer.filePath,
        lineNo: composer.lineNo,
        codeLine: composer.codeLine,
        question: composerBody,
      });
      onSendToAi(prompt, 1);
      setComposer(null);
      setComposerBody("");
      onClose();
      return;
    }

    const created = createDiffReviewComment({
      panelId: panel.id,
      sourceRef: source === "gitlab" && mrDetail ? `gl-mr-${mrDetail.iid}` : "wb-local",
      filePath: composer.filePath,
      side: composer.side,
      lineNo: composer.lineNo,
      codeLine: composer.codeLine,
      kind: composerKind,
      body: composerBody,
    });
    if (!created) return;
    persistComments((prev) => [...prev, created]);
    setComposer(null);
    setComposerBody("");
    setRightTab("drafts");
  };

  const handleSendDrafts = async (target: "ai" | "gitlab" | "both") => {
    if (draftComments.length === 0) return;
    if (target === "ai" || target === "both") {
      const prompt = formatDiffReviewPrompt(draftComments, {
        jiraKey: panel.jiraKey,
        branch: mrDetail?.sourceBranch || panel.branch,
        title: mrDetail?.title || panel.title,
      });
      if (prompt && onSendToAi) {
        onSendToAi(prompt, draftComments.length);
      }
    }

    if ((target === "gitlab" || target === "both") && mrDetail) {
      setBusyAction(true);
      setError(null);
      let okCount = 0;
      let fbCount = 0;
      try {
        for (const c of draftComments) {
          const prefix = `[${kindText(c.kind)}] `;
          const res = await postGitLabMrComment(mrDetail.iid, {
            project: mrDetail.project,
            body: `${prefix}${c.body}`,
            filePath: c.filePath,
            side: c.side,
            lineNo: c.lineNo,
            diffRefs: mrDetail.diffRefs,
          });
          okCount += 1;
          if (res.fallbackNote) fbCount += 1;
        }
        onNotify?.(
          fbCount > 0
            ? t(wbMsgs.postedFallbackToast, { ok: okCount, fb: fbCount })
            : t(wbMsgs.postedOkToast, { ok: okCount, iid: mrDetail.iid }),
        );
        await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
        setBusyAction(false);
        return;
      } finally {
        setBusyAction(false);
      }
    }

    const sentIds = new Set(draftComments.map((c) => c.id));
    persistComments((prev) =>
      prev.map((c) => (sentIds.has(c.id) ? { ...c, status: "sent" as const } : c)),
    );
    if (target === "ai") onClose();
  };

  const handleSendOpenThreadsToAi = () => {
    if (!onSendToAi || openThreads.length === 0) return;
    const payload = openThreads.map((d) => ({
      filePath: d.position?.newPath || d.position?.oldPath || null,
      lineNo: d.position?.newLine ?? d.position?.oldLine ?? null,
      authorName: d.notes[0]?.authorName || "reviewer",
      body: d.notes.map((n) => n.body).join("\n"),
    }));
    const prompt = formatOpenThreadsPrompt(payload, {
      jiraKey: panel.jiraKey,
      mrIid: mrDetail?.iid,
      branch: mrDetail?.sourceBranch || panel.branch,
    });
    if (prompt) {
      onSendToAi(prompt, payload.length);
      onClose();
    }
  };

  const handleReplyThread = async (discId: string) => {
    if (!mrDetail) return;
    const text = (replyDrafts[discId] || "").trim();
    if (!text) return;
    setBusyAction(true);
    try {
      await replyGitLabMrDiscussion(mrDetail.iid, discId, text, mrDetail.project);
      setReplyDrafts((prev) => ({ ...prev, [discId]: "" }));
      await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handlePostGeneralComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!mrDetail) return;
    const body = generalCommentBody.trim();
    if (!body) return;
    setBusyAction(true);
    setError(null);
    try {
      await postGitLabMrComment(mrDetail.iid, {
        project: mrDetail.project,
        body,
      });
      setGeneralCommentBody("");
      onNotify?.(t(wbMsgs.generalCommentOk, { iid: mrDetail.iid }));
      await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleResolveThread = async (discId: string, nextResolved: boolean) => {
    if (!mrDetail) return;
    setBusyAction(true);
    try {
      await resolveGitLabMrDiscussion(mrDetail.iid, discId, nextResolved, mrDetail.project);
      await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleToggleApprove = async () => {
    if (!mrDetail) return;
    setBusyAction(true);
    try {
      await setGitLabMrApproval(mrDetail.iid, !approved, mrDetail.project);
      onNotify?.(t(wbMsgs.actionDoneApprove));
      await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleMerge = async () => {
    if (!mrDetail) return;
    setBusyAction(true);
    try {
      const result = await mergeGitLabMr(mrDetail.iid, {
        project: mrDetail.project,
        squash: mergeSquash,
        removeSourceBranch: mergeRemoveBranch,
        ...(panel.jiraKey ? { ticketId: panel.jiraKey } : {}),
        sourceBranch: mrDetail.sourceBranch,
      });
      setShowMergeConfirm(false);
      onNotify?.(t(wbMsgs.actionDoneMerge, { iid: mrDetail.iid }));
      if (result.jiraSync?.attempted && result.jiraSync?.ok) {
        onNotify?.(t(wbMsgs.jiraSyncedToast));
      }
      await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleRetryJob = async (jobId: number) => {
    if (!mrDetail) return;
    setBusyAction(true);
    try {
      await retryGitLabPipelineJob(jobId, mrDetail.project);
      onNotify?.(t(wbMsgs.actionDoneRetry, { id: jobId }));
      await loadMrDetailByIid(mrDetail.iid, mrDetail.project);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleCreateMr = async (e: FormEvent) => {
    e.preventDefault();
    if (!createSource.trim() || !createTitle.trim()) return;
    setBusyAction(true);
    setError(null);
    try {
      const created = await createGitLabMr({
        project: defaultProject || undefined,
        sourceBranch: createSource.trim(),
        targetBranch: createTarget.trim() || "main",
        title: createTitle.trim(),
        description: createDesc,
        draft: createDraft,
        ...(panel.jiraKey ? { ticketId: panel.jiraKey } : {}),
      });
      setShowCreateMr(false);
      onNotify?.(t(wbMsgs.actionDoneCreate, { iid: created.iid }));
      if (created.jiraSync?.attempted && created.jiraSync?.ok) {
        onNotify?.(t(wbMsgs.jiraSyncedToast));
      }
      setSource("gitlab");
      await loadMrDetailByIid(created.iid, defaultProject || undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleCommitAndPush = async (e: FormEvent) => {
    e.preventDefault();
    if (!commitMsg.trim() || typeof commitAndPushGitChanges !== "function") return;
    setBusyAction(true);
    setError(null);
    const activeRepo = localRepoPath || localWorkingTree?.repoPath || panel.repo || undefined;
    try {
      const filesToStage =
        selectedCommitFiles.size > 0 && localWorkingTree?.files
          ? Array.from(selectedCommitFiles)
          : undefined;
      const res = await commitAndPushGitChanges({
        repoPath: activeRepo,
        message: commitMsg.trim(),
        branch: commitBranch.trim() || undefined,
        createBranch: commitCreateBranch,
        push: commitAlsoPush,
        files: filesToStage,
      });
      setShowCommitPush(false);
      if (res.branch) setCreateSource(res.branch);
      onNotify?.(
        t(wbMsgs.commitSuccessToast, {
          hash: res.commitHash || "HEAD",
          branch: res.branch,
          pushed: res.pushed ? t(wbMsgs.commitPushedSuffix) : "",
        }),
      );
      await loadLocalGitContext(activeRepo);
      onRefreshLocal?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyAction(false);
    }
  };

  const handleSyncGit = async () => {
    setSyncingGit(true);
    const activeRepo = localRepoPath || localWorkingTree?.repoPath || panel.repo || undefined;
    try {
      const res = await syncGitBranch({ repoPath: activeRepo, rebase: true });
      if (res.conflicted) {
        onNotify?.(t(wbMsgs.conflictBadge, { n: res.conflictFiles.length }));
      } else {
        onNotify?.(res.detail);
      }
      await loadLocalGitContext(activeRepo);
      onRefreshLocal?.();
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncingGit(false);
    }
  };

  const handleRunLocalCheck = async () => {
    if (!selectedCheckId || typeof runLocalRepoCheck !== "function") return;
    setRunningCheck(true);
    const activeRepo = localRepoPath || localWorkingTree?.repoPath || panel.repo || undefined;
    try {
      const res = await runLocalRepoCheck({ repoPath: activeRepo, checkId: selectedCheckId });
      setLastCheckResult(res);
      setShowCheckLogs(true);
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : String(err));
    } finally {
      setRunningCheck(false);
    }
  };

  const handleSendCheckErrorToAi = () => {
    if (!lastCheckResult || !onSendToAi) return;
    const prompt = [
      `[Local Verify Failure] Script: ${lastCheckResult.label} (${lastCheckResult.checkId})`,
      `Exit code: ${lastCheckResult.exitCode} (${lastCheckResult.durationMs}ms)`,
      `Repository: ${lastCheckResult.repoPath}`,
      "",
      "```log",
      lastCheckResult.output,
      "```",
      "",
      t(wbMsgs.checkSendAiPrompt),
    ].join("\n");
    onSendToAi(prompt, 1);
    onNotify?.(t(wbMsgs.checkSentAiToast));
  };

  const handleLoadMrFromInput = (e: FormEvent) => {
    e.preventDefault();
    const raw = iidInput.trim();
    if (!raw) return;
    const urlRef = parseGitLabMrRefFromUrl(raw);
    if (urlRef) {
      setDefaultProject(urlRef.project);
      setSource("gitlab");
      void loadMrDetailByIid(urlRef.iid, urlRef.project);
      return;
    }
    const num = Number(raw.replace(/^!/, ""));
    if (Number.isInteger(num) && num > 0) {
      setSource("gitlab");
      void loadMrDetailByIid(num, defaultProject || undefined);
      return;
    }
    setError(t(wbMsgs.mrLoadErrInvalid));
  };

  const renderFileSection = (label: string, items: NormalizedFile[], defaultHidden = false) => {
    if (items.length === 0) return null;
    const expanded = !defaultHidden || noiseOpen;
    return (
      <div className="mb-2">
        <button
          type="button"
          onClick={defaultHidden ? () => setNoiseOpen((v) => !v) : undefined}
          className={`flex w-full items-center justify-between px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-white/50 ${
            defaultHidden ? "hover:text-white/80" : "cursor-default"
          }`}
        >
          <span>{label}</span>
          <span className="font-mono tabular-nums">{`${items.length}${defaultHidden ? (expanded ? " −" : " +") : ""}`}</span>
        </button>
        {expanded && (
          <ul className="space-y-0.5 px-1">
            {items.map((f) => {
              const active = selectedFilePath === f.path;
              const isViewed = viewedList.includes(f.path);
              const threadCount = threadCountByFile.get(f.path) ?? 0;
              const name = f.path.split("/").pop() || f.path;
              return (
                <li
                  key={f.id}
                  className={`flex items-center gap-1.5 rounded px-1.5 py-1 text-[11px] transition-colors ${
                    active ? "bg-hud-cyan/15 text-white" : "text-white/75 hover:bg-white/[0.05]"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={isViewed}
                    onChange={() => toggleViewed(f.path)}
                    title={t(wbMsgs.viewedLabel)}
                    className="h-3 w-3 shrink-0 accent-[#22d3ee]"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedFilePath(f.path);
                      const el = document.getElementById(`wb-file-${f.id}`);
                      el?.scrollIntoView({ behavior: "smooth", block: "start" });
                    }}
                    className={`min-w-0 flex-1 truncate text-left ${isViewed ? "line-through opacity-55" : ""}`}
                    title={f.path}
                  >
                    <span className={`mr-1 font-mono text-[10px] font-semibold ${statusTagTone(f.statusTag)}`}>
                      {f.statusTag}
                    </span>
                    {name}
                  </button>
                  {threadCount > 0 && (
                    <span className="shrink-0 font-mono text-[10px] tabular-nums text-hud-amber">
                      {threadCount}
                    </span>
                  )}
                  <span className="shrink-0 font-mono text-[9.5px] tabular-nums text-[#6ee7b7]">
                    {`+${f.block.insertions}`}
                  </span>
                  <span className="shrink-0 font-mono text-[9.5px] tabular-nums text-hud-red">
                    {`-${f.block.deletions}`}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    );
  };

  const renderComposerBox = () => {
    if (!composer) return null;
    const isAsk = composer.mode === "ask";
    return (
      <div className="border-y border-white/12 bg-[#0b1324] px-3 py-2 font-sans">
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[10.5px]">
          <span className="min-w-0 truncate font-mono text-white/65">
            {`${isAsk ? "AI · " : ""}${composer.filePath}${composer.lineNo !== null ? `:${composer.lineNo}` : ""}`}
          </span>
          {!isAsk && (
            <div className="inline-flex items-center gap-1 rounded bg-white/[0.04] p-0.5">
              {(["fix", "question", "suggestion"] as DiffCommentKind[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setComposerKind(k)}
                  className={`rounded px-2 py-0.5 text-[10px] font-medium ${
                    composerKind === k ? "bg-white/15 text-white" : "text-white/55 hover:text-white/85"
                  }`}
                >
                  {kindText(k)}
                </button>
              ))}
            </div>
          )}
        </div>
        <textarea
          value={composerBody}
          onChange={(e) => setComposerBody(e.target.value)}
          rows={2}
          maxLength={1000}
          placeholder={t(isAsk ? wbMsgs.askAiPh : wbMsgs.commentPh)}
          className="w-full resize-y rounded border border-white/12 bg-[#060b16] p-2 text-[11.5px] text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55"
        />
        <div className="mt-1.5 flex items-center justify-end gap-2">
          <button
            type="button"
            onClick={() => {
              setComposer(null);
              setComposerBody("");
            }}
            className="rounded border border-white/12 px-2.5 py-1 text-[11px] text-white/75 hover:bg-white/[0.08]"
          >
            {t(wbMsgs.cancel)}
          </button>
          <button
            type="button"
            disabled={!composerBody.trim()}
            onClick={handleSaveComposer}
            className="rounded bg-hud-cyan/25 px-3 py-1 text-[11px] font-semibold text-white hover:bg-hud-cyan/35 disabled:opacity-40"
          >
            {t(isAsk ? wbMsgs.askAiSend : wbMsgs.saveDraft)}
          </button>
        </div>
      </div>
    );
  };

  const renderInlineDiscussions = (filePath: string, side: DiffCommentSide, lineNo: number | null) => {
    if (lineNo === null || source !== "gitlab" || !mrDetail) return null;
    const matched = mrDetail.discussions.filter((d) => {
      if (!d.position) return false;
      const p = d.position.newPath || d.position.oldPath;
      if (p !== filePath) return false;
      return side === "old" ? d.position.oldLine === lineNo : d.position.newLine === lineNo;
    });
    if (matched.length === 0) return null;
    return (
      <div className="space-y-1.5 border-y border-white/[0.08] bg-[#0a1222] px-3 py-2 font-sans">
        {matched.map((d) => (
          <div key={d.id} className="rounded border border-white/[0.08] bg-[#070d1a] p-2 text-[11px]">
            <div className="mb-1 flex items-center justify-between gap-2 text-[10px]">
              <span className={d.resolved ? "text-[#6ee7b7]" : "text-hud-amber"}>
                {t(d.resolved ? wbMsgs.resolvedTag : wbMsgs.openTag)}
              </span>
              {d.resolvable && (
                <button
                  type="button"
                  disabled={busyAction}
                  onClick={() => void handleResolveThread(d.id, !d.resolved)}
                  className="text-white/60 hover:text-hud-cyan"
                >
                  {t(d.resolved ? wbMsgs.unresolveBtn : wbMsgs.resolveBtn)}
                </button>
              )}
            </div>
            {d.notes.map((n) => (
              <div key={n.id} className="mt-1 first:mt-0">
                <span className="font-semibold text-white/85">{n.authorName}</span>
                <p className="mt-0.5 whitespace-pre-wrap text-white/75">{n.body}</p>
              </div>
            ))}
          </div>
        ))}
      </div>
    );
  };

  const safeMrUrl = mrDetail?.webUrl ? sanitizeSafeHttpUrl(mrDetail.webUrl) : null;

  return (
    <div
      className="fixed inset-0 z-[120] flex flex-col bg-[#050912]/98 text-white backdrop-blur-md"
      role="dialog"
      aria-modal="true"
      aria-label={t(wbMsgs.title)}
      data-testid="review-workbench-modal"
    >
      {/* Top Header + "Merge Readiness" 4-Light Strip */}
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] bg-[#080f1e] px-4 py-2.5">
        <div className="flex min-w-0 flex-wrap items-center gap-2.5">
          <span className="text-sm font-semibold text-white">{t(wbMsgs.title)}</span>
          <div className="inline-flex items-center gap-0.5 rounded-md bg-white/[0.05] p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setSource("gitlab")}
              data-testid="wb-source-gitlab"
              className={`rounded px-2.5 py-1 font-medium whitespace-nowrap ${
                source === "gitlab" ? "bg-hud-cyan/25 text-white" : "text-white/60 hover:text-white"
              }`}
            >
              {t(wbMsgs.sourceGitlab)}
            </button>
            <button
              type="button"
              onClick={() => setSource("local")}
              data-testid="wb-source-local"
              className={`rounded px-2.5 py-1 font-medium whitespace-nowrap ${
                source === "local" ? "bg-hud-cyan/25 text-white" : "text-white/60 hover:text-white"
              }`}
            >
              {t(wbMsgs.sourceLocal)}
            </button>
          </div>

          {source === "local" && localWorkingTree && (
            <div className="flex flex-wrap items-center gap-1.5">
              {localWorkingTree.repos.length > 1 && (
                <select
                  value={localRepoPath || localWorkingTree.repoPath || ""}
                  onChange={(e) => {
                    const nextRepo = e.target.value;
                    setLocalRepoPath(nextRepo);
                    void loadLocalGitContext(nextRepo);
                  }}
                  aria-label={t(wbMsgs.repoSelectAria)}
                  data-testid="wb-repo-select"
                  className="max-w-[200px] rounded border border-white/12 bg-[#060b16] px-2 py-1 text-[11px] text-white outline-none focus:border-hud-cyan/60"
                >
                  {localWorkingTree.repos.map((r) => (
                    <option key={r.path} value={r.path}>
                      {r.kind === "worktree" ? `${r.name} (${t(wbMsgs.worktreeBadge)})` : r.name}
                    </option>
                  ))}
                </select>
              )}
              <div className="inline-flex items-center gap-0.5 rounded bg-white/[0.04] p-0.5 text-[10.5px]">
                <button
                  type="button"
                  onClick={() => setLocalScope("working")}
                  data-testid="wb-local-scope-working"
                  className={`rounded px-2 py-0.5 whitespace-nowrap ${
                    localScope === "working" ? "bg-white/15 text-white" : "text-white/60 hover:text-white"
                  }`}
                >
                  {t(wbMsgs.localScopeWorking, { n: localWorkingTree.totalFiles })}
                </button>
                <button
                  type="button"
                  onClick={() => setLocalScope("commits")}
                  data-testid="wb-local-scope-commits"
                  className={`rounded px-2 py-0.5 whitespace-nowrap ${
                    localScope === "commits" ? "bg-white/15 text-white" : "text-white/60 hover:text-white"
                  }`}
                >
                  {t(wbMsgs.localScopeCommits)}
                </button>
              </div>

              {typeof localWorkingTree.aheadCount === "number" && localWorkingTree.aheadCount > 0 && (
                <span className="font-mono text-[10.5px] tabular-nums text-hud-cyan" aria-label={t(wbMsgs.aheadBadge, { n: localWorkingTree.aheadCount })}>
                  {t(wbMsgs.aheadBadge, { n: localWorkingTree.aheadCount })}
                </span>
              )}
              {typeof localWorkingTree.behindCount === "number" && localWorkingTree.behindCount > 0 && (
                <span className="font-mono text-[10.5px] tabular-nums text-hud-amber" aria-label={t(wbMsgs.behindBadge, { n: localWorkingTree.behindCount })}>
                  {t(wbMsgs.behindBadge, { n: localWorkingTree.behindCount })}
                </span>
              )}
              {localWorkingTree.hasConflicts && (
                <span className="rounded bg-hud-red/20 px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-hud-red">
                  {t(wbMsgs.conflictBadge, { n: localWorkingTree.conflictFiles?.length || 1 })}
                </span>
              )}
              {localWorkingTree.hasRemoteOrigin && (
                <button
                  type="button"
                  disabled={syncingGit}
                  onClick={() => void handleSyncGit()}
                  data-testid="wb-sync-git-btn"
                  className="whitespace-nowrap rounded border border-white/15 bg-white/[0.06] px-2 py-0.5 text-[10.5px] text-white hover:bg-white/[0.12] disabled:opacity-45"
                >
                  {syncingGit ? t(wbMsgs.syncing) : t(wbMsgs.syncBtn)}
                </button>
              )}
            </div>
          )}

          {localWorkingTree?.available && localWorkingTree.files.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setShowCommitPush((v) => !v);
                setShowCreateMr(false);
              }}
              data-testid="wb-commit-push-btn"
              className="whitespace-nowrap rounded border border-[#34d399]/45 bg-[#10b981]/15 px-2.5 py-1 text-[11px] font-medium text-[#d1fae5] hover:bg-[#10b981]/25"
            >
              {t(wbMsgs.commitPushBtn)}
            </button>
          )}

          {tokenSet && !standaloneMode && (
            <button
              type="button"
              onClick={() => {
                setShowCreateMr((v) => !v);
                setShowCommitPush(false);
              }}
              data-testid="wb-create-mr-btn"
              className="whitespace-nowrap rounded border border-hud-cyan/40 bg-hud-cyan/15 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-hud-cyan/25"
            >
              {t(wbMsgs.createMrBtn)}
            </button>
          )}

          {source === "gitlab" && tokenSet && (
            <div className="flex flex-wrap items-center gap-1.5">
              {mrList.length > 0 && (
                <select
                  value={selectedMrIid ?? ""}
                  onChange={(e) => {
                    const num = Number(e.target.value);
                    if (num > 0) void loadMrDetailByIid(num, defaultProject || undefined);
                  }}
                  className="max-w-[240px] rounded border border-white/12 bg-[#060b16] px-2 py-1 text-[11px] text-white outline-none focus:border-hud-cyan/60"
                >
                  <option value="">{t(wbMsgs.mrPickerPh)}</option>
                  {mrList.map((m) => (
                    <option key={m.iid} value={m.iid}>{`!${m.iid} · ${m.title}`}</option>
                  ))}
                </select>
              )}
              <form
                onSubmit={handleLoadMrFromInput}
                className="flex items-center gap-1"
              >
                <input
                  type="text"
                  value={iidInput}
                  onChange={(e) => setIidInput(e.target.value)}
                  placeholder={t(wbMsgs.mrIidPh)}
                  data-testid="wb-mr-iid-input"
                  className="w-40 rounded border border-white/12 bg-[#060b16] px-2 py-1 font-mono text-[11px] text-white placeholder:text-white/35 outline-none focus:border-hud-cyan/60 sm:w-52"
                />
                <button
                  type="submit"
                  data-testid="wb-mr-load-btn"
                  className="rounded border border-white/12 bg-white/[0.06] px-2 py-1 text-[11px] text-white/85 hover:bg-white/[0.12]"
                >
                  {t(wbMsgs.mrLoadBtn)}
                </button>
              </form>
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {source === "gitlab" && mrDetail && (
            <div className="hidden items-center gap-3 border-r border-white/[0.08] pr-3 text-[11px] lg:flex">
              <button
                type="button"
                onClick={() => setRightTab("ci")}
                className={`font-mono ${
                  ciStatus === "passing"
                    ? "text-[#6ee7b7]"
                    : ciStatus === "failing"
                      ? "text-hud-red"
                      : "text-hud-amber"
                }`}
              >
                {`${t(wbMsgs.lightCi)}: ${t(ciStatus === "passing" ? wbMsgs.ok : ciStatus === "failing" ? wbMsgs.fail : wbMsgs.pending)}`}
              </button>
              <span className={`font-mono ${hasConflicts ? "text-hud-red" : "text-[#6ee7b7]"}`}>
                {`${t(wbMsgs.lightConflict)}: ${t(hasConflicts ? wbMsgs.hasConflict : wbMsgs.clean)}`}
              </span>
              <button
                type="button"
                onClick={() => {
                  setThreadFilter("open");
                  setRightTab("threads");
                }}
                className={`font-mono tabular-nums ${openThreadCount > 0 ? "text-hud-amber" : "text-[#6ee7b7]"}`}
              >
                {`${t(wbMsgs.lightThreads)}: ${openThreadCount}`}
              </button>
              <span className={`font-mono ${approved ? "text-[#6ee7b7]" : "text-white/55"}`}>
                {`${t(wbMsgs.lightApproval)}: ${approved ? t(wbMsgs.ok) : "—"}`}
              </span>
            </div>
          )}

          {source === "gitlab" && mrDetail && mrDetail.state === "open" && (
            <>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => void handleToggleApprove()}
                className="whitespace-nowrap rounded border border-white/15 bg-white/[0.06] px-2.5 py-1 text-[11px] text-white hover:bg-white/[0.12] disabled:opacity-45"
              >
                {t(approved ? wbMsgs.unapproveBtn : wbMsgs.approveBtn)}
              </button>
              <button
                type="button"
                disabled={busyAction}
                onClick={() => setShowMergeConfirm((v) => !v)}
                className={`whitespace-nowrap rounded px-3 py-1 text-[11px] font-semibold disabled:opacity-45 ${
                  mergeReady
                    ? "bg-[#10b981] text-[#052e16] hover:opacity-90"
                    : "border border-hud-amber/40 bg-hud-amber/15 text-hud-amber hover:bg-hud-amber/25"
                }`}
              >
                {t(wbMsgs.mergeBtn)}
              </button>
            </>
          )}

          {safeMrUrl && (
            <a
              href={safeMrUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="whitespace-nowrap rounded border border-white/12 px-2.5 py-1 text-[11px] text-hud-cyan hover:bg-white/[0.06]"
            >
              {t(wbMsgs.openGitlab)}
            </a>
          )}
          <button
            type="button"
            onClick={onClose}
            data-testid="wb-close-btn"
            className="whitespace-nowrap rounded border border-white/15 bg-white/[0.06] px-3 py-1 text-[11px] text-white hover:bg-white/[0.12]"
          >
            {t(wbMsgs.close)}
          </button>
        </div>
      </header>

      {/* Inline Commit & Push drawer */}
      {showCommitPush && localWorkingTree?.available && (
        <form
          onSubmit={(e) => void handleCommitAndPush(e)}
          data-testid="wb-commit-push-form"
          className="grid grid-cols-1 gap-2 border-b border-white/[0.08] bg-[#0a1222] px-4 py-3 md:grid-cols-4"
        >
          <div className="md:col-span-4 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-white">{t(wbMsgs.commitPushTitle)}</span>
            <span className="font-mono text-[11px] text-hud-cyan">
              {`${localWorkingTree.repoName} · ${localWorkingTree.branch}${localWorkingTree.isWorktree ? ` · ${t(wbMsgs.worktreeBadge)}` : ""}`}
            </span>
          </div>
          <input
            type="text"
            value={commitMsg}
            onChange={(e) => setCommitMsg(e.target.value)}
            placeholder={t(wbMsgs.commitMsgPh)}
            required
            data-testid="wb-commit-msg"
            className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55 md:col-span-2"
          />
          <input
            type="text"
            value={commitBranch}
            onChange={(e) => setCommitBranch(e.target.value)}
            placeholder={t(wbMsgs.commitBranchPh)}
            data-testid="wb-commit-branch"
            className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 font-mono text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-white/75">
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={commitCreateBranch}
                onChange={(e) => setCommitCreateBranch(e.target.checked)}
                className="accent-[#22d3ee]"
              />
              {t(wbMsgs.commitCreateBranch)}
            </label>
            {localWorkingTree.hasRemoteOrigin && (
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={commitAlsoPush}
                  onChange={(e) => setCommitAlsoPush(e.target.checked)}
                  className="accent-[#22d3ee]"
                />
                {t(wbMsgs.commitAlsoPush)}
              </label>
            )}
          </div>

          {/* Selective Staging in Workbench */}
          {localWorkingTree.files.length > 0 && (
            <div className="md:col-span-4 space-y-1.5 rounded border border-white/[0.07] bg-[#070d18] p-2 text-xs">
              <div className="flex items-center justify-between gap-2 text-[11px]">
                <span className="font-semibold text-white/80">{t(wbMsgs.stageHeading)}</span>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-white/50">
                    {t(wbMsgs.stageCount, {
                      selected: selectedCommitFiles.size,
                      total: localWorkingTree.files.length,
                    })}
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      setSelectedCommitFiles(new Set(localWorkingTree.files.map((f) => f.path)))
                    }
                    className="text-hud-cyan hover:underline"
                  >
                    {t(wbMsgs.stageSelectAll)}
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedCommitFiles(new Set())}
                    className="text-white/50 hover:underline"
                  >
                    {t(wbMsgs.stageClear)}
                  </button>
                </div>
              </div>
              <div className="max-h-36 space-y-1 overflow-y-auto font-mono text-[10.5px]">
                {localWorkingTree.files.map((f) => {
                  const checked = selectedCommitFiles.has(f.path);
                  return (
                    <label
                      key={f.path}
                      className={`flex items-center justify-between gap-2 rounded px-1.5 py-0.5 transition-colors ${
                        checked ? "bg-white/[0.05] text-white" : "text-white/45"
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-1.5 truncate">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => {
                            setSelectedCommitFiles((prev) => {
                              const next = new Set(prev);
                              if (next.has(f.path)) next.delete(f.path);
                              else next.add(f.path);
                              return next;
                            });
                          }}
                          className="accent-[#22d3ee]"
                        />
                        <span className="font-bold text-hud-cyan">{f.status}</span>
                        <span className="truncate">{f.path}</span>
                      </span>
                      <span className="shrink-0 tabular-nums text-white/50">{`+${f.insertions} -${f.deletions}`}</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          <div className="md:col-span-4 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCommitPush(false)}
              className="rounded border border-white/12 px-2.5 py-1 text-xs text-white/75 hover:bg-white/[0.08]"
            >
              {t(wbMsgs.cancel)}
            </button>
            <button
              type="submit"
              disabled={busyAction || !commitMsg.trim()}
              data-testid="wb-commit-push-submit"
              className="rounded bg-[#10b981] px-3 py-1 text-xs font-semibold text-[#052e16] hover:opacity-90 disabled:opacity-45"
            >
              {commitAlsoPush && localWorkingTree.hasRemoteOrigin
                ? t(wbMsgs.commitSubmitPush)
                : t(wbMsgs.commitSubmitLocal)}
            </button>
          </div>
        </form>
      )}

      {/* Inline Create MR drawer */}
      {showCreateMr && (
        <form
          onSubmit={(e) => void handleCreateMr(e)}
          className="grid grid-cols-1 gap-2 border-b border-white/[0.08] bg-[#0a1222] px-4 py-3 md:grid-cols-4"
        >
          <div className="md:col-span-4 text-xs font-semibold text-white">{t(wbMsgs.createMrTitle)}</div>
          {localWorkingTree?.available &&
            (localWorkingTree.totalFiles > 0 ||
              (localWorkingTree.hasRemoteOrigin && !localWorkingTree.remoteOriginBranchExists)) && (
              <div
                data-testid="wb-create-mr-preflight"
                className="md:col-span-4 flex flex-wrap items-center justify-between gap-2 rounded border border-hud-amber/30 bg-[#161209] px-3 py-1.5 text-[11px] text-hud-amber"
              >
                <span>
                  {localWorkingTree.totalFiles > 0
                    ? t(wbMsgs.createMrDirtyWarn, {
                        n: localWorkingTree.totalFiles,
                        branch: localWorkingTree.branch || "HEAD",
                      })
                    : t(wbMsgs.createMrUnpushedWarn, {
                        branch: createSource.trim() || localWorkingTree.branch || "HEAD",
                      })}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setShowCreateMr(false);
                    setShowCommitPush(true);
                  }}
                  className="shrink-0 whitespace-nowrap rounded border border-hud-amber/40 bg-hud-amber/15 px-2 py-0.5 text-[10.5px] font-medium text-white hover:bg-hud-amber/25"
                >
                  {t(wbMsgs.switchToCommitBtn)}
                </button>
              </div>
            )}
          <input
            value={createSource}
            onChange={(e) => setCreateSource(e.target.value)}
            placeholder={t(wbMsgs.createMrSourcePh)}
            required
            className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 font-mono text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55"
          />
          <input
            value={createTarget}
            onChange={(e) => setCreateTarget(e.target.value)}
            placeholder={t(wbMsgs.createMrTargetPh)}
            className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 font-mono text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55"
          />
          <input
            value={createTitle}
            onChange={(e) => setCreateTitle(e.target.value)}
            placeholder={t(wbMsgs.createMrSubjectPh)}
            required
            className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55 md:col-span-2"
          />
          <textarea
            value={createDesc}
            onChange={(e) => setCreateDesc(e.target.value)}
            placeholder={t(wbMsgs.createMrDescPh)}
            rows={2}
            className="rounded border border-white/12 bg-[#060b16] px-2.5 py-1.5 text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/55 md:col-span-3"
          />
          <div className="flex flex-col justify-between gap-2">
            <label className="flex items-center gap-2 text-xs text-white/75">
              <input
                type="checkbox"
                checked={createDraft}
                onChange={(e) => setCreateDraft(e.target.checked)}
                className="accent-[#22d3ee]"
              />
              {t(wbMsgs.createMrDraft)}
            </label>
            <div className="flex items-center justify-end gap-1.5">
              <button
                type="button"
                onClick={() => setShowCreateMr(false)}
                className="rounded border border-white/12 px-2.5 py-1 text-xs text-white/75 hover:bg-white/[0.08]"
              >
                {t(wbMsgs.cancel)}
              </button>
              <button
                type="submit"
                disabled={busyAction}
                className="rounded bg-hud-cyan px-3 py-1 text-xs font-semibold text-hud-bg disabled:opacity-45"
              >
                {t(wbMsgs.createMrSubmit)}
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Inline Merge Confirmation bar */}
      {showMergeConfirm && mrDetail && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hud-amber/30 bg-[#18130a] px-4 py-2.5 text-xs">
          <div className="min-w-0">
            <div className="font-semibold text-white">{t(wbMsgs.mergeConfirmTitle, { iid: mrDetail.iid })}</div>
            {!mergeReady && <p className="mt-0.5 text-hud-amber">{t(wbMsgs.mergeWarnBlocked)}</p>}
            {gitlabUser && (
              <p className="mt-0.5 font-mono text-[10.5px] text-white/55">
                {t(wbMsgs.actingAs, { user: gitlabUser.username })}
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1.5 text-white/80">
              <input
                type="checkbox"
                checked={mergeSquash}
                onChange={(e) => setMergeSquash(e.target.checked)}
                className="accent-[#22d3ee]"
              />
              {t(wbMsgs.mergeSquash)}
            </label>
            <label className="flex items-center gap-1.5 text-white/80">
              <input
                type="checkbox"
                checked={mergeRemoveBranch}
                onChange={(e) => setMergeRemoveBranch(e.target.checked)}
                className="accent-[#22d3ee]"
              />
              {t(wbMsgs.mergeRemoveBranch)}
            </label>
            <button
              type="button"
              onClick={() => setShowMergeConfirm(false)}
              className="rounded border border-white/15 px-2.5 py-1 text-white/75 hover:bg-white/[0.08]"
            >
              {t(wbMsgs.cancel)}
            </button>
            <button
              type="button"
              disabled={busyAction}
              onClick={() => void handleMerge()}
              className="rounded bg-[#10b981] px-3 py-1 font-semibold text-[#052e16] disabled:opacity-45"
            >
              {t(wbMsgs.mergeConfirm)}
            </button>
          </div>
        </div>
      )}

      {source === "gitlab" && !tokenSet && (
        <div className="border-b border-hud-amber/25 bg-[#161209] px-4 py-2 text-xs text-hud-amber">
          {t(wbMsgs.noTokenNotice)}
        </div>
      )}
      {error && (
        <div className="border-b border-hud-red/30 bg-[#1a0b0f] px-4 py-2 text-xs text-[#fecdd3]" role="alert">
          {error}
        </div>
      )}
      {source === "gitlab" && mrDetail?.overflow && (
        <div className="border-b border-hud-amber/25 bg-[#161209] px-4 py-1.5 text-[11px] text-hud-amber">
          {t(wbMsgs.overflowWarn)}
        </div>
      )}

      {/* 3-Column Body */}
      <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[260px_1fr_320px]">
        {/* Left Column: Smart File Tree + Ticket Requirements */}
        <aside className="flex min-h-0 flex-col border-b border-white/[0.08] bg-[#070d19] lg:border-b-0 lg:border-r">
          <div className="flex items-center gap-1 border-b border-white/[0.07] px-2 py-2 text-[11px]">
            <button
              type="button"
              onClick={() => setLeftTab("files")}
              className={`rounded px-2.5 py-1 font-medium ${
                leftTab === "files" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
              }`}
            >
              {t(wbMsgs.leftFiles, { n: files.length })}
            </button>
            <button
              type="button"
              onClick={() => setLeftTab("ticket")}
              className={`rounded px-2.5 py-1 font-medium ${
                leftTab === "ticket" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
              }`}
            >
              {t(wbMsgs.leftTicket)}
            </button>
          </div>
          {leftTab === "files" ? (
            <>
              <div className="space-y-1.5 p-2">
                <input
                  type="text"
                  value={fileFilter}
                  onChange={(e) => setFileFilter(e.target.value)}
                  placeholder={t(wbMsgs.filterPh)}
                  className="w-full rounded border border-white/10 bg-[#050912] px-2.5 py-1.5 text-[11px] text-white placeholder:text-white/35 outline-none focus:border-hud-cyan/50"
                />
                {files.length > 0 && (
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2 px-0.5 text-[10.5px]">
                      <span
                        data-testid="wb-viewed-progress"
                        className="font-mono tabular-nums text-white/60"
                      >
                        {t(wbMsgs.viewedProgress, { done: viewedCountInFiles, total: files.length })}
                      </span>
                      <button
                        type="button"
                        onClick={() => setUnviewedOnly((v) => !v)}
                        data-testid="wb-unviewed-toggle"
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                          unviewedOnly
                            ? "border-hud-cyan/45 bg-hud-cyan/15 text-white"
                            : "border-white/10 text-white/55 hover:text-white"
                        }`}
                      >
                        {t(wbMsgs.unviewedOnly)}
                      </button>
                    </div>
                    <div className="h-1 w-full overflow-hidden rounded-full bg-white/[0.08]">
                      <div
                        className="h-full bg-[#10b981] transition-all"
                        style={{
                          width: `${Math.round((viewedCountInFiles / files.length) * 100)}%`,
                        }}
                      />
                    </div>
                  </div>
                )}
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto pb-3">
                {renderFileSection(t(wbMsgs.groupCore), groupedFiles.core)}
                {renderFileSection(t(wbMsgs.groupTest), groupedFiles.test)}
                {renderFileSection(t(wbMsgs.groupNoise), groupedFiles.noise, true)}
              </div>
            </>
          ) : (
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-xs">
              <div>
                <div className="font-mono text-[11px] text-hud-cyan">{panel.jiraKey || t(wbMsgs.leftTicket)}</div>
                <h3 className="mt-0.5 font-semibold text-white">{panel.title}</h3>
              </div>
              {linkedGate && (
                <div className="rounded border border-hud-amber/30 bg-[#161209] p-2 text-[11px] text-hud-amber">
                  {linkedGate.question}
                </div>
              )}
              {panel.branch && (
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-white/45">{t(wbMsgs.ticketBranch)}</div>
                  <div className="font-mono text-[11px] text-white/80">{panel.branch}</div>
                </div>
              )}
              {panel.repo && (
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-white/45">{t(wbMsgs.ticketRepo)}</div>
                  <div className="font-mono text-[11px] text-white/80">{panel.repo}</div>
                </div>
              )}
              {mrDetail?.description && (
                <p className="whitespace-pre-wrap rounded border border-white/[0.08] bg-[#050912] p-2 text-[11px] text-white/75">
                  {mrDetail.description}
                </p>
              )}
              {panel.scratchpad && (
                <p className="whitespace-pre-wrap rounded border border-white/[0.08] bg-[#050912] p-2 text-[11px] text-white/75">
                  {panel.scratchpad}
                </p>
              )}
              {linkedTasks.length > 0 && (
                <div>
                  <div className="mb-1 text-[10px] uppercase tracking-wider text-white/45">
                    {t(wbMsgs.ticketTasks)}
                  </div>
                  <ul className="space-y-1">
                    {linkedTasks.slice(0, 6).map((tk) => (
                      <li key={tk.taskId} className="truncate text-[11px] text-white/75">
                        <span className="mr-1.5 font-mono text-[10px] text-hud-cyan">{tk.status}</span>
                        {tk.title || tk.taskId}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </aside>

        {/* Center Column: Full Diff Reader */}
        <main className="flex min-h-0 flex-col bg-[#050912]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.07] bg-[#070d19] px-3 py-1.5 text-[11px]">
            <div className="flex items-center gap-2">
              <div className="inline-flex rounded bg-white/[0.05] p-0.5">
                <button
                  type="button"
                  onClick={() => setDiffMode("unified")}
                  className={`rounded px-2 py-0.5 ${diffMode === "unified" ? "bg-white/15 text-white" : "text-white/55"}`}
                >
                  {t(wbMsgs.modeUnified)}
                </button>
                <button
                  type="button"
                  onClick={() => setDiffMode("split")}
                  className={`rounded px-2 py-0.5 ${diffMode === "split" ? "bg-white/15 text-white" : "text-white/55"}`}
                >
                  {t(wbMsgs.modeSplit)}
                </button>
              </div>
              <label className="flex items-center gap-1.5 text-white/65">
                <input
                  type="checkbox"
                  checked={ignoreWhitespace}
                  onChange={(e) => setIgnoreWhitespace(e.target.checked)}
                  className="accent-[#22d3ee]"
                />
                {t(wbMsgs.ignoreWs)}
              </label>
              {selectedFilePath && (
                <button
                  type="button"
                  onClick={() => setFocusSingleFile((v) => !v)}
                  className={`rounded border px-2 py-0.5 ${
                    focusSingleFile
                      ? "border-hud-cyan/45 bg-hud-cyan/15 text-white"
                      : "border-white/12 text-white/65"
                  }`}
                >
                  {t(focusSingleFile ? wbMsgs.focusedFile : wbMsgs.allFiles)}
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <span className="hidden text-[10.5px] text-white/40 xl:inline">{t(wbMsgs.shortcutsHint)}</span>
              {source === "gitlab" && mrDetail && (
                <>
                  {lastSyncedAtMs && (
                    <span
                      data-testid="wb-last-synced"
                      className="hidden font-mono text-[10.5px] tabular-nums text-white/50 sm:inline"
                    >
                      {t(wbMsgs.lastSynced, {
                        time: new Date(lastSyncedAtMs).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                          second: "2-digit",
                        }),
                      })}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => setAutoRefresh((v) => !v)}
                    data-testid="wb-autorefresh-toggle"
                    className={`rounded border px-2 py-0.5 text-[10.5px] whitespace-nowrap ${
                      autoRefresh
                        ? "border-hud-cyan/40 bg-hud-cyan/15 text-white"
                        : "border-white/12 text-white/55 hover:text-white"
                    }`}
                  >
                    {t(autoRefresh ? wbMsgs.autoRefreshOn : wbMsgs.autoRefreshOff)}
                  </button>
                  <button
                    type="button"
                    onClick={() => void loadMrDetailByIid(mrDetail.iid, mrDetail.project)}
                    data-testid="wb-refresh-btn"
                    className="rounded border border-white/12 px-2 py-0.5 text-white/75 hover:bg-white/[0.08]"
                  >
                    {t(wbMsgs.refresh)}
                  </button>
                </>
              )}
              {source === "local" && (
                <button
                  type="button"
                  onClick={() => {
                    void loadLocalGitContext();
                    onRefreshLocal?.();
                  }}
                  data-testid="wb-local-refresh-btn"
                  className="rounded border border-white/12 px-2 py-0.5 text-white/75 hover:bg-white/[0.08]"
                >
                  {t(wbMsgs.refresh)}
                </button>
              )}
            </div>
          </div>

          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
            {source === "local" && availableChecks.length > 0 && (
              <div
                className="space-y-1.5 rounded-lg border border-white/[0.08] bg-[#070e1c] p-2.5 text-[11px]"
                data-testid="wb-local-checks"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-white/80">
                      {t(wbMsgs.checksHeading)}
                    </span>
                    <select
                      value={selectedCheckId}
                      onChange={(e) => setSelectedCheckId(e.target.value)}
                      className="rounded border border-white/12 bg-[#060b16] px-2 py-0.5 font-mono text-[10.5px] text-white outline-none focus:border-hud-cyan/50"
                    >
                      {availableChecks.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={runningCheck || !selectedCheckId}
                      onClick={() => void handleRunLocalCheck()}
                      data-testid="wb-run-check-btn"
                      className="rounded border border-hud-cyan/40 bg-hud-cyan/15 px-2.5 py-0.5 text-[10.5px] font-medium text-white hover:bg-hud-cyan/25 disabled:opacity-45"
                    >
                      {runningCheck ? t(wbMsgs.runningCheck) : t(wbMsgs.runCheckBtn)}
                    </button>
                  </div>
                </div>

                {lastCheckResult && (
                  <div className="space-y-1 rounded border border-white/[0.06] bg-[#050a14] p-2 text-[10.5px]">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={`font-semibold ${
                            lastCheckResult.passed ? "text-[#6ee7b7]" : "text-hud-red"
                          }`}
                        >
                          {lastCheckResult.passed
                            ? t(wbMsgs.checkPassed)
                            : t(wbMsgs.checkFailed, { code: lastCheckResult.exitCode })}
                        </span>
                        <span className="font-mono text-white/50">
                          {t(wbMsgs.checkDuration, { ms: lastCheckResult.durationMs })}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        {!lastCheckResult.passed && onSendToAi && (
                          <button
                            type="button"
                            onClick={handleSendCheckErrorToAi}
                            data-testid="wb-check-send-ai"
                            className="rounded bg-hud-red/20 px-2 py-0.5 text-[10px] font-semibold text-[#fecdd3] hover:bg-hud-red/30"
                          >
                            {t(wbMsgs.checkSendAiBtn)}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => setShowCheckLogs((v) => !v)}
                          className="font-mono text-[10px] text-white/55 hover:text-white"
                        >
                          {showCheckLogs ? "[-]" : "[+]"}
                        </button>
                      </div>
                    </div>
                    {showCheckLogs && lastCheckResult.output && (
                      <pre className="max-h-48 overflow-y-auto whitespace-pre-wrap rounded bg-black/40 p-2 font-mono text-[10px] text-white/80">
                        {lastCheckResult.output}
                      </pre>
                    )}
                  </div>
                )}
              </div>
            )}

            {loading ? (
              <p className="py-10 text-center text-xs text-white/50">{t(wbMsgs.loading)}</p>
            ) : displayedFiles.length === 0 ? (
              <p className="py-10 text-center text-xs text-white/50">{t(wbMsgs.emptyDiff)}</p>
            ) : (
              displayedFiles.map((f) => {
                const isCollapsed = Boolean(collapsedFiles[f.id]);
                const isViewed = viewedList.includes(f.path);
                return (
                  <section
                    key={f.id}
                    id={`wb-file-${f.id}`}
                    className="overflow-hidden rounded-lg border border-white/[0.09] bg-[#070d1a]"
                  >
                    <div className="sticky top-0 z-10 flex items-center justify-between gap-2 border-b border-white/[0.08] bg-[#0a1222] px-3 py-1.5 text-[11px]">
                      <button
                        type="button"
                        onClick={() =>
                          setCollapsedFiles((prev) => ({ ...prev, [f.id]: !prev[f.id] }))
                        }
                        className="flex min-w-0 flex-1 items-center gap-2 text-left font-mono text-hud-cyan"
                      >
                        <span className="text-white/50">{isCollapsed ? "▸" : "▾"}</span>
                        <span className="truncate">{f.path}</span>
                      </button>
                      <div className="flex shrink-0 items-center gap-2.5">
                        <span className="font-mono text-[10.5px] tabular-nums text-[#6ee7b7]">{`+${f.block.insertions}`}</span>
                        <span className="font-mono text-[10.5px] tabular-nums text-hud-red">{`-${f.block.deletions}`}</span>
                        <label className="flex items-center gap-1 text-[10.5px] text-white/65">
                          <input
                            type="checkbox"
                            checked={isViewed}
                            onChange={() => toggleViewed(f.path)}
                            className="accent-[#22d3ee]"
                          />
                          {t(wbMsgs.viewedLabel)}
                        </label>
                      </div>
                    </div>

                    {!isCollapsed && (
                      <div className="overflow-x-auto font-mono text-[11px] leading-relaxed">
                        {diffMode === "unified" ? (
                          <div>
                            {f.block.lines.map((line, i) => {
                              const commentable =
                                line.kind === "add" || line.kind === "del" || line.kind === "context";
                              const side: DiffCommentSide = line.kind === "del" ? "old" : "new";
                              const lineNo =
                                line.kind === "del"
                                  ? line.oldLineNo
                                  : (line.newLineNo ?? line.oldLineNo);
                              const targetKey = `${f.id}:${side}:${lineNo ?? i}`;
                              return (
                                <div key={targetKey}>
                                  <div
                                    className={`group flex items-start gap-1.5 px-2 py-px ${
                                      line.kind === "add"
                                        ? "bg-[#10b981]/12 text-[#a7f3d0]"
                                        : line.kind === "del"
                                          ? "bg-hud-red/12 text-[#fecdd3]"
                                          : line.kind === "hunk" || line.kind === "meta"
                                            ? "bg-white/[0.03] text-hud-cyan"
                                            : "text-white/75 hover:bg-white/[0.03]"
                                    }`}
                                  >
                                    <span className="w-8 shrink-0 select-none text-right tabular-nums text-white/30">
                                      {line.oldLineNo ?? ""}
                                    </span>
                                    <span className="w-8 shrink-0 select-none text-right tabular-nums text-white/40">
                                      {line.newLineNo ?? ""}
                                    </span>
                                    {commentable && lineNo !== null ? (
                                      <span className="flex w-8 shrink-0 items-center justify-center gap-0.5 opacity-35 transition-opacity group-hover:opacity-100">
                                        <button
                                          type="button"
                                          title={t(wbMsgs.addCommentTitle, { line: lineNo })}
                                          onClick={() => {
                                            setComposer({
                                              mode: "comment",
                                              targetKey,
                                              filePath: f.path,
                                              oldPath: f.oldPath,
                                              side,
                                              lineNo,
                                              codeLine: line.text,
                                            });
                                            setComposerKind("fix");
                                            setComposerBody("");
                                          }}
                                          className="rounded px-0.5 text-hud-cyan hover:bg-hud-cyan/20"
                                        >
                                          {"+"}
                                        </button>
                                        {onSendToAi && (
                                          <button
                                            type="button"
                                            title={t(wbMsgs.askAiTitle, { line: lineNo })}
                                            onClick={() => {
                                              setComposer({
                                                mode: "ask",
                                                targetKey,
                                                filePath: f.path,
                                                oldPath: f.oldPath,
                                                side,
                                                lineNo,
                                                codeLine: line.text,
                                              });
                                              setComposerBody("");
                                            }}
                                            className="rounded px-0.5 text-hud-amber hover:bg-hud-amber/20"
                                          >
                                            {"?"}
                                          </button>
                                        )}
                                      </span>
                                    ) : (
                                      <span className="w-8 shrink-0" />
                                    )}
                                    <span className="min-w-0 flex-1 whitespace-pre">
                                      {line.kind === "hunk" || line.kind === "meta"
                                        ? line.text
                                        : tokenizeCodeLine(line.text, f.path).map((tk, ti) => (
                                            <span key={ti} className={codeTokenClass(tk.kind)}>
                                              {tk.text}
                                            </span>
                                          ))}
                                    </span>
                                  </div>
                                  {composer?.targetKey === targetKey && renderComposerBox()}
                                  {commentable && renderInlineDiscussions(f.path, side, lineNo)}
                                </div>
                              );
                            })}
                          </div>
                        ) : (
                          <div className="min-w-[680px]">
                            {f.block.splitRows.map((row, i) => {
                              if (row.kind === "hunk" || row.kind === "meta") {
                                return (
                                  <div key={`${f.id}-h-${i}`} className="bg-white/[0.03] px-2.5 py-0.5 text-hud-cyan">
                                    {row.hunkText}
                                  </div>
                                );
                              }
                              const wsEqual =
                                ignoreWhitespace &&
                                row.left?.kind === "del" &&
                                row.right?.kind === "add" &&
                                normalizeWhitespace(row.left.text) === normalizeWhitespace(row.right.text);
                              const leftNo = row.left?.lineNo ?? null;
                              const rightNo = row.right?.lineNo ?? null;
                              const leftKey = `${f.id}:old:${leftNo ?? i}`;
                              const rightKey = `${f.id}:new:${rightNo ?? i}`;
                              const leftCanComment = leftNo !== null && Boolean(row.left) && row.left?.kind !== "empty";
                              const rightCanComment = rightNo !== null && Boolean(row.right) && row.right?.kind !== "empty";
                              return (
                                <div key={`${f.id}-r-${i}`}>
                                  <div className="grid grid-cols-2 divide-x divide-white/[0.07]">
                                    <div
                                      className={`group flex items-start gap-1.5 px-2 py-px ${
                                        row.left?.kind === "del" && !wsEqual
                                          ? "bg-hud-red/12 text-[#fecdd3]"
                                          : "text-white/75"
                                      }`}
                                    >
                                      <span className="w-7 shrink-0 select-none text-right tabular-nums text-white/30">
                                        {leftNo ?? ""}
                                      </span>
                                      {leftCanComment ? (
                                        <span className="flex w-8 shrink-0 items-center justify-center gap-0.5 opacity-35 transition-opacity group-hover:opacity-100">
                                          <button
                                            type="button"
                                            title={t(wbMsgs.addCommentTitle, { line: leftNo })}
                                            onClick={() => {
                                              setComposer({
                                                mode: "comment",
                                                targetKey: leftKey,
                                                filePath: f.path,
                                                oldPath: f.oldPath,
                                                side: "old",
                                                lineNo: leftNo,
                                                codeLine: row.left?.text ?? "",
                                              });
                                              setComposerKind("fix");
                                              setComposerBody("");
                                            }}
                                            className="rounded px-0.5 text-hud-cyan hover:bg-hud-cyan/20"
                                          >
                                            {"+"}
                                          </button>
                                          {onSendToAi && (
                                            <button
                                              type="button"
                                              title={t(wbMsgs.askAiTitle, { line: leftNo })}
                                              onClick={() => {
                                                setComposer({
                                                  mode: "ask",
                                                  targetKey: leftKey,
                                                  filePath: f.path,
                                                  oldPath: f.oldPath,
                                                  side: "old",
                                                  lineNo: leftNo,
                                                  codeLine: row.left?.text ?? "",
                                                });
                                                setComposerBody("");
                                              }}
                                              className="rounded px-0.5 text-hud-amber hover:bg-hud-amber/20"
                                            >
                                              {"?"}
                                            </button>
                                          )}
                                        </span>
                                      ) : (
                                        <span className="w-8 shrink-0" />
                                      )}
                                      <span className="min-w-0 flex-1 whitespace-pre">
                                        {tokenizeCodeLine(row.left?.text ?? "", f.path).map((tk, ti) => (
                                          <span key={ti} className={codeTokenClass(tk.kind)}>
                                            {tk.text}
                                          </span>
                                        ))}
                                      </span>
                                    </div>
                                    <div
                                      className={`group flex items-start gap-1.5 px-2 py-px ${
                                        row.right?.kind === "add" && !wsEqual
                                          ? "bg-[#10b981]/12 text-[#a7f3d0]"
                                          : "text-white/75"
                                      }`}
                                    >
                                      <span className="w-7 shrink-0 select-none text-right tabular-nums text-white/40">
                                        {rightNo ?? ""}
                                      </span>
                                      {rightCanComment ? (
                                        <span className="flex w-8 shrink-0 items-center justify-center gap-0.5 opacity-35 transition-opacity group-hover:opacity-100">
                                          <button
                                            type="button"
                                            title={t(wbMsgs.addCommentTitle, { line: rightNo })}
                                            onClick={() => {
                                              setComposer({
                                                mode: "comment",
                                                targetKey: rightKey,
                                                filePath: f.path,
                                                oldPath: f.oldPath,
                                                side: "new",
                                                lineNo: rightNo,
                                                codeLine: row.right?.text ?? "",
                                              });
                                              setComposerKind("fix");
                                              setComposerBody("");
                                            }}
                                            className="rounded px-0.5 text-hud-cyan hover:bg-hud-cyan/20"
                                          >
                                            {"+"}
                                          </button>
                                          {onSendToAi && (
                                            <button
                                              type="button"
                                              title={t(wbMsgs.askAiTitle, { line: rightNo })}
                                              onClick={() => {
                                                setComposer({
                                                  mode: "ask",
                                                  targetKey: rightKey,
                                                  filePath: f.path,
                                                  oldPath: f.oldPath,
                                                  side: "new",
                                                  lineNo: rightNo,
                                                  codeLine: row.right?.text ?? "",
                                                });
                                                setComposerBody("");
                                              }}
                                              className="rounded px-0.5 text-hud-amber hover:bg-hud-amber/20"
                                            >
                                              {"?"}
                                            </button>
                                          )}
                                        </span>
                                      ) : (
                                        <span className="w-8 shrink-0" />
                                      )}
                                      <span className="min-w-0 flex-1 whitespace-pre">
                                        {tokenizeCodeLine(row.right?.text ?? "", f.path).map((tk, ti) => (
                                          <span key={ti} className={codeTokenClass(tk.kind)}>
                                            {tk.text}
                                          </span>
                                        ))}
                                      </span>
                                    </div>
                                  </div>
                                  {(composer?.targetKey === leftKey || composer?.targetKey === rightKey) && renderComposerBox()}
                                  {renderInlineDiscussions(f.path, "old", leftNo)}
                                  {rightNo !== leftNo && renderInlineDiscussions(f.path, "new", rightNo)}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    )}
                  </section>
                );
              })
            )}
          </div>
        </main>

        {/* Right Column: Live Context (Threads | CI Failure | Draft Tray) */}
        <aside className="flex min-h-0 flex-col border-t border-white/[0.08] bg-[#070d19] lg:border-l lg:border-t-0">
          <div className="flex items-center gap-1 border-b border-white/[0.07] px-2 py-2 text-[11px]">
            <button
              type="button"
              onClick={() => setRightTab("drafts")}
              className={`rounded px-2 py-1 font-medium whitespace-nowrap ${
                rightTab === "drafts" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
              }`}
            >
              {t(wbMsgs.rightDrafts, { n: draftComments.length })}
            </button>
            <button
              type="button"
              onClick={() => setRightTab("threads")}
              className={`rounded px-2 py-1 font-medium whitespace-nowrap ${
                rightTab === "threads" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
              }`}
            >
              {t(wbMsgs.rightThreads, { n: openThreadCount })}
            </button>
            <button
              type="button"
              onClick={() => setRightTab("ci")}
              className={`rounded px-2 py-1 font-medium whitespace-nowrap ${
                rightTab === "ci" ? "bg-white/12 text-white" : "text-white/55 hover:text-white"
              }`}
            >
              {t(wbMsgs.rightCi, { n: mrDetail?.pipeline?.failedJobs.length ?? 0 })}
            </button>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-3 text-xs">
            {rightTab === "drafts" && (
              <div className="space-y-3">
                {draftComments.length === 0 ? (
                  <p className="text-[11px] text-white/50">{t(wbMsgs.draftEmpty)}</p>
                ) : (
                  <>
                    <div className="flex flex-wrap gap-1.5">
                      {onSendToAi && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleSendDrafts("ai")}
                          className="rounded bg-hud-cyan/20 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-hud-cyan/30 disabled:opacity-45"
                        >
                          {t(wbMsgs.sendToAi)}
                        </button>
                      )}
                      {source === "gitlab" && mrDetail && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleSendDrafts("gitlab")}
                          className="rounded border border-[#34d399]/40 bg-[#10b981]/20 px-2.5 py-1.5 text-[11px] font-medium text-[#d1fae5] hover:bg-[#10b981]/30 disabled:opacity-45"
                        >
                          {t(wbMsgs.sendToGitlab)}
                        </button>
                      )}
                      {source === "gitlab" && mrDetail && onSendToAi && (
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleSendDrafts("both")}
                          className="rounded bg-hud-cyan px-2.5 py-1.5 text-[11px] font-semibold text-hud-bg hover:opacity-90 disabled:opacity-45"
                        >
                          {t(wbMsgs.sendToBoth)}
                        </button>
                      )}
                    </div>
                    <ul className="divide-y divide-white/[0.06]">
                      {draftComments.map((c) => {
                        const isEditing = editingDraftId === c.id;
                        return (
                          <li key={c.id} className="py-2 text-[11px]">
                            <div className="flex items-center justify-between gap-2">
                              <span className={`font-semibold ${kindTone(c.kind)}`}>{kindText(c.kind)}</span>
                              <div className="flex items-center gap-2">
                                {!isEditing && (
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setEditingDraftId(c.id);
                                      setEditingDraftBody(c.body);
                                      setEditingDraftKind(c.kind);
                                    }}
                                    className="text-[10px] text-white/55 hover:text-hud-cyan"
                                  >
                                    {t(wbMsgs.editBtn)}
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (isEditing) setEditingDraftId(null);
                                    persistComments((prev) => prev.filter((x) => x.id !== c.id));
                                  }}
                                  className="text-[10px] text-white/45 hover:text-hud-red"
                                >
                                  {t(wbMsgs.deleteBtn)}
                                </button>
                              </div>
                            </div>
                            <div className="truncate font-mono text-[10px] text-white/50">
                              {`${c.filePath}${c.lineNo !== null ? `:${c.lineNo}` : ""}`}
                            </div>
                            {isEditing ? (
                              <div className="mt-1.5 space-y-1.5">
                                <div className="inline-flex items-center gap-1 rounded bg-white/[0.04] p-0.5">
                                  {(["fix", "question", "suggestion"] as DiffCommentKind[]).map((k) => (
                                    <button
                                      key={k}
                                      type="button"
                                      onClick={() => setEditingDraftKind(k)}
                                      className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                                        editingDraftKind === k
                                          ? "bg-white/15 text-white"
                                          : "text-white/55 hover:text-white/85"
                                      }`}
                                    >
                                      {kindText(k)}
                                    </button>
                                  ))}
                                </div>
                                <textarea
                                  value={editingDraftBody}
                                  onChange={(e) => setEditingDraftBody(e.target.value)}
                                  rows={2}
                                  maxLength={1000}
                                  className="w-full resize-y rounded border border-white/12 bg-[#050912] p-1.5 text-[11px] text-white outline-none focus:border-hud-cyan/55"
                                />
                                <div className="flex justify-end gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => setEditingDraftId(null)}
                                    className="rounded border border-white/12 px-2 py-0.5 text-[10.5px] text-white/70 hover:bg-white/[0.08]"
                                  >
                                    {t(wbMsgs.cancel)}
                                  </button>
                                  <button
                                    type="button"
                                    disabled={!editingDraftBody.trim()}
                                    onClick={() => {
                                      const nextBody = editingDraftBody.trim();
                                      if (!nextBody) return;
                                      persistComments((prev) =>
                                        prev.map((x) =>
                                          x.id === c.id
                                            ? { ...x, body: nextBody, kind: editingDraftKind }
                                            : x,
                                        ),
                                      );
                                      setEditingDraftId(null);
                                    }}
                                    className="rounded bg-hud-cyan/25 px-2.5 py-0.5 text-[10.5px] font-semibold text-white hover:bg-hud-cyan/35 disabled:opacity-40"
                                  >
                                    {t(wbMsgs.saveBtn)}
                                  </button>
                                </div>
                              </div>
                            ) : (
                              <p className="mt-0.5 whitespace-pre-wrap text-white/85">{c.body}</p>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </>
                )}

                {sentComments.length > 0 && (
                  <div className="border-t border-white/[0.08] pt-3">
                    <div className="mb-1.5 flex items-center justify-between gap-2 text-[10.5px]">
                      <span className="font-semibold text-white/55">
                        {t(wbMsgs.sentSection, { n: sentComments.length })}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          persistComments((prev) =>
                            prev.filter((x) => !(x.panelId === panel.id && x.status === "sent")),
                          )
                        }
                        className="text-[10px] text-white/50 hover:text-hud-red"
                      >
                        {t(wbMsgs.clearSentBtn)}
                      </button>
                    </div>
                    <ul className="divide-y divide-white/[0.05]">
                      {sentComments.map((c) => (
                        <li key={c.id} className="py-1.5 text-[10.5px] opacity-75">
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate font-mono text-[10px] text-white/55">
                              {`${c.filePath}${c.lineNo !== null ? `:${c.lineNo}` : ""}`}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                persistComments((prev) =>
                                  prev.map((x) =>
                                    x.id === c.id ? { ...x, status: "draft" as const } : x,
                                  ),
                                )
                              }
                              className="shrink-0 text-[10px] text-hud-cyan hover:underline"
                            >
                              {t(wbMsgs.reopenBtn)}
                            </button>
                          </div>
                          <p className="mt-0.5 line-clamp-2 whitespace-pre-wrap text-white/70">{c.body}</p>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}

            {rightTab === "threads" && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="inline-flex rounded bg-white/[0.05] p-0.5 text-[10.5px]">
                    <button
                      type="button"
                      onClick={() => setThreadFilter("open")}
                      className={`rounded px-2 py-0.5 ${threadFilter === "open" ? "bg-white/15 text-white" : "text-white/55"}`}
                    >
                      {t(wbMsgs.threadsOpen)}
                    </button>
                    <button
                      type="button"
                      onClick={() => setThreadFilter("all")}
                      className={`rounded px-2 py-0.5 ${threadFilter === "all" ? "bg-white/15 text-white" : "text-white/55"}`}
                    >
                      {t(wbMsgs.threadsAll)}
                    </button>
                  </div>
                  {openThreadCount > 0 && onSendToAi && (
                    <button
                      type="button"
                      onClick={handleSendOpenThreadsToAi}
                      className="rounded bg-hud-cyan/25 px-2 py-1 text-[10.5px] font-semibold text-white hover:bg-hud-cyan/35"
                    >
                      {t(wbMsgs.sendOpenThreadsAi)}
                    </button>
                  )}
                </div>
                {source === "gitlab" && mrDetail && (
                  <form
                    onSubmit={(e) => void handlePostGeneralComment(e)}
                    className="space-y-1.5 rounded border border-white/[0.08] bg-[#050912] p-2"
                  >
                    <textarea
                      value={generalCommentBody}
                      onChange={(e) => setGeneralCommentBody(e.target.value)}
                      rows={2}
                      maxLength={2000}
                      placeholder={t(wbMsgs.generalCommentPh)}
                      data-testid="wb-general-comment-input"
                      className="w-full resize-y rounded border border-white/10 bg-[#080f1e] p-1.5 text-[11px] text-white placeholder:text-white/35 outline-none focus:border-hud-cyan/55"
                    />
                    <div className="flex justify-end">
                      <button
                        type="submit"
                        disabled={busyAction || !generalCommentBody.trim()}
                        data-testid="wb-general-comment-submit"
                        className="rounded border border-hud-cyan/40 bg-hud-cyan/15 px-2.5 py-1 text-[10.5px] font-medium text-white hover:bg-hud-cyan/25 disabled:opacity-40"
                      >
                        {t(wbMsgs.generalCommentSend)}
                      </button>
                    </div>
                  </form>
                )}
                {visibleThreads.length === 0 ? (
                  <p className="text-[11px] text-white/50">{t(wbMsgs.noThreads)}</p>
                ) : (
                  <div className="space-y-2">
                    {visibleThreads.map((d) => {
                      const locPath = d.position?.newPath || d.position?.oldPath;
                      const locLine = d.position?.newLine ?? d.position?.oldLine;
                      return (
                        <div key={d.id} className="rounded border border-white/[0.08] bg-[#050912] p-2.5 text-[11px]">
                          <div className="flex items-center justify-between gap-2 text-[10px]">
                            <span className={d.resolved ? "text-[#6ee7b7]" : "text-hud-amber"}>
                              {t(d.resolved ? wbMsgs.resolvedTag : wbMsgs.openTag)}
                            </span>
                            {d.resolvable && (
                              <button
                                type="button"
                                disabled={busyAction}
                                onClick={() => void handleResolveThread(d.id, !d.resolved)}
                                className="text-white/60 hover:text-hud-cyan"
                              >
                                {t(d.resolved ? wbMsgs.unresolveBtn : wbMsgs.resolveBtn)}
                              </button>
                            )}
                          </div>
                          {locPath && (
                            <div className="mt-1 truncate font-mono text-[10px] text-hud-cyan">
                              {`${locPath}${locLine ? `:${locLine}` : ""}`}
                            </div>
                          )}
                          <div className="mt-1 space-y-1">
                            {d.notes.map((n) => (
                              <div key={n.id}>
                                <span className="font-semibold text-white/90">{n.authorName}</span>
                                <p className="whitespace-pre-wrap text-white/75">{n.body}</p>
                              </div>
                            ))}
                          </div>
                          <div className="mt-2 flex gap-1.5">
                            <input
                              value={replyDrafts[d.id] || ""}
                              onChange={(e) =>
                                setReplyDrafts((prev) => ({ ...prev, [d.id]: e.target.value }))
                              }
                              placeholder={t(wbMsgs.replyPh)}
                              className="min-w-0 flex-1 rounded border border-white/10 bg-[#080f1e] px-2 py-1 text-[10.5px] text-white placeholder:text-white/35 outline-none focus:border-hud-cyan/55"
                            />
                            <button
                              type="button"
                              disabled={busyAction || !(replyDrafts[d.id] || "").trim()}
                              onClick={() => void handleReplyThread(d.id)}
                              className="rounded border border-white/12 bg-white/[0.06] px-2 py-1 text-[10.5px] text-white hover:bg-white/[0.12] disabled:opacity-40"
                            >
                              {t(wbMsgs.replySend)}
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {rightTab === "ci" && (
              <div className="space-y-3">
                {!mrDetail?.pipeline?.failedJobs.length ? (
                  <p className="text-[11px] text-white/50">{t(wbMsgs.noCiFail)}</p>
                ) : (
                  mrDetail.pipeline.failedJobs.map((job) => (
                    <div key={job.id} className="space-y-2 rounded border border-hud-red/30 bg-[#14090d] p-2.5 text-[11px]">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="truncate font-semibold text-white">{job.name}</div>
                          <div className="font-mono text-[10px] text-hud-red">{`${job.stage} · ${job.status}`}</div>
                        </div>
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void handleRetryJob(job.id)}
                          className="shrink-0 rounded border border-white/15 bg-white/[0.08] px-2 py-1 text-[10.5px] text-white hover:bg-white/[0.15] disabled:opacity-45"
                        >
                          {t(wbMsgs.retryJob)}
                        </button>
                      </div>
                      {job.logExcerpt && (
                        <>
                          <pre className="max-h-56 overflow-auto rounded bg-[#050912] p-2 font-mono text-[10px] leading-relaxed text-[#fecdd3]">
                            {job.logExcerpt}
                          </pre>
                          {onSendToAi && (
                            <button
                              type="button"
                              onClick={() => {
                                const prompt = formatCiFailurePrompt({
                                  jiraKey: panel.jiraKey,
                                  mrIid: mrDetail.iid,
                                  branch: mrDetail.sourceBranch,
                                  jobName: job.name,
                                  stage: job.stage,
                                  logExcerpt: job.logExcerpt,
                                });
                                onSendToAi(prompt, 1);
                                onClose();
                              }}
                              className="w-full rounded bg-hud-cyan/25 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-hud-cyan/35"
                            >
                              {t(wbMsgs.sendCiAi)}
                            </button>
                          )}
                        </>
                      )}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
