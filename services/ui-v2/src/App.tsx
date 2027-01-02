import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import { auth, signOutDesk } from "@/lib/firebase";
import {
  clearWorkspaceSyncCache,
  hydrateWorkspaceFromFirestore,
  syncActiveWorkspaceSnapshot,
} from "@/lib/workspaceFirestoreSync";
import {
  createOrg,
  fetchGates,
  fetchGitLabNotifications,
  fetchMe,
  fetchOrgs,
  fetchWatchdog,
  logout,
  resolveGate,
  type GitLabInboxEvent,
  type Me,
  type OrgRow,
  type WatchFinding,
} from "@/lib/session";
import { subscribeLiveEvents } from "@/lib/liveEvents";
import { useCompanySnapshot } from "@/lib/useCompanySnapshot";
import { ActivityInboxModal, loadActivityInbox, saveActivityInbox, type ActivityItem } from "@/components/company/ActivityInboxModal";
import { ActivityToastFeed } from "@/components/company/ActivityToastFeed";
import { CommandPalette } from "@/components/company/CommandPalette";
import { CompanyMap } from "@/components/company/CompanyMap";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { MobileBottomSheet } from "@/components/company/MobileBottomSheet";
import { MyTasksDrawer } from "@/components/company/MyTasksDrawer";
import { SessionPanel } from "@/components/company/SessionPanel";
import { TicketForm } from "@/components/company/TicketForm";
import { OnboardingWizardModal } from "@/components/desk/OnboardingWizardModal";
import type { TaskChatPanelItem } from "@/components/desk/vrTaskChatGrid";
import type { OrcaStatus, PendingGate } from "@/lib/companyTypes";
import { isSoundMuted, setSoundMuted } from "@/lib/soundAlerts";
import { Login } from "@/pages/Login";
const Settings = lazy(() =>
  import("@/pages/Settings").then((m) => ({ default: m.Settings })),
);
const TicketBoard = lazy(() =>
  import("@/pages/TicketBoard").then((m) => ({ default: m.TicketBoard })),
);
const VirtualOffice = lazy(() =>
  import("@/components/office/VirtualOffice").then((m) => ({ default: m.VirtualOffice })),
);
import { TelemetryPiP } from "@/components/company/TelemetryPiP";
const SimulationOrchestrator = lazy(() =>
  import("@/components/company/SimulationOrchestrator").then((m) => ({ default: m.SimulationOrchestrator })),
);
const AnalyticsDashboard = lazy(() =>
  import("@/components/company/AnalyticsDashboard").then((m) => ({ default: m.AnalyticsDashboard })),
);
const SelfHealingWatchdogPanel = lazy(() =>
  import("@/components/company/SelfHealingWatchdogPanel").then((m) => ({ default: m.SelfHealingWatchdogPanel })),
);
const VRReviewWorkbenchModal = lazy(() =>
  import("@/components/desk/VRReviewWorkbenchModal").then((m) => ({ default: m.VRReviewWorkbenchModal })),
);
import { DevDesk } from "@/pages/DevDesk";
import {
  DEFAULT_DESK_STATE,
  applyLayoutPreset,
  jumpToDeskPanel,
  loadDeskState,
  saveDeskState,
  type DeskLayoutPreset,
  type DeskState,
} from "@/lib/devDesk";
import {
  DEFAULT_USER_PREFS,
  loadUserPreferences,
  saveLocalProfileUpdatedAt,
  saveUserPreferences,
  type DeskUserPreferences,
} from "@/components/desk/vrDeskTools";

const msgs = defineMessages({
  logout: { id: "shell.logout", defaultMessage: "Đăng xuất", description: "Nút đăng xuất" },
  orcaBadge: { id: "shell.map.orca", defaultMessage: "ORCA LIVE", description: "Badge nguồn thật từ orca" },
  degraded: { id: "shell.map.degraded", defaultMessage: "Orca không với tới", description: "Badge lỗi nguồn thật" },
  all: { id: "shell.map.filter-all", defaultMessage: "Tất cả ({n})", description: "Filter tất cả trạng thái, kèm số đảo" },
  settings: { id: "shell.settings.nav", defaultMessage: "Cài đặt", description: "Nút mở phần cài đặt" },
  myTasks: { id: "shell.mytasks.nav", defaultMessage: "Việc của tôi", description: "Nút mở drawer việc của tôi" },
  tickets: { id: "shell.tickets.nav", defaultMessage: "Ticket Board", description: "Nút mở Ticket Board & Duyệt Gate" },
  orgPick: { id: "shell.orgs.pick", defaultMessage: "Chọn dự án", description: "Aria-label org switcher" },
  backToMap: { id: "shell.map.back", defaultMessage: "Bản đồ", description: "Nút quay lại bản đồ" },
  mapNav: { id: "shell.map.nav", defaultMessage: "Bản đồ", description: "Nút mở bản đồ trên mobile" },
  office: { id: "shell.office.nav", defaultMessage: "Văn phòng 3D", description: "Nút mở văn phòng ảo 3D" },
  desk: { id: "shell.desk.nav", defaultMessage: "Bàn làm việc", description: "Nút mở Bàn làm việc Dev" },
  returnDesk: { id: "shell.desk.return", defaultMessage: "← Bàn làm việc", description: "Nút quay lại Bàn làm việc sau khi nhảy sang 3D/Map" },
  newTicket: { id: "shell.ticket.new", defaultMessage: "Tạo ticket", description: "Nút mở form tạo ticket harness" },
  cmdk: { id: "shell.cmdk.open", defaultMessage: "Tìm nhanh", description: "Nút mở Command Palette trên thanh điều hướng" },
  defaultOrgName: { id: "shell.orgs.default-name", defaultMessage: "Dự án chính", description: "Tên org mặc định tự tạo khi admin chưa có org nào" },
  noOrgHint: { id: "shell.orgs.none", defaultMessage: "chưa có dự án — liên hệ quản trị", description: "Member chưa thuộc org nào" },
  analyticsTrigger: { id: "shell.analytics.trigger", defaultMessage: "Analytics", description: "Nút mở màn hình Analytics Dashboard" },
  healTrigger: { id: "shell.heal.trigger", defaultMessage: "Self-Heal", description: "Nút mở bảng Self-Healing Watchdog" },
  telemetryNav: { id: "shell.telemetry.nav", defaultMessage: "Telemetry", description: "Nút bật tắt cửa sổ thông số Telemetry Live" },
  inboxBell: { id: "shell.inbox.bell", defaultMessage: "Cảnh báo", description: "Nút chuông mở hộp cảnh báo & lịch sử hoạt động" },
  loadingOffice: { id: "shell.office.loading", defaultMessage: "Đang tải Văn phòng 3D…", description: "Thông báo chờ khi tải lười module 3D VirtualOffice" },
  loadingView: { id: "shell.view.loading", defaultMessage: "Đang tải màn hình…", description: "Thông báo chờ khi tải lười các màn hình phụ" },
  mobileNavAria: { id: "shell.mobile-nav.aria", defaultMessage: "Mở menu điều hướng", description: "Aria label nút menu điều hướng trên di động" },
  orcaModalTitle: { id: "shell.orca-guide.title", defaultMessage: "Chế độ cục bộ · Chưa kết nối Orca", description: "Tiêu đề hộp thoại hướng dẫn khi Orca chưa chạy" },
  orcaModalDesc: { id: "shell.orca-guide.desc", defaultMessage: "Hiện chưa kết nối được tới Orca runtime cục bộ ({detail}).", description: "Mô tả trạng thái chưa kết nối Orca" },
  orcaModalAvailable: { id: "shell.orca-guide.available", defaultMessage: "Bạn vẫn có thể tạo và duyệt Ticket, dùng Checklist, Ghi chú, Snippet và xem Analytics từ dữ liệu cục bộ.", description: "Giải thích các tính năng vẫn hoạt động offline" },
  orcaModalNext: { id: "shell.orca-guide.next", defaultMessage: "Để mở chat trực tiếp với AI Agent, hãy khởi động Orca trên máy cục bộ hoặc kiểm tra cấu hình kết nối trong Cài đặt.", description: "Hướng dẫn bước tiếp theo để bật AI Agent" },
  orcaModalTickets: { id: "shell.orca-guide.open-tickets", defaultMessage: "Mở Ticket Board", description: "Nút chuyển sang Ticket Board từ modal hướng dẫn Orca" },
  orcaModalSettings: { id: "shell.orca-guide.open-settings", defaultMessage: "Mở Cài đặt", description: "Nút chuyển sang Cài đặt từ modal hướng dẫn Orca" },
  orcaModalClose: { id: "shell.orca-guide.close", defaultMessage: "Đóng", description: "Nút đóng modal hướng dẫn Orca" },
  opsNav: { id: "shell.ops.nav", defaultMessage: "Vận hành", description: "Menu nhóm công cụ vận hành (Bản đồ, Văn phòng 3D, Analytics, Self-Heal, Telemetry)" },
  quickMrNav: { id: "shell.ops.quick-mr", defaultMessage: "Review MR nhanh", description: "Mở Review Workbench trực tiếp cho bất kỳ GitLab MR nào" },
  onboardingNav: { id: "shell.onboarding.nav", defaultMessage: "Thiết lập nhanh", description: "Nút mở trình hướng dẫn khởi tạo workspace" },
});

const FILTERS: (OrcaStatus | "all")[] = ["all", "working", "blocked", "waiting", "done"];
const KEYCAP_CMDK = "⌘K";

function useIsMobile(breakpointPx = 767): boolean {
  const [isMobile, setIsMobile] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
    return window.matchMedia(`(max-width: ${breakpointPx}px)`).matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const mq = window.matchMedia(`(max-width: ${breakpointPx}px)`);
    const update = () => setIsMobile(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, [breakpointPx]);

  return isMobile;
}

/**
 * Màn điều hành REPO-CENTRIC (B chốt 2026-12-22: không team) — MỘT TẦNG PHẲNG.
 * Filter KHÔNG xoá đảo — chỉ làm mờ (CompanyMap tự dim, giữ memorize không
 * gian). Chips hiển thị số đảo mỗi trạng thái. Panel bot là CỘT RIÊNG bên
 * phải khi chọn node (hoặc MobileBottomSheet trên màn hình nhỏ).
 */
export default function App() {
  useLocale();
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [selectedId, selectId] = useState<string | null>(null);
  const [filter, setFilter] = useState<OrcaStatus | "all">("all");
  const [view, setView] = useState<"map" | "office" | "desk" | "tickets" | "settings" | "analytics">("desk");
  const [settingsSection, setSettingsSection] = useState<"orgs" | "desk" | "webhook" | undefined>(undefined);
  const [focusedTicketId, setFocusedTicketId] = useState<string | null>(null);
  const [panelInitMode, setPanelInitMode] = useState<"chat" | "task" | null>(null);
  const [panelFocusTaskId, setPanelFocusTaskId] = useState<string | null>(null);
  const [panelIntentKey, setPanelIntentKey] = useState(0);
  const [cmdPaletteOpen, setCmdPaletteOpen] = useState(false);
  const [showMyTasks, setShowMyTasks] = useState(false);
  const [showTicketForm, setShowTicketForm] = useState(false);
  const [showSimulation, setShowSimulation] = useState(false);
  const [showWatchdogModal, setShowWatchdogModal] = useState(false);
  const [showTelemetry, setShowTelemetry] = useState(false);
  const [inboxOpen, setInboxOpen] = useState(false);
  const [inboxItems, setInboxItems] = useState<ActivityItem[]>(() => loadActivityInbox());
  const [soundMuted, setSoundMutedState] = useState<boolean>(() => isSoundMuted());
  const [topBarVisible, setTopBarVisible] = useState(false);
  const [navMenuOpen, setNavMenuOpen] = useState(false);
  const [opsMenuOpen, setOpsMenuOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [showOrcaGuideModal, setShowOrcaGuideModal] = useState(false);
  const [showOnboardingModal, setShowOnboardingModal] = useState(false);
  const [quickMrModal, setQuickMrModal] = useState<{ open: boolean; initialRef?: string }>({ open: false });
  const [deskState, setDeskState] = useState<DeskState>(DEFAULT_DESK_STATE);
  const [deskOpenRequest, setDeskOpenRequest] = useState<{
    panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">;
    prefill?: string;
    autoOpenWorkbench?: boolean;
    version: number;
  } | null>(null);
  const [cameFromDesk, setCameFromDesk] = useState(false);
  const [gates, setGates] = useState<PendingGate[]>([]);
  const [findings, setFindings] = useState<WatchFinding[]>([]);
  const [gitLabNotifs, setGitLabNotifs] = useState<GitLabInboxEvent[]>([]);
  const [sentGateIds, setSentGateIds] = useState<Set<string>>(new Set());
  const [gateDeliveries, setGateDeliveries] = useState<Record<string, GateDeliveryState>>({});
  const [orgs, setOrgs] = useState<OrgRow[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string>("");
  const [fbUser, setFbUser] = useState<User | null>(() => auth.currentUser);
  const snap = useCompanySnapshot();
  const isMobile = useIsMobile();
  const viewHistoryRef = useRef<Array<"map" | "office" | "desk" | "tickets" | "settings" | "analytics">>([]);
  const navMenuRef = useRef<HTMLDivElement>(null);
  const opsMenuRef = useRef<HTMLDivElement>(null);
  const mobileNavRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!navMenuOpen && !mobileNavOpen && !opsMenuOpen) return undefined;
    const onClickOutside = (e: MouseEvent) => {
      if (navMenuOpen && navMenuRef.current && !navMenuRef.current.contains(e.target as Node)) {
        setNavMenuOpen(false);
      }
      if (opsMenuOpen && opsMenuRef.current && !opsMenuRef.current.contains(e.target as Node)) {
        setOpsMenuOpen(false);
      }
      if (mobileNavOpen && mobileNavRef.current && !mobileNavRef.current.contains(e.target as Node)) {
        setMobileNavOpen(false);
      }
    };
    window.addEventListener("mousedown", onClickOutside);
    return () => window.removeEventListener("mousedown", onClickOutside);
  }, [mobileNavOpen, navMenuOpen, opsMenuOpen]);

  const [deskUserPrefs, setDeskUserPrefs] = useState<DeskUserPreferences>(DEFAULT_USER_PREFS);
  const [deskBackupVersion, setDeskBackupVersion] = useState(0);
  const deskUserKey = me?.email ?? null;
  useEffect(() => {
    if (!deskUserKey) return;
    setDeskState(loadDeskState(deskUserKey));
    setDeskUserPrefs(loadUserPreferences(deskUserKey));
  }, [deskUserKey]);

  const handleDeskBackupRestored = useCallback(() => {
    if (deskUserKey) {
      setDeskUserPrefs(loadUserPreferences(deskUserKey));
    }
    setDeskBackupVersion((v) => v + 1);
  }, [deskUserKey]);

  const updateDeskState = useCallback(
    (updater: (prev: DeskState) => DeskState) => {
      setDeskState((prev) => {
        const next = updater(prev);
        if (deskUserKey) saveDeskState(deskUserKey, next);
        return next;
      });
    },
    [deskUserKey],
  );

  const updateDeskUserPrefs = useCallback(
    (updater: (prev: DeskUserPreferences) => DeskUserPreferences, options?: { bumpLocalTimestamp?: boolean }) => {
      setDeskUserPrefs((prev) => {
        const next = updater(prev);
        if (deskUserKey) {
          saveUserPreferences(deskUserKey, next);
          if (options?.bumpLocalTimestamp !== false) {
            saveLocalProfileUpdatedAt(deskUserKey, new Date().toISOString());
          }
        }
        return next;
      });
    },
    [deskUserKey],
  );

  const navigateView = useCallback((next: "map" | "office" | "desk" | "tickets" | "settings" | "analytics") => {
    if (next === "settings") {
      setSettingsSection(undefined);
    }
    if (next === "desk") {
      setCameFromDesk(false);
    }
    setView((prev) => {
      if (prev === next) return prev;
      viewHistoryRef.current.push(prev);
      if (viewHistoryRef.current.length > 20) {
        viewHistoryRef.current.shift();
      }
      return next;
    });
  }, []);

  const jumpFromDeskTo = useCallback((targetView: "office" | "map", botId: string) => {
    setCameFromDesk(true);
    selectId(botId);
    setView(targetView);
  }, []);

  const handleApplyDeskPreset = useCallback(
    (preset: DeskLayoutPreset) => {
      updateDeskState((prev) => applyLayoutPreset(prev, preset));
      navigateView("desk");
    },
    [navigateView, updateDeskState],
  );

  const openWebhookSettings = useCallback(() => {
    setSettingsSection("webhook");
    setView((prev) => {
      if (prev === "settings") return prev;
      viewHistoryRef.current.push(prev);
      if (viewHistoryRef.current.length > 20) {
        viewHistoryRef.current.shift();
      }
      return "settings";
    });
  }, []);

  const openDeskSettings = useCallback(() => {
    setSettingsSection("desk");
    setView((prev) => {
      if (prev === "settings") return prev;
      viewHistoryRef.current.push(prev);
      if (viewHistoryRef.current.length > 20) {
        viewHistoryRef.current.shift();
      }
      return "settings";
    });
  }, []);

  const openTicketDiffInDesk = useCallback(
    (ticket: {
      id: string;
      title: string;
      botId?: string | null;
      branch?: string | null;
      repo?: string | null;
      prUrl?: string | null;
    }) => {
      const panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt"> = {
        id: `jira_${ticket.id}`,
        source: "jira",
        title: ticket.title,
        jiraKey: ticket.id,
        panelTab: "diff",
        ...(ticket.botId ? { botId: ticket.botId } : {}),
        ...(ticket.branch ? { branch: ticket.branch } : {}),
        ...(ticket.repo ? { repo: ticket.repo } : {}),
        ...(ticket.prUrl ? { prUrl: ticket.prUrl } : {}),
      };
      setDeskOpenRequest((prev) => ({
        panel,
        autoOpenWorkbench: true,
        version: (prev?.version ?? 0) + 1,
      }));
      navigateView("desk");
    },
    [navigateView],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        e.stopPropagation();
        setCmdPaletteOpen((prev) => !prev);
        return;
      }
      const target = e.target as HTMLElement | null;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement ||
        target?.isContentEditable
      ) {
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && e.key === "ArrowLeft") {
        e.preventDefault();
        e.stopPropagation();
        if (selectedId) {
          selectId(null);
        } else {
          const prevView = viewHistoryRef.current.pop();
          if (prevView) setView(prevView);
        }
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (cmdPaletteOpen) {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          setCmdPaletteOpen(false);
        }
        return;
      }
      if (e.key === "Escape") {
        setNavMenuOpen(false);
        setOpsMenuOpen(false);
        setMobileNavOpen(false);
        setShowOrcaGuideModal(false);
        setShowOnboardingModal(false);
        setShowMyTasks(false);
        setShowTicketForm(false);
        setShowSimulation(false);
        setShowWatchdogModal(false);
        setInboxOpen(false);
        setShowTelemetry(false);
        setQuickMrModal({ open: false });
        return;
      }
      const hasOpenOverlay =
        inboxOpen ||
        quickMrModal.open ||
        showSimulation ||
        showWatchdogModal ||
        showTicketForm ||
        showMyTasks ||
        showOrcaGuideModal ||
        showOnboardingModal ||
        navMenuOpen ||
        opsMenuOpen ||
        mobileNavOpen;
      if (hasOpenOverlay || view !== "office") return;
      const k = e.key.toLowerCase();
      if (k === "u") {
        setTopBarVisible((prev) => !prev);
      } else if (k === "m") {
        setView((prev) => {
          const next = prev === "map" ? "office" : "map";
          viewHistoryRef.current.push(prev);
          return next;
        });
      } else if (k === "b") {
        setView((prev) => {
          const next = prev === "tickets" ? "office" : "tickets";
          viewHistoryRef.current.push(prev);
          return next;
        });
      } else if (k === "g") {
        setSettingsSection(undefined);
        setView((prev) => {
          const next = prev === "settings" ? "office" : "settings";
          viewHistoryRef.current.push(prev);
          return next;
        });
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [cmdPaletteOpen, inboxOpen, mobileNavOpen, navMenuOpen, opsMenuOpen, quickMrModal.open, selectedId, showMyTasks, showOnboardingModal, showOrcaGuideModal, showSimulation, showTicketForm, showWatchdogModal, view]);

  useEffect(() => {
    fetchMe().then(setMe).catch(() => setMe(null));
    const onUnauth = () => setMe(null);
    window.addEventListener("agentos:unauthorized", onUnauth);
    const unsubAuth = onAuthStateChanged(auth, (u) => setFbUser(u));
    return () => {
      window.removeEventListener("agentos:unauthorized", onUnauth);
      unsubAuth();
    };
  }, []);

  useEffect(() => {
    if (me === null) return undefined;
    fetchOrgs().then(async (os) => {
      if (me && me.role === "admin" && os.length === 0) {
        // org là bắt buộc (B chốt: phải có ít nhất 1) — admin lần đầu vào
        // portal chưa có dự án → tự tạo mặc định, idempotent theo cờ
        try {
          await createOrg(t(msgs.defaultOrgName));
          os = await fetchOrgs();
        } catch {
          /* tạo lỗi → để UI trống + form tạo tay trong Cài đặt */
        }
      }
      setOrgs(os);
      // default = org đầu tiên; org bị xoá → rơi về org đầu còn lại
      setActiveOrgId((prev) => (os.some((o) => o.id === prev) ? prev : (os[0]?.id ?? "")));
    }).catch(() => setOrgs([]));
    return undefined;
  }, [me]);

  const activeOrg = orgs.find((o) => o.id === activeOrgId) ?? null;

  // Gates chờ duyệt & cảnh báo Watchdog — cập nhật live qua SSE push, poll dự phòng 30s
  useEffect(() => {
    if (me === null) return undefined;
    const tick = () => {
      fetchGates().then((g) => setGates(g.gates ?? [])).catch(() => setGates([]));
      fetchWatchdog().then(setFindings).catch(() => setFindings([]));
      fetchGitLabNotifications().then((list) => {
        if (Array.isArray(list)) setGitLabNotifs(list);
      }).catch(() => undefined);
    };
    tick();
    const unsub = subscribeLiveEvents(
      ["gates:updated", "watchdog:updated", "tickets:updated"],
      () => {
        tick();
      },
    );
    const iv = setInterval(tick, 30_000);
    return () => {
      unsub();
      clearInterval(iv);
    };
  }, [me]);

  // Hydrate Tickets, Tasks, Gates, and Bot chats from Firestore once per verified Firebase user
  useEffect(() => {
    if (!me || !fbUser?.uid || !fbUser.emailVerified) return undefined;
    let cancelled = false;
    void hydrateWorkspaceFromFirestore(fbUser)
      .then((res) => {
        if (cancelled) return;
        if (
          res.restoredTickets > 0 ||
          res.restoredTasks > 0 ||
          res.restoredGates > 0 ||
          res.restoredChats > 0
        ) {
          void snap.refetch();
          fetchGates().then((g) => setGates(g.gates ?? [])).catch(() => undefined);
        }
      })
      .catch(() => undefined);

    const syncIv = window.setInterval(() => {
      if (activeOrgId) {
        void syncActiveWorkspaceSnapshot(fbUser, activeOrgId).catch(() => undefined);
      }
    }, 45_000);

    return () => {
      cancelled = true;
      window.clearInterval(syncIv);
    };
  }, [activeOrgId, fbUser, me, snap]);

  const handleResolveGate = async (gate: PendingGate, resolution: string, note?: string) => {
    const res = await resolveGate(gate.gateId, resolution, note);
    setSentGateIds((prev) => new Set(prev).add(gate.gateId));
    setGateDeliveries((prev) => ({
      ...prev,
      [gate.gateId]: { mode: res?.mode || "direct", sentAt: Date.now(), resolution },
    }));
    fetchGates().then((g) => setGates(g.gates ?? [])).catch(() => undefined);
  };

  const data = snap.data ?? null;
  const selected = data?.bots.find((b) => b.id === selectedId) ?? null;
  const count = (s: OrcaStatus) => data?.bots.filter((b) => b.status === s).length ?? 0;

  // Map mọi sessionId của Bot về parentBotId để Gate gắn session vẫn khớp bubble/card Bot
  const sessionToBotId = useMemo(() => {
    const map = new Map<string, string>();
    for (const b of data?.bots ?? []) {
      map.set(b.id, b.id);
      for (const s of b.sessions ?? []) {
        map.set(s.sessionId, b.id);
      }
    }
    return map;
  }, [data?.bots]);

  const openBotChat = useCallback(
    (botId: string, opts?: { composerMode?: "chat" | "task"; focusTaskId?: string | null }) => {
      const mapped = sessionToBotId.get(botId) ?? botId;
      setView((prev) => {
        if (prev === "tickets" || prev === "settings" || prev === "analytics") {
          viewHistoryRef.current.push(prev);
          return "map";
        }
        return prev;
      });
      selectId(mapped);
      setPanelInitMode(opts?.composerMode ?? null);
      setPanelFocusTaskId(opts?.focusTaskId ?? null);
      setPanelIntentKey((k) => k + 1);
    },
    [sessionToBotId],
  );

  const handleOpenBotInDeskPanel = useCallback(
    (botId: string) => {
      const mapped = sessionToBotId.get(botId) ?? botId;
      const bot = data?.bots.find((b) => b.id === mapped);
      const preferredSessionId = bot?.sessions?.[0]?.sessionId ?? null;
      updateDeskState((prev) =>
        jumpToDeskPanel(prev, { botId: mapped, sessionId: preferredSessionId }, { openInNew: true }).state,
      );
      navigateView("desk");
    },
    [data?.bots, navigateView, sessionToBotId, updateDeskState],
  );

  const openTicket = useCallback(
    (ticketId: string) => {
      setFocusedTicketId(ticketId);
      navigateView("tickets");
    },
    [navigateView],
  );

  const handleSelectBot = useCallback((botId: string | null) => {
    selectId(botId);
    setPanelInitMode(null);
    setPanelFocusTaskId(null);
  }, []);

  const handleQuickTask = useCallback(
    (botId: string) => {
      openBotChat(botId, { composerMode: "task" });
    },
    [openBotChat],
  );

  const handleCaptureActivityItem = useCallback((item: ActivityItem) => {
    setInboxItems((prev) => {
      const deduped = prev.filter((x) => x.id !== item.id);
      const next = [item, ...deduped].slice(0, 60);
      saveActivityInbox(next);
      return next;
    });
  }, []);

  const handleMarkAllRead = useCallback(() => {
    setInboxItems((prev) => {
      const next = prev.map((x) => (x.read ? x : { ...x, read: true }));
      saveActivityInbox(next);
      return next;
    });
  }, []);

  const handleSelectInboxItem = useCallback(
    (item: ActivityItem) => {
      setInboxItems((prev) => {
        const next = prev.map((x) => (x.id === item.id ? { ...x, read: true } : x));
        saveActivityInbox(next);
        return next;
      });
      setInboxOpen(false);
      if (item.actionUrl?.startsWith("mr:")) {
        const mrRef = item.actionUrl.replace(/^mr:/, "");
        setQuickMrModal({ open: true, initialRef: mrRef });
      } else if (item.botId) {
        openBotChat(item.botId, { focusTaskId: item.taskId ?? null });
      } else if (item.ticketId) {
        openTicket(item.ticketId);
      } else {
        navigateView("tickets");
      }
    },
    [navigateView, openBotChat, openTicket],
  );

  const handleToggleSound = useCallback(() => {
    setSoundMutedState((prev) => {
      const next = !prev;
      setSoundMuted(next);
      return next;
    });
  }, []);

  const handleHealedRefresh = useCallback(() => {
    void snap.refetch();
    fetchGates().then((g) => setGates(g.gates ?? [])).catch(() => undefined);
    fetchWatchdog().then(setFindings).catch(() => undefined);
  }, [snap]);

  const resolveGateBotId = (g: PendingGate): string | null =>
    g.botId ? (sessionToBotId.get(g.botId) ?? g.botId) : null;

  const scopedGates = (activeOrg?.run_id
    ? gates.filter((g) => !g.runId || g.runId === activeOrg.run_id)
    : gates
  ).map((g) => {
    const mappedBotId = resolveGateBotId(g);
    return mappedBotId && mappedBotId !== g.botId ? { ...g, botId: mappedBotId } : g;
  });

  // watchdog findings lọc theo org đang chọn (finding không gắn org → hiện mọi org)
  const scopedFindings = activeOrg?.id
    ? findings.filter((f) => !f.orgId || f.orgId === activeOrg.id)
    : findings;
  const gateCounts: Record<string, number> = {};
  for (const g of scopedGates) {
    if (g.botId) gateCounts[g.botId] = (gateCounts[g.botId] ?? 0) + 1;
  }
  const selectedGates = selected ? scopedGates.filter((g) => g.botId === selected.id) : [];
  const unassignedGates = scopedGates.filter((g) => !g.botId);
  const unreadInboxCount = inboxItems.filter((i) => !i.read).length;
  const issueCount =
    (data?.bots.filter((b) => b.status === "blocked").length ?? 0) + scopedFindings.length;

  if (me === undefined) return null;
  if (me === null) return <Login onSuccess={setMe} />;

  const showTopBar = view !== "office" || topBarVisible;

  const sessionPanelNode = selected ? (
    <SessionPanel
      bot={selected}
      onClose={() => handleSelectBot(null)}
      orgId={activeOrg?.id}
      gates={selectedGates}
      unassignedGates={unassignedGates}
      sentGateIds={sentGateIds}
      gateDeliveries={gateDeliveries}
      onResolveGate={handleResolveGate}
      initialComposerMode={panelInitMode}
      initialFocusTaskId={panelFocusTaskId}
      panelIntentKey={panelIntentKey}
      onOpenTicket={openTicket}
      availableBots={data?.bots}
    />
  ) : null;

  return (
    <div className="flex h-screen w-screen flex-col">
      {showTopBar && (
      <div className="agentos-topbar-enter relative z-40 flex h-12 shrink-0 items-center justify-between gap-4 border-b border-white/[0.06] bg-[#060a14]/75 px-4 backdrop-blur-xl">
        {/* Zone 1: Mobile Menu + Brand + view-specific filter tabs (map/office only) */}
        <div className="flex min-w-0 items-center gap-2">
          <div className="relative md:hidden" ref={mobileNavRef}>
            <button
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              aria-expanded={mobileNavOpen}
              aria-label={t(msgs.mobileNavAria)}
              data-testid="mobile-nav-trigger"
              className={`bbgo-topbar-icon-btn h-8 w-8 ${mobileNavOpen ? "is-active" : ""}`}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                <line x1="3" y1="6" x2="21" y2="6" />
                <line x1="3" y1="12" x2="21" y2="12" />
                <line x1="3" y1="18" x2="21" y2="18" />
              </svg>
            </button>
            {mobileNavOpen && (
              <div
                className="bbgo-topbar-menu absolute left-0 top-full z-50 mt-2 flex w-56 flex-col gap-1 p-2"
                data-testid="mobile-nav-popover"
              >
                {(["map", "tickets", "settings"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => {
                      setMobileNavOpen(false);
                      navigateView(v);
                    }}
                    className={`rounded-lg px-2.5 py-2 text-left text-xs font-medium whitespace-nowrap transition-colors hover:bg-white/8 ${
                      view === v ? "bg-white/10 text-cyan-300" : "bbgo-text"
                    }`}
                  >
                    {v === "map"
                      ? t(msgs.mapNav)
                      : v === "tickets"
                        ? t(msgs.tickets)
                        : t(msgs.settings)}
                  </button>
                ))}
                <div className="my-0.5 border-t border-white/[0.07]" />
                <button
                  type="button"
                  onClick={() => {
                    setMobileNavOpen(false);
                    setShowOnboardingModal(true);
                  }}
                  className="rounded-lg px-2.5 py-2 text-left text-xs font-medium text-cyan-200 whitespace-nowrap hover:bg-white/8"
                >
                  {t(msgs.onboardingNav)}
                </button>
              </div>
            )}
          </div>

          {/* brand: tên sản phẩm, không phải copy dịch được */}
          {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
          <span className="bbgo-brand shrink-0 whitespace-nowrap">AgentOS</span>
          {(view === "map" || view === "office") && (
            <>
              <span className="bbgo-divider hidden lg:block" aria-hidden />
              <div className="hidden items-center gap-1 lg:flex">
                {FILTERS.map((f) => (
                  <button key={f} onClick={() => setFilter(f)}
                          className={`bbgo-chip ${filter === f ? "is-active" : ""} ${f !== "all" && count(f) === 0 ? "is-empty" : ""}`}
                          data-testid={`filter-button-${f}`}>
                    {f === "all" ? t(msgs.all, { n: data?.bots.length ?? 0 }) : `${f} ${count(f)}`}
                  </button>
                ))}
              </div>
            </>
          )}
          {data?.degraded && (
            <button
              type="button"
              onClick={() => setShowOrcaGuideModal(true)}
              data-testid="orca-status-btn"
              title={data.degraded}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-rose-400/25 bg-rose-500/10 px-2 py-1 font-mono text-[10.5px] whitespace-nowrap text-rose-200 transition-colors hover:border-rose-400/45 hover:bg-rose-500/20"
            >
              <span>{t(msgs.degraded)}</span>
            </button>
          )}
        </div>

        {/* Zone 2: Focused primary navigation + Ops dropdown for secondary tools */}
        <nav className="hidden items-center gap-5 md:flex">
          <button
            type="button"
            onClick={() => navigateView("desk")}
            className={`bbgo-nav-link shrink-0 whitespace-nowrap ${view === "desk" ? "is-active" : ""}`}
            data-testid="desk-nav-btn"
          >
            {t(msgs.desk)}
          </button>
          <button
            type="button"
            onClick={() => navigateView("tickets")}
            className={`bbgo-nav-link shrink-0 whitespace-nowrap ${view === "tickets" ? "is-active" : ""}`}
            data-testid="tickets-nav-btn"
          >
            {t(msgs.tickets)}
          </button>

          <div className="relative" ref={opsMenuRef}>
            <button
              type="button"
              onClick={() => setOpsMenuOpen((v) => !v)}
              aria-expanded={opsMenuOpen}
              data-testid="ops-nav-trigger"
              className={`bbgo-nav-link inline-flex shrink-0 items-center gap-1 whitespace-nowrap ${
                view === "map" || view === "office" || view === "analytics" ? "is-active" : ""
              }`}
            >
              <span>{t(msgs.opsNav)}</span>
              <span className="text-[10px] opacity-75" aria-hidden>{"▾"}</span>
            </button>
            {opsMenuOpen && (
              <div
                className="bbgo-topbar-menu absolute left-0 top-full z-50 mt-2 flex w-52 flex-col gap-1 p-2"
                data-testid="ops-nav-popover"
              >
                <button
                  type="button"
                  onClick={() => {
                    setOpsMenuOpen(false);
                    navigateView("map");
                  }}
                  className={`rounded-lg px-2.5 py-1.5 text-left text-xs whitespace-nowrap transition-colors hover:bg-white/8 ${
                    view === "map" ? "bg-white/10 text-cyan-300" : "bbgo-text"
                  }`}
                  data-testid="map-nav-btn"
                >
                  {t(msgs.backToMap)}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpsMenuOpen(false);
                    navigateView("office");
                  }}
                  className={`rounded-lg px-2.5 py-1.5 text-left text-xs whitespace-nowrap transition-colors hover:bg-white/8 ${
                    view === "office" ? "bg-white/10 text-cyan-300" : "bbgo-text"
                  }`}
                  data-testid="office-nav-btn"
                >
                  {t(msgs.office)}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpsMenuOpen(false);
                    navigateView("analytics");
                  }}
                  className={`rounded-lg px-2.5 py-1.5 text-left text-xs whitespace-nowrap transition-colors hover:bg-white/8 ${
                    view === "analytics" ? "bg-white/10 text-cyan-300" : "bbgo-text"
                  }`}
                  data-testid="analytics-nav-btn"
                >
                  {t(msgs.analyticsTrigger)}
                </button>
                <div className="my-0.5 border-t border-white/[0.07]" />
                <button
                  type="button"
                  onClick={() => {
                    setOpsMenuOpen(false);
                    setShowWatchdogModal(true);
                  }}
                  className="flex items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs bbgo-text whitespace-nowrap hover:bg-white/8"
                  data-testid="ops-watchdog-btn"
                >
                  <span>{t(msgs.healTrigger)}</span>
                  {issueCount > 0 && (
                    <span className="font-mono text-[11px] tabular-nums text-amber-300">{issueCount}</span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpsMenuOpen(false);
                    setShowTelemetry((prev) => !prev);
                  }}
                  className={`rounded-lg px-2.5 py-1.5 text-left text-xs whitespace-nowrap hover:bg-white/8 ${
                    showTelemetry ? "text-cyan-300" : "bbgo-text"
                  }`}
                  data-testid="ops-telemetry-btn"
                >
                  {t(msgs.telemetryNav)}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setOpsMenuOpen(false);
                    setQuickMrModal({ open: true });
                  }}
                  className="rounded-lg px-2.5 py-1.5 text-left text-xs bbgo-text whitespace-nowrap hover:bg-white/8"
                  data-testid="ops-quick-mr-btn"
                >
                  {t(msgs.quickMrNav)}
                </button>
              </div>
            )}
          </div>
        </nav>

        {/* Zone 3: Minimal Utility Icons + Primary Ticket CTA + Workspace Menu */}
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={() => setCmdPaletteOpen(true)}
            title={`${t(msgs.cmdk)} (${KEYCAP_CMDK})`}
            aria-label={t(msgs.cmdk)}
            className="bbgo-topbar-icon-btn gap-1.5"
            data-testid="cmdk-trigger"
          >
            <svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <circle cx="7" cy="7" r="4.75" stroke="currentColor" strokeWidth="1.45" />
              <path d="M10.75 10.75L14 14" stroke="currentColor" strokeWidth="1.45" strokeLinecap="round" />
            </svg>
            <span className="hidden font-mono text-[10.5px] opacity-70 sm:inline">{KEYCAP_CMDK}</span>
          </button>

          <button
            type="button"
            onClick={() => setInboxOpen(true)}
            className="bbgo-topbar-icon-btn"
            data-testid="inbox-nav-btn"
            aria-label={t(msgs.inboxBell)}
            title={t(msgs.inboxBell)}
          >
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
              <path d="M13.73 21a2 2 0 0 1-3.46 0" />
            </svg>
            {unreadInboxCount > 0 && (
              <span
                className="ml-1 inline-flex min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[10px] font-bold text-white tabular-nums"
                data-testid="inbox-unread-badge"
              >
                {unreadInboxCount > 99 ? "99+" : unreadInboxCount}
              </span>
            )}
          </button>

          {activeOrg && (
            <button
              type="button"
              onClick={() => setShowTicketForm(true)}
              className="bbgo-desk-toolbar-btn is-primary"
              data-testid="new-ticket-btn"
            >
              {t(msgs.newTicket)}
            </button>
          )}

          {/* Account & Workspace Overflow Menu */}
          <div className="relative" ref={navMenuRef}>
            <button
              type="button"
              onClick={() => setNavMenuOpen((v) => !v)}
              aria-expanded={navMenuOpen}
              aria-label={t(msgs.settings)}
              className={`bbgo-topbar-icon-btn relative h-8 w-8 rounded-full border border-white/12 bg-white/[0.05] text-[11.5px] font-semibold text-slate-100 ${navMenuOpen ? "is-active" : ""}`}
              data-testid="nav-menu-trigger"
            >
              <span>{(me.email || "U").slice(0, 1).toUpperCase()}</span>
              {issueCount > 0 && (
                <span
                  className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border border-[#060a14] bg-amber-400"
                  aria-hidden="true"
                />
              )}
            </button>

            {navMenuOpen && (
              <div
                className="bbgo-topbar-menu absolute right-0 top-full z-50 mt-2 flex w-64 flex-col gap-1 p-2"
                data-testid="nav-menu-popover"
              >
                {me.email && (
                  <div className="border-b border-white/[0.07] px-2.5 pb-2 pt-1">
                    <div className="truncate text-xs font-medium text-slate-100" data-testid="auth-identity" title={me.role}>
                      {me.email}
                    </div>
                    <div className="mt-0.5 text-[11px] bbgo-muted">{me.role}</div>
                  </div>
                )}

                <div className="px-2 py-1">
                  <select
                    value={activeOrgId}
                    onChange={(e) => setActiveOrgId(e.target.value)}
                    className="w-full rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs bbgo-text outline-none"
                    aria-label={t(msgs.orgPick)}
                    data-testid="org-switcher"
                  >
                    {orgs.map((o) => (
                      <option key={o.id} value={o.id} className="bg-[#0d1424]">{o.name}</option>
                    ))}
                  </select>
                  {orgs.length === 0 && (
                    <span className="mt-1 block text-[11px] text-amber-300" data-testid="no-org-hint">
                      {t(msgs.noOrgHint)}
                    </span>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setNavMenuOpen(false);
                    setShowOnboardingModal(true);
                  }}
                  className="rounded-lg px-2.5 py-1.5 text-left text-xs font-medium text-cyan-200 hover:bg-white/8"
                  data-testid="open-onboarding-btn"
                >
                  {t(msgs.onboardingNav)}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNavMenuOpen(false);
                    setShowMyTasks(true);
                  }}
                  className="rounded-lg px-2.5 py-1.5 text-left text-xs bbgo-text hover:bg-white/8"
                  data-testid="my-tasks-btn"
                >
                  {t(msgs.myTasks)}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNavMenuOpen(false);
                    setShowTelemetry((prev) => !prev);
                  }}
                  className={`flex items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs hover:bg-white/8 ${showTelemetry ? "text-cyan-300" : "bbgo-text"}`}
                  data-testid="telemetry-nav-btn"
                >
                  <span>{t(msgs.telemetryNav)}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNavMenuOpen(false);
                    setShowWatchdogModal(true);
                  }}
                  className="flex items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs bbgo-text hover:bg-white/8"
                  data-testid="watchdog-nav-btn"
                >
                  <span>{t(msgs.healTrigger)}</span>
                  {issueCount > 0 && (
                    <span className="font-mono text-[11px] tabular-nums text-amber-300">{issueCount}</span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setNavMenuOpen(false);
                    navigateView("settings");
                  }}
                  className={`rounded-lg px-2.5 py-1.5 text-left text-xs hover:bg-white/8 ${view === "settings" ? "text-cyan-300" : "bbgo-text"}`}
                  data-testid="settings-nav-btn"
                >
                  {t(msgs.settings)}
                </button>

                <div className="my-0.5 border-t border-white/[0.07]" />

                <button
                  type="button"
                  onClick={() => {
                    setNavMenuOpen(false);
                    clearWorkspaceSyncCache();
                    void Promise.allSettled([logout(), signOutDesk()]).then(() => setMe(null));
                  }}
                  className="rounded-lg px-2.5 py-1.5 text-left text-xs text-rose-300 hover:bg-rose-500/12"
                >
                  {t(msgs.logout)}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
      )}

      {showMyTasks && (
        <MyTasksDrawer
          onClose={() => setShowMyTasks(false)}
          orgId={activeOrg?.id}
          onOpenBotChat={(botId, opts) => openBotChat(botId, opts)}
          onSelectTicket={(ticketId) => openTicket(ticketId)}
        />
      )}
      {showTicketForm && activeOrg && (
        <TicketForm
          org={activeOrg}
          bots={data?.bots ?? []}
          onClose={() => setShowTicketForm(false)}
        />
      )}

      {view === "office" ? (
        <div key="office" className="agentos-view-enter flex min-h-0 flex-1">
          <div className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
            <div className="relative min-h-0 flex-1">
              <Suspense
                fallback={
                  <div className="flex h-full items-center justify-center text-sm bbgo-muted" data-testid="office-lazy-fallback">
                    {t(msgs.loadingOffice)}
                  </div>
                }
              >
                <VirtualOffice
                  bots={data?.bots ?? []}
                  source={data?.source}
                  selectedBotId={selectedId}
                  gateCounts={gateCounts}
                  selfHealCount={issueCount}
                  unreadAlertsCount={unreadInboxCount}
                  onNavigateView={(next) => navigateView(next)}
                  onOpenSelfHeal={() => setShowWatchdogModal(true)}
                  onOpenCommandPalette={() => setCmdPaletteOpen(true)}
                  onOpenInbox={() => setInboxOpen(true)}
                  onOpenChat={(botId) => openBotChat(botId)}
                  onCloseChat={() => handleSelectBot(null)}
                  onOpenSettings={() => navigateView("settings")}
                />
              </Suspense>
            </div>
          </div>
          {!isMobile && sessionPanelNode && (
            <div className="flex shrink-0 items-stretch p-4">
              <div className="flex min-w-0 flex-col">{sessionPanelNode}</div>
            </div>
          )}
        </div>
      ) : view === "desk" ? (
        <div key="desk" className="agentos-view-enter flex min-h-0 flex-1 overflow-hidden">
          <DevDesk
            me={me}
            orgId={activeOrg?.id}
            bots={data?.bots ?? []}
            gates={scopedGates}
            findings={scopedFindings}
            sentGateIds={sentGateIds}
            gateDeliveries={gateDeliveries}
            sessionToBotId={sessionToBotId}
            deskState={deskState}
            onChangeDeskState={updateDeskState}
            userPrefs={deskUserPrefs}
            onChangeUserPrefs={updateDeskUserPrefs}
            backupVersion={deskBackupVersion}
            onResolveGate={handleResolveGate}
            onOpenTicket={(ticketId) => {
              setCameFromDesk(true);
              openTicket(ticketId);
            }}
            onJump3D={(botId) => jumpFromDeskTo("office", botId)}
            onJumpMap={(botId) => jumpFromDeskTo("map", botId)}
            onOpenSelfHeal={() => setShowWatchdogModal(true)}
            onOpenDeskSettings={openDeskSettings}
            onOpenQuickMrReview={(mrRef) => setQuickMrModal({ open: true, initialRef: mrRef })}
            onNavigateView={navigateView}
            incomingOpenRequest={deskOpenRequest}
          />
        </div>
      ) : view === "tickets" ? (
        <div key="tickets" className="agentos-view-enter min-h-0 flex-1 overflow-hidden px-4 pb-4">
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-sm bbgo-muted">
                {t(msgs.loadingView)}
              </div>
            }
          >
            <TicketBoard
              orgId={activeOrg?.id}
              bots={data?.bots ?? []}
              findings={scopedFindings}
              initialTicketId={focusedTicketId}
              onOpenBotChat={(botId, opts) => openBotChat(botId, { focusTaskId: opts?.focusTaskId ?? null })}
              onOpenDiffReview={openTicketDiffInDesk}
              onCreateTicket={activeOrg ? () => setShowTicketForm(true) : undefined}
              onOpenSimulation={() => setShowSimulation(true)}
              onOpenOnboarding={() => setShowOnboardingModal(true)}
            />
          </Suspense>
        </div>
      ) : view === "analytics" ? (
        <div key="analytics" className="agentos-view-enter min-h-0 flex-1 overflow-auto">
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-sm bbgo-muted">
                {t(msgs.loadingView)}
              </div>
            }
          >
            <AnalyticsDashboard
              bots={data?.bots ?? []}
              findings={scopedFindings}
              orgId={activeOrg?.id}
              onOpenBotChat={(botId) => openBotChat(botId)}
            />
          </Suspense>
        </div>
      ) : view === "settings" ? (
        <div key="settings" className="agentos-view-enter min-h-0 flex-1 overflow-auto">
          <Suspense
            fallback={
              <div className="flex h-full items-center justify-center text-sm bbgo-muted">
                {t(msgs.loadingView)}
              </div>
            }
          >
            <Settings
              me={me}
              orgId={activeOrg?.id}
              initialSection={settingsSection}
              soundMuted={soundMuted}
              onToggleSound={handleToggleSound}
              deskState={deskState}
              onChangeDeskState={updateDeskState}
              deskUserPrefs={deskUserPrefs}
              onChangeDeskUserPrefs={updateDeskUserPrefs}
              bots={data?.bots ?? []}
              onApplyDeskPreset={handleApplyDeskPreset}
              onDeskBackupRestored={handleDeskBackupRestored}
            />
          </Suspense>
        </div>
      ) : (
      /* map + panel bot: hai vùng nằm cạnh nhau, không chồng lấn */
      <div key="map" className="agentos-view-enter flex min-h-0 flex-1">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="relative min-h-0 flex-1">
            {data && (
              <CompanyMap
                snapshot={data}
                filter={filter}
                selectedId={selectedId}
                onSelect={handleSelectBot}
                onQuickTask={handleQuickTask}
                onOpenSettings={() => navigateView("settings")}
                onOpenTickets={() => navigateView("tickets")}
                gateCounts={gateCounts}
              />
            )}
          </div>
        </div>
        {!isMobile && sessionPanelNode && (
          <div className="flex shrink-0 items-stretch p-4">
            <div className="flex min-w-0 flex-col">{sessionPanelNode}</div>
          </div>
        )}
      </div>
      )}

      {cameFromDesk && view !== "desk" && (
        <button
          type="button"
          onClick={() => navigateView("desk")}
          className="fixed left-4 top-14 z-30 cursor-pointer rounded-full border border-cyan-300/45 bg-[#0b1220]/90 px-3 py-1.5 text-xs font-medium text-cyan-100 shadow-lg backdrop-blur-md hover:bg-cyan-500/20"
          data-testid="return-to-desk-btn"
        >
          {t(msgs.returnDesk)}
        </button>
      )}

      {isMobile && (view === "office" || view === "map") && selected && (
        <MobileBottomSheet
          open={Boolean(selected)}
          onClose={() => handleSelectBot(null)}
          title={selected.name}
        >
          {sessionPanelNode}
        </MobileBottomSheet>
      )}

      <CommandPalette
        open={cmdPaletteOpen}
        onClose={() => setCmdPaletteOpen(false)}
        bots={data?.bots ?? []}
        gates={scopedGates}
        findings={scopedFindings}
        gateCounts={gateCounts}
        orgId={activeOrg?.id}
        selectedBotId={selectedId}
        sessionToBotId={sessionToBotId}
        onSelectBot={(botId, opts) => openBotChat(botId, opts)}
        onSelectTicket={openTicket}
        onNavigateView={navigateView}
        onOpenWebhooks={openWebhookSettings}
        onOpenNewTicket={activeOrg ? () => setShowTicketForm(true) : undefined}
        onOpenQuickMrReview={(mrRef) => setQuickMrModal({ open: true, initialRef: mrRef })}
        onOpenMyTasks={() => setShowMyTasks(true)}
        onOpenInbox={() => setInboxOpen(true)}
        onOpenSimulation={() => setShowSimulation(true)}
        onToggleTelemetry={() => setShowTelemetry((prev) => !prev)}
        onOpenSelfHeal={() => setShowWatchdogModal(true)}
        soundMuted={soundMuted}
        onToggleSound={handleToggleSound}
        deskPresets={deskState.layoutPresets}
        onOpenBotInDeskPanel={handleOpenBotInDeskPanel}
        onApplyDeskPreset={handleApplyDeskPreset}
      />

      {quickMrModal.open && (
        <Suspense fallback={null}>
          <VRReviewWorkbenchModal
            open={quickMrModal.open}
            onClose={() => setQuickMrModal({ open: false })}
            userKey={me.email}
            standaloneMode
            initialMrRef={quickMrModal.initialRef}
            panel={{
              id: "quick_mr_review",
              source: "jira",
              title: t(msgs.quickMrNav),
              minimized: false,
              lastActiveAt: Date.now(),
            }}
            onSendToAi={
              data?.bots?.[0]
                ? (prompt) => {
                    const targetBot = data.bots[0];
                    setQuickMrModal({ open: false });
                    setDeskOpenRequest((prev) => ({
                      panel: {
                        id: `ai_${targetBot.id}`,
                        source: "ai",
                        title: targetBot.name,
                        botId: targetBot.id,
                      },
                      prefill: prompt,
                      version: (prev?.version ?? 0) + 1,
                    }));
                    navigateView("desk");
                  }
                : undefined
            }
          />
        </Suspense>
      )}

      <ActivityToastFeed
        bots={data?.bots ?? []}
        gates={scopedGates}
        findings={scopedFindings}
        notifications={gitLabNotifs}
        enabled={Boolean(me)}
        sessionToBotId={sessionToBotId}
        onSelectBot={(botId, opts) => openBotChat(botId, opts)}
        onSelectTicket={openTicket}
        onOpenQuickMrReview={(mrRef) => setQuickMrModal({ open: true, initialRef: mrRef })}
        onCaptureItem={handleCaptureActivityItem}
      />

      <ActivityInboxModal
        open={inboxOpen}
        onClose={() => setInboxOpen(false)}
        items={inboxItems}
        gates={scopedGates}
        findings={scopedFindings}
        sessionToBotId={sessionToBotId}
        defaultFilter={scopedGates.length > 0 ? "gate" : "all"}
        onMarkAllRead={handleMarkAllRead}
        onSelectItem={handleSelectInboxItem}
        onSelectBot={(botId, opts) => openBotChat(botId, opts)}
        onSelectTicket={openTicket}
        onOpenQuickMrReview={(mrRef) => setQuickMrModal({ open: true, initialRef: mrRef })}
      />

      <TelemetryPiP
        bots={data?.bots ?? []}
        activeOrgsCount={orgs.length}
        open={showTelemetry}
        onClose={() => setShowTelemetry(false)}
      />

      {showSimulation && (
        <Suspense fallback={null}>
          <SimulationOrchestrator
            bots={data?.bots ?? []}
            orgId={activeOrg?.id}
            onClose={() => setShowSimulation(false)}
            onOpenBotChat={(botId, opts) => openBotChat(botId, opts)}
          />
        </Suspense>
      )}

      {showWatchdogModal && (
        <Suspense fallback={null}>
          <SelfHealingWatchdogPanel
            bots={data?.bots ?? []}
            findings={scopedFindings}
            gateCounts={gateCounts}
            onClose={() => setShowWatchdogModal(false)}
            onHealed={handleHealedRefresh}
            onOpenBotChat={(botId) => openBotChat(botId)}
          />
        </Suspense>
      )}

      {showOrcaGuideModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
          onClick={() => setShowOrcaGuideModal(false)}
          data-testid="orca-guide-modal"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md space-y-4 rounded-2xl border border-white/12 bg-[#0b1222] p-5 text-slate-100 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-white">{t(msgs.orcaModalTitle)}</h2>
                <p className="mt-1 text-xs text-rose-200/90">
                  {t(msgs.orcaModalDesc, { detail: data?.degraded ?? "Orca unreachable" })}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowOrcaGuideModal(false)}
                aria-label={t(msgs.orcaModalClose)}
                className="rounded-lg px-2 py-1 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
              >
                {"×"}
              </button>
            </div>

            <div className="space-y-2 rounded-xl border border-white/[0.08] bg-white/[0.03] p-3 text-xs leading-relaxed text-slate-300">
              <p>{t(msgs.orcaModalAvailable)}</p>
              <p className="text-slate-400">{t(msgs.orcaModalNext)}</p>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setShowOrcaGuideModal(false);
                  setShowOnboardingModal(true);
                }}
                className="rounded-lg border border-cyan-400/35 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/25"
              >
                {t(msgs.onboardingNav)}
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowOrcaGuideModal(false);
                  navigateView("tickets");
                }}
                className="rounded-lg border border-white/12 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-white/10"
              >
                {t(msgs.orcaModalTickets)}
              </button>
              <button
                type="button"
                onClick={() => {
                  setShowOrcaGuideModal(false);
                  navigateView("settings");
                }}
                className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3 py-1.5 text-xs font-medium text-sky-100 hover:bg-sky-500/30"
              >
                {t(msgs.orcaModalSettings)}
              </button>
              <button
                type="button"
                onClick={() => setShowOrcaGuideModal(false)}
                className="rounded-lg px-3 py-1.5 text-xs font-medium text-slate-400 hover:bg-white/8 hover:text-white"
              >
                {t(msgs.orcaModalClose)}
              </button>
            </div>
          </div>
        </div>
      )}

      <OnboardingWizardModal
        open={showOnboardingModal}
        onClose={() => setShowOnboardingModal(false)}
        onWorkspaceSeeded={handleHealedRefresh}
        orcaConnected={data?.aiMode === "orca"}
        onOpenTickets={() => navigateView("tickets")}
        onOpenDesk={() => navigateView("desk")}
      />
    </div>
  );
}

