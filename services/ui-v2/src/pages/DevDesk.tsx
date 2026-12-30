import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  cancelTask,
  dispatchTask,
  fetchCompanyTasks,
  fetchMyTasks,
  fetchTicketBoard,
  forceDispatchTask,
  retryTask,
  sendChat,
  type Me,
  type MyTask,
  type TicketBoardRow,
  type WatchFinding,
} from "@/lib/session";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { SessionPanel } from "@/components/company/SessionPanel";
import { LayoutModeIcon, PanelIcon } from "@/components/company/DeskIcons";
import { VRDeskViewport } from "@/components/desk/VRDeskViewport";
import { isWebGLAvailable } from "@/components/desk/vrDeskScene";
import {
  GATE_PRIORITY_FILTERS,
  countGatesByPriority,
  filterGatesByPriority,
  gatePriorityMsgs,
  getGatePriority,
  getGatePriorityFilterLabel,
  getGatePriorityLabel,
} from "@/lib/gatePriority";
import {
  MAX_DESK_PANELS,
  applyLayoutPreset,
  clampSplitRatio,
  closeDeskPanel,
  defaultSplitRatioForMode,
  deleteLayoutPreset,
  isRiskyTerminalCommand,
  jumpToDeskPanel,
  matchesPersonalScope,
  normalizeDeskTaskBucket,
  pickBestSessionForTask,
  saveLayoutPreset,
  swapDeskPanels,
  toggleDefaultLayoutPreset,
  toggleDeskPin,
  type DeskLayoutMode,
  type DeskPanelItem,
  type DeskState,
  type DeskStatusFilter,
} from "@/lib/devDesk";

const msgs = defineMessages({
  title: { id: "shell.desk.title", defaultMessage: "Bàn làm việc Dev", description: "Tiêu đề màn hình Bàn làm việc Dev" },
  scopePersonal: { id: "shell.desk.scope-personal", defaultMessage: "Của tôi + Đã ghim", description: "Chế độ lọc theo task tự tạo và bot/repo đã ghim" },
  scopeAll: { id: "shell.desk.scope-all", defaultMessage: "Toàn dự án", description: "Chế độ lọc toàn bộ dự án" },
  repoAll: { id: "shell.desk.repo-all", defaultMessage: "Tất cả repo", description: "Tuỳ chọn lọc tất cả repo" },
  searchPh: { id: "shell.desk.search-ph", defaultMessage: "Tìm tên bot, task, gate, repo…", description: "Placeholder tìm kiếm trên Bàn làm việc Dev" },
  clearSearch: { id: "shell.desk.clear-search", defaultMessage: "Xoá từ khoá", description: "Nút xoá nhanh từ khoá tìm kiếm" },
  resetFilters: { id: "shell.desk.reset-filters", defaultMessage: "Xoá lọc", description: "Nút xoá tất cả bộ lọc trên header" },
  emptyBots: { id: "shell.desk.empty-bots", defaultMessage: "Không có bot khớp bộ lọc hiện tại.", description: "Trạng thái trống danh sách bot khi lọc" },
  filterSummary: { id: "shell.desk.filter-summary", defaultMessage: "{work} mục · {bots} bot", description: "Tóm tắt số mục và bot khớp bộ lọc trên header" },
  statusAll: { id: "shell.desk.status-all", defaultMessage: "Tất cả", description: "Lọc mọi trạng thái" },
  statusActive: { id: "shell.desk.status-active", defaultMessage: "Đang chạy", description: "Lọc task đang chạy" },
  statusQueued: { id: "shell.desk.status-queued", defaultMessage: "Chờ", description: "Lọc task đang chờ" },
  statusGate: { id: "shell.desk.status-gate", defaultMessage: "Cần bạn", description: "Lọc gate chờ duyệt" },
  statusFailed: { id: "shell.desk.status-failed", defaultMessage: "Lỗi", description: "Lọc task lỗi/bị chặn" },
  statusDone: { id: "shell.desk.status-done", defaultMessage: "Xong", description: "Lọc task đã hoàn thành" },
  collapseList: { id: "shell.desk.collapse-list", defaultMessage: "Thu gọn", description: "Thu gọn cột danh sách trái" },
  expandList: { id: "shell.desk.expand-list", defaultMessage: "Mở cột việc", description: "Mở lại cột danh sách trái" },
  quickDispatchBtn: { id: "shell.desk.quick-dispatch", defaultMessage: "+ Giao việc nhanh", description: "Nút bật form giao việc nhanh" },
  quickDispatchPh: { id: "shell.desk.quick-dispatch-ph", defaultMessage: "Tiêu đề | Đặc tả task…", description: "Placeholder nhập nhanh task" },
  quickDispatchSubmit: { id: "shell.desk.quick-dispatch-submit", defaultMessage: "Giao task", description: "Nút gửi giao việc nhanh" },
  sectionGates: { id: "shell.desk.section-gates", defaultMessage: "Cần bạn (Gates)", description: "Mục gate chờ duyệt" },
  sectionIssues: { id: "shell.desk.section-issues", defaultMessage: "Lỗi & Bot bị chặn", description: "Mục lỗi và bot bị chặn" },
  sectionWork: { id: "shell.desk.section-work", defaultMessage: "Task & Ticket", description: "Mục task và ticket cá nhân" },
  sectionBots: { id: "shell.desk.section-bots", defaultMessage: "Bot & Repo đã ghim", description: "Mục bot và repo đã ghim" },
  emptyWork: { id: "shell.desk.empty-work", defaultMessage: "Chưa có việc khớp bộ lọc hiện tại.", description: "Trạng thái trống danh sách việc" },
  emptyScopeAction: { id: "shell.desk.empty-scope-action", defaultMessage: "Xem toàn dự án", description: "Nút mở rộng sang toàn dự án khi trống" },
  emptyPanelsTitle: { id: "shell.desk.empty-panels-title", defaultMessage: "Chưa mở phiên nào", description: "Tiêu đề khi chưa mở panel chat/terminal" },
  emptyPanelsHint: { id: "shell.desk.empty-panels-hint", defaultMessage: "Chọn một task, gate, lỗi hoặc bot ở cột bên trái để theo dõi và tương tác trực tiếp ngay tại đây.", description: "Gợi ý khi chưa mở panel" },
  openFirstBot: { id: "shell.desk.open-first-bot", defaultMessage: "Mở bot đầu tiên", description: "Nút mở nhanh bot đầu tiên" },
  open: { id: "shell.desk.open", defaultMessage: "Mở", description: "Mở vào panel đang chọn" },
  newPanel: { id: "shell.desk.new-panel", defaultMessage: "+ Panel", description: "Mở thêm panel mới" },
  askBot: { id: "shell.desk.ask-bot", defaultMessage: "Hỏi bot", description: "Mở chat bot kèm nội dung lỗi" },
  askBotPrompt: { id: "shell.desk.ask-bot-prompt", defaultMessage: "Hãy kiểm tra lỗi sau và đề xuất cách sửa: {err}", description: "Mẫu câu hỏi tự động gửi bot về lỗi" },
  approve: { id: "shell.desk.approve", defaultMessage: "Duyệt", description: "Duyệt nhanh gate" },
  retry: { id: "shell.desk.retry", defaultMessage: "Thử lại", description: "Thử lại task lỗi" },
  runNow: { id: "shell.desk.run-now", defaultMessage: "Chạy ngay", description: "Ép chạy task đang chờ" },
  cancel: { id: "shell.desk.cancel", defaultMessage: "Huỷ", description: "Huỷ task" },
  selfHeal: { id: "shell.desk.self-heal", defaultMessage: "Self-Heal", description: "Mở bảng tự phục hồi watchdog" },
  openBoard: { id: "shell.desk.open-board", defaultMessage: "Board →", description: "Mở ticket trên Ticket Board" },
  pinBot: { id: "shell.desk.pin-bot", defaultMessage: "Ghim", description: "Ghim bot hoặc repo" },
  unpinBot: { id: "shell.desk.unpin-bot", defaultMessage: "Đã ghim", description: "Bỏ ghim bot hoặc repo" },
  pinPanel: { id: "shell.desk.pin-panel", defaultMessage: "Ghim panel", description: "Khoá panel không bị ghi đè khi Jump" },
  unpinPanel: { id: "shell.desk.unpin-panel", defaultMessage: "Bỏ ghim panel", description: "Mở khoá panel" },
  pauseLive: { id: "shell.desk.pause-live", defaultMessage: "Tạm dừng", description: "Tạm dừng làm mới live panel" },
  resumeLive: { id: "shell.desk.resume-live", defaultMessage: "Tiếp tục", description: "Tiếp tục làm mới live panel" },
  refreshNow: { id: "shell.desk.refresh-now", defaultMessage: "Làm mới", description: "Làm mới ngay màn hình panel" },
  maximize: { id: "shell.desk.maximize", defaultMessage: "Phóng to", description: "Phóng to panel" },
  restore: { id: "shell.desk.restore", defaultMessage: "Thu nhỏ", description: "Thu nhỏ panel về lưới" },
  swapPanel: { id: "shell.desk.swap-panel", defaultMessage: "Đổi chỗ", description: "Hoán đổi vị trí với panel kế tiếp" },
  closePanel: { id: "shell.desk.close-panel", defaultMessage: "Đóng", description: "Đóng panel" },
  jump3D: { id: "shell.desk.jump-3d", defaultMessage: "3D", description: "Nhảy camera tới bot trong Văn phòng 3D" },
  jumpMap: { id: "shell.desk.jump-map", defaultMessage: "Map", description: "Nhảy tới bot trên Bản đồ 2D" },
  addPanel: { id: "shell.desk.add-panel", defaultMessage: "+ Thêm panel", description: "Thêm panel mới trên thanh bố cục" },
  panelFullNotice: { id: "shell.desk.panel-full", defaultMessage: "Đã mở đủ 4 panel và tất cả đang ghim — hãy bỏ ghim hoặc đóng 1 panel để mở thêm.", description: "Thông báo khi cả 4 panel đều bị ghim" },
  layoutLabel: { id: "shell.desk.layout-label", defaultMessage: "Bố cục", description: "Nhãn chọn bố cục multi-panel" },
  layout1: { id: "shell.desk.layout-1", defaultMessage: "1 cột", description: "Bố cục 1 cột" },
  layout2: { id: "shell.desk.layout-2", defaultMessage: "2 cột dọc", description: "Bố cục 2 cột dọc song song" },
  layout3: { id: "shell.desk.layout-3", defaultMessage: "Lưới 3", description: "Bố cục lưới 3 panel (1 chính + 2 phụ)" },
  layout4: { id: "shell.desk.layout-4", defaultMessage: "Lưới 4", description: "Bố cục lưới 4 panel (2×2)" },
  slotEmpty: { id: "shell.desk.slot-empty", defaultMessage: "Khung {n} trống", description: "Nhãn khung trống khi chuyển sang bố cục nhiều panel" },
  slotOpenBot: { id: "shell.desk.slot-open-bot", defaultMessage: "+ Mở bot vào khung", description: "Nút mở bot vào khung trống" },
  shortcutHint: { id: "shell.desk.shortcut-hint", defaultMessage: "Alt+1..4 đổi panel", description: "Gợi ý phím tắt chuyển panel" },
  unassigned: { id: "shell.desk.unassigned", defaultMessage: "Chưa gán worker", description: "Nhãn task/gate chưa gán bot" },
  botOffline: { id: "shell.desk.bot-offline", defaultMessage: "Bot hiện không có trong danh sách live", description: "Thông báo khi bot của panel bị offline" },
  loadError: { id: "shell.desk.load-error", defaultMessage: "Không tải được danh sách task", description: "Lỗi tải task trên Bàn làm việc" },
  retryLoad: { id: "shell.desk.retry-load", defaultMessage: "Tải lại", description: "Nút tải lại dữ liệu" },
  pickBotPh: { id: "shell.desk.pick-bot", defaultMessage: "Chọn bot để mở panel", description: "Aria label chọn bot khi mở panel mới" },
  pinnedBadge: { id: "shell.desk.pinned-label", defaultMessage: "Ghim", description: "Nhãn ngắn panel đang ghim" },
  presetSaveBtn: { id: "shell.desk.preset-save-btn", defaultMessage: "Lưu preset", description: "Nút lưu bố cục multi-panel hiện tại làm preset mặc định" },
  presetSavedShort: { id: "shell.desk.preset-saved-short", defaultMessage: "Đã lưu ✓", description: "Phản hồi ngắn sau khi lưu preset bố cục" },
  presetSavedNotice: { id: "shell.desk.preset-saved", defaultMessage: "Đã lưu preset “{name}” — tự khôi phục trong phiên làm việc sau.", description: "Thông báo sau khi lưu preset bố cục vào localStorage" },
  presetsBtn: { id: "shell.desk.presets-btn", defaultMessage: "Preset", description: "Nút mở danh sách preset bố cục đã lưu" },
  presetNamePh: { id: "shell.desk.preset-name-ph", defaultMessage: "Tên preset (ví dụ: Debug 2 cột)…", description: "Placeholder nhập tên preset bố cục" },
  presetSaveCustom: { id: "shell.desk.preset-save-custom", defaultMessage: "Lưu", description: "Nút lưu preset với tên tự đặt" },
  presetEmpty: { id: "shell.desk.preset-empty", defaultMessage: "Chưa có preset nào được lưu.", description: "Trạng thái trống danh sách preset bố cục" },
  presetDefaultBadge: { id: "shell.desk.preset-default", defaultMessage: "Mặc định", description: "Nhãn preset tự động khôi phục khi mở phiên mới" },
  presetApply: { id: "shell.desk.preset-apply", defaultMessage: "Áp dụng", description: "Nút áp dụng preset bố cục" },
  presetSetDefault: { id: "shell.desk.preset-set-default", defaultMessage: "Đặt mặc định", description: "Đặt preset tự khôi phục ở phiên sau" },
  presetUnsetDefault: { id: "shell.desk.preset-unset-default", defaultMessage: "Bỏ mặc định", description: "Bỏ tự khôi phục preset ở phiên sau" },
  presetDelete: { id: "shell.desk.preset-delete", defaultMessage: "Xoá", description: "Xoá preset bố cục đã lưu" },
  presetActiveBadge: { id: "shell.desk.preset-active-badge", defaultMessage: "Mặc định: {name}", description: "Nhãn preset mặc định đang kích hoạt trên header" },
  moreActions: { id: "shell.desk.more-actions", defaultMessage: "Thao tác khác", description: "Nút mở menu thao tác phụ của panel" },
  dragPanelTip: { id: "shell.desk.drag-panel-tip", defaultMessage: "Kéo để đổi vị trí panel", description: "Tooltip tay kéo hoán đổi vị trí panel" },
  resizeSplitTip: { id: "shell.desk.resize-split-tip", defaultMessage: "Kéo để chỉnh độ rộng cột (nhấp đúp để đặt lại)", description: "Tooltip thanh ngăn chỉnh độ rộng cột" },
  alertError: { id: "shell.desk.alert-error", defaultMessage: "Lỗi", description: "Nhãn cảnh báo lỗi/chặn trên viền panel" },
  alertGate: { id: "shell.desk.alert-gate", defaultMessage: "Gate {n}", description: "Nhãn gate chờ duyệt trên viền panel" },
  alertNew: { id: "shell.desk.alert-new", defaultMessage: "Mới", description: "Nhãn hoạt động mới chưa đọc trên viền panel" },
  broadcastToggle: { id: "shell.desk.broadcast-toggle", defaultMessage: "Gửi hàng loạt", description: "Nút mở thanh gửi lệnh hàng loạt" },
  broadcastPh: { id: "shell.desk.broadcast-ph", defaultMessage: "Nhập lệnh hoặc câu hỏi gửi tới các panel đã chọn…", description: "Placeholder thanh gửi hàng loạt" },
  broadcastSend: { id: "shell.desk.broadcast-send", defaultMessage: "Gửi ({n})", description: "Nút gửi lệnh hàng loạt tới n panel" },
  broadcastAll: { id: "shell.desk.broadcast-all", defaultMessage: "Chọn tất cả", description: "Nút chọn toàn bộ panel đang mở để gửi hàng loạt" },
  broadcastResult: { id: "shell.desk.broadcast-result", defaultMessage: "Đã gửi {ok}/{total} panel.", description: "Thông báo kết quả gửi lệnh hàng loạt" },
  broadcastRiskWarn: { id: "shell.desk.broadcast-risk-warn", defaultMessage: "Có terminal worker trong danh sách nhận lệnh rủi ro cao. Vẫn gửi?", description: "Cảnh báo an toàn trước khi gửi hàng loạt lệnh nguy hiểm tới terminal" },
  broadcastConfirm: { id: "shell.desk.broadcast-confirm", defaultMessage: "Vẫn gửi hàng loạt", description: "Nút xác nhận gửi lệnh hàng loạt rủi ro" },
  broadcastCancel: { id: "shell.desk.broadcast-cancel", defaultMessage: "Huỷ", description: "Nút huỷ gửi lệnh hàng loạt rủi ro" },
  openSettings: { id: "shell.desk.open-settings", defaultMessage: "Cài đặt Bàn làm việc", description: "Nút mở cài đặt Bàn làm việc Dev" },
  dragToSlotHint: { id: "shell.desk.drag-slot-hint", defaultMessage: "Kéo bot từ cột trái vào đây", description: "Gợi ý ngắn gọn trong khung trống" },
  toggleScopeHint: { id: "shell.desk.toggle-scope-hint", defaultMessage: "Nhấn để đổi phạm vi hiển thị", description: "Tooltip chuyển đổi phạm vi Của tôi / Toàn dự án" },
  stageActive: { id: "shell.desk.stage-active", defaultMessage: "Đang trên sân khấu", description: "Nhãn khu vực các cửa sổ đang mở trong Stage Strip" },
  dockInbox: { id: "shell.desk.dock-inbox", defaultMessage: "Hộp thư", description: "Nút mở hộp thư Gate/Lỗi trên Dock nổi" },
  dockFocus: { id: "shell.desk.dock-focus", defaultMessage: "Tập trung", description: "Nút phóng to/thu nhỏ cửa sổ hiện tại kiểu Stage Manager" },
  dockDispatch: { id: "shell.desk.dock-dispatch", defaultMessage: "Giao việc", description: "Nút bật form giao việc nhanh trên Dock nổi" },
  dockSearch: { id: "shell.desk.dock-search", defaultMessage: "Tìm nhanh", description: "Nút focus ô tìm kiếm trên Dock nổi" },
});

const LAYOUT_MODES: DeskLayoutMode[] = ["1", "2", "3", "4"];
const STATUS_FILTERS: DeskStatusFilter[] = ["all", "active", "queued", "gate", "failed", "done"];

function useNarrowStage(breakpointPx = 1023): boolean {
  const [narrow, setNarrow] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
    return window.matchMedia(`(max-width: ${breakpointPx}px)`).matches;
  });
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const mq = window.matchMedia(`(max-width: ${breakpointPx}px)`);
    const update = () => setNarrow(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, [breakpointPx]);
  return narrow;
}

type UnifiedWorkItem = {
  key: string;
  kind: "task" | "ticket";
  id: string;
  title: string;
  status: string;
  bucket: Exclude<DeskStatusFilter, "all" | "gate">;
  botId: string | null;
  botName: string | null;
  repo: string | null;
  createdBy: string | null;
  detail: string | null;
  task?: BotTask;
  ticket?: TicketBoardRow;
};

export function DevDesk({
  me,
  orgId,
  bots,
  gates,
  findings,
  sentGateIds,
  gateDeliveries,
  sessionToBotId,
  deskState,
  onChangeDeskState,
  onResolveGate,
  onOpenTicket,
  onJump3D,
  onJumpMap,
  onOpenSelfHeal,
  onOpenDeskSettings,
}: {
  me: Me;
  orgId?: string;
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  sentGateIds: Set<string>;
  gateDeliveries: Record<string, GateDeliveryState>;
  sessionToBotId: Map<string, string>;
  deskState: DeskState;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  onResolveGate: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
  onJump3D: (botId: string) => void;
  onJumpMap: (botId: string) => void;
  onOpenSelfHeal: () => void;
  onOpenDeskSettings?: () => void;
}) {
  const [companyTasks, setCompanyTasks] = useState<BotTask[]>([]);
  const [myTasks, setMyTasks] = useState<MyTask[]>([]);
  const [tickets, setTickets] = useState<TicketBoardRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [dispatchOpen, setDispatchOpen] = useState(false);
  const [dispatchText, setDispatchText] = useState("");
  const [dispatchBotId, setDispatchBotId] = useState<string>("");
  const [dispatchBusy, setDispatchBusy] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [presetMenuOpen, setPresetMenuOpen] = useState(false);
  const [presetName, setPresetName] = useState("");
  const [presetSavedFlash, setPresetSavedFlash] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [refreshTicks, setRefreshTicks] = useState<Record<string, number>>({});
  const [panelMenuId, setPanelMenuId] = useState<string | null>(null);
  const [broadcastOpen, setBroadcastOpen] = useState(false);
  const [broadcastText, setBroadcastText] = useState("");
  const [broadcastTargets, setBroadcastTargets] = useState<string[]>([]);
  const [broadcastBusy, setBroadcastBusy] = useState(false);
  const [broadcastConfirm, setBroadcastConfirm] = useState(false);
  const [dropTargetKey, setDropTargetKey] = useState<string | null>(null);
  const [unreadPanels, setUnreadPanels] = useState<Record<string, boolean>>({});
  const [sectionOverrides, setSectionOverrides] = useState<Partial<Record<"gates" | "issues" | "work" | "bots", boolean>>>({});
  const dragRef = useRef<{ kind: "bot"; botId: string } | { kind: "panel"; panelId: string } | null>(null);
  const lastBotSnapRef = useRef<Record<string, string>>({});
  const searchInputRef = useRef<HTMLInputElement>(null);
  const gridWrapRef = useRef<HTMLDivElement>(null);
  const narrowStage = useNarrowStage();
  const webglSupported = useMemo(() => isWebGLAvailable(), []);
  const [deskViewMode, setDeskViewMode] = useState<"vr3d" | "2d">(() =>
    isWebGLAvailable() ? "vr3d" : "2d",
  );

  const botMap = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);

  const loadData = useCallback(async () => {
    setLoadErr(null);
    try {
      const [allT, mineT, boardRows] = await Promise.all([
        fetchCompanyTasks(true).catch(() => [] as BotTask[]),
        fetchMyTasks().catch(() => [] as MyTask[]),
        orgId ? fetchTicketBoard(orgId).catch(() => [] as TicketBoardRow[]) : Promise.resolve([] as TicketBoardRow[]),
      ]);
      setCompanyTasks(allT);
      setMyTasks(mineT);
      setTickets(boardRows);
    } catch (err: unknown) {
      setLoadErr(err instanceof Error ? err.message : t(msgs.loadError));
    } finally {
      setLoading(false);
    }
  }, [orgId]);

  useEffect(() => {
    setLoading(true);
    void loadData();
    const iv = window.setInterval(() => {
      void loadData();
    }, 8000);
    return () => window.clearInterval(iv);
  }, [loadData]);

  useEffect(() => {
    if (!dispatchBotId && bots[0]?.id) {
      setDispatchBotId(bots[0].id);
    }
  }, [bots, dispatchBotId]);

  // Keep broadcast target selections in sync with open panels
  useEffect(() => {
    setBroadcastTargets((prev) => {
      const valid = prev.filter((id) => deskState.panels.some((p) => p.panelId === id));
      if (valid.length === 0 && deskState.panels.length > 0) {
        return deskState.panels.map((p) => p.panelId);
      }
      return valid;
    });
  }, [deskState.panels]);

  // Track new activity in unfocused panels
  useEffect(() => {
    const updates: Record<string, boolean> = {};
    let hasUpdate = false;
    for (const p of deskState.panels) {
      const b = botMap.get(p.botId);
      if (!b) continue;
      const sig = `${b.since ?? 0}:${b.work?.replies ?? 0}:${b.status}`;
      const prevSig = lastBotSnapRef.current[p.panelId];
      if (prevSig && prevSig !== sig && p.panelId !== deskState.activePanelId) {
        updates[p.panelId] = true;
        hasUpdate = true;
      }
      lastBotSnapRef.current[p.panelId] = sig;
    }
    if (hasUpdate) {
      setUnreadPanels((prev) => ({ ...prev, ...updates }));
    }
  }, [botMap, deskState.activePanelId, deskState.panels]);

  // Clear unread indicator when user focuses a panel
  useEffect(() => {
    if (!deskState.activePanelId) return;
    setUnreadPanels((prev) => {
      if (!prev[deskState.activePanelId!]) return prev;
      const next = { ...prev };
      delete next[deskState.activePanelId!];
      return next;
    });
  }, [deskState.activePanelId]);

  // Close panel overflow menus on outside click
  useEffect(() => {
    if (!panelMenuId) return undefined;
    const onDocClick = () => setPanelMenuId(null);
    window.addEventListener("click", onDocClick);
    return () => window.removeEventListener("click", onDocClick);
  }, [panelMenuId]);

  // Keyboard shortcuts: /, Esc, Alt+1..4, Shift+Alt+W
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inField = Boolean(
        target &&
          (target.tagName === "INPUT" ||
            target.tagName === "TEXTAREA" ||
            target.tagName === "SELECT" ||
            target.isContentEditable),
      );

      if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey && !inField) {
        e.preventDefault();
        searchInputRef.current?.focus();
        searchInputRef.current?.select();
        return;
      }

      if (e.key === "Escape") {
        if (panelMenuId) {
          setPanelMenuId(null);
          return;
        }
        if (pickerOpen) {
          setPickerOpen(false);
          return;
        }
        if (presetMenuOpen) {
          setPresetMenuOpen(false);
          return;
        }
        if (broadcastConfirm) {
          setBroadcastConfirm(false);
          return;
        }
        if (broadcastOpen) {
          setBroadcastOpen(false);
          return;
        }
        if (search) {
          setSearch("");
          return;
        }
        if (deskState.maximizedPanelId) {
          onChangeDeskState((prev) => ({ ...prev, maximizedPanelId: null }));
        }
        return;
      }

      if (e.altKey && e.shiftKey && !e.metaKey && !e.ctrlKey && e.key.toLowerCase() === "w") {
        const activeId = deskState.activePanelId ?? deskState.panels[0]?.panelId;
        if (activeId) {
          e.preventDefault();
          onChangeDeskState((prev) => closeDeskPanel(prev, activeId));
        }
        return;
      }

      if (!e.altKey || e.shiftKey || e.metaKey || e.ctrlKey) return;
      const num = Number(e.key);
      if (num >= 1 && num <= 4) {
        const panelTarget = deskState.panels[num - 1];
        if (panelTarget) {
          e.preventDefault();
          onChangeDeskState((prev) => ({ ...prev, activePanelId: panelTarget.panelId }));
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    broadcastConfirm,
    broadcastOpen,
    deskState.activePanelId,
    deskState.maximizedPanelId,
    deskState.panels,
    onChangeDeskState,
    panelMenuId,
    pickerOpen,
    presetMenuOpen,
    search,
  ]);

  const handleJump = useCallback(
    (
      target: { botId: string | null; sessionId?: string | null; focusTaskId?: string | null; ticketId?: string | null },
      opts?: { openInNew?: boolean; prefillText?: string },
    ) => {
      if (!target.botId) {
        if (target.ticketId) onOpenTicket(target.ticketId);
        return;
      }
      const mappedBotId = sessionToBotId.get(target.botId) ?? target.botId;
      const bot = botMap.get(mappedBotId);
      const resolvedSessionId =
        target.sessionId ??
        pickBestSessionForTask(bot, target.focusTaskId, companyTasks);

      setNotice(null);
      onChangeDeskState((prev) => {
        const res = jumpToDeskPanel(
          prev,
          {
            botId: mappedBotId,
            sessionId: resolvedSessionId,
            focusTaskId: target.focusTaskId ?? null,
            ticketId: target.ticketId ?? null,
          },
          opts,
        );
        if (res.full) {
          setNotice(t(msgs.panelFullNotice));
        }
        return res.state;
      });
    },
    [botMap, companyTasks, onChangeDeskState, onOpenTicket, sessionToBotId],
  );

  const allRepos = useMemo(() => {
    const set = new Set<string>();
    for (const b of bots) {
      if (b.repo) set.add(b.repo);
    }
    return Array.from(set).sort();
  }, [bots]);

  const unifiedWork = useMemo<UnifiedWorkItem[]>(() => {
    const myTaskMap = new Map(myTasks.map((mt) => [mt.taskId, mt]));
    const items: UnifiedWorkItem[] = [];
    for (const tk of companyTasks) {
      const mappedBotId = tk.botId ? (sessionToBotId.get(tk.botId) ?? tk.botId) : null;
      const bot = mappedBotId ? botMap.get(mappedBotId) : undefined;
      const mt = myTaskMap.get(tk.taskId);
      items.push({
        key: `task:${tk.taskId}`,
        kind: "task",
        id: tk.taskId,
        title: tk.title,
        status: tk.status,
        bucket: normalizeDeskTaskBucket(tk.status),
        botId: mappedBotId,
        botName: bot?.name ?? tk.botName ?? null,
        repo: bot?.repo ?? null,
        createdBy: mt?.createdBy ?? tk.requestedBy ?? null,
        detail: tk.lastFailure || tk.result || tk.spec || null,
        task: tk,
      });
    }
    for (const row of tickets) {
      const mappedBotId = row.botId ? (sessionToBotId.get(row.botId) ?? row.botId) : null;
      const bot = mappedBotId ? botMap.get(mappedBotId) : undefined;
      items.push({
        key: `ticket:${row.id}`,
        kind: "ticket",
        id: row.id,
        title: row.title,
        status: row.status,
        bucket: normalizeDeskTaskBucket(row.status),
        botId: mappedBotId,
        botName: bot?.name ?? row.botName ?? null,
        repo: bot?.repo ?? null,
        createdBy: row.createdBy ?? null,
        detail: row.route || null,
        ticket: row,
      });
    }
    return items;
  }, [botMap, companyTasks, myTasks, sessionToBotId, tickets]);

  const q = search.trim().toLowerCase();

  const scopedGates = useMemo(() => {
    return gates.filter((g) => {
      const mappedBotId = g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null;
      const bot = mappedBotId ? botMap.get(mappedBotId) : undefined;
      if (deskState.repoFilter !== "all" && bot?.repo !== deskState.repoFilter) return false;
      if (deskState.scope === "personal") {
        const hasPins = deskState.pinnedBotIds.length > 0 || deskState.pinnedRepos.length > 0;
        const ok = matchesPersonalScope(
          { botId: mappedBotId, repo: bot?.repo ?? null },
          me.email,
          deskState.pinnedBotIds,
          deskState.pinnedRepos,
        );
        // Unassigned or matching pins remain visible in personal mode when no pins exist yet
        if (hasPins && mappedBotId && !ok) return false;
      }
      if (q) {
        const hay = `${g.question} ${g.botName ?? ""} ${g.ticketId ?? ""} ${g.gateId}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [botMap, deskState.pinnedBotIds, deskState.pinnedRepos, deskState.repoFilter, deskState.scope, gates, me.email, q, sessionToBotId]);

  const gatePriorityCounts = useMemo(() => countGatesByPriority(scopedGates), [scopedGates]);
  const visibleGates = useMemo(
    () => filterGatesByPriority(scopedGates, deskState.gatePriority),
    [deskState.gatePriority, scopedGates],
  );

  const visibleWork = useMemo(() => {
    return unifiedWork.filter((item) => {
      if (deskState.repoFilter !== "all" && item.repo !== deskState.repoFilter) return false;
      if (deskState.scope === "personal") {
        const ok = matchesPersonalScope(
          { createdBy: item.createdBy, botId: item.botId, repo: item.repo },
          me.email,
          deskState.pinnedBotIds,
          deskState.pinnedRepos,
        );
        if (!ok) return false;
      }
      if (deskState.statusFilter !== "all" && deskState.statusFilter !== "gate") {
        if (item.bucket !== deskState.statusFilter) return false;
      }
      if (q) {
        const hay = `${item.title} ${item.id} ${item.botName ?? ""} ${item.repo ?? ""} ${item.detail ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [deskState.pinnedBotIds, deskState.pinnedRepos, deskState.repoFilter, deskState.scope, deskState.statusFilter, me.email, q, unifiedWork]);

  const issueItems = useMemo(() => {
    const failedTasks = visibleWork.filter((w) => w.bucket === "failed");
    const blockedBots = bots.filter((b) => {
      if (b.status !== "blocked") return false;
      if (deskState.repoFilter !== "all" && b.repo !== deskState.repoFilter) return false;
      if (q && !`${b.name} ${b.id} ${b.repo ?? ""} ${b.status}`.toLowerCase().includes(q)) return false;
      if (deskState.scope === "personal" && deskState.pinnedBotIds.length + deskState.pinnedRepos.length > 0) {
        return matchesPersonalScope({ botId: b.id, repo: b.repo }, me.email, deskState.pinnedBotIds, deskState.pinnedRepos);
      }
      return true;
    });
    const scopedFindings = findings.filter((f) => {
      if (deskState.repoFilter !== "all" && f.repo && f.repo !== deskState.repoFilter) return false;
      if (q && !`${f.message} ${f.ticketId ?? ""} ${f.repo ?? ""}`.toLowerCase().includes(q)) return false;
      return true;
    });
    return { failedTasks, blockedBots, scopedFindings };
  }, [bots, deskState.pinnedBotIds, deskState.pinnedRepos, deskState.repoFilter, deskState.scope, findings, me.email, q, visibleWork]);

  const sortedBots = useMemo(() => {
    return [...bots].sort((a, b) => {
      const pa = deskState.pinnedBotIds.includes(a.id) ? 0 : 1;
      const pb = deskState.pinnedBotIds.includes(b.id) ? 0 : 1;
      if (pa !== pb) return pa - pb;
      return a.name.localeCompare(b.name);
    });
  }, [bots, deskState.pinnedBotIds]);

  const gateBotIds = useMemo(() => {
    const set = new Set<string>();
    for (const g of scopedGates) {
      if (g.botId) set.add(sessionToBotId.get(g.botId) ?? g.botId);
    }
    return set;
  }, [scopedGates, sessionToBotId]);

  const visibleBots = useMemo(() => {
    return sortedBots.filter((b) => {
      if (deskState.repoFilter !== "all" && b.repo !== deskState.repoFilter) return false;
      if (q && !`${b.name} ${b.id} ${b.repo ?? ""} ${b.kind} ${b.status}`.toLowerCase().includes(q)) return false;
      if (deskState.statusFilter === "active") return b.status === "working";
      if (deskState.statusFilter === "queued") return b.status === "waiting" || b.status === "idle";
      if (deskState.statusFilter === "gate") return gateBotIds.has(b.id);
      if (deskState.statusFilter === "failed") return b.status === "blocked";
      if (deskState.statusFilter === "done") return b.status === "done";
      return true;
    });
  }, [deskState.repoFilter, deskState.statusFilter, gateBotIds, q, sortedBots]);

  const hasActiveFilter = Boolean(q) || deskState.statusFilter !== "all" || deskState.repoFilter !== "all";

  const handleTaskAction = async (kind: "retry" | "force" | "cancel", task: BotTask) => {
    setBusyId(task.taskId);
    try {
      if (kind === "retry") await retryTask(task.taskId);
      if (kind === "force") await forceDispatchTask(task.taskId);
      if (kind === "cancel") await cancelTask(task.taskId);
      await loadData();
    } catch (err: unknown) {
      setNotice(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyId(null);
    }
  };

  const handleQuickDispatch = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = dispatchText.trim();
    if (!raw || !dispatchBotId || dispatchBusy) return;
    const sep = raw.indexOf("|");
    const title = sep > 0 ? raw.slice(0, sep).trim() : undefined;
    const spec = sep > 0 ? raw.slice(sep + 1).trim() : raw;
    if (!spec) return;
    setDispatchBusy(true);
    setNotice(null);
    try {
      await dispatchTask({ spec, title, botId: dispatchBotId, orgId });
      setDispatchText("");
      setDispatchOpen(false);
      await loadData();
      handleJump({ botId: dispatchBotId });
    } catch (err: unknown) {
      setNotice(err instanceof Error ? err.message : String(err));
    } finally {
      setDispatchBusy(false);
    }
  };

  const updatePanel = useCallback(
    (panelId: string, patch: Partial<DeskPanelItem>) => {
      onChangeDeskState((prev) => ({
        ...prev,
        panels: prev.panels.map((p) => (p.panelId === panelId ? { ...p, ...patch } : p)),
      }));
    },
    [onChangeDeskState],
  );

  const activePanel =
    deskState.panels.find((p) => p.panelId === deskState.activePanelId) ?? deskState.panels[0] ?? null;

  const displayedPanels = useMemo(() => {
    if (deskState.maximizedPanelId) {
      const target = deskState.panels.find((p) => p.panelId === deskState.maximizedPanelId);
      if (target) return [target];
    }
    if (narrowStage && activePanel) {
      return [activePanel];
    }
    const maxVisible = Number(deskState.layoutMode);
    if (deskState.panels.length <= maxVisible) return deskState.panels;
    const slice = deskState.panels.slice(0, maxVisible);
    if (activePanel && !slice.some((p) => p.panelId === activePanel.panelId)) {
      slice[slice.length - 1] = activePanel;
    }
    return slice;
  }, [activePanel, deskState.layoutMode, deskState.maximizedPanelId, deskState.panels, narrowStage]);

  const effectiveGridMode: DeskLayoutMode = deskState.maximizedPanelId || narrowStage
    ? "1"
    : deskState.layoutMode;

  const emptySlotCount =
    deskState.maximizedPanelId || narrowStage || deskState.panels.length === 0
      ? 0
      : Math.max(0, Number(effectiveGridMode) - displayedPanels.length);

  const openBotIds = useMemo(() => new Set(deskState.panels.map((p) => p.botId)), [deskState.panels]);
  const quickSlotBots = useMemo(() => {
    const unopened = sortedBots.filter((b) => !openBotIds.has(b.id));
    return (unopened.length > 0 ? unopened : sortedBots).slice(0, 4);
  }, [openBotIds, sortedBots]);

  const layoutLabelFor = (mode: DeskLayoutMode) => {
    if (mode === "1") return t(msgs.layout1);
    if (mode === "2") return t(msgs.layout2);
    if (mode === "3") return t(msgs.layout3);
    return t(msgs.layout4);
  };

  const showGatesSection = deskState.statusFilter === "all" || deskState.statusFilter === "gate";
  const showIssuesSection = deskState.statusFilter === "all" || deskState.statusFilter === "failed";
  const showWorkSection = deskState.statusFilter !== "gate";

  const isGatesExpanded =
    sectionOverrides.gates ?? (scopedGates.length > 0 || deskState.statusFilter === "gate");
  const isIssuesExpanded = sectionOverrides.issues ?? true;
  const isWorkExpanded =
    sectionOverrides.work ??
    (visibleWork.length > 0 || loading || hasActiveFilter || deskState.statusFilter !== "all");
  const isBotsExpanded = sectionOverrides.bots ?? true;

  const toggleSection = (key: "gates" | "issues" | "work" | "bots", currentExpanded: boolean) => {
    setSectionOverrides((prev) => ({ ...prev, [key]: !currentExpanded }));
  };

  const totalIssueCount =
    issueItems.failedTasks.length + issueItems.blockedBots.length + issueItems.scopedFindings.length;

  const defaultPresetName =
    deskState.layoutPresets?.find((p) => p.id === deskState.defaultLayoutPresetId)?.name ??
    layoutLabelFor(deskState.layoutMode);

  const renderSectionChevron = (expanded: boolean) => (
    <svg
      width="12"
      height="12"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className={`shrink-0 text-slate-500 transition-transform duration-150 ${expanded ? "rotate-90" : ""}`}
    >
      <path d="M6 4l4 4-4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );

  if (deskViewMode === "vr3d") {
    return (
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden" data-testid="dev-desk-view">
        <VRDeskViewport
          me={me}
          orgId={orgId}
          bots={bots}
          gates={gates}
          findings={findings}
          companyTasks={companyTasks}
          tickets={tickets}
          pinnedBotIds={deskState.pinnedBotIds}
          sentGateIds={sentGateIds}
          gateDeliveries={gateDeliveries}
          sessionToBotId={sessionToBotId}
          deskState={deskState}
          busyTaskId={busyId}
          onChangeDeskState={onChangeDeskState}
          onTogglePinBot={(botId) =>
            onChangeDeskState((prev) => ({
              ...prev,
              pinnedBotIds: toggleDeskPin(prev.pinnedBotIds, botId),
            }))
          }
          onResolveGate={onResolveGate}
          onTaskAction={handleTaskAction}
          onDispatchTask={async ({ title, spec, botId }) => {
            await dispatchTask({ title, spec, botId, orgId });
            await loadData();
          }}
          onOpenTicket={onOpenTicket}
          onJumpBot={(botId, openInNew) => handleJump({ botId }, { openInNew })}
          onJump3D={onJump3D}
          onJumpMap={onJumpMap}
          onOpenSelfHeal={onOpenSelfHeal}
          onOpenDeskSettings={onOpenDeskSettings}
          onSwitchTo2D={() => setDeskViewMode("2d")}
        />
      </div>
    );
  }

  return (
    <div className="bbgo-desk-root flex min-h-0 flex-1 flex-col overflow-hidden" data-testid="dev-desk-view">
      {/* Single-Row Floating Midnight Glass Header */}
      <header className="bbgo-desk-header flex flex-col" data-testid="desk-header">
        <div className="flex h-11 items-center gap-2.5 px-3">
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => onChangeDeskState((prev) => ({ ...prev, sidebarCollapsed: !prev.sidebarCollapsed }))}
              title={deskState.sidebarCollapsed ? t(msgs.expandList) : t(msgs.collapseList)}
              aria-label={deskState.sidebarCollapsed ? t(msgs.expandList) : t(msgs.collapseList)}
              className={`bbgo-desk-icon-btn ${deskState.sidebarCollapsed ? "is-active" : ""}`}
              data-testid={deskState.sidebarCollapsed ? "desk-expand-sidebar" : "desk-collapse-sidebar"}
            >
              <svg width="15" height="15" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                <rect x="2" y="2.5" width="12" height="11" rx="1.8" stroke="currentColor" strokeWidth="1.35" />
                <path d="M6 2.5v11" stroke="currentColor" strokeWidth="1.35" />
              </svg>
            </button>
            <h1 className="whitespace-nowrap text-[13px] font-semibold tracking-tight bbgo-text">
              {t(msgs.title)}
            </h1>
          </div>

          {/* Inline Spotlight Search */}
          <div className="relative mx-auto flex min-w-[140px] max-w-[320px] flex-1 items-center">
            <svg
              width="13"
              height="13"
              viewBox="0 0 16 16"
              fill="none"
              aria-hidden="true"
              className="pointer-events-none absolute left-2.5 text-slate-500"
            >
              <circle cx="7" cy="7" r="4.75" stroke="currentColor" strokeWidth="1.4" />
              <path d="M10.75 10.75L14 14" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
            </svg>
            <input
              ref={searchInputRef}
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t(msgs.searchPh)}
              aria-label={t(msgs.searchPh)}
              className="h-7 w-full rounded-lg border border-white/[0.06] bg-white/[0.04] pl-8 pr-6 text-xs bbgo-text placeholder:text-slate-500 outline-none transition-colors focus:border-cyan-300/45 focus:bg-white/[0.07]"
              data-testid="desk-search-input"
            />
            {search ? (
              <button
                type="button"
                aria-label={t(msgs.clearSearch)}
                onClick={() => setSearch("")}
                className="absolute right-1.5 rounded px-1 text-xs bbgo-muted hover:text-white"
                data-testid="desk-search-clear"
              >
                ×
              </button>
            ) : (
              <kbd className="pointer-events-none absolute right-2 hidden font-mono text-[10px] text-slate-500 sm:inline">
                /
              </kbd>
            )}
          </div>

          {/* Compact Layout, Presets & Add Panel */}
          <div
            className="flex shrink-0 items-center gap-1.5"
            role="toolbar"
            aria-label={t(msgs.layoutLabel)}
            data-testid="desk-layout-toolbar"
          >
            {webglSupported && (
              <button
                type="button"
                onClick={() => setDeskViewMode("vr3d")}
                className="bbgo-desk-toolbar-btn is-primary"
                data-testid="desk-switch-to-vr3d"
              >
                {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
                <span>VR 3D</span>
              </button>
            )}
            <div className="bbgo-desk-layout-group" role="group" aria-label={t(msgs.layoutLabel)}>
              {LAYOUT_MODES.map((mode) => {
                const isSelected = deskState.layoutMode === mode && !deskState.maximizedPanelId;
                const label = layoutLabelFor(mode);
                return (
                  <button
                    key={mode}
                    type="button"
                    title={label}
                    aria-label={label}
                    aria-pressed={isSelected}
                    onClick={() => onChangeDeskState((prev) => ({ ...prev, layoutMode: mode, maximizedPanelId: null }))}
                    className={`bbgo-desk-layout-btn ${isSelected ? "is-active" : ""}`}
                    data-testid={`desk-layout-${mode}`}
                  >
                    <LayoutModeIcon mode={mode} />
                  </button>
                );
              })}
            </div>

            <div className="relative flex items-center">
              <button
                type="button"
                onClick={() => {
                  setPresetMenuOpen((v) => !v);
                  setPickerOpen(false);
                }}
                className={`bbgo-desk-toolbar-btn ${presetMenuOpen ? "is-active" : ""}`}
                data-testid="desk-presets-btn"
              >
                <span>{t(msgs.presetsBtn)}</span>
                {(deskState.layoutPresets?.length ?? 0) > 0 && (
                  <span className="font-mono text-[11px] tabular-nums bbgo-muted">
                    {deskState.layoutPresets?.length}
                  </span>
                )}
                {deskState.defaultLayoutPresetId && (
                  <span
                    className="font-mono text-[11px] text-amber-300"
                    title={t(msgs.presetActiveBadge, { name: defaultPresetName })}
                    data-testid="desk-default-preset-badge"
                    aria-label={t(msgs.presetActiveBadge, { name: defaultPresetName })}
                  >
                    ★
                  </span>
                )}
              </button>
              {presetMenuOpen && (
                <div
                  className="absolute right-0 top-full z-30 mt-1.5 w-72 rounded-lg border border-white/12 bg-[#0c1322] p-2.5 shadow-2xl"
                  data-testid="desk-presets-menu"
                >
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const clean = presetName.trim() || layoutLabelFor(deskState.layoutMode);
                      onChangeDeskState((prev) => saveLayoutPreset(prev, clean, true).state);
                      setPresetName("");
                      setPresetSavedFlash(true);
                      setNotice(t(msgs.presetSavedNotice, { name: clean }));
                      setPresetMenuOpen(false);
                      window.setTimeout(() => setPresetSavedFlash(false), 1800);
                    }}
                    className="flex items-center gap-1.5"
                  >
                    <input
                      value={presetName}
                      onChange={(e) => setPresetName(e.target.value)}
                      placeholder={t(msgs.presetNamePh)}
                      className="min-w-0 flex-1 rounded-md border border-white/10 bg-white/[0.04] px-2.5 py-1 text-xs bbgo-text outline-none focus:border-cyan-300/60"
                      data-testid="desk-preset-name-input"
                    />
                    <button
                      type="submit"
                      className="bbgo-desk-toolbar-btn is-primary h-7 px-2.5 text-[11px]"
                      data-testid="desk-preset-save-custom"
                    >
                      {t(msgs.presetSaveCustom)}
                    </button>
                  </form>

                  <div className="mt-2 divide-y divide-white/6">
                    {(deskState.layoutPresets ?? []).length === 0 ? (
                      <p className="py-2.5 text-center text-[11px] bbgo-muted">{t(msgs.presetEmpty)}</p>
                    ) : (
                      (deskState.layoutPresets ?? []).map((preset) => {
                        const isDefault = deskState.defaultLayoutPresetId === preset.id;
                        return (
                          <div
                            key={preset.id}
                            className="flex flex-col gap-1 py-2 text-xs"
                            data-testid={`desk-preset-item-${preset.id}`}
                          >
                            <div className="flex items-center gap-1.5">
                              <LayoutModeIcon mode={preset.layoutMode} />
                              <span className="truncate font-medium bbgo-text">{preset.name}</span>
                              {isDefault && (
                                <span className="ml-auto font-mono text-[10px] text-amber-300 whitespace-nowrap">
                                  {t(msgs.presetDefaultBadge)}
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-1">
                              <span className="font-mono text-[10px] tabular-nums bbgo-muted">
                                {`${preset.panels.length}/${MAX_DESK_PANELS}`}
                              </span>
                              <button
                                type="button"
                                onClick={() => {
                                  onChangeDeskState((prev) => applyLayoutPreset(prev, preset));
                                  setPresetMenuOpen(false);
                                }}
                                className="bbgo-desk-ghost-btn is-accent ml-auto"
                                data-testid={`desk-preset-apply-${preset.id}`}
                              >
                                {t(msgs.presetApply)}
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  onChangeDeskState((prev) => toggleDefaultLayoutPreset(prev, preset.id))
                                }
                                className="bbgo-desk-ghost-btn"
                                data-testid={`desk-preset-default-${preset.id}`}
                              >
                                {isDefault ? t(msgs.presetUnsetDefault) : t(msgs.presetSetDefault)}
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  onChangeDeskState((prev) => deleteLayoutPreset(prev, preset.id))
                                }
                                className="bbgo-desk-ghost-btn is-danger"
                                data-testid={`desk-preset-delete-${preset.id}`}
                              >
                                {t(msgs.presetDelete)}
                              </button>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => {
                const fallbackName = presetName.trim() || layoutLabelFor(deskState.layoutMode);
                onChangeDeskState((prev) => saveLayoutPreset(prev, fallbackName, true).state);
                setPresetName("");
                setPresetSavedFlash(true);
                setNotice(t(msgs.presetSavedNotice, { name: fallbackName }));
                window.setTimeout(() => setPresetSavedFlash(false), 1800);
              }}
              className={`bbgo-desk-toolbar-btn hidden md:inline-flex ${presetSavedFlash ? "is-active" : ""}`}
              data-testid="desk-save-layout-btn"
            >
              {presetSavedFlash ? t(msgs.presetSavedShort) : t(msgs.presetSaveBtn)}
            </button>

            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setPickerOpen((v) => !v);
                  setPresetMenuOpen(false);
                }}
                disabled={deskState.panels.length >= MAX_DESK_PANELS}
                className="bbgo-desk-toolbar-btn is-primary"
                data-testid="desk-add-panel-btn"
              >
                {t(msgs.addPanel)}
              </button>
              {pickerOpen && (
                <div
                  className="absolute right-0 top-full z-30 mt-1.5 max-h-64 w-56 overflow-y-auto rounded-lg border border-white/12 bg-[#0c1322] p-1 shadow-2xl"
                  aria-label={t(msgs.pickBotPh)}
                  data-testid="desk-add-panel-menu"
                >
                  {sortedBots.map((b) => (
                    <button
                      key={b.id}
                      type="button"
                      onClick={() => {
                        setPickerOpen(false);
                        handleJump({ botId: b.id }, { openInNew: true });
                      }}
                      className="flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-1.5 text-left text-xs bbgo-text hover:bg-white/8"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <span className={`bbgo-desk-bot-dot st-${b.status}`} aria-hidden="true" />
                        <span className="truncate font-medium">{b.name}</span>
                      </span>
                      <span className="font-mono text-[10px] bbgo-muted">{b.kind}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Batch Broadcast Command Bar */}
        {broadcastOpen && deskState.panels.length > 0 && (
          <div
            className="flex flex-col gap-2 border-t border-white/8 bg-black/25 px-3.5 py-2"
            data-testid="desk-broadcast-bar"
          >
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() =>
                  setBroadcastTargets((prev) =>
                    prev.length === deskState.panels.length ? [] : deskState.panels.map((p) => p.panelId),
                  )
                }
                className="bbgo-desk-ghost-btn"
                data-testid="desk-broadcast-select-all"
              >
                {t(msgs.broadcastAll)}
              </button>
              {deskState.panels.map((p, idx) => {
                const b = botMap.get(p.botId);
                const checked = broadcastTargets.includes(p.panelId);
                return (
                  <label
                    key={p.panelId}
                    className={`inline-flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] transition-colors ${
                      checked
                        ? "border-cyan-300/45 bg-cyan-500/12 text-cyan-100"
                        : "border-white/8 bg-white/[0.03] bbgo-muted"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() =>
                        setBroadcastTargets((prev) =>
                          prev.includes(p.panelId)
                            ? prev.filter((id) => id !== p.panelId)
                            : [...prev, p.panelId],
                        )
                      }
                      className="h-3 w-3 accent-cyan-400"
                      data-testid={`desk-broadcast-target-${p.panelId}`}
                    />
                    <span className="font-mono tabular-nums">{`${idx + 1}.`}</span>
                    <span className="max-w-[120px] truncate">{b?.name ?? p.botId}</span>
                  </label>
                );
              })}
            </div>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const text = broadcastText.trim();
                const selectedPanels = deskState.panels.filter((p) => broadcastTargets.includes(p.panelId));
                if (!text || selectedPanels.length === 0 || broadcastBusy) return;
                const hitsTerminal = selectedPanels.some((p) => {
                  const b = botMap.get(p.botId);
                  return b?.kind === "terminal" || (p.sessionId?.startsWith("term_") ?? false);
                });
                if (hitsTerminal && isRiskyTerminalCommand(text).risky && !broadcastConfirm) {
                  setBroadcastConfirm(true);
                  return;
                }
                setBroadcastConfirm(false);
                setBroadcastBusy(true);
                let okCount = 0;
                const ticks: Record<string, number> = {};
                await Promise.all(
                  selectedPanels.map(async (p) => {
                    const b = botMap.get(p.botId);
                    const sid = p.sessionId ?? b?.sessions?.[0]?.sessionId ?? p.botId;
                    try {
                      await sendChat(sid, text);
                      okCount += 1;
                      ticks[p.panelId] = 1;
                    } catch {
                      /* counted in summary */
                    }
                  }),
                );
                setRefreshTicks((prev) => {
                  const next = { ...prev };
                  for (const pid of Object.keys(ticks)) {
                    next[pid] = (next[pid] ?? 0) + 1;
                  }
                  return next;
                });
                setBroadcastBusy(false);
                setBroadcastText("");
                setNotice(t(msgs.broadcastResult, { ok: okCount, total: selectedPanels.length }));
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                value={broadcastText}
                onChange={(e) => {
                  setBroadcastText(e.target.value);
                  if (broadcastConfirm) setBroadcastConfirm(false);
                }}
                placeholder={t(msgs.broadcastPh)}
                className="min-w-[220px] flex-1 rounded-md border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs bbgo-text outline-none focus:border-cyan-300/55"
                data-testid="desk-broadcast-input"
              />
              {broadcastConfirm ? (
                <div className="flex items-center gap-1.5 rounded-md border border-rose-400/35 bg-rose-500/12 px-2.5 py-1 text-[11px] text-rose-200" data-testid="desk-broadcast-confirm-box">
                  <span>{t(msgs.broadcastRiskWarn)}</span>
                  <button
                    type="submit"
                    className="bbgo-desk-toolbar-btn is-primary h-6 px-2 text-[11px]"
                    data-testid="desk-broadcast-confirm-send"
                  >
                    {t(msgs.broadcastConfirm)}
                  </button>
                  <button
                    type="button"
                    onClick={() => setBroadcastConfirm(false)}
                    className="bbgo-desk-ghost-btn"
                  >
                    {t(msgs.broadcastCancel)}
                  </button>
                </div>
              ) : (
                <button
                  type="submit"
                  disabled={broadcastBusy || !broadcastText.trim() || broadcastTargets.length === 0}
                  className="bbgo-desk-toolbar-btn is-primary"
                  data-testid="desk-broadcast-send-btn"
                >
                  <PanelIcon name="send" />
                  <span>{t(msgs.broadcastSend, { n: broadcastTargets.length })}</span>
                </button>
              )}
            </form>
          </div>
        )}
      </header>

      <div className="bbgo-desk-body flex min-h-0 flex-1 overflow-hidden">
      {/* Floating Glass Stage Rail: Live Window Cards + Smart Collapsible Inbox */}
      {!deskState.sidebarCollapsed && (
        <aside className="bbgo-desk-sidebar flex min-h-0 w-[min(100vw,286px)] shrink-0 flex-col" data-testid="desk-sidebar">
          {deskState.panels.length > 0 && (
            <div className="border-b border-white/[0.06] px-2.5 pb-2.5 pt-2.5" data-testid="desk-stage-strip">
              <div className="mb-1.5 flex items-center justify-between px-1">
                <span className="text-[11px] font-semibold tracking-wide text-slate-300">
                  {t(msgs.stageActive)}
                </span>
                <span className="font-mono text-[10.5px] tabular-nums bbgo-muted">
                  {deskState.panels.length}/{MAX_DESK_PANELS}
                </span>
              </div>
              <div className="space-y-1.5">
                {deskState.panels.map((p, idx) => {
                  const b = botMap.get(p.botId);
                  const isAct = p.panelId === activePanel?.panelId;
                  const pGates = gates.filter(
                    (g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === p.botId,
                  ).length;
                  const pErr =
                    b?.status === "blocked" ||
                    companyTasks.some(
                      (tk) =>
                        (tk.botId ? (sessionToBotId.get(tk.botId) ?? tk.botId) : null) === p.botId &&
                        normalizeDeskTaskBucket(tk.status) === "failed",
                    );
                  return (
                    <button
                      key={`stage-${p.panelId}`}
                      type="button"
                      onClick={() =>
                        onChangeDeskState((prev) => ({
                          ...prev,
                          activePanelId: p.panelId,
                        }))
                      }
                      className={`bbgo-desk-stage-card ${isAct ? "is-active" : ""} ${
                        pErr ? "is-error" : pGates > 0 ? "is-gate" : ""
                      }`}
                      data-testid={`desk-stage-card-${p.panelId}`}
                    >
                      <div className="flex items-center gap-1.5">
                        <span className={`bbgo-desk-bot-dot st-${b?.status ?? "idle"}`} aria-hidden="true" />
                        <span className="min-w-0 flex-1 truncate text-[12px] font-semibold bbgo-text">
                          {b?.name ?? p.botId}
                        </span>
                        <span className="font-mono text-[10px] tabular-nums bbgo-muted">{idx + 1}</span>
                      </div>
                      <div className="flex items-center gap-1.5 text-[10.5px] bbgo-muted">
                        <span className="min-w-0 flex-1 truncate">{b?.repo || b?.kind || p.botId}</span>
                        {pErr && <span className="shrink-0 font-semibold text-rose-300">{t(msgs.alertError)}</span>}
                        {!pErr && pGates > 0 && (
                          <span className="shrink-0 font-semibold text-amber-300">
                            {t(msgs.alertGate, { n: pGates })}
                          </span>
                        )}
                        {!pErr && pGates === 0 && unreadPanels[p.panelId] && !isAct && (
                          <span className="shrink-0 font-semibold text-sky-300">{t(msgs.alertNew)}</span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Relocated Status & Repo Filters inside Stage Rail */}
          <div
            className="flex flex-col gap-1.5 border-b border-white/[0.06] px-2.5 py-2"
            data-testid="desk-header-filter-bar"
          >
            <div
              className="flex flex-wrap items-center gap-0.5"
              role="group"
              aria-label={t(msgs.statusAll)}
              data-testid="desk-status-filter-bar"
            >
              {STATUS_FILTERS.map((st) => {
                const active = deskState.statusFilter === st;
                return (
                  <button
                    key={st}
                    type="button"
                    aria-pressed={active}
                    onClick={() => onChangeDeskState((prev) => ({ ...prev, statusFilter: st }))}
                    className={`bbgo-desk-status-tab ${active ? "is-active" : ""}`}
                    data-testid={`desk-status-filter-${st}`}
                  >
                    <span>
                      {st === "all"
                        ? t(msgs.statusAll)
                        : st === "active"
                          ? t(msgs.statusActive)
                          : st === "queued"
                            ? t(msgs.statusQueued)
                            : st === "gate"
                              ? t(msgs.statusGate)
                              : st === "failed"
                                ? t(msgs.statusFailed)
                                : t(msgs.statusDone)}
                    </span>
                    {st === "gate" && scopedGates.length > 0 && (
                      <span className="font-mono text-[10.5px] tabular-nums text-amber-300">
                        {scopedGates.length}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center justify-between gap-1.5 px-1">
              <select
                value={deskState.repoFilter}
                onChange={(e) => onChangeDeskState((prev) => ({ ...prev, repoFilter: e.target.value }))}
                className="min-w-0 max-w-[140px] flex-1 rounded-md bg-white/[0.03] px-1.5 py-1 text-[11px] text-slate-300 outline-none hover:bg-white/[0.06] focus:bg-white/[0.07]"
                aria-label={t(msgs.repoAll)}
                data-testid="desk-repo-filter"
              >
                <option value="all" className="bg-[#0d1424]">{t(msgs.repoAll)}</option>
                {allRepos.map((repo) => (
                  <option key={repo} value={repo} className="bg-[#0d1424]">{repo}</option>
                ))}
              </select>

              <span className="shrink-0 font-mono text-[10px] tabular-nums bbgo-muted whitespace-nowrap">
                {t(msgs.filterSummary, { work: visibleWork.length + visibleGates.length, bots: visibleBots.length })}
              </span>

              {hasActiveFilter && (
                <button
                  type="button"
                  onClick={() => {
                    setSearch("");
                    onChangeDeskState((prev) => ({ ...prev, statusFilter: "all", repoFilter: "all" }));
                  }}
                  className="bbgo-desk-ghost-btn is-accent shrink-0"
                  data-testid="desk-filter-reset"
                >
                  {t(msgs.resetFilters)}
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-col gap-2 border-b border-white/[0.06] px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                title={t(msgs.toggleScopeHint)}
                onClick={() =>
                  onChangeDeskState((prev) => ({
                    ...prev,
                    scope: prev.scope === "personal" ? "all" : "personal",
                  }))
                }
                className="truncate text-[11px] font-medium bbgo-muted transition-colors hover:text-slate-200"
              >
                {deskState.scope === "personal" ? t(msgs.scopePersonal) : t(msgs.scopeAll)}
              </button>
              <button
                type="button"
                onClick={() => setDispatchOpen((v) => !v)}
                className={`bbgo-desk-ghost-btn is-accent shrink-0 ${dispatchOpen ? "bg-cyan-500/15" : ""}`}
                data-testid="desk-quick-dispatch-toggle"
              >
                {t(msgs.quickDispatchBtn)}
              </button>
            </div>

            {dispatchOpen && (
              <form
                onSubmit={handleQuickDispatch}
                className="flex flex-col gap-1.5 rounded-lg border border-white/10 bg-black/25 p-2"
                data-testid="desk-quick-dispatch-form"
              >
                <input
                  value={dispatchText}
                  onChange={(e) => setDispatchText(e.target.value)}
                  placeholder={t(msgs.quickDispatchPh)}
                  autoFocus
                  className="w-full rounded-md bg-white/[0.05] px-2.5 py-1.5 text-xs bbgo-text outline-none focus:ring-1 focus:ring-cyan-300/50"
                />
                <div className="flex items-center gap-1.5">
                  <select
                    value={dispatchBotId}
                    onChange={(e) => setDispatchBotId(e.target.value)}
                    className="min-w-0 flex-1 rounded-md bg-white/[0.05] px-2 py-1 text-[11px] bbgo-text outline-none"
                  >
                    {bots.map((b) => (
                      <option key={b.id} value={b.id} className="bg-[#0d1424]">{b.name}</option>
                    ))}
                  </select>
                  <button
                    type="submit"
                    disabled={dispatchBusy || !dispatchText.trim() || !dispatchBotId}
                    className="bbgo-desk-toolbar-btn is-primary h-6 px-2 text-[11px]"
                  >
                    {t(msgs.quickDispatchSubmit)}
                  </button>
                </div>
              </form>
            )}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto divide-y divide-white/6">
            {loadErr && (
              <div className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-xs text-rose-300" role="alert">
                <span className="truncate">{loadErr}</span>
                <button type="button" onClick={() => void loadData()} className="bbgo-desk-ghost-btn shrink-0">
                  {t(msgs.retryLoad)}
                </button>
              </div>
            )}

            {/* 1. Pending Gates (auto-collapsed when empty) */}
            {showGatesSection && (
              <section data-testid="desk-section-gates">
                <button
                  type="button"
                  aria-expanded={isGatesExpanded}
                  onClick={() => toggleSection("gates", isGatesExpanded)}
                  className="bbgo-desk-section-toggle"
                >
                  <span className="flex items-center gap-1.5">
                    {renderSectionChevron(isGatesExpanded)}
                    <span>{t(msgs.sectionGates)}</span>
                  </span>
                  <span
                    className={`font-mono text-[11px] tabular-nums ${
                      scopedGates.length > 0 ? "text-amber-300" : "bbgo-muted"
                    }`}
                  >
                    {scopedGates.length}
                  </span>
                </button>

                {isGatesExpanded && (
                  <div className="px-2 pb-2.5">
                    {scopedGates.length > 1 && (
                      <div className="mb-1.5 flex items-center gap-1 px-1.5" role="group" aria-label={t(gatePriorityMsgs.filterAriaLabel)}>
                        {GATE_PRIORITY_FILTERS.map((level) => {
                          const count = level === "all" ? scopedGates.length : gatePriorityCounts[level];
                          const active = deskState.gatePriority === level;
                          return (
                            <button
                              key={level}
                              type="button"
                              onClick={() => onChangeDeskState((prev) => ({ ...prev, gatePriority: level }))}
                              className={`bbgo-desk-ghost-btn text-[10.5px] ${active ? "is-accent bg-white/[0.06]" : "bbgo-muted"}`}
                              data-testid={`desk-gate-priority-${level}`}
                            >
                              <span>{getGatePriorityFilterLabel(level)}</span>
                              <span className="font-mono tabular-nums opacity-75">{count}</span>
                            </button>
                          );
                        })}
                      </div>
                    )}
                    {visibleGates.length === 0 ? (
                      <p className="px-2 py-1.5 text-xs bbgo-muted">{t(gatePriorityMsgs.filterEmpty)}</p>
                    ) : (
                      <div className="space-y-0.5">
                        {visibleGates.map((g) => {
                          const priority = getGatePriority(g);
                          const isSent = sentGateIds.has(g.gateId);
                          const delivery = gateDeliveries[g.gateId];
                          return (
                            <div key={g.gateId} className="bbgo-desk-row text-xs" data-testid={`desk-gate-${g.gateId}`}>
                              <div className="flex items-center gap-1.5 text-[11px]">
                                <span className={`bbgo-priority-meta is-${priority}`}>{getGatePriorityLabel(priority)}</span>
                                <span className="bbgo-muted">·</span>
                                <span className="truncate font-medium bbgo-text">{g.botName ?? t(msgs.unassigned)}</span>
                                {g.ticketId && <span className="font-mono tabular-nums bbgo-muted">· {g.ticketId}</span>}
                              </div>
                              <p className="mt-0.5 line-clamp-2 text-[12px] leading-snug text-slate-300">{g.question}</p>
                              <div className="mt-1.5 flex items-center gap-1.5">
                                {!isSent ? (
                                  <button
                                    type="button"
                                    onClick={() => void onResolveGate(g, g.options[0] || "approve")}
                                    className="bbgo-desk-ghost-btn is-accent bg-cyan-500/10"
                                  >
                                    {g.options[0] || t(msgs.approve)}
                                  </button>
                                ) : (
                                  <span className="text-[11px] text-emerald-300">
                                    {delivery?.mode === "relayed" ? "⏳" : "✓"}
                                  </span>
                                )}
                                <button
                                  type="button"
                                  onClick={() => handleJump({ botId: g.botId, focusTaskId: g.taskId, ticketId: g.ticketId })}
                                  className="bbgo-desk-ghost-btn"
                                >
                                  {t(msgs.open)}
                                </button>
                                {g.botId && (
                                  <button
                                    type="button"
                                    onClick={() => handleJump({ botId: g.botId, focusTaskId: g.taskId, ticketId: g.ticketId }, { openInNew: true })}
                                    className="bbgo-desk-ghost-btn bbgo-desk-row-actions ml-auto"
                                  >
                                    {t(msgs.newPanel)}
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </section>
            )}

            {/* 2. Failed Tasks, Blocked Bots & Watchdog Findings */}
            {showIssuesSection && totalIssueCount > 0 && (
              <section data-testid="desk-section-issues">
                <div className="flex items-center pr-2">
                  <button
                    type="button"
                    aria-expanded={isIssuesExpanded}
                    onClick={() => toggleSection("issues", isIssuesExpanded)}
                    className="bbgo-desk-section-toggle flex-1"
                  >
                    <span className="flex items-center gap-1.5">
                      {renderSectionChevron(isIssuesExpanded)}
                      <span>{t(msgs.sectionIssues)}</span>
                    </span>
                    <span className="font-mono text-[11px] tabular-nums text-rose-300">{totalIssueCount}</span>
                  </button>
                  <button type="button" onClick={onOpenSelfHeal} className="bbgo-desk-ghost-btn text-[10.5px]">
                    {t(msgs.selfHeal)}
                  </button>
                </div>

                {isIssuesExpanded && (
                  <div className="space-y-0.5 px-2 pb-2.5">
                    {issueItems.blockedBots.map((b) => (
                      <div key={`blocked-${b.id}`} className="bbgo-desk-row text-xs">
                        <div className="flex items-center gap-1.5">
                          <span className="bbgo-desk-bot-dot st-blocked" aria-hidden="true" />
                          <span className="truncate font-medium bbgo-text">{b.name}</span>
                          <span className="bbgo-muted text-[11px]">· {b.status}</span>
                        </div>
                        <div className="mt-1 flex items-center gap-1">
                          <button type="button" onClick={() => handleJump({ botId: b.id })} className="bbgo-desk-ghost-btn is-accent">
                            {t(msgs.open)}
                          </button>
                          <button type="button" onClick={() => handleJump({ botId: b.id }, { openInNew: true })} className="bbgo-desk-ghost-btn bbgo-desk-row-actions">
                            {t(msgs.newPanel)}
                          </button>
                        </div>
                      </div>
                    ))}
                    {issueItems.failedTasks.map((w) => (
                      <div key={`fail-${w.key}`} className="bbgo-desk-row text-xs">
                        <div className="flex items-center gap-1.5">
                          <span className="truncate font-medium text-rose-200">{w.title}</span>
                          <span className="ml-auto shrink-0 font-mono text-[10.5px] text-rose-300">{w.status}</span>
                        </div>
                        {w.detail && <p className="mt-0.5 line-clamp-2 text-[11px] text-rose-200/75">{w.detail}</p>}
                        <div className="mt-1 flex items-center gap-1">
                          {w.botId && (
                            <button
                              type="button"
                              onClick={() =>
                                handleJump(
                                  { botId: w.botId, focusTaskId: w.kind === "task" ? w.id : null, ticketId: w.kind === "ticket" ? w.id : null },
                                  { prefillText: w.detail ? t(msgs.askBotPrompt, { err: w.detail }) : undefined },
                                )
                              }
                              className="bbgo-desk-ghost-btn is-accent"
                            >
                              {t(msgs.askBot)}
                            </button>
                          )}
                          {w.task && (
                            <button
                              type="button"
                              disabled={busyId === w.task.taskId}
                              onClick={() => void handleTaskAction("retry", w.task!)}
                              className="bbgo-desk-ghost-btn bbgo-desk-row-actions"
                            >
                              {t(msgs.retry)}
                            </button>
                          )}
                          {w.kind === "ticket" && (
                            <button type="button" onClick={() => onOpenTicket(w.id)} className="bbgo-desk-ghost-btn bbgo-desk-row-actions ml-auto">
                              {t(msgs.openBoard)}
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                    {issueItems.scopedFindings.map((f, idx) => (
                      <div key={`find-${f.kind}-${idx}`} className="bbgo-desk-row text-xs">
                        <p className="text-[11.5px] text-amber-200/90">{f.message}</p>
                        {f.ticketId && (
                          <button type="button" onClick={() => onOpenTicket(f.ticketId!)} className="bbgo-desk-ghost-btn mt-1">
                            {t(msgs.openBoard)}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* 3. Unified Tasks & Tickets (auto-collapsed when empty) */}
            {showWorkSection && (
              <section data-testid="desk-section-work">
                <button
                  type="button"
                  aria-expanded={isWorkExpanded}
                  onClick={() => toggleSection("work", isWorkExpanded)}
                  className="bbgo-desk-section-toggle"
                >
                  <span className="flex items-center gap-1.5">
                    {renderSectionChevron(isWorkExpanded)}
                    <span>{t(msgs.sectionWork)}</span>
                  </span>
                  <span className="font-mono text-[11px] tabular-nums bbgo-muted">{visibleWork.length}</span>
                </button>

                {isWorkExpanded && (
                  <div className="px-2 pb-2.5">
                    {loading && visibleWork.length === 0 ? (
                      <div className="space-y-1.5 px-1 py-1">
                        <div className="h-9 animate-pulse rounded-md bg-white/[0.04]" />
                        <div className="h-9 animate-pulse rounded-md bg-white/[0.04]" />
                      </div>
                    ) : visibleWork.length === 0 ? (
                      <div className="px-2 py-1.5 text-xs bbgo-muted">
                        <p>{t(msgs.emptyWork)}</p>
                        {deskState.scope === "personal" && (
                          <button
                            type="button"
                            onClick={() => onChangeDeskState((prev) => ({ ...prev, scope: "all" }))}
                            className="bbgo-desk-ghost-btn is-accent mt-1.5"
                          >
                            {t(msgs.emptyScopeAction)}
                          </button>
                        )}
                      </div>
                    ) : (
                      <div className="space-y-0.5">
                        {visibleWork.map((item) => (
                          <div
                            key={item.key}
                            className="bbgo-desk-row cursor-pointer text-xs"
                            data-testid={`desk-work-${item.id}`}
                            onClick={() => {
                              if (item.botId) {
                                handleJump({
                                  botId: item.botId,
                                  focusTaskId: item.kind === "task" ? item.id : null,
                                  ticketId: item.kind === "ticket" ? item.id : null,
                                });
                              } else if (item.kind === "ticket") {
                                onOpenTicket(item.id);
                              }
                            }}
                          >
                            <div className="flex items-center gap-2">
                              <span className="min-w-0 flex-1 truncate font-medium bbgo-text">{item.title}</span>
                              {item.botId && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    handleJump({
                                      botId: item.botId,
                                      focusTaskId: item.kind === "task" ? item.id : null,
                                      ticketId: item.kind === "ticket" ? item.id : null,
                                    });
                                  }}
                                  className="bbgo-desk-ghost-btn is-accent bbgo-desk-row-actions shrink-0"
                                  data-testid={`desk-jump-${item.id}`}
                                >
                                  {t(msgs.open)}
                                </button>
                              )}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 text-[11px] bbgo-muted">
                              <span className={item.bucket === "failed" ? "text-rose-300" : item.bucket === "active" ? "text-emerald-300" : ""}>
                                {item.status}
                              </span>
                              <span aria-hidden>·</span>
                              <span className="font-mono tabular-nums">{item.id}</span>
                              {item.botName && (
                                <>
                                  <span aria-hidden>·</span>
                                  <span className="truncate">{item.botName}</span>
                                </>
                              )}
                            </div>
                            <div
                              className="bbgo-desk-row-actions mt-1 flex items-center gap-1"
                              onClick={(e) => e.stopPropagation()}
                            >
                              {item.botId ? (
                                <button
                                  type="button"
                                  onClick={() =>
                                    handleJump(
                                      {
                                        botId: item.botId,
                                        focusTaskId: item.kind === "task" ? item.id : null,
                                        ticketId: item.kind === "ticket" ? item.id : null,
                                      },
                                      { openInNew: true },
                                    )
                                  }
                                  className="bbgo-desk-ghost-btn"
                                  data-testid={`desk-jump-new-${item.id}`}
                                >
                                  {t(msgs.newPanel)}
                                </button>
                              ) : (
                                <span className="text-[10.5px] bbgo-muted">{t(msgs.unassigned)}</span>
                              )}
                              {item.task && item.bucket === "queued" && (
                                <button
                                  type="button"
                                  disabled={busyId === item.task.taskId}
                                  onClick={() => void handleTaskAction("force", item.task!)}
                                  className="bbgo-desk-ghost-btn"
                                >
                                  {t(msgs.runNow)}
                                </button>
                              )}
                              {item.task && (item.bucket === "active" || item.bucket === "queued") && (
                                <button
                                  type="button"
                                  disabled={busyId === item.task.taskId}
                                  onClick={() => void handleTaskAction("cancel", item.task!)}
                                  className="bbgo-desk-ghost-btn is-danger"
                                >
                                  {t(msgs.cancel)}
                                </button>
                              )}
                              {item.kind === "ticket" && (
                                <button type="button" onClick={() => onOpenTicket(item.id)} className="bbgo-desk-ghost-btn ml-auto">
                                  {t(msgs.openBoard)}
                                </button>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </section>
            )}

            {/* 4. Compact Bots & Repos List */}
            <section data-testid="desk-section-bots">
              <button
                type="button"
                aria-expanded={isBotsExpanded}
                onClick={() => toggleSection("bots", isBotsExpanded)}
                className="bbgo-desk-section-toggle"
              >
                <span className="flex items-center gap-1.5">
                  {renderSectionChevron(isBotsExpanded)}
                  <span>{t(msgs.sectionBots)}</span>
                </span>
                <span className="font-mono text-[11px] tabular-nums bbgo-muted">
                  {visibleBots.length}/{bots.length}
                </span>
              </button>

              {isBotsExpanded && (
                <div className="space-y-0.5 px-2 pb-3">
                  {visibleBots.length === 0 ? (
                    <p className="px-2 py-2 text-xs bbgo-muted" data-testid="desk-bots-empty">
                      {t(msgs.emptyBots)}
                    </p>
                  ) : (
                    visibleBots.map((bot) => {
                      const isPinned = deskState.pinnedBotIds.includes(bot.id);
                      const sessionCount = bot.sessions?.length ?? 1;
                      const isOpenInDesk = openBotIds.has(bot.id);
                      return (
                        <div
                          key={bot.id}
                          draggable
                          onDragStart={(e) => {
                            dragRef.current = { kind: "bot", botId: bot.id };
                            e.dataTransfer.setData("text/plain", `bot:${bot.id}`);
                            e.dataTransfer.effectAllowed = "copyMove";
                          }}
                          onDragEnd={() => {
                            dragRef.current = null;
                            setDropTargetKey(null);
                          }}
                          onClick={() => handleJump({ botId: bot.id })}
                          className={`bbgo-desk-row flex cursor-pointer items-center gap-2 text-xs ${
                            isOpenInDesk ? "bg-white/[0.03]" : ""
                          }`}
                          data-testid={`desk-bot-${bot.id}`}
                        >
                          <span className={`bbgo-desk-bot-dot st-${bot.status}`} title={bot.status} aria-hidden="true" />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-1.5">
                              <span className="truncate font-medium bbgo-text">{bot.name}</span>
                              {isPinned && (
                                <span className="text-[10px] text-cyan-300/80" title={t(msgs.unpinBot)} aria-label={t(msgs.unpinBot)}>
                                  <PanelIcon name="pin" />
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-1 text-[11px] bbgo-muted">
                              <span className="truncate">{bot.repo || bot.status}</span>
                              <span aria-hidden>·</span>
                              <span className="font-mono tabular-nums shrink-0">
                                {bot.kind}
                                {sessionCount > 1 ? ` ×${sessionCount}` : ""}
                              </span>
                            </div>
                          </div>

                          <div
                            className="bbgo-desk-row-actions flex shrink-0 items-center gap-0.5"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <button
                              type="button"
                              onClick={() => handleJump({ botId: bot.id })}
                              className="bbgo-desk-ghost-btn is-accent"
                              data-testid={`desk-bot-open-${bot.id}`}
                            >
                              {t(msgs.open)}
                            </button>
                            <button
                              type="button"
                              onClick={() => handleJump({ botId: bot.id }, { openInNew: true })}
                              title={t(msgs.newPanel)}
                              aria-label={t(msgs.newPanel)}
                              className="bbgo-desk-ghost-btn px-1"
                              data-testid={`desk-bot-new-panel-${bot.id}`}
                            >
                              +
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                onChangeDeskState((prev) => ({
                                  ...prev,
                                  pinnedBotIds: toggleDeskPin(prev.pinnedBotIds, bot.id),
                                }))
                              }
                              title={isPinned ? t(msgs.unpinBot) : t(msgs.pinBot)}
                              aria-label={isPinned ? t(msgs.unpinBot) : t(msgs.pinBot)}
                              className={`bbgo-desk-ghost-btn px-1 ${isPinned ? "is-accent" : ""}`}
                              data-testid={`desk-pin-bot-${bot.id}`}
                            >
                              <PanelIcon name="pin" />
                            </button>
                            <button
                              type="button"
                              onClick={() => onJump3D(bot.id)}
                              title={t(msgs.jump3D)}
                              className="bbgo-desk-ghost-btn px-1 text-[10.5px]"
                            >
                              {t(msgs.jump3D)}
                            </button>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              )}
            </section>
          </div>
        </aside>
      )}

      {/* Right Multi-Panel Chat / Terminal Stage */}
      <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" data-testid="desk-stage">
        {/* Narrow screen tab switcher across open panels */}
        {narrowStage && deskState.panels.length > 1 && (
          <div className="flex items-center gap-1 overflow-x-auto border-b border-white/8 px-3 py-1.5">
            {deskState.panels.map((p, idx) => {
              const b = botMap.get(p.botId);
              const isActive = p.panelId === activePanel?.panelId;
              return (
                <button
                  key={p.panelId}
                  type="button"
                  onClick={() => onChangeDeskState((prev) => ({ ...prev, activePanelId: p.panelId }))}
                  className={`bbgo-desk-toolbar-btn ${isActive ? "is-active" : ""}`}
                >
                  {idx + 1}. {b?.name ?? p.botId}
                </button>
              );
            })}
          </div>
        )}

        {notice && (
          <div className="flex items-center justify-between gap-2 border-b border-amber-400/20 bg-amber-500/8 px-3.5 py-1.5 text-xs text-amber-200" role="status">
            <span>{notice}</span>
            <button type="button" onClick={() => setNotice(null)} className="bbgo-muted hover:text-white">×</button>
          </div>
        )}

        {deskState.panels.length === 0 ? (
          <div className="flex min-h-0 flex-1 flex-col gap-3 p-3.5" data-testid="desk-empty-panels">
            <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
              <div>
                <h2 className="text-sm font-semibold bbgo-text">{t(msgs.emptyPanelsTitle)}</h2>
                <p className="text-xs bbgo-muted">{t(msgs.emptyPanelsHint)}</p>
              </div>
              {bots.length > 0 && (
                <button
                  type="button"
                  onClick={() => handleJump({ botId: bots[0].id }, { openInNew: true })}
                  className="bbgo-desk-toolbar-btn is-primary"
                  data-testid="desk-open-first-bot"
                >
                  {t(msgs.openFirstBot)}
                </button>
              )}
            </div>
            <div
              className={`bbgo-desk-grid min-h-0 flex-1 overflow-hidden mode-${effectiveGridMode}`}
              data-testid="desk-empty-preview-grid"
            >
              {Array.from({ length: Number(effectiveGridMode) }).map((_, idx) => {
                const slotNum = idx + 1;
                const isPrimarySlot = idx === 0;
                return (
                  <div
                    key={`preview-slot-${slotNum}`}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setDropTargetKey(`preview-${slotNum}`);
                    }}
                    onDragLeave={() => setDropTargetKey((prev) => (prev === `preview-${slotNum}` ? null : prev))}
                    onDrop={(e) => {
                      e.preventDefault();
                      const raw = e.dataTransfer.getData("text/plain");
                      const d = dragRef.current ?? (raw.startsWith("bot:") ? { kind: "bot" as const, botId: raw.slice(4) } : null);
                      dragRef.current = null;
                      setDropTargetKey(null);
                      if (d?.kind === "bot") handleJump({ botId: d.botId }, { openInNew: true });
                    }}
                    className={`bbgo-desk-empty-slot flex min-h-0 min-w-0 flex-col items-center justify-center gap-2.5 p-4 text-center ${
                      dropTargetKey === `preview-${slotNum}` ? "is-drop-target" : ""
                    }`}
                    data-testid={`desk-empty-slot-${slotNum}`}
                  >
                    <span className="text-xs font-medium bbgo-muted">
                      {t(msgs.slotEmpty, { n: slotNum })}
                    </span>
                    {isPrimarySlot && quickSlotBots.length > 0 ? (
                      <div className="flex flex-wrap items-center justify-center gap-1.5">
                        {quickSlotBots.map((b) => (
                          <button
                            key={b.id}
                            type="button"
                            onClick={() => handleJump({ botId: b.id }, { openInNew: true })}
                            className="bbgo-desk-toolbar-btn border-white/10 bg-white/[0.03] text-xs"
                            data-testid={`desk-preview-slot-${slotNum}-bot-${b.id}`}
                          >
                            <span className={`bbgo-desk-bot-dot st-${b.status}`} aria-hidden="true" />
                            <span>{b.name}</span>
                          </button>
                        ))}
                      </div>
                    ) : (
                      <span className="text-[11px] text-slate-500">{t(msgs.dragToSlotHint)}</span>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ) : (
          <div
            ref={gridWrapRef}
            className="relative flex min-h-0 flex-1 overflow-hidden"
          >
          {!narrowStage && !deskState.maximizedPanelId && effectiveGridMode !== "1" && (
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label={t(msgs.resizeSplitTip)}
              title={t(msgs.resizeSplitTip)}
              data-testid="desk-split-resizer"
              style={{
                left: `${(deskState.splitRatio ?? defaultSplitRatioForMode(effectiveGridMode)) * 100}%`,
              }}
              className="bbgo-desk-split-resizer"
              onDoubleClick={() =>
                onChangeDeskState((prev) => ({
                  ...prev,
                  splitRatio: defaultSplitRatioForMode(effectiveGridMode),
                }))
              }
              onPointerDown={(e) => {
                e.preventDefault();
                const rect = gridWrapRef.current?.getBoundingClientRect();
                if (!rect || rect.width <= 0) return;
                const onMove = (ev: PointerEvent) => {
                  const ratio = clampSplitRatio((ev.clientX - rect.left) / rect.width);
                  onChangeDeskState((prev) => ({ ...prev, splitRatio: ratio }));
                };
                const onUp = () => {
                  window.removeEventListener("pointermove", onMove);
                  window.removeEventListener("pointerup", onUp);
                };
                window.addEventListener("pointermove", onMove);
                window.addEventListener("pointerup", onUp);
              }}
            />
          )}
          <div
            style={
              effectiveGridMode === "1"
                ? undefined
                : ({
                    ["--desk-left-fr" as string]: `${deskState.splitRatio ?? defaultSplitRatioForMode(effectiveGridMode)}fr`,
                    ["--desk-right-fr" as string]: `${1 - (deskState.splitRatio ?? defaultSplitRatioForMode(effectiveGridMode))}fr`,
                  } as React.CSSProperties)
            }
            className={`bbgo-desk-grid min-h-0 flex-1 overflow-hidden p-2.5 mode-${effectiveGridMode}`}
            data-testid="desk-panel-grid"
          >
            {displayedPanels.map((panel, index) => {
              const bot = botMap.get(panel.botId);
              const isActive = panel.panelId === activePanel?.panelId;
              const isMaximized = panel.panelId === deskState.maximizedPanelId;
              const nextPanel = deskState.panels[(deskState.panels.findIndex((x) => x.panelId === panel.panelId) + 1) % deskState.panels.length];
              const botGates = gates.filter((g) => {
                const mapped = g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null;
                return mapped === panel.botId;
              });
              const unassignedGates = index === 0 ? gates.filter((g) => !g.botId) : [];

              const botHasError =
                bot?.status === "blocked" ||
                companyTasks.some(
                  (tk) =>
                    (tk.botId ? (sessionToBotId.get(tk.botId) ?? tk.botId) : null) === panel.botId &&
                    normalizeDeskTaskBucket(tk.status) === "failed",
                );
              const isUnread = Boolean(unreadPanels[panel.panelId]) && !isActive;
              const alertClass = botHasError
                ? "is-alert-error"
                : botGates.length > 0
                  ? "is-alert-gate"
                  : isUnread
                    ? "is-alert-new"
                    : "";
              const menuOpen = panelMenuId === panel.panelId;

              const headerActions = (
                <>
                  {botHasError && (
                    <span className="font-mono text-[10px] font-semibold text-rose-300" data-testid={`desk-panel-alert-${panel.panelId}`}>
                      {t(msgs.alertError)}
                    </span>
                  )}
                  {!botHasError && botGates.length > 0 && (
                    <span className="font-mono text-[10px] font-semibold text-amber-300" data-testid={`desk-panel-alert-${panel.panelId}`}>
                      {t(msgs.alertGate, { n: botGates.length })}
                    </span>
                  )}
                  {!botHasError && botGates.length === 0 && isUnread && (
                    <span className="font-mono text-[10px] font-semibold text-sky-300" data-testid={`desk-panel-alert-${panel.panelId}`}>
                      {t(msgs.alertNew)}
                    </span>
                  )}
                  <div className={`flex items-center gap-0.5 ${panel.pinned || menuOpen ? "" : "bbgo-desk-panel-actions-quiet"}`}>
                    <span
                      draggable
                      title={t(msgs.dragPanelTip)}
                      onDragStart={(e) => {
                        dragRef.current = { kind: "panel", panelId: panel.panelId };
                        e.dataTransfer.setData("text/plain", `panel:${panel.panelId}`);
                        e.dataTransfer.effectAllowed = "move";
                      }}
                      onDragEnd={() => {
                        dragRef.current = null;
                        setDropTargetKey(null);
                      }}
                      className="bbgo-desk-icon-btn cursor-grab active:cursor-grabbing"
                      data-testid={`desk-panel-drag-${panel.panelId}`}
                    >
                      <PanelIcon name="grip" />
                    </span>
                    <button
                      type="button"
                      title={panel.paused ? t(msgs.resumeLive) : t(msgs.pauseLive)}
                      aria-label={panel.paused ? t(msgs.resumeLive) : t(msgs.pauseLive)}
                      onClick={(e) => {
                        e.stopPropagation();
                        updatePanel(panel.panelId, { paused: !panel.paused });
                      }}
                      className={`bbgo-desk-icon-btn ${panel.paused ? "is-active" : ""}`}
                      data-testid={`desk-panel-pause-${panel.panelId}`}
                    >
                      <PanelIcon name={panel.paused ? "play" : "pause"} />
                    </button>
                    <button
                      type="button"
                      title={t(msgs.refreshNow)}
                      aria-label={t(msgs.refreshNow)}
                      onClick={(e) => {
                        e.stopPropagation();
                        setRefreshTicks((prev) => ({ ...prev, [panel.panelId]: (prev[panel.panelId] ?? 0) + 1 }));
                      }}
                      className="bbgo-desk-icon-btn"
                    >
                      <PanelIcon name="refresh" />
                    </button>
                    <button
                      type="button"
                      title={panel.pinned ? t(msgs.unpinPanel) : t(msgs.pinPanel)}
                      aria-label={panel.pinned ? t(msgs.unpinPanel) : t(msgs.pinPanel)}
                      onClick={(e) => {
                        e.stopPropagation();
                        updatePanel(panel.panelId, { pinned: !panel.pinned });
                      }}
                      className={`bbgo-desk-icon-btn ${panel.pinned ? "is-active" : ""}`}
                      data-testid={`desk-panel-pin-${panel.panelId}`}
                    >
                      <PanelIcon name="pin" />
                    </button>
                    <button
                      type="button"
                      title={isMaximized ? t(msgs.restore) : t(msgs.maximize)}
                      aria-label={isMaximized ? t(msgs.restore) : t(msgs.maximize)}
                      onClick={(e) => {
                        e.stopPropagation();
                        onChangeDeskState((prev) => ({
                          ...prev,
                          maximizedPanelId: prev.maximizedPanelId === panel.panelId ? null : panel.panelId,
                          activePanelId: panel.panelId,
                        }));
                      }}
                      className="bbgo-desk-icon-btn"
                      data-testid={`desk-panel-max-${panel.panelId}`}
                    >
                      <PanelIcon name={isMaximized ? "restore" : "max"} />
                    </button>
                    <div className="relative">
                      <button
                        type="button"
                        title={t(msgs.moreActions)}
                        aria-label={t(msgs.moreActions)}
                        onClick={(e) => {
                          e.stopPropagation();
                          setPanelMenuId((prev) => (prev === panel.panelId ? null : panel.panelId));
                        }}
                        className={`bbgo-desk-icon-btn ${menuOpen ? "is-active" : ""}`}
                        data-testid={`desk-panel-menu-${panel.panelId}`}
                      >
                        <PanelIcon name="more" />
                      </button>
                      {menuOpen && (
                        <div
                          onClick={(e) => e.stopPropagation()}
                          className="absolute right-0 top-full z-30 mt-1 flex w-36 flex-col rounded-lg border border-white/12 bg-[#0c1322] p-1 shadow-2xl"
                          data-testid={`desk-panel-menu-pop-${panel.panelId}`}
                        >
                          {deskState.panels.length > 1 && nextPanel && nextPanel.panelId !== panel.panelId && (
                            <button
                              type="button"
                              onClick={() => {
                                setPanelMenuId(null);
                                onChangeDeskState((prev) => swapDeskPanels(prev, panel.panelId, nextPanel.panelId));
                              }}
                              className="rounded px-2 py-1 text-left text-xs bbgo-text hover:bg-white/10"
                            >
                              {t(msgs.swapPanel)}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => {
                              setPanelMenuId(null);
                              onJump3D(panel.botId);
                            }}
                            className="rounded px-2 py-1 text-left text-xs bbgo-text hover:bg-white/10"
                          >
                            {t(msgs.jump3D)}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setPanelMenuId(null);
                              onJumpMap(panel.botId);
                            }}
                            className="rounded px-2 py-1 text-left text-xs bbgo-text hover:bg-white/10"
                          >
                            {t(msgs.jumpMap)}
                          </button>
                        </div>
                      )}
                    </div>
                    <button
                      type="button"
                      title={t(msgs.closePanel)}
                      aria-label={t(msgs.closePanel)}
                      onClick={(e) => {
                        e.stopPropagation();
                        onChangeDeskState((prev) => closeDeskPanel(prev, panel.panelId));
                      }}
                      className="bbgo-desk-icon-btn"
                      data-testid={`desk-panel-close-${panel.panelId}`}
                    >
                      <PanelIcon name="close" />
                    </button>
                  </div>
                </>
              );

              return (
                <div
                  key={panel.panelId}
                  onPointerDown={() => {
                    if (!isActive) {
                      onChangeDeskState((prev) => ({ ...prev, activePanelId: panel.panelId }));
                    }
                  }}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDropTargetKey(`panel-${panel.panelId}`);
                  }}
                  onDragLeave={() => setDropTargetKey((prev) => (prev === `panel-${panel.panelId}` ? null : prev))}
                  onDrop={(e) => {
                    e.preventDefault();
                    const raw = e.dataTransfer.getData("text/plain");
                    const d =
                      dragRef.current ??
                      (raw.startsWith("panel:")
                        ? { kind: "panel" as const, panelId: raw.slice(6) }
                        : raw.startsWith("bot:")
                          ? { kind: "bot" as const, botId: raw.slice(4) }
                          : null);
                    dragRef.current = null;
                    setDropTargetKey(null);
                    if (!d) return;
                    if (d.kind === "panel" && d.panelId !== panel.panelId) {
                      onChangeDeskState((prev) => swapDeskPanels(prev, d.panelId, panel.panelId));
                    } else if (d.kind === "bot") {
                      if (panel.pinned) {
                        handleJump({ botId: d.botId }, { openInNew: true });
                      } else {
                        updatePanel(panel.panelId, { botId: d.botId, sessionId: null, focusTaskId: null, paused: false, scrollTop: 0 });
                        onChangeDeskState((prev) => ({ ...prev, activePanelId: panel.panelId }));
                      }
                    }
                  }}
                  className={`bbgo-desk-panel flex min-h-0 min-w-0 flex-col overflow-hidden ${isActive ? "is-active" : ""} ${alertClass} ${
                    dropTargetKey === `panel-${panel.panelId}` ? "is-drop-target" : ""
                  }`}
                  data-testid={`desk-panel-${panel.panelId}`}
                >
                  {bot ? (
                    <SessionPanel
                      bot={bot}
                      panelMode
                      headerActions={headerActions}
                      activeSessionIdOverride={panel.sessionId}
                      onActiveSessionChange={(sid) => updatePanel(panel.panelId, { sessionId: sid })}
                      paused={panel.paused}
                      refreshTrigger={refreshTicks[panel.panelId] ?? 0}
                      externalDraft={panel.draftText ?? ""}
                      onExternalDraftChange={(text) => updatePanel(panel.panelId, { draftText: text })}
                      prefillText={panel.draftText}
                      prefillVersion={panel.prefillVersion}
                      initialScrollTop={panel.scrollTop}
                      onScrollTopChange={(top) => updatePanel(panel.panelId, { scrollTop: top })}
                      onClose={() => onChangeDeskState((prev) => closeDeskPanel(prev, panel.panelId))}
                      orgId={orgId}
                      gates={botGates}
                      unassignedGates={unassignedGates}
                      sentGateIds={sentGateIds}
                      gateDeliveries={gateDeliveries}
                      onResolveGate={onResolveGate}
                      initialFocusTaskId={panel.focusTaskId}
                      onOpenTicket={onOpenTicket}
                    />
                  ) : (
                    <div className="flex h-full flex-col p-3 text-xs">
                      <div className="flex items-center gap-2">
                        <span className="font-mono bbgo-text">{panel.botId}</span>
                        <div className="ml-auto flex items-center gap-1">{headerActions}</div>
                      </div>
                      <p className="mt-4 bbgo-muted">{t(msgs.botOffline)}</p>
                    </div>
                  )}
                </div>
              );
            })}
            {Array.from({ length: emptySlotCount }).map((_, idx) => {
              const slotNum = displayedPanels.length + idx + 1;
              return (
                <div
                  key={`empty-slot-${slotNum}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDropTargetKey(`slot-${slotNum}`);
                  }}
                  onDragLeave={() => setDropTargetKey((prev) => (prev === `slot-${slotNum}` ? null : prev))}
                  onDrop={(e) => {
                    e.preventDefault();
                    const raw = e.dataTransfer.getData("text/plain");
                    const d = dragRef.current ?? (raw.startsWith("bot:") ? { kind: "bot" as const, botId: raw.slice(4) } : null);
                    dragRef.current = null;
                    setDropTargetKey(null);
                    if (d?.kind === "bot") handleJump({ botId: d.botId }, { openInNew: true });
                  }}
                  className={`bbgo-desk-empty-slot flex min-h-0 min-w-0 flex-col items-center justify-center gap-2.5 p-4 text-center ${
                    dropTargetKey === `slot-${slotNum}` ? "is-drop-target" : ""
                  }`}
                  data-testid={`desk-empty-slot-${slotNum}`}
                >
                  <span className="text-xs font-medium bbgo-muted">
                    {t(msgs.slotEmpty, { n: slotNum })}
                  </span>
                  {quickSlotBots.length > 0 ? (
                    <div className="flex flex-wrap items-center justify-center gap-1.5">
                      {quickSlotBots.map((b) => (
                        <button
                          key={b.id}
                          type="button"
                          onClick={() => handleJump({ botId: b.id }, { openInNew: true })}
                          className="bbgo-desk-toolbar-btn border-white/10 bg-white/[0.03] text-xs"
                          data-testid={`desk-slot-${slotNum}-bot-${b.id}`}
                        >
                          <span className={`bbgo-desk-bot-dot st-${b.status}`} aria-hidden="true" />
                          <span>{b.name}</span>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setPickerOpen(true)}
                      className="bbgo-desk-toolbar-btn is-primary text-xs"
                    >
                      {t(msgs.slotOpenBot)}
                    </button>
                  )}
                </div>
              );
            })}
          </div>
          </div>
        )}

        {/* Floating Midnight Glass OS Dock (in-flow so it never overlaps inputs) */}
        <div className="flex shrink-0 justify-center pt-1">
          <nav className="bbgo-desk-dock" aria-label={t(msgs.title)} data-testid="desk-os-dock">
            {deskState.panels.map((p, idx) => {
              const b = botMap.get(p.botId);
              const isAct = p.panelId === activePanel?.panelId;
              const pGates = gates.filter(
                (g) => (g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null) === p.botId,
              ).length;
              return (
                <button
                  key={`dock-${p.panelId}`}
                  type="button"
                  onClick={() =>
                    onChangeDeskState((prev) => ({
                      ...prev,
                      activePanelId: p.panelId,
                    }))
                  }
                  title={`${idx + 1}. ${b?.name ?? p.botId}`}
                  className={`bbgo-desk-dock-btn ${isAct ? "is-active" : ""}`}
                  data-testid={`desk-dock-panel-${p.panelId}`}
                >
                  <span className={`bbgo-desk-bot-dot st-${b?.status ?? "idle"}`} aria-hidden="true" />
                  <span className="max-w-[92px] truncate text-[11.5px]">{b?.name ?? p.botId}</span>
                  {pGates > 0 && (
                    <span className="font-mono text-[10.5px] tabular-nums text-amber-300">{pGates}</span>
                  )}
                </button>
              );
            })}

            {deskState.panels.length > 0 && (
              <span className="mx-0.5 h-5 w-px bg-white/10" aria-hidden="true" />
            )}

            <button
              type="button"
              onClick={() => {
                setSectionOverrides((prev) => ({ ...prev, gates: true, issues: true }));
                onChangeDeskState((prev) => ({ ...prev, sidebarCollapsed: false }));
              }}
              className="bbgo-desk-dock-btn"
              data-testid="desk-dock-inbox"
            >
              <span>{t(msgs.dockInbox)}</span>
              {scopedGates.length + totalIssueCount > 0 && (
                <span className="font-mono text-[11px] tabular-nums text-amber-300">
                  {scopedGates.length + totalIssueCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => {
                setDispatchOpen(true);
                onChangeDeskState((prev) => ({ ...prev, sidebarCollapsed: false }));
              }}
              className="bbgo-desk-dock-btn"
              data-testid="desk-dock-dispatch"
            >
              <span>{t(msgs.dockDispatch)}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setBroadcastOpen((v) => !v);
                setBroadcastConfirm(false);
              }}
              disabled={deskState.panels.length === 0}
              className={`bbgo-desk-dock-btn ${broadcastOpen ? "is-active" : ""}`}
              data-testid="desk-broadcast-toggle"
            >
              <span>{t(msgs.broadcastToggle)}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                searchInputRef.current?.focus();
                searchInputRef.current?.select();
              }}
              className="bbgo-desk-dock-btn"
              data-testid="desk-dock-search"
            >
              <span>{t(msgs.dockSearch)}</span>
            </button>

            {activePanel && (
              <button
                type="button"
                onClick={() =>
                  onChangeDeskState((prev) => ({
                    ...prev,
                    maximizedPanelId:
                      prev.maximizedPanelId === activePanel.panelId ? null : activePanel.panelId,
                  }))
                }
                className={`bbgo-desk-dock-btn ${deskState.maximizedPanelId ? "is-active" : ""}`}
                data-testid="desk-dock-focus"
              >
                <span>
                  {deskState.maximizedPanelId ? t(msgs.restore) : t(msgs.dockFocus)}
                </span>
              </button>
            )}

            {onOpenDeskSettings && (
              <button
                type="button"
                onClick={onOpenDeskSettings}
                title={t(msgs.openSettings)}
                aria-label={t(msgs.openSettings)}
                className="bbgo-desk-dock-btn px-2"
                data-testid="desk-dock-settings"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" className="h-3.5 w-3.5" aria-hidden="true">
                  <circle cx="12" cy="12" r="3" />
                  <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.09a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
                </svg>
              </button>
            )}
          </nav>
        </div>
      </main>
      </div>
    </div>
  );
}
