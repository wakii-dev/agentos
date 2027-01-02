import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { BotWorkloadPanel } from "@/components/company/BotWorkloadPanel";
import { DagNodeGraphModal } from "@/components/company/DagNodeGraphModal";
import { PhaseDiffModal } from "@/components/company/PhaseDiffModal";
import { TaskProgressBar, computePhaseProgress } from "@/components/company/TaskProgressBar";
import { TicketDeliveryModal } from "@/components/company/TicketDeliveryModal";
import { classifyMrTriageBucket, sanitizeSafeHttpUrl } from "@/lib/diffReview";
import {
  BOT_DOMAINS_EVENT,
  detectBotDomains,
  detectDomainsFromText,
  DOMAIN_CATALOG,
  loadBotDomainOverrides,
  pickBestBotForTask,
  type TechDomain,
} from "@/lib/taskAutoAssign";
import { auth } from "@/lib/firebase";
import { exportGateAuditPdf } from "@/lib/analyticsExport";
import { subscribeLiveEvents } from "@/lib/liveEvents";
import { syncGateDecisionToFirestore, syncTicketTimelineToFirestore } from "@/lib/workspaceFirestoreSync";
import {
  decideTicketGate,
  fetchCompanyTasks,
  fetchGateAudit,
  fetchTicketBoard,
  fetchTicketTimeline,
  forceDispatchTask,
  retryTask,
  retryTicket,
  syncTicketJiraStatus,
  triggerPeerReview,
  updateTicketDelivery,
  type BoardStatus,
  type PeerReviewResult,
  type PhaseRevision,
  type TicketBoardRow,
  type TicketCheckStatus,
  type TicketDeliveryInfo,
  type TicketPrState,
  type TicketTimelinePayload,
  type WatchFinding,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.board.title", defaultMessage: "Ticket Board & Duyệt Gate", description: "Tiêu đề màn Ticket Board" },
  subtitle: { id: "shell.board.subtitle", defaultMessage: "Theo dõi tiến độ xử lý ticket, từng bước thực thi và duyệt Gate.", description: "Mô tả ngắn Ticket Board" },
  searchPh: { id: "shell.board.search-ph", defaultMessage: "Tìm theo mã hoặc tiêu đề ticket…", description: "Placeholder tìm kiếm ticket" },
  refresh: { id: "shell.board.refresh", defaultMessage: "Làm mới", description: "Nút làm mới dữ liệu" },
  createCta: { id: "shell.board.create-cta", defaultMessage: "Tạo ticket đầu tiên", description: "CTA tạo ticket khi danh sách trống" },
  filterAll: { id: "shell.board.filter.all", defaultMessage: "Tất cả", description: "Lọc tất cả" },
  filterRunning: { id: "shell.board.filter.running", defaultMessage: "Đang chạy", description: "Lọc đang chạy" },
  filterWaiting: { id: "shell.board.filter.waiting", defaultMessage: "Chờ duyệt Gate", description: "Lọc chờ duyệt" },
  filterEscalated: { id: "shell.board.filter.escalated", defaultMessage: "Bị chặn / Escalation", description: "Lọc leo thang" },
  filterDone: { id: "shell.board.filter.done", defaultMessage: "Hoàn tất", description: "Lọc hoàn tất" },
  routeAll: { id: "shell.board.route-all", defaultMessage: "Mọi route", description: "Lọc tất cả route" },
  botAll: { id: "shell.board.bot-all", defaultMessage: "Mọi bot", description: "Lọc tất cả bot" },
  openBotChat: { id: "shell.board.open-bot-chat", defaultMessage: "Mở chat bot →", description: "Mở khung chat của bot phụ trách ticket hoặc phase" },
  phaseRetry: { id: "shell.board.phase-retry", defaultMessage: "Thử lại phase", description: "Nút thử lại phase lỗi ngay trên Ticket Board" },
  phaseDispatch: { id: "shell.board.phase-dispatch", defaultMessage: "Chạy ngay", description: "Nút đẩy chạy ngay task của phase" },
  findingsCount: { id: "shell.board.findings-count", defaultMessage: "{n} cảnh báo", description: "Số watchdog finding gắn với ticket" },
  noOrg: { id: "shell.board.no-org", defaultMessage: "Chưa chọn dự án nào.", description: "Thông báo chưa có org" },
  emptyList: { id: "shell.board.empty", defaultMessage: "Chưa có ticket nào khớp bộ lọc.", description: "Danh sách ticket rỗng" },
  retry: { id: "shell.board.retry", defaultMessage: "Thử lại", description: "Nút thử lại khi lỗi" },
  selectHint: { id: "shell.board.select-hint", defaultMessage: "Chọn một ticket để xem timeline dọc và duyệt gate.", description: "Gợi ý chọn ticket" },
  loading: { id: "shell.board.loading", defaultMessage: "Đang tải…", description: "Trạng thái tải" },
  loadErr: { id: "shell.board.load-err", defaultMessage: "Không tải được danh sách ticket", description: "Lỗi tải danh sách" },
  timelineErr: { id: "shell.board.timeline-err", defaultMessage: "Không tải được timeline ticket", description: "Lỗi tải timeline" },
  phasesTitle: { id: "shell.board.phases", defaultMessage: "Tiến trình DAG", description: "Tiêu đề thanh phase" },
  timelineTitle: { id: "shell.board.timeline", defaultMessage: "Timeline dọc", description: "Tiêu đề timeline" },
  timelineEmpty: { id: "shell.board.timeline-empty", defaultMessage: "Chưa có sự kiện nào được ghi nhận.", description: "Timeline rỗng" },
  gateHeading: { id: "shell.board.gate.heading", defaultMessage: "Gate đang chờ con người duyệt", description: "Tiêu đề hộp duyệt gate" },
  gateNotePh: { id: "shell.board.gate.note-ph", defaultMessage: "Ghi chú hoặc lý do (bắt buộc khi yêu cầu làm lại / leo thang)…", description: "Placeholder lý do duyệt gate" },
  gateApprove: { id: "shell.board.gate.approve", defaultMessage: "Chấp thuận", description: "Nút chấp thuận gate" },
  gateChanges: { id: "shell.board.gate.changes", defaultMessage: "Yêu cầu làm lại", description: "Nút yêu cầu làm lại" },
  gateEscalate: { id: "shell.board.gate.escalate", defaultMessage: "Leo thang", description: "Nút leo thang" },
  gateNoteReq: { id: "shell.board.gate.note-required", defaultMessage: "Vui lòng nhập lý do trước khi yêu cầu làm lại hoặc leo thang.", description: "Lỗi thiếu lý do" },
  gateDone: { id: "shell.board.gate.done", defaultMessage: "Đã ghi nhận quyết định ({action}) bởi {actor}.", description: "Xác nhận đã duyệt gate" },
  raiOk: { id: "shell.board.rai.ok", defaultMessage: "RAI sẵn sàng", description: "Nhãn trạng thái RAI tốt" },
  raiFallback: { id: "shell.board.rai.fallback", defaultMessage: "RAI bỏ qua (fail-safe)", description: "Nhãn trạng thái RAI fallback" },
  raiEscalated: { id: "shell.board.rai.escalated", defaultMessage: "RAI cảnh báo leo thang", description: "Nhãn trạng thái RAI leo thang" },
  gateWaitingCount: { id: "shell.board.gate.waiting-count", defaultMessage: "{n} gate chờ", description: "Số gate chờ trên hàng ticket" },
  dagGraphBtn: { id: "shell.board.dag-graph", defaultMessage: "Sơ đồ DAG", description: "Nút mở modal sơ đồ DAG node graph" },
  simBtn: { id: "shell.board.simulation", defaultMessage: "Mô phỏng DAG", description: "Nút mở mô phỏng đa agent từ Ticket Board" },
  phaseDragHint: { id: "shell.board.phase-drag-hint", defaultMessage: "Kéo thả phase để sắp xếp lại thứ tự ưu tiên", description: "Gợi ý kéo thả sắp xếp lại thứ tự phase" },
  phaseResetOrder: { id: "shell.board.phase-reset-order", defaultMessage: "Mặc định", description: "Đặt lại thứ tự phase mặc định" },
  phaseMoveLeft: { id: "shell.board.phase-move-left", defaultMessage: "Đẩy phase sang trái", description: "Nút đẩy thứ tự phase sang trái" },
  workloadBtn: { id: "shell.board.workload-btn", defaultMessage: "Tải bot", description: "Nút mở biểu đồ tải bot và gắn chuyên môn thủ công" },
  domainAll: { id: "shell.board.domain-all", defaultMessage: "Mọi chuyên môn", description: "Lọc tất cả chuyên môn kỹ thuật" },
  smartAssignPhase: { id: "shell.board.phase-smart-assign", defaultMessage: "Gợi ý: {name} ({score}%)", description: "Nút phân công nhanh thông minh cho phase đang chờ" },
  shortcutHint: { id: "shell.board.shortcut-hint", defaultMessage: "Phím tắt: j/k chuyển ticket · / tìm · a duyệt Gate · r ghi chú từ chối", description: "Gợi ý phím tắt duyệt ticket và gate" },
  onboardingCta: { id: "shell.board.onboarding-cta", defaultMessage: "Thiết lập & Nạp mẫu", description: "Nút mở hướng dẫn thiết lập và nạp dữ liệu mẫu khi danh sách trống" },
  exportAuditPdf: { id: "shell.board.export-audit-pdf", defaultMessage: "Xuất Gate Audit PDF", description: "Nút xuất nhanh báo cáo PDF lịch sử duyệt Gate từ Ticket Board" },
  exportAuditDone: { id: "shell.board.export-audit-done", defaultMessage: "Đã tải báo cáo {file}", description: "Thông báo đã xuất file PDF Gate Audit" },
  planSummaryLabel: { id: "shell.board.gate.plan", defaultMessage: "Kế hoạch thực thi (Orca)", description: "Nhãn phần kế hoạch thực thi trong thẻ duyệt Gate" },
  executionOutputLabel: { id: "shell.board.gate.output", defaultMessage: "Đầu ra dự kiến", description: "Nhãn phần đầu ra dự kiến trong thẻ duyệt Gate" },
  riskNotesLabel: { id: "shell.board.gate.risks", defaultMessage: "Rủi ro & kiểm tra", description: "Nhãn phần lưu ý rủi ro trong thẻ duyệt Gate" },
  savedViewSave: { id: "shell.board.views.save", defaultMessage: "Lưu bộ lọc", description: "Nút lưu bộ lọc ticket hiện tại" },
  savedViewPh: { id: "shell.board.views.ph", defaultMessage: "Tên bộ lọc…", description: "Placeholder tên bộ lọc đã lưu" },
  bulkSelected: { id: "shell.board.bulk.selected", defaultMessage: "Đã chọn {n} ticket", description: "Số lượng ticket đang chọn cho thao tác hàng loạt" },
  bulkSelectAll: { id: "shell.board.bulk.select-all", defaultMessage: "Chọn tất cả", description: "Chọn tất cả ticket đang hiển thị" },
  bulkClear: { id: "shell.board.bulk.clear", defaultMessage: "Bỏ chọn", description: "Xoá danh sách ticket đã chọn" },
  bulkApprove: { id: "shell.board.bulk.approve", defaultMessage: "Duyệt Gate", description: "Chấp thuận các Gate đang chờ của ticket đã chọn" },
  bulkRetry: { id: "shell.board.bulk.retry", defaultMessage: "Thử lại lỗi", description: "Thử lại các ticket lỗi đã chọn" },
  bulkDone: { id: "shell.board.bulk.done", defaultMessage: "Đã xử lý {ok}/{total} ticket.", description: "Thông báo hoàn tất thao tác hàng loạt" },
  diffBtn: { id: "shell.board.phase-diff", defaultMessage: "So sánh ({n})", description: "Nút mở modal so sánh các phiên bản phase DAG" },
  mobileGateOpen: { id: "shell.board.mobile-gate-open", defaultMessage: "Duyệt Gate ({phase})", description: "Nút mở ngăn trượt duyệt Gate trên mobile" },
  mobileGateClose: { id: "shell.board.mobile-gate-close", defaultMessage: "Đóng", description: "Nút đóng ngăn duyệt Gate trên mobile" },
  savedViewRemove: { id: "shell.board.views.remove", defaultMessage: "Xoá bộ lọc {name}", description: "Nhãn trợ năng nút xoá bộ lọc đã lưu" },
  bulkSelectRow: { id: "shell.board.bulk.select-row", defaultMessage: "Chọn ticket {id}", description: "Nhãn trợ năng ô chọn một ticket" },
  peerReviewBtn: { id: "shell.board.peer-review-btn", defaultMessage: "Peer Review tự động", description: "Nút kích hoạt bot reviewer thẩm định tự động phase DAG" },
  peerReviewBusy: { id: "shell.board.peer-review-busy", defaultMessage: "Đang thẩm định…", description: "Trạng thái đang chạy peer review" },
  peerReviewTitle: { id: "shell.board.peer-review-title", defaultMessage: "Thẩm định đa Agent ({reviewer})", description: "Tiêu đề kết quả peer review đa agent" },
  peerReviewScore: { id: "shell.board.peer-review-score", defaultMessage: "Điểm: {score}/100", description: "Điểm chất lượng peer review" },
  peerReviewPassed: { id: "shell.board.peer-review-passed", defaultMessage: "Đạt chuẩn", description: "Nhãn peer review đạt" },
  peerReviewNeedsRevision: { id: "shell.board.peer-review-needs-revision", defaultMessage: "Cần sửa", description: "Nhãn peer review cần chỉnh sửa" },
  healthAll: { id: "shell.board.health.all", defaultMessage: "Mọi CI/PR", description: "Lọc tất cả trạng thái CI và PR" },
  healthCiFailing: { id: "shell.board.health.ci-failing", defaultMessage: "CI lỗi", description: "Lọc ticket có build hoặc test lỗi" },
  healthPrOpen: { id: "shell.board.health.pr-open", defaultMessage: "PR đang mở", description: "Lọc ticket có PR đang mở hoặc nháp" },
  healthReadyMerge: { id: "shell.board.health.ready-merge", defaultMessage: "Sẵn sàng Merge", description: "Lọc ticket có MR mở và CI đạt" },
  reviewDiffBtn: { id: "shell.board.review-diff-btn", defaultMessage: "Review Diff →", description: "Nút mở trực tiếp tab Diff trong Desk OS" },
  editDeliveryBtn: { id: "shell.board.edit-delivery-btn", defaultMessage: "Gắn PR / Cập nhật CI", description: "Nút mở modal cập nhật thông tin PR và CI" },
  deliverySavedToast: { id: "shell.board.delivery-saved", defaultMessage: "Đã cập nhật trạng thái PR/MR & CI cho {id}.", description: "Thông báo đã lưu trạng thái PR/CI" },
  deliveryPrLabel: { id: "shell.board.delivery.pr-label", defaultMessage: "PR #{n}", description: "Nhãn ngắn số PR" },
  deliveryBuildLabel: { id: "shell.board.delivery.build-label", defaultMessage: "Build: {state}", description: "Nhãn ngắn trạng thái build" },
  deliveryTestLabel: { id: "shell.board.delivery.test-label", defaultMessage: "Test: {state}", description: "Nhãn ngắn trạng thái test" },
  deliveryTestCountLabel: { id: "shell.board.delivery.test-count-label", defaultMessage: "Test: {passed}/{total} ({state})", description: "Nhãn ngắn số lượng và trạng thái test" },
  deliveryCiLink: { id: "shell.board.delivery.ci-link", defaultMessage: "CI Log ↗", description: "Liên kết mở CI log" },
  deliveryNoInfo: { id: "shell.board.delivery.no-info", defaultMessage: "Chưa gắn PR / CI", description: "Trạng thái chưa có thông tin PR hoặc CI" },
  checkUnknownShort: { id: "shell.board.delivery.check-unknown-short", defaultMessage: "chưa rõ", description: "Trạng thái CI chưa rõ viết thường" },
  checkPendingShort: { id: "shell.board.delivery.check-pending-short", defaultMessage: "đang chạy", description: "Trạng thái CI đang chạy viết thường" },
  checkPassingShort: { id: "shell.board.delivery.check-passing-short", defaultMessage: "đạt", description: "Trạng thái CI đạt viết thường" },
  checkFailingShort: { id: "shell.board.delivery.check-failing-short", defaultMessage: "lỗi", description: "Trạng thái CI lỗi viết thường" },
  prDraftShort: { id: "shell.board.delivery.pr-draft-short", defaultMessage: "nháp", description: "Trạng thái PR draft" },
  prOpenShort: { id: "shell.board.delivery.pr-open-short", defaultMessage: "mở", description: "Trạng thái PR open" },
  prMergedShort: { id: "shell.board.delivery.pr-merged-short", defaultMessage: "đã gộp", description: "Trạng thái PR merged" },
  prClosedShort: { id: "shell.board.delivery.pr-closed-short", defaultMessage: "đã đóng", description: "Trạng thái PR closed" },
  jiraSyncBtn: { id: "shell.board.jira-sync-btn", defaultMessage: "Đồng bộ Jira", description: "Nút đồng bộ trạng thái ticket sang Jira" },
  jiraSyncedToast: { id: "shell.board.jira-synced-toast", defaultMessage: "Đã cập nhật trạng thái Jira ({status})", description: "Thông báo cập nhật Jira thành công" },
  jiraSyncErrToast: { id: "shell.board.jira-sync-err", defaultMessage: "Lỗi đồng bộ Jira: {err}", description: "Thông báo lỗi đồng bộ Jira" },
});

const PHASE_ORDER_KEY = "agentos.ticket_phase_order.v1";
const SAVED_VIEWS_KEY = "agentos.ticket_saved_views.v1";

type SavedFilterView = {
  id: string;
  name: string;
  statusFilter: BoardStatus;
  routeFilter: string;
  botFilter: string;
  domainFilter: TechDomain | "all";
  query: string;
};

function loadSavedViews(): SavedFilterView[] {
  try {
    const raw = window.localStorage.getItem(SAVED_VIEWS_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    return Array.isArray(parsed) ? (parsed as SavedFilterView[]) : [];
  } catch {
    return [];
  }
}

function saveViewsToStorage(views: SavedFilterView[]) {
  try {
    window.localStorage.setItem(SAVED_VIEWS_KEY, JSON.stringify(views));
  } catch {
    /* ignore */
  }
}

function loadPhaseOrders(): Record<string, string[]> {
  try {
    const raw = window.localStorage.getItem(PHASE_ORDER_KEY);
    return raw ? (JSON.parse(raw) as Record<string, string[]>) : {};
  } catch {
    return {};
  }
}

function savePhaseOrders(next: Record<string, string[]>) {
  try {
    window.localStorage.setItem(PHASE_ORDER_KEY, JSON.stringify(next));
  } catch {
    /* ignore */
  }
}

const FILTER_OPTIONS: { key: BoardStatus; label: keyof typeof msgs }[] = [
  { key: "all", label: "filterAll" },
  { key: "waiting_gate", label: "filterWaiting" },
  { key: "escalated", label: "filterEscalated" },
  { key: "running", label: "filterRunning" },
  { key: "done", label: "filterDone" },
];

function fmtTime(tsMs: number): string {
  if (!tsMs) return "—";
  try {
    return new Date(tsMs).toLocaleString("vi-VN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "—";
  }
}

function statusDotClass(status: string): string {
  if (status === "done" || status === "ok" || status === "completed") return "bg-emerald-400";
  if (status === "waiting_gate" || status === "warn" || status === "fallback") return "bg-amber-400";
  if (status === "escalated" || status === "err" || status === "failed") return "bg-rose-400";
  return "bg-cyan-400";
}

function checkStatusColorClass(status?: TicketCheckStatus): string {
  if (status === "passing") return "text-[#6ee7b7]";
  if (status === "failing") return "text-hud-red";
  if (status === "pending") return "text-hud-amber";
  return "text-white/55";
}

function checkStatusText(status?: TicketCheckStatus): string {
  if (status === "passing") return t(msgs.checkPassingShort);
  if (status === "failing") return t(msgs.checkFailingShort);
  if (status === "pending") return t(msgs.checkPendingShort);
  return t(msgs.checkUnknownShort);
}

function prStateColorClass(state?: TicketPrState | null): string {
  if (state === "merged") return "text-[#c4b5fd]";
  if (state === "open") return "text-hud-cyan";
  if (state === "draft") return "text-hud-amber";
  if (state === "closed") return "text-white/55";
  return "text-white/55";
}

function prStateText(state?: TicketPrState | null): string {
  if (state === "merged") return t(msgs.prMergedShort);
  if (state === "open") return t(msgs.prOpenShort);
  if (state === "draft") return t(msgs.prDraftShort);
  if (state === "closed") return t(msgs.prClosedShort);
  return "";
}

function isCiFailing(delivery?: TicketDeliveryInfo | null): boolean {
  return delivery?.buildStatus === "failing" || delivery?.testStatus === "failing";
}

function isPrOpen(delivery?: TicketDeliveryInfo | null): boolean {
  return delivery?.prState === "open" || delivery?.prState === "draft";
}

export function TicketBoard({
  orgId,
  bots = [],
  companyTasks,
  findings = [],
  initialTicketId,
  onCreateTicket,
  onOpenBotChat,
  onOpenDiffReview,
  onOpenSimulation,
  onOpenOnboarding,
}: {
  orgId?: string;
  bots?: BotBubble[];
  companyTasks?: BotTask[];
  findings?: WatchFinding[];
  initialTicketId?: string | null;
  onCreateTicket?: () => void;
  onOpenBotChat?: (botId: string, opts?: { focusTaskId?: string }) => void;
  onOpenDiffReview?: (ticket: {
    id: string;
    title: string;
    botId?: string | null;
    branch?: string | null;
    repo?: string | null;
    prUrl?: string | null;
  }) => void;
  onOpenSimulation?: () => void;
  onOpenOnboarding?: () => void;
}) {
  const [statusFilter, setStatusFilter] = useState<BoardStatus>("all");
  const [healthFilter, setHealthFilter] = useState<"all" | "ci_failing" | "pr_open" | "ready_merge">("all");
  const [routeFilter, setRouteFilter] = useState<string>("all");
  const [botFilter, setBotFilter] = useState<string>("all");
  const [domainFilter, setDomainFilter] = useState<TechDomain | "all">("all");
  const [domainOverrides, setDomainOverrides] = useState<Record<string, TechDomain[]>>(() =>
    loadBotDomainOverrides(),
  );
  const [fetchedTasks, setFetchedTasks] = useState<BotTask[]>([]);
  const [workloadOpen, setWorkloadOpen] = useState(false);
  const [deliveryModalOpen, setDeliveryModalOpen] = useState(false);
  const [jiraSyncing, setJiraSyncing] = useState(false);
  const [query, setQuery] = useState("");
  const [rows, setRows] = useState<TicketBoardRow[]>([]);
  const [listLoading, setListLoading] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(initialTicketId ?? null);
  const [timeline, setTimeline] = useState<TicketTimelinePayload | null>(null);
  const [tlLoading, setTlLoading] = useState(false);
  const [tlError, setTlError] = useState<string | null>(null);

  const [note, setNote] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [busyPhase, setBusyPhase] = useState<string | null>(null);
  const [exportingAudit, setExportingAudit] = useState(false);
  const [gateMsg, setGateMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [dagOpen, setDagOpen] = useState(false);
  const [phaseOrders, setPhaseOrders] = useState<Record<string, string[]>>(() => loadPhaseOrders());
  const [draggingPhaseKey, setDraggingPhaseKey] = useState<string | null>(null);
  const [savedViews, setSavedViews] = useState<SavedFilterView[]>(() => loadSavedViews());
  const [newViewName, setNewViewName] = useState("");
  const [savingViewOpen, setSavingViewOpen] = useState(false);
  const [selectedBulkIds, setSelectedBulkIds] = useState<Set<string>>(() => new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [mobileGateOpen, setMobileGateOpen] = useState(false);
  const [diffTarget, setDiffTarget] = useState<{ phaseKey: string; revisions: PhaseRevision[] } | null>(null);
  const [peerReviewResults, setPeerReviewResults] = useState<Record<string, PeerReviewResult>>({});
  const [busyReviewPhase, setBusyReviewPhase] = useState<string | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const noteInputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const onDomainsChanged = () => setDomainOverrides(loadBotDomainOverrides());
    window.addEventListener(BOT_DOMAINS_EVENT, onDomainsChanged);
    return () => window.removeEventListener(BOT_DOMAINS_EVENT, onDomainsChanged);
  }, []);

  const liveTasks = companyTasks ?? fetchedTasks;
  const botById = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);
  const mrTriageCounts = useMemo(() => {
    let needsFix = 0;
    let openCount = 0;
    let readyMerge = 0;
    for (const r of rows) {
      if (isCiFailing(r.delivery)) needsFix += 1;
      if (isPrOpen(r.delivery)) openCount += 1;
      const bucket = classifyMrTriageBucket({
        prState: r.delivery?.prState,
        buildStatus: r.delivery?.buildStatus,
        testStatus: r.delivery?.testStatus,
      });
      if (bucket === "ready_merge") readyMerge += 1;
    }
    return { needsFix, openCount, readyMerge };
  }, [rows]);
  const filteredRows = useMemo(() => {
    return rows.filter((r) => {
      if (healthFilter === "ci_failing" && !isCiFailing(r.delivery)) return false;
      if (healthFilter === "pr_open" && !isPrOpen(r.delivery)) return false;
      if (healthFilter === "ready_merge") {
        const bucket = classifyMrTriageBucket({
          prState: r.delivery?.prState,
          buildStatus: r.delivery?.buildStatus,
          testStatus: r.delivery?.testStatus,
        });
        if (bucket !== "ready_merge") return false;
      }
      if (domainFilter === "all") return true;
      const textDomains = detectDomainsFromText(`${r.title} ${r.route} ${r.currentPhase}`);
      if (textDomains.includes(domainFilter)) return true;
      const assignedBot = r.botId ? botById.get(r.botId) : undefined;
      return assignedBot ? detectBotDomains(assignedBot, domainOverrides).includes(domainFilter) : false;
    });
  }, [botById, domainFilter, domainOverrides, healthFilter, rows]);

  const orderedPhases = useMemo(() => {
    if (!timeline) return [];
    const savedOrder = phaseOrders[timeline.ticket.id];
    if (!savedOrder || savedOrder.length === 0) return timeline.phases;
    const rank = new Map(savedOrder.map((k, idx) => [k, idx]));
    return [...timeline.phases].sort((a, b) => (rank.get(a.key) ?? 999) - (rank.get(b.key) ?? 999));
  }, [phaseOrders, timeline]);

  const reorderPhases = useCallback(
    (fromKey: string, toKey: string) => {
      if (!timeline || fromKey === toKey) return;
      const keys = orderedPhases.map((p) => p.key);
      const fromIdx = keys.indexOf(fromKey);
      const toIdx = keys.indexOf(toKey);
      if (fromIdx < 0 || toIdx < 0) return;
      const nextKeys = [...keys];
      const [moved] = nextKeys.splice(fromIdx, 1);
      nextKeys.splice(toIdx, 0, moved);
      setPhaseOrders((prev) => {
        const next = { ...prev, [timeline.ticket.id]: nextKeys };
        savePhaseOrders(next);
        return next;
      });
    },
    [orderedPhases, timeline],
  );

  useEffect(() => {
    if (initialTicketId) {
      setSelectedId(initialTicketId);
    }
  }, [initialTicketId]);

  const loadBoard = useCallback(
    async (signal?: AbortSignal) => {
      if (!orgId) {
        setRows([]);
        return;
      }
      setListLoading(true);
      setListError(null);
      try {
        const boardPromise = fetchTicketBoard(orgId, {
          status: statusFilter,
          route: routeFilter,
          botId: botFilter,
          q: query,
          signal,
        });
        const tasksPromise = companyTasks ? null : fetchCompanyTasks(true).catch(() => null);
        const [data, live] = await Promise.all([boardPromise, tasksPromise]);
        if (live) setFetchedTasks(live);
        setRows(data);
        setSelectedId((prev) =>
          prev && data.some((r) => r.id === prev) ? prev : (data[0]?.id ?? null),
        );
      } catch (err) {
        if ((err as Error)?.name === "AbortError") return;
        setListError(err instanceof Error ? err.message : t(msgs.loadErr));
      } finally {
        setListLoading(false);
      }
    },
    [botFilter, companyTasks, orgId, query, routeFilter, statusFilter],
  );

  const loadTimeline = useCallback(async (ticketId: string, signal?: AbortSignal) => {
    setTlLoading(true);
    setTlError(null);
    try {
      const data = await fetchTicketTimeline(ticketId, signal);
      setTimeline(data);
      if (auth.currentUser?.uid && auth.currentUser.emailVerified) {
        void syncTicketTimelineToFirestore(auth.currentUser, data).catch(() => undefined);
      }
    } catch (err) {
      if ((err as Error)?.name === "AbortError") return;
      setTlError(err instanceof Error ? err.message : t(msgs.timelineErr));
      setTimeline(null);
    } finally {
      setTlLoading(false);
    }
  }, []);

  // Reset cleanly on org switch to prevent cross-org stale data
  useEffect(() => {
    setRows([]);
    setSelectedId(null);
    setTimeline(null);
    setGateMsg(null);
    setNote("");
  }, [orgId]);

  useEffect(() => {
    if (!orgId) return undefined;
    const ctrl = new AbortController();
    void loadBoard(ctrl.signal);
    const iv = setInterval(() => void loadBoard(), 60_000);
    const unsubscribe = subscribeLiveEvents(["tickets:updated", "gates:updated", "peer-review:updated"], () => {
      void loadBoard();
      if (selectedId) void loadTimeline(selectedId);
    });
    return () => {
      ctrl.abort();
      clearInterval(iv);
      unsubscribe();
    };
  }, [orgId, loadBoard, loadTimeline, selectedId]);

  useEffect(() => {
    if (!selectedId) {
      setTimeline(null);
      setMobileGateOpen(false);
      return undefined;
    }
    const ctrl = new AbortController();
    void loadTimeline(selectedId, ctrl.signal);
    return () => ctrl.abort();
  }, [selectedId, loadTimeline]);

  const handleDecision = useCallback(async (action: "approve" | "request_changes" | "escalate") => {
    if (!selectedId || !timeline?.pendingGate) return;
    if ((action === "request_changes" || action === "escalate") && !note.trim()) {
      setGateMsg({ kind: "err", text: t(msgs.gateNoteReq) });
      return;
    }
    setBusyAction(action);
    setGateMsg(null);
    try {
      const res = await decideTicketGate(selectedId, {
        phase: timeline.pendingGate.phase,
        action,
        note: note.trim() || undefined,
      });
      const submittedNote = note.trim();
      setNote("");
      setGateMsg({ kind: "ok", text: t(msgs.gateDone, { action: res.action, actor: res.decidedBy }) });
      if (auth.currentUser?.uid && auth.currentUser.emailVerified) {
        void syncGateDecisionToFirestore(auth.currentUser, {
          ticketId: selectedId,
          ticketTitle: timeline.ticket.title,
          gateId: `${selectedId}/${timeline.pendingGate.phase}`,
          phase: timeline.pendingGate.phase,
          action: res.action,
          note: submittedNote,
          decidedBy: res.decidedBy,
          tsMs: Date.now(),
        }).catch(() => undefined);
      }
      await Promise.all([loadTimeline(selectedId), loadBoard()]);
    } catch (err) {
      setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyAction(null);
    }
  }, [loadBoard, loadTimeline, note, selectedId, timeline]);

  const handleSyncTicketJira = useCallback(async () => {
    if (!timeline?.ticket?.id || jiraSyncing) return;
    setJiraSyncing(true);
    setGateMsg(null);
    try {
      const outcome = await syncTicketJiraStatus(timeline.ticket.id);
      if (outcome.ok && outcome.jiraSync?.ok) {
        setGateMsg({
          kind: "ok",
          text: t(msgs.jiraSyncedToast, { status: outcome.jiraSync.statusLabel || "In Review" }),
        });
      } else {
        setGateMsg({
          kind: "err",
          text: t(msgs.jiraSyncErrToast, { err: outcome.jiraSync?.detail || "Failed to sync Jira" }),
        });
      }
    } catch (e) {
      setGateMsg({
        kind: "err",
        text: t(msgs.jiraSyncErrToast, { err: e instanceof Error ? e.message : String(e) }),
      });
    } finally {
      setJiraSyncing(false);
    }
  }, [jiraSyncing, timeline]);

  const handleExportAuditPdf = useCallback(async () => {
    if (exportingAudit) return;
    setExportingAudit(true);
    setGateMsg(null);
    try {
      const audit = await fetchGateAudit();
      const file = exportGateAuditPdf(audit.decisions ?? [], {
        title: t(msgs.title),
        pendingCount: audit.pendingCount ?? 0,
      });
      setGateMsg({ kind: "ok", text: t(msgs.exportAuditDone, { file }) });
    } catch (err) {
      setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setExportingAudit(false);
    }
  }, [exportingAudit]);

  const handleSaveView = useCallback(() => {
    const clean = newViewName.trim();
    if (!clean) return;
    const view: SavedFilterView = {
      id: `view-${Date.now().toString(36)}`,
      name: clean.slice(0, 32),
      statusFilter,
      routeFilter,
      botFilter,
      domainFilter,
      query,
    };
    const next = [view, ...savedViews.filter((v) => v.name !== view.name)].slice(0, 8);
    setSavedViews(next);
    saveViewsToStorage(next);
    setNewViewName("");
    setSavingViewOpen(false);
  }, [botFilter, domainFilter, newViewName, query, routeFilter, savedViews, statusFilter]);

  const toggleBulkRow = useCallback((id: string) => {
    setSelectedBulkIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  const handleBulkAction = useCallback(
    async (action: "approve" | "retry") => {
      const ids = Array.from(selectedBulkIds);
      if (ids.length === 0 || bulkBusy) return;
      setBulkBusy(true);
      setGateMsg(null);
      let ok = 0;
      for (const id of ids) {
        try {
          if (action === "retry") {
            await retryTicket(id);
            ok += 1;
          } else if (action === "approve") {
            const row = rows.find((r) => r.id === id);
            if (row && row.pendingGatesCount > 0) {
              await decideTicketGate(id, { phase: row.currentPhase || "checkpoint", action: "approve" });
              ok += 1;
            }
          }
        } catch {
          /* continue processing remaining tickets */
        }
      }
      setBulkBusy(false);
      setSelectedBulkIds(new Set());
      setGateMsg({ kind: "ok", text: t(msgs.bulkDone, { ok, total: ids.length }) });
      await loadBoard();
      if (selectedId) await loadTimeline(selectedId);
    },
    [bulkBusy, loadBoard, loadTimeline, rows, selectedBulkIds, selectedId],
  );

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (dagOpen || workloadOpen || deliveryModalOpen) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName ?? "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) {
        return;
      }

      if (e.key === "/") {
        e.preventDefault();
        searchInputRef.current?.focus();
        searchInputRef.current?.select();
        return;
      }

      if (e.key === "j" || e.key === "ArrowDown") {
        if (filteredRows.length === 0) return;
        e.preventDefault();
        const curIdx = filteredRows.findIndex((r) => r.id === selectedId);
        const nextIdx = curIdx < 0 ? 0 : Math.min(filteredRows.length - 1, curIdx + 1);
        setSelectedId(filteredRows[nextIdx].id);
        setGateMsg(null);
        setNote("");
        return;
      }

      if (e.key === "k" || e.key === "ArrowUp") {
        if (filteredRows.length === 0) return;
        e.preventDefault();
        const curIdx = filteredRows.findIndex((r) => r.id === selectedId);
        const prevIdx = curIdx < 0 ? 0 : Math.max(0, curIdx - 1);
        setSelectedId(filteredRows[prevIdx].id);
        setGateMsg(null);
        setNote("");
        return;
      }

      if (e.key === "a" && timeline?.pendingGate && busyAction === null) {
        e.preventDefault();
        void handleDecision("approve");
        return;
      }

      if (e.key === "r" && timeline?.pendingGate) {
        e.preventDefault();
        noteInputRef.current?.focus();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [busyAction, dagOpen, deliveryModalOpen, filteredRows, handleDecision, selectedId, timeline, workloadOpen]);

  if (!orgId) {
    return (
      <div className="flex h-full items-center justify-center rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-8 text-sm text-slate-400 backdrop-blur-xl">
        {t(msgs.noOrg)}
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3.5 pt-2" data-testid="ticket-board">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 px-4 py-3 shadow-[0_12px_32px_rgba(2,6,23,0.45)] backdrop-blur-xl">
        <div className="min-w-0">
          <h1 className="text-base font-semibold text-slate-100">{t(msgs.title)}</h1>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5">
            <p className="text-xs text-slate-400">{t(msgs.subtitle)}</p>
            <span className="hidden font-mono text-[10.5px] text-slate-500 xl:inline" data-testid="board-shortcut-hint">
              {t(msgs.shortcutHint)}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-cyan-400/40 hover:bg-white/[0.06] hover:text-white"
            onClick={() => setWorkloadOpen(true)}
            data-testid="board-workload-btn"
          >
            {t(msgs.workloadBtn)}
          </button>
          {onOpenSimulation && (
            <button
              type="button"
              className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-cyan-400/40 hover:bg-white/[0.06] hover:text-white"
              onClick={onOpenSimulation}
              data-testid="board-simulation-btn"
            >
              {t(msgs.simBtn)}
            </button>
          )}
          <button
            type="button"
            disabled={exportingAudit}
            className="rounded-lg border border-cyan-400/35 bg-cyan-500/12 px-3 py-1.5 text-xs font-medium text-cyan-100 transition-colors hover:bg-cyan-500/20 disabled:opacity-50"
            onClick={() => void handleExportAuditPdf()}
            data-testid="board-export-audit-pdf-btn"
          >
            {t(msgs.exportAuditPdf)}
          </button>
          <button
            type="button"
            className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-1.5 text-xs font-medium text-slate-200 transition-colors hover:border-cyan-400/40 hover:bg-white/[0.06] hover:text-white"
            onClick={() => {
              void loadBoard();
              if (selectedId) void loadTimeline(selectedId);
            }}
            data-testid="board-refresh-btn"
          >
            {t(msgs.refresh)}
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {FILTER_OPTIONS.map((opt) => {
          const isSelected = statusFilter === opt.key;
          return (
            <button
              key={opt.key}
              type="button"
              onClick={() => setStatusFilter(opt.key)}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                isSelected
                  ? "border-cyan-400/45 bg-cyan-500/15 text-cyan-100"
                  : "border-white/[0.08] bg-[#0b1222]/80 text-slate-300 hover:border-white/20 hover:text-white"
              }`}
              data-testid={`board-filter-${opt.key}`}
            >
              {t(msgs[opt.label])}
            </button>
          );
        })}
        <span className="h-4 w-px bg-white/10" aria-hidden />
        {([
          { key: "all", label: "healthAll", count: null },
          { key: "ci_failing", label: "healthCiFailing", count: mrTriageCounts.needsFix },
          { key: "pr_open", label: "healthPrOpen", count: mrTriageCounts.openCount },
          { key: "ready_merge", label: "healthReadyMerge", count: mrTriageCounts.readyMerge },
        ] as const).map((h) => {
          const active = healthFilter === h.key;
          return (
            <button
              key={h.key}
              type="button"
              onClick={() => setHealthFilter(h.key)}
              className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                active
                  ? h.key === "ci_failing"
                    ? "border-hud-red/45 bg-hud-red/15 text-[#fecdd3]"
                    : h.key === "ready_merge"
                      ? "border-[#34d399]/45 bg-[#10b981]/20 text-[#d1fae5]"
                      : "border-hud-cyan/45 bg-hud-cyan/15 text-white"
                  : "border-white/[0.08] bg-[#0b1222]/80 text-white/75 hover:border-white/20 hover:text-white"
              }`}
              data-testid={`board-health-filter-${h.key}`}
            >
              {h.count !== null && h.count > 0 ? `${t(msgs[h.label])} (${h.count})` : t(msgs[h.label])}
            </button>
          );
        })}
        <select
          value={routeFilter}
          onChange={(e) => setRouteFilter(e.target.value)}
          className="rounded-lg border border-white/[0.1] bg-[#0b1222]/90 px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-cyan-400/50"
          data-testid="board-route-filter"
          aria-label={t(msgs.routeAll)}
        >
          <option value="all" className="bg-[#0b1222]">{t(msgs.routeAll)}</option>
          {(["fullflow", "quickfix", "discovery"] as const).map((r) => (
            <option key={r} value={r} className="bg-[#0b1222]">{r}</option>
          ))}
        </select>
        {bots.length > 0 && (
          <select
            value={botFilter}
            onChange={(e) => setBotFilter(e.target.value)}
            className="rounded-lg border border-white/[0.1] bg-[#0b1222]/90 px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-cyan-400/50"
            data-testid="board-bot-filter"
            aria-label={t(msgs.botAll)}
          >
            <option value="all" className="bg-[#0b1222]">{t(msgs.botAll)}</option>
            {bots.map((b) => (
              <option key={b.id} value={b.id} className="bg-[#0b1222]">{b.name}</option>
            ))}
          </select>
        )}
        <select
          value={domainFilter}
          onChange={(e) => setDomainFilter(e.target.value as TechDomain | "all")}
          className="rounded-lg border border-white/[0.1] bg-[#0b1222]/90 px-2.5 py-1.5 text-xs text-slate-200 outline-none focus:border-cyan-400/50"
          data-testid="board-domain-filter"
          aria-label={t(msgs.domainAll)}
        >
          <option value="all" className="bg-[#0b1222]">{t(msgs.domainAll)}</option>
          {DOMAIN_CATALOG.map((d) => (
            <option key={d.id} value={d.id} className="bg-[#0b1222]">{d.label}</option>
          ))}
        </select>
        <input
          ref={searchInputRef}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t(msgs.searchPh)}
          className="ml-auto min-w-[200px] rounded-lg border border-white/[0.1] bg-[#0b1222]/90 px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/60 focus:outline-none focus:ring-1 focus:ring-cyan-400/25"
          data-testid="board-search"
        />
        <button
          type="button"
          onClick={() => setSavingViewOpen((v) => !v)}
          className="rounded-lg border border-white/[0.1] bg-[#0b1222]/90 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-400/40 hover:text-white"
          data-testid="board-save-view-toggle"
        >
          {t(msgs.savedViewSave)}
        </button>
      </div>

      {(savingViewOpen || savedViews.length > 0) && (
        <div className="flex flex-wrap items-center gap-2" data-testid="board-saved-views-bar">
          {savedViews.map((v) => (
            <div
              key={v.id}
              className="flex items-center gap-1 rounded-lg border border-white/[0.1] bg-[#0b1222]/85 px-2 py-1 text-[11px] text-slate-200"
            >
              <button
                type="button"
                onClick={() => {
                  setStatusFilter(v.statusFilter);
                  setRouteFilter(v.routeFilter);
                  setBotFilter(v.botFilter);
                  setDomainFilter(v.domainFilter);
                  setQuery(v.query);
                }}
                className="cursor-pointer hover:text-cyan-300"
                data-testid={`saved-view-apply-${v.id}`}
              >
                {v.name}
              </button>
              <button
                type="button"
                aria-label={t(msgs.savedViewRemove, { name: v.name })}
                onClick={() => {
                  const next = savedViews.filter((item) => item.id !== v.id);
                  setSavedViews(next);
                  saveViewsToStorage(next);
                }}
                className="cursor-pointer pl-1 text-slate-500 hover:text-rose-300"
              >
                {"×"}
              </button>
            </div>
          ))}
          {savingViewOpen && (
            <div className="flex items-center gap-1.5">
              <input
                value={newViewName}
                onChange={(e) => setNewViewName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleSaveView();
                }}
                placeholder={t(msgs.savedViewPh)}
                className="w-36 rounded-lg border border-white/15 bg-[#060a14] px-2.5 py-1 text-[11px] text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/60 focus:outline-none"
                data-testid="board-save-view-input"
              />
              <button
                type="button"
                onClick={handleSaveView}
                className="rounded-lg border border-cyan-400/45 bg-cyan-500/20 px-2.5 py-1 text-[11px] font-semibold text-cyan-100 hover:bg-cyan-500/30"
                data-testid="board-save-view-confirm"
              >
                {t(msgs.savedViewSave)}
              </button>
            </div>
          )}
        </div>
      )}

      {selectedBulkIds.size > 0 && (
        <div
          className="flex flex-wrap items-center gap-2 rounded-xl border border-cyan-400/35 bg-cyan-500/10 px-3.5 py-2 text-xs text-cyan-100"
          data-testid="board-bulk-bar"
        >
          <span className="font-semibold">{t(msgs.bulkSelected, { n: selectedBulkIds.size })}</span>
          <button
            type="button"
            disabled={bulkBusy}
            onClick={() => void handleBulkAction("approve")}
            className="rounded-lg border border-emerald-400/45 bg-emerald-500/20 px-2.5 py-1 font-medium text-emerald-100 hover:bg-emerald-500/30 disabled:opacity-50"
            data-testid="bulk-approve-btn"
          >
            {t(msgs.bulkApprove)}
          </button>
          <button
            type="button"
            disabled={bulkBusy}
            onClick={() => void handleBulkAction("retry")}
            className="rounded-lg border border-amber-400/45 bg-amber-500/20 px-2.5 py-1 font-medium text-amber-100 hover:bg-amber-500/30 disabled:opacity-50"
            data-testid="bulk-retry-btn"
          >
            {t(msgs.bulkRetry)}
          </button>
          <button
            type="button"
            onClick={() => setSelectedBulkIds(new Set())}
            className="ml-auto rounded-lg border border-white/15 bg-white/8 px-2.5 py-1 text-slate-200 hover:bg-white/15"
            data-testid="bulk-clear-btn"
          >
            {t(msgs.bulkClear)}
          </button>
        </div>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-[minmax(320px,400px)_1fr]">
        {/* Left: Ticket list */}
        <section className="flex min-h-0 flex-col overflow-hidden rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 shadow-[0_18px_40px_rgba(2,6,23,0.45)] backdrop-blur-xl" aria-label={t(msgs.title)}>
          {listLoading && rows.length === 0 ? (
            <div className="flex flex-col gap-2 p-4" aria-busy="true">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-16 animate-pulse rounded-lg bg-white/5" />
              ))}
            </div>
          ) : listError ? (
            <div className="flex flex-col items-start gap-3 p-5 text-sm">
              <p className="text-rose-300" role="alert">{listError}</p>
              <button
                type="button"
                className="rounded-lg border border-white/12 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/[0.1]"
                onClick={() => void loadBoard()}
              >
                {t(msgs.retry)}
              </button>
            </div>
          ) : filteredRows.length === 0 ? (
            <div className="flex flex-col items-center justify-center gap-3 p-8 text-center">
              <p className="text-sm text-slate-400">{t(msgs.emptyList)}</p>
              <div className="flex flex-wrap items-center justify-center gap-2">
                {onCreateTicket && (
                  <button
                    type="button"
                    className="rounded-lg border border-cyan-400/45 bg-cyan-500/20 px-3 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30"
                    onClick={onCreateTicket}
                  >
                    {t(msgs.createCta)}
                  </button>
                )}
                {onOpenOnboarding && (
                  <button
                    type="button"
                    className="rounded-lg border border-white/[0.12] bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/[0.1]"
                    onClick={onOpenOnboarding}
                    data-testid="board-onboarding-btn"
                  >
                    {t(msgs.onboardingCta)}
                  </button>
                )}
              </div>
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between border-b border-white/[0.06] px-4 py-2 text-[11px] text-slate-400">
                <label className="flex cursor-pointer items-center gap-2">
                  <input
                    type="checkbox"
                    checked={filteredRows.length > 0 && filteredRows.every((r) => selectedBulkIds.has(r.id))}
                    onChange={(e) => {
                      if (e.target.checked) {
                        setSelectedBulkIds(new Set(filteredRows.map((r) => r.id)));
                      } else {
                        setSelectedBulkIds(new Set());
                      }
                    }}
                    className="h-3.5 w-3.5 accent-cyan-400"
                    data-testid="bulk-select-all"
                  />
                  <span>{t(msgs.bulkSelectAll)}</span>
                </label>
                <span className="font-mono tabular-nums">{filteredRows.length}</span>
              </div>
              <ul className="min-h-0 flex-1 divide-y divide-white/[0.06] overflow-y-auto">
              {filteredRows.map((r) => {
                const active = r.id === selectedId;
                const checked = selectedBulkIds.has(r.id);
                const rowFindings = Math.max(
                  r.findingsCount ?? 0,
                  findings.filter((f) => f.ticketId === r.id).length,
                );
                return (
                  <li key={r.id} className="flex items-stretch">
                    <div className="flex items-center pl-3">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleBulkRow(r.id)}
                        aria-label={t(msgs.bulkSelectRow, { id: r.id })}
                        className="h-3.5 w-3.5 accent-cyan-400"
                        data-testid={`bulk-check-${r.id}`}
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedId(r.id);
                        setGateMsg(null);
                        setNote("");
                      }}
                      className={`flex min-w-0 flex-1 flex-col gap-1 border-l-2 px-3 py-3 text-left transition-colors ${
                        active
                          ? "border-l-cyan-400 bg-cyan-500/[0.11]"
                          : "border-l-transparent hover:bg-white/[0.04]"
                      }`}
                      data-testid={`ticket-row-${r.id}`}
                    >
                      <div className="flex items-center gap-2">
                        <span className={`h-2 w-2 shrink-0 rounded-full ${statusDotClass(r.boardStatus)}`} />
                        <span className="font-mono text-xs bbgo-muted tabular-nums">{r.id}</span>
                        <span className="ml-auto text-[11px] bbgo-muted tabular-nums">
                          {fmtTime(r.updatedAtMs)}
                        </span>
                      </div>
                      <p className="truncate text-sm font-medium bbgo-text">{r.title}</p>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] bbgo-muted tabular-nums">
                        <span>{r.route}</span>
                        <span aria-hidden>·</span>
                        <span>{r.currentPhase}</span>
                        {(r.botName || r.botId) && (
                          <>
                            <span aria-hidden>·</span>
                            <span className="text-cyan-200">{r.botName || r.botId}</span>
                          </>
                        )}
                        {r.pendingGatesCount > 0 && (
                          <>
                            <span aria-hidden>·</span>
                            <span className="text-amber-300" data-testid={`ticket-gate-count-${r.id}`}>
                              {t(msgs.gateWaitingCount, { n: r.pendingGatesCount })}
                            </span>
                          </>
                        )}
                        {rowFindings > 0 && (
                          <>
                            <span aria-hidden>·</span>
                            <span className="text-rose-300" data-testid={`ticket-finding-count-${r.id}`}>
                              {t(msgs.findingsCount, { n: rowFindings })}
                            </span>
                          </>
                        )}
                        {r.raiStatus === "ok" && <span className="text-emerald-300">{t(msgs.raiOk)}</span>}
                        {r.raiStatus === "fallback" && <span className="text-amber-300">{t(msgs.raiFallback)}</span>}
                        {r.raiStatus === "escalated" && <span className="text-rose-300">{t(msgs.raiEscalated)}</span>}
                      </div>
                      {r.delivery && (r.delivery.prNumber || r.delivery.buildStatus !== "unknown" || r.delivery.testStatus !== "unknown") && (
                        <div
                          className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] font-mono tabular-nums"
                          data-testid={`ticket-delivery-row-${r.id}`}
                        >
                          {r.delivery.prNumber && (
                            <span className={prStateColorClass(r.delivery.prState)}>
                              {t(msgs.deliveryPrLabel, { n: r.delivery.prNumber })}
                              {r.delivery.prState ? ` (${prStateText(r.delivery.prState)})` : ""}
                            </span>
                          )}
                          {r.delivery.prNumber && (r.delivery.buildStatus !== "unknown" || r.delivery.testStatus !== "unknown") && (
                            <span className="text-white/30" aria-hidden>·</span>
                          )}
                          {r.delivery.buildStatus !== "unknown" && (
                            <span className={checkStatusColorClass(r.delivery.buildStatus)}>
                              {t(msgs.deliveryBuildLabel, { state: checkStatusText(r.delivery.buildStatus) })}
                            </span>
                          )}
                          {r.delivery.buildStatus !== "unknown" && r.delivery.testStatus !== "unknown" && (
                            <span className="text-white/30" aria-hidden>·</span>
                          )}
                          {r.delivery.testStatus !== "unknown" && (
                            <span className={checkStatusColorClass(r.delivery.testStatus)}>
                              {r.delivery.testsPassed !== null && r.delivery.testsTotal !== null
                                ? t(msgs.deliveryTestCountLabel, {
                                    passed: r.delivery.testsPassed,
                                    total: r.delivery.testsTotal,
                                    state: checkStatusText(r.delivery.testStatus),
                                  })
                                : t(msgs.deliveryTestLabel, { state: checkStatusText(r.delivery.testStatus) })}
                            </span>
                          )}
                        </div>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
            </>
          )}
        </section>

        {/* Right: Vertical Timeline & Gate Approvals */}
        <section className="flex min-h-0 flex-col gap-4 overflow-y-auto rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_18px_40px_rgba(2,6,23,0.45)] backdrop-blur-xl">
          {!selectedId ? (
            <div className="flex h-full items-center justify-center text-sm text-slate-400">
              {t(msgs.selectHint)}
            </div>
          ) : tlLoading && !timeline ? (
            <div className="flex flex-col gap-3" aria-busy="true">
              <div className="h-6 w-1/2 animate-pulse rounded bg-white/5" />
              <div className="h-24 animate-pulse rounded-lg bg-white/5" />
              <div className="h-40 animate-pulse rounded-lg bg-white/5" />
            </div>
          ) : tlError ? (
            <div className="flex flex-col items-start gap-3 text-sm">
              <p className="text-rose-300" role="alert">{tlError}</p>
              <button
                type="button"
                className="rounded-lg border border-white/12 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/[0.1]"
                onClick={() => void loadTimeline(selectedId)}
              >
                {t(msgs.retry)}
              </button>
            </div>
          ) : timeline ? (
            <>
              <header className="flex flex-wrap items-start justify-between gap-2 border-b border-white/[0.08] pb-3.5">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-xs bbgo-muted">
                    <span className="font-mono tabular-nums">{timeline.ticket.id}</span>
                    <span>·</span>
                    <span>{timeline.ticket.route}</span>
                    <span>·</span>
                    <span>{timeline.ticket.status}</span>
                    {(timeline.ticket.botName || timeline.ticket.bot_id) && (
                      <>
                        <span>·</span>
                        <span className="text-cyan-200">{timeline.ticket.botName || timeline.ticket.bot_id}</span>
                      </>
                    )}
                    {timeline.ticket.repos.length > 0 && (
                      <>
                        <span>·</span>
                        <span>{timeline.ticket.repos.join(", ")}</span>
                      </>
                    )}
                  </div>
                  <h2 className="mt-1 text-lg font-semibold bbgo-text">{timeline.ticket.title}</h2>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {(() => {
                    const phaseProgress = computePhaseProgress(orderedPhases);
                    return phaseProgress ? (
                      <TaskProgressBar
                        completed={phaseProgress.completed}
                        total={phaseProgress.total}
                        percent={phaseProgress.percent}
                        hasFailure={phaseProgress.hasFailure}
                        testId="ticket-header-progress"
                      />
                    ) : null;
                  })()}
                  {onOpenDiffReview && (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenDiffReview({
                          id: timeline.ticket.id,
                          title: timeline.ticket.title,
                          botId: timeline.ticket.bot_id ?? null,
                          branch: timeline.ticket.delivery?.branch ?? null,
                          repo: timeline.ticket.repos?.[0] ?? null,
                          prUrl: timeline.ticket.delivery?.prUrl ?? null,
                        })
                      }
                      className="bbgo-task-mini-btn is-accent"
                      data-testid="ticket-review-diff-btn"
                    >
                      {t(msgs.reviewDiffBtn)}
                    </button>
                  )}
                  {timeline.ticket.bot_id && onOpenBotChat && (
                    <button
                      type="button"
                      onClick={() => onOpenBotChat(timeline.ticket.bot_id!)}
                      className="bbgo-task-mini-btn"
                      data-testid="ticket-open-bot-chat"
                    >
                      {t(msgs.openBotChat)}
                    </button>
                  )}
                  <span className="text-xs bbgo-muted">{timeline.ticket.created_by}</span>
                </div>
              </header>

              {/* PR/MR & CI/CD Delivery Strip (zero-pill metadata) */}
              {(() => {
                const d = timeline.ticket.delivery ?? null;
                const safePrUrl = d?.prUrl ? sanitizeSafeHttpUrl(d.prUrl) : null;
                const safeCiUrl = d?.ciUrl ? sanitizeSafeHttpUrl(d.ciUrl) : null;
                const hasDelivery = Boolean(
                  d && (d.branch || d.prNumber || d.buildStatus !== "unknown" || d.testStatus !== "unknown" || d.summary),
                );
                return (
                  <div
                    className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.06] pb-3 text-xs"
                    data-testid="ticket-delivery-strip"
                  >
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 font-mono tabular-nums">
                      {hasDelivery && d ? (
                        <>
                          {d.branch && <span className="text-white/80">{d.branch}</span>}
                          {d.branch && (d.prNumber || d.buildStatus !== "unknown" || d.testStatus !== "unknown") && (
                            <span className="text-white/30" aria-hidden>·</span>
                          )}
                          {d.prNumber ? (
                            safePrUrl ? (
                              <a
                                href={safePrUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className={`underline decoration-white/20 underline-offset-2 hover:text-white ${prStateColorClass(d.prState)}`}
                                data-testid="ticket-delivery-pr-link"
                              >
                                {t(msgs.deliveryPrLabel, { n: d.prNumber })}
                                {d.prState ? ` (${prStateText(d.prState)})` : ""}
                              </a>
                            ) : (
                              <span className={prStateColorClass(d.prState)}>
                                {t(msgs.deliveryPrLabel, { n: d.prNumber })}
                                {d.prState ? ` (${prStateText(d.prState)})` : ""}
                              </span>
                            )
                          ) : null}
                          {d.prNumber && (d.buildStatus !== "unknown" || d.testStatus !== "unknown") && (
                            <span className="text-white/30" aria-hidden>·</span>
                          )}
                          {d.buildStatus !== "unknown" && (
                            <span className={checkStatusColorClass(d.buildStatus)}>
                              {t(msgs.deliveryBuildLabel, { state: checkStatusText(d.buildStatus) })}
                            </span>
                          )}
                          {d.buildStatus !== "unknown" && d.testStatus !== "unknown" && (
                            <span className="text-white/30" aria-hidden>·</span>
                          )}
                          {d.testStatus !== "unknown" && (
                            <span className={checkStatusColorClass(d.testStatus)}>
                              {d.testsPassed !== null && d.testsTotal !== null
                                ? t(msgs.deliveryTestCountLabel, {
                                    passed: d.testsPassed,
                                    total: d.testsTotal,
                                    state: checkStatusText(d.testStatus),
                                  })
                                : t(msgs.deliveryTestLabel, { state: checkStatusText(d.testStatus) })}
                            </span>
                          )}
                          {safeCiUrl && (
                            <>
                              <span className="text-white/30" aria-hidden>·</span>
                              <a
                                href={safeCiUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-hud-cyan underline decoration-hud-cyan/35 underline-offset-2 hover:text-white"
                              >
                                {t(msgs.deliveryCiLink)}
                              </a>
                            </>
                          )}
                          {d.summary && (
                            <span className="w-full font-sans text-[11px] text-white/60">
                              {d.summary}
                            </span>
                          )}
                        </>
                      ) : (
                        <span className="font-sans text-white/45">{t(msgs.deliveryNoInfo)}</span>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {(timeline.ticket as unknown as { externalKey?: string })?.externalKey && (
                        <button
                          type="button"
                          disabled={jiraSyncing}
                          onClick={() => void handleSyncTicketJira()}
                          className="bbgo-task-mini-btn shrink-0"
                          data-testid="ticket-sync-jira-btn"
                        >
                          {jiraSyncing ? "…" : t(msgs.jiraSyncBtn)}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setDeliveryModalOpen(true)}
                        className="bbgo-task-mini-btn shrink-0"
                        data-testid="ticket-edit-delivery-btn"
                      >
                        {t(msgs.editDeliveryBtn)}
                      </button>
                    </div>
                  </div>
                );
              })()}

              {findings.filter((f) => f.ticketId === timeline.ticket.id).map((f, idx) => (
                <div key={idx} className="rounded-lg border border-rose-400/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-200" role="alert">
                  {f.message}
                </div>
              ))}

              {/* Pending Gate Approval Card */}
              {timeline.pendingGate && (
                <div
                  className="rounded-xl border border-amber-400/35 bg-[#1a150b]/75 p-4"
                  data-testid="pending-gate-card"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-sm font-semibold text-amber-200">{t(msgs.gateHeading)}</p>
                    <span className="font-mono text-xs text-amber-200/80 tabular-nums">
                      {timeline.pendingGate.phase}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-200">{timeline.pendingGate.title}</p>
                  {timeline.pendingGate.planSummary && (
                    <div
                      className="mt-3 rounded-lg border border-white/10 bg-[#060a14]/70 p-2.5 text-xs"
                      data-testid="gate-plan-summary"
                    >
                      <div className="text-[10.5px] font-semibold uppercase tracking-wider text-cyan-300">
                        {t(msgs.planSummaryLabel)}
                      </div>
                      <p className="mt-1 whitespace-pre-wrap text-slate-200">{timeline.pendingGate.planSummary}</p>
                    </div>
                  )}
                  {timeline.pendingGate.executionOutput && (
                    <div
                      className="mt-2 rounded-lg border border-white/10 bg-[#060a14]/70 p-2.5 text-xs"
                      data-testid="gate-execution-output"
                    >
                      <div className="text-[10.5px] font-semibold uppercase tracking-wider text-emerald-300">
                        {t(msgs.executionOutputLabel)}
                      </div>
                      <p className="mt-1 whitespace-pre-wrap text-slate-200">{timeline.pendingGate.executionOutput}</p>
                    </div>
                  )}
                  {timeline.pendingGate.riskNotes && (
                    <div
                      className="mt-2 rounded-lg border border-amber-400/20 bg-amber-500/[0.06] p-2.5 text-xs"
                      data-testid="gate-risk-notes"
                    >
                      <div className="text-[10.5px] font-semibold uppercase tracking-wider text-amber-300">
                        {t(msgs.riskNotesLabel)}
                      </div>
                      <p className="mt-1 whitespace-pre-wrap text-amber-100/90">{timeline.pendingGate.riskNotes}</p>
                    </div>
                  )}
                  <textarea
                    ref={noteInputRef}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder={t(msgs.gateNotePh)}
                    rows={2}
                    className="mt-3 w-full rounded-lg border border-white/15 bg-[#060a14]/85 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-amber-300/60 focus:outline-none"
                    data-testid="gate-note-input"
                  />
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleDecision("approve")}
                      className="rounded-lg border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/30 disabled:opacity-50"
                      data-testid="gate-approve-btn"
                    >
                      {t(msgs.gateApprove)}
                    </button>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleDecision("request_changes")}
                      className="rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/30 disabled:opacity-50"
                      data-testid="gate-changes-btn"
                    >
                      {t(msgs.gateChanges)}
                    </button>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() => void handleDecision("escalate")}
                      className="rounded-lg border border-rose-400/50 bg-rose-500/20 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-500/30 disabled:opacity-50"
                      data-testid="gate-escalate-btn"
                    >
                      {t(msgs.gateEscalate)}
                    </button>
                  </div>
                </div>
              )}

              {gateMsg && (
                <p
                  role={gateMsg.kind === "err" ? "alert" : "status"}
                  className={`text-xs ${gateMsg.kind === "err" ? "text-rose-300" : "text-emerald-300"}`}
                  data-testid="gate-feedback"
                >
                  {gateMsg.text}
                </p>
              )}

              {/* DAG Phase Progress */}
              <div>
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider bbgo-muted">
                      {t(msgs.phasesTitle)}
                    </h3>
                    <span className="text-[11px] bbgo-muted">{t(msgs.phaseDragHint)}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {phaseOrders[timeline.ticket.id] && (
                      <button
                        type="button"
                        onClick={() => {
                          setPhaseOrders((prev) => {
                            const next = { ...prev };
                            delete next[timeline.ticket.id];
                            savePhaseOrders(next);
                            return next;
                          });
                        }}
                        className="bbgo-task-mini-btn"
                        data-testid="board-phase-reset-btn"
                      >
                        {t(msgs.phaseResetOrder)}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setDagOpen(true)}
                      className="bbgo-task-mini-btn is-accent"
                      data-testid="board-dag-graph-btn"
                    >
                      {t(msgs.dagGraphBtn)}
                    </button>
                  </div>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
                  {orderedPhases.map((ph, idx) => {
                    const phaseBot = ph.botId || timeline.ticket.bot_id || null;
                    const phaseBotLabel = ph.botName || ph.botId || timeline.ticket.botName || timeline.ticket.bot_id;
                    const isFailed = ph.status === "failed";
                    const isQueued = Boolean(ph.taskId && ["ready", "pending", "waiting", "blocked"].includes(ph.status));
                    const isBusy = busyPhase === ph.key;
                    const isDragging = draggingPhaseKey === ph.key;
                    return (
                      <div
                        key={ph.key}
                        draggable
                        onDragStart={() => setDraggingPhaseKey(ph.key)}
                        onDragOver={(e) => {
                          e.preventDefault();
                        }}
                        onDrop={(e) => {
                          e.preventDefault();
                          if (draggingPhaseKey) reorderPhases(draggingPhaseKey, ph.key);
                          setDraggingPhaseKey(null);
                        }}
                        onDragEnd={() => setDraggingPhaseKey(null)}
                        className={`flex cursor-grab flex-col justify-between gap-2 rounded-xl border px-3 py-2.5 text-xs transition-colors ${
                          isDragging
                            ? "border-cyan-400/70 bg-cyan-500/15 opacity-75"
                            : "border-white/[0.08] bg-[#060a14]/65 hover:border-white/15"
                        }`}
                        data-testid={`board-phase-${ph.key}`}
                      >
                        <div>
                          <div className="flex items-center gap-1.5">
                            <span className={`h-1.5 w-1.5 rounded-full ${statusDotClass(ph.status)}`} />
                            <span className="font-mono font-semibold bbgo-text">{ph.key}</span>
                            {phaseBotLabel && (
                              <span className="ml-auto truncate text-[10.5px] text-cyan-200/80">{phaseBotLabel}</span>
                            )}
                            {idx > 0 && (
                              <button
                                type="button"
                                onClick={() => reorderPhases(ph.key, orderedPhases[idx - 1].key)}
                                className="px-0.5 text-[10px] bbgo-muted hover:text-white"
                                aria-label={t(msgs.phaseMoveLeft)}
                                data-testid={`phase-move-left-${ph.key}`}
                              >
                                {"←"}
                              </button>
                            )}
                          </div>
                          <p className="mt-1 truncate text-[11px] bbgo-muted" title={ph.result || ph.title}>
                            {ph.status}
                            {ph.raiTouchpoint ? ` · ${ph.raiTouchpoint}` : ""}
                          </p>
                          {ph.result && (
                            <p className="mt-0.5 truncate text-[10.5px] text-slate-300" title={ph.result}>
                              {ph.result}
                            </p>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1">
                          {isFailed && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void (async () => {
                                if (!selectedId) return;
                                setBusyPhase(ph.key);
                                setGateMsg(null);
                                try {
                                  if (ph.taskId) {
                                    await retryTask(ph.taskId, phaseBot || undefined);
                                  } else {
                                    await retryTicket(selectedId);
                                  }
                                  await Promise.all([loadTimeline(selectedId), loadBoard()]);
                                } catch (err) {
                                  setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                                } finally {
                                  setBusyPhase(null);
                                }
                              })()}
                              className="bbgo-task-mini-btn is-danger"
                              data-testid={`phase-retry-${ph.key}`}
                            >
                              {t(msgs.phaseRetry)}
                            </button>
                          )}
                          {isQueued && ph.taskId && (
                            <>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void (async () => {
                                  if (!selectedId || !ph.taskId) return;
                                  setBusyPhase(ph.key);
                                  setGateMsg(null);
                                  try {
                                    await forceDispatchTask(ph.taskId, phaseBot || undefined);
                                    await Promise.all([loadTimeline(selectedId), loadBoard()]);
                                  } catch (err) {
                                    setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                                  } finally {
                                    setBusyPhase(null);
                                  }
                                })()}
                                className="bbgo-task-mini-btn is-accent"
                                data-testid={`phase-dispatch-${ph.key}`}
                              >
                                {t(msgs.phaseDispatch)}
                              </button>
                              {(() => {
                                const smartRec =
                                  bots.length > 0
                                    ? pickBestBotForTask(
                                        {
                                          taskId: ph.taskId,
                                          title: `${timeline.ticket.title} ${ph.title || ph.key}`,
                                          spec: timeline.ticket.title,
                                          botId: phaseBot ?? undefined,
                                        },
                                        bots,
                                        liveTasks,
                                      )
                                    : null;
                                if (!smartRec) return null;
                                return (
                                  <button
                                    type="button"
                                    disabled={isBusy}
                                    onClick={() => void (async () => {
                                      if (!selectedId || !ph.taskId) return;
                                      setBusyPhase(ph.key);
                                      setGateMsg(null);
                                      try {
                                        await forceDispatchTask(ph.taskId, smartRec.bot.id);
                                        await Promise.all([loadTimeline(selectedId), loadBoard()]);
                                      } catch (err) {
                                        setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                                      } finally {
                                        setBusyPhase(null);
                                      }
                                    })()}
                                    className="bbgo-task-mini-btn is-accent"
                                    data-testid={`phase-smart-assign-${ph.key}`}
                                  >
                                    {`⚡ ${t(msgs.smartAssignPhase, {
                                      name: smartRec.bot.name,
                                      score: smartRec.compositeScore,
                                    })}`}
                                  </button>
                                );
                              })()}
                            </>
                          )}
                          {Array.isArray(ph.revisions) && ph.revisions.length > 0 && (
                            <button
                              type="button"
                              onClick={() => setDiffTarget({ phaseKey: ph.key, revisions: ph.revisions! })}
                              className="bbgo-task-mini-btn"
                              data-testid={`phase-diff-btn-${ph.key}`}
                            >
                              {t(msgs.diffBtn, { n: ph.revisions.length })}
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={isBusy || busyReviewPhase === ph.key}
                            onClick={() => void (async () => {
                              if (!selectedId) return;
                              setBusyReviewPhase(ph.key);
                              setGateMsg(null);
                              try {
                                const res = await triggerPeerReview(selectedId, {
                                  phase: ph.key,
                                  reviewer: "orca.reviewer",
                                });
                                setPeerReviewResults((prev) => ({
                                  ...prev,
                                  [`${selectedId}:${ph.key}`]: res,
                                }));
                                await Promise.all([loadTimeline(selectedId), loadBoard()]);
                              } catch (err) {
                                setGateMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
                              } finally {
                                setBusyReviewPhase(null);
                              }
                            })()}
                            className="bbgo-task-mini-btn is-accent"
                            data-testid={`phase-peer-review-${ph.key}`}
                          >
                            {busyReviewPhase === ph.key ? t(msgs.peerReviewBusy) : t(msgs.peerReviewBtn)}
                          </button>
                          {phaseBot && onOpenBotChat && (
                            <button
                              type="button"
                              onClick={() => onOpenBotChat(phaseBot, ph.taskId ? { focusTaskId: ph.taskId } : undefined)}
                              className="bbgo-task-mini-btn ml-auto"
                              data-testid={`phase-open-bot-${ph.key}`}
                            >
                              {t(msgs.openBotChat)}
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
                {(() => {
                  const ticketReviews = orderedPhases
                    .map((ph) => peerReviewResults[`${timeline.ticket.id}:${ph.key}`])
                    .filter((r): r is PeerReviewResult => Boolean(r));
                  if (ticketReviews.length === 0) return null;
                  const latest = ticketReviews[ticketReviews.length - 1];
                  return (
                    <div
                      className="mt-3 rounded-xl border border-line bg-black/25 p-3 text-xs"
                      data-testid="board-peer-review-card"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold bbgo-text">
                            {t(msgs.peerReviewTitle, { reviewer: latest.reviewer })}
                          </span>
                          <span className="font-mono text-[11px] bbgo-muted">
                            {latest.phaseKey}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold bbgo-text">
                            {t(msgs.peerReviewScore, { score: latest.score })}
                          </span>
                          <span
                            className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                              latest.status === "passed"
                                ? "bg-status-ok-bg text-status-ok"
                                : "bg-status-warn-bg text-status-warn"
                            }`}
                          >
                            {latest.status === "passed" ? t(msgs.peerReviewPassed) : t(msgs.peerReviewNeedsRevision)}
                          </span>
                        </div>
                      </div>
                      <p className="mt-1.5 text-[11px] bbgo-muted">{latest.summary}</p>
                      <ul className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                        {latest.criteria.map((c) => (
                          <li
                            key={c.name}
                            className="flex flex-col gap-0.5 rounded-lg border border-white/10 bg-white/[0.03] px-2.5 py-1.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-medium bbgo-text">{c.name}</span>
                              <span className="font-mono text-[10.5px] bbgo-muted">{c.score}%</span>
                            </div>
                            <span className="text-[10.5px] bbgo-muted">{c.note}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })()}
              </div>

              {/* Vertical Timeline */}
              <div>
                <h3 className="mb-3 text-xs font-semibold uppercase tracking-wider bbgo-muted">
                  {t(msgs.timelineTitle)}
                </h3>
                {timeline.timeline.length === 0 ? (
                  <p className="text-xs bbgo-muted">{t(msgs.timelineEmpty)}</p>
                ) : (
                  <ol className="relative flex flex-col gap-3 border-l border-white/10 pl-4">
                    {timeline.timeline.map((ev) => (
                      <li key={ev.id} className="relative">
                        <span
                          className={`absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full ring-4 ring-[#0b1220] ${statusDotClass(ev.status)}`}
                        />
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <span className="text-sm font-medium bbgo-text">{ev.title}</span>
                          <span className="font-mono text-[11px] bbgo-muted tabular-nums">
                            {fmtTime(ev.tsMs)}
                          </span>
                        </div>
                        {ev.detail && <p className="mt-0.5 text-xs bbgo-muted">{ev.detail}</p>}
                        {ev.actor && (
                          <p className="mt-0.5 text-[11px] text-slate-400">{ev.actor}</p>
                        )}
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            </>
          ) : null}
        </section>
      </div>

      {timeline?.pendingGate && (
        <div className="fixed inset-x-0 bottom-3 z-30 flex justify-center px-4 lg:hidden">
          <button
            type="button"
            onClick={() => setMobileGateOpen(true)}
            className="w-full max-w-sm rounded-full border border-amber-400/50 bg-[#1a150b]/95 px-4 py-2.5 text-xs font-semibold text-amber-100 shadow-2xl backdrop-blur-xl"
            data-testid="mobile-gate-pill"
          >
            {t(msgs.mobileGateOpen, { phase: timeline.pendingGate.phase })}
          </button>
        </div>
      )}

      {mobileGateOpen && timeline?.pendingGate && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-black/65 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileGateOpen(false)}
          data-testid="mobile-gate-drawer"
        >
          <div
            className="max-h-[82vh] w-full overflow-y-auto rounded-t-2xl border-t border-amber-400/40 bg-[#0d1424]/98 p-4 text-slate-100 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-white/20" />
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-semibold text-amber-200">{t(msgs.gateHeading)}</p>
              <button
                type="button"
                onClick={() => setMobileGateOpen(false)}
                className="rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200"
              >
                {t(msgs.mobileGateClose)}
              </button>
            </div>
            <p className="mt-1.5 text-xs text-slate-200">{timeline.pendingGate.title}</p>
            {timeline.pendingGate.planSummary && (
              <p className="mt-2 rounded-lg border border-white/10 bg-black/40 p-2 text-xs text-slate-300 whitespace-pre-wrap">
                {timeline.pendingGate.planSummary}
              </p>
            )}
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={t(msgs.gateNotePh)}
              rows={2}
              className="mt-3 w-full rounded-lg border border-white/15 bg-[#060a14] px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500"
            />
            <div className="mt-3 grid grid-cols-3 gap-2">
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => {
                  void handleDecision("approve");
                  setMobileGateOpen(false);
                }}
                className="rounded-lg border border-emerald-400/50 bg-emerald-500/20 py-2 text-xs font-semibold text-emerald-200"
              >
                {t(msgs.gateApprove)}
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => {
                  void handleDecision("request_changes");
                  setMobileGateOpen(false);
                }}
                className="rounded-lg border border-amber-400/50 bg-amber-500/20 py-2 text-xs font-semibold text-amber-200"
              >
                {t(msgs.gateChanges)}
              </button>
              <button
                type="button"
                disabled={busyAction !== null}
                onClick={() => {
                  void handleDecision("escalate");
                  setMobileGateOpen(false);
                }}
                className="rounded-lg border border-rose-400/50 bg-rose-500/20 py-2 text-xs font-semibold text-rose-200"
              >
                {t(msgs.gateEscalate)}
              </button>
            </div>
          </div>
        </div>
      )}

      <DagNodeGraphModal
        open={dagOpen}
        onClose={() => setDagOpen(false)}
        timeline={timeline}
        orderedPhases={orderedPhases}
        ticketId={timeline?.ticket.id}
        onOpenBotChat={onOpenBotChat}
        onDagSaved={(updatedPhases) => {
          if (timeline) {
            setPhaseOrders((prev) => {
              const next = { ...prev, [timeline.ticket.id]: updatedPhases.map((p) => p.key) };
              savePhaseOrders(next);
              return next;
            });
          }
          if (selectedId) void loadTimeline(selectedId);
        }}
      />

      <PhaseDiffModal
        open={Boolean(diffTarget)}
        phaseKey={diffTarget?.phaseKey ?? ""}
        revisions={diffTarget?.revisions ?? []}
        onClose={() => setDiffTarget(null)}
      />

      <BotWorkloadPanel
        open={workloadOpen}
        onClose={() => setWorkloadOpen(false)}
        bots={bots}
        companyTasks={liveTasks}
      />

      <TicketDeliveryModal
        open={deliveryModalOpen}
        ticketId={timeline?.ticket.id ?? ""}
        initial={timeline?.ticket.delivery ?? null}
        onClose={() => setDeliveryModalOpen(false)}
        onSave={async (patch) => {
          if (!selectedId) return;
          await updateTicketDelivery(selectedId, patch);
          setGateMsg({ kind: "ok", text: t(msgs.deliverySavedToast, { id: selectedId }) });
          await Promise.all([loadTimeline(selectedId), loadBoard()]);
        }}
      />
    </div>
  );
}
