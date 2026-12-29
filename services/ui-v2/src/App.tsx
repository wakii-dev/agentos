import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { createOrg, fetchGates, fetchMe, fetchOrgs, fetchWatchdog, logout, resolveGate, type Me, type OrgRow, type WatchFinding } from "@/lib/session";
import { useCompanySnapshot } from "@/lib/useCompanySnapshot";
import { ActivityToastFeed } from "@/components/company/ActivityToastFeed";
import { CommandPalette } from "@/components/company/CommandPalette";
import { CompanyMap } from "@/components/company/CompanyMap";
import { GatesBar, type GateDeliveryState } from "@/components/company/GatesBar";
import { MyTasksDrawer } from "@/components/company/MyTasksDrawer";
import { SessionPanel } from "@/components/company/SessionPanel";
import { TicketForm } from "@/components/company/TicketForm";
import type { OrcaStatus, PendingGate } from "@/lib/companyTypes";
import { Login } from "@/pages/Login";
import { Settings } from "@/pages/Settings";
import { TicketBoard } from "@/pages/TicketBoard";
import { VirtualOffice } from "@/components/office/VirtualOffice";
import { TelemetryPiP } from "@/components/company/TelemetryPiP";
import { SimulationOrchestrator } from "@/components/company/SimulationOrchestrator";
import { AnalyticsDashboard } from "@/components/company/AnalyticsDashboard";
import { SelfHealingWatchdogPanel } from "@/components/company/SelfHealingWatchdogPanel";

const msgs = defineMessages({
  logout: { id: "shell.logout", defaultMessage: "Đăng xuất", description: "Nút đăng xuất" },
  mockBadge: { id: "shell.map.mock", defaultMessage: "MOCK", description: "Badge nguồn mock" },
  orcaBadge: { id: "shell.map.orca", defaultMessage: "ORCA LIVE", description: "Badge nguồn thật từ orca" },
  degraded: { id: "shell.map.degraded", defaultMessage: "Orca không với tới", description: "Badge lỗi nguồn thật" },
  all: { id: "shell.map.filter-all", defaultMessage: "Tất cả ({n})", description: "Filter tất cả trạng thái, kèm số đảo" },
  settings: { id: "shell.settings.nav", defaultMessage: "Cài đặt", description: "Nút mở phần cài đặt" },
  myTasks: { id: "shell.mytasks.nav", defaultMessage: "Việc của tôi", description: "Nút mở drawer việc của tôi" },
  tickets: { id: "shell.tickets.nav", defaultMessage: "Ticket Board", description: "Nút mở Ticket Board & Duyệt Gate" },
  orgPick: { id: "shell.orgs.pick", defaultMessage: "Chọn dự án", description: "Aria-label org switcher" },
  backToMap: { id: "shell.map.back", defaultMessage: "Bản đồ", description: "Nút quay lại bản đồ" },
  office: { id: "shell.office.nav", defaultMessage: "Văn phòng 3D", description: "Nút mở văn phòng ảo 3D" },
  newTicket: { id: "shell.ticket.new", defaultMessage: "Tạo ticket", description: "Nút mở form tạo ticket harness" },
  cmdk: { id: "shell.cmdk.open", defaultMessage: "Tìm nhanh", description: "Nút mở Command Palette trên thanh điều hướng" },
  defaultOrgName: { id: "shell.orgs.default-name", defaultMessage: "Dự án chính", description: "Tên org mặc định tự tạo khi admin chưa có org nào" },
  noOrgHint: { id: "shell.orgs.none", defaultMessage: "chưa có dự án — liên hệ quản trị", description: "Member chưa thuộc org nào" },
  simTrigger: { id: "shell.sim.trigger", defaultMessage: "Chạy mô phỏng DAG", description: "Nút mở mô phỏng đa agent" },
});

const FILTERS: (OrcaStatus | "all")[] = ["all", "working", "blocked", "waiting", "done"];
const KEYCAP_CMDK = "⌘K";

/**
 * Màn điều hành REPO-CENTRIC (B chốt 2026-12-22: không team) — MỘT TẦNG PHẲNG.
 * Filter KHÔNG xoá đảo — chỉ làm mờ (CompanyMap tự dim, giữ memorize không
 * gian). Chips hiển thị số đảo mỗi trạng thái. Panel bot là CỘT RIÊNG bên
 * phải khi chọn node.
 */
export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [selectedId, selectId] = useState<string | null>(null);
  const [filter, setFilter] = useState<OrcaStatus | "all">("all");
  const [view, setView] = useState<"map" | "office" | "tickets" | "settings" | "analytics">("office");
  const [focusedTicketId, setFocusedTicketId] = useState<string | null>(null);
  const [panelInitMode, setPanelInitMode] = useState<"chat" | "task" | null>(null);
  const [panelFocusTaskId, setPanelFocusTaskId] = useState<string | null>(null);
  const [panelIntentKey, setPanelIntentKey] = useState(0);
  const [cmdPaletteOpen, setCmdPaletteOpen] = useState(false);
  const [showMyTasks, setShowMyTasks] = useState(false);
  const [showTicketForm, setShowTicketForm] = useState(false);
  const [showSimulation, setShowSimulation] = useState(false);
  const [showWatchdogModal, setShowWatchdogModal] = useState(false);
  const [topBarVisible, setTopBarVisible] = useState(false);
  const [gates, setGates] = useState<PendingGate[]>([]);
  const [findings, setFindings] = useState<WatchFinding[]>([]);
  const [sentGateIds, setSentGateIds] = useState<Set<string>>(new Set());
  const [gateDeliveries, setGateDeliveries] = useState<Record<string, GateDeliveryState>>({});
  const [orgs, setOrgs] = useState<OrgRow[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string>("");
  const snap = useCompanySnapshot();
  const viewHistoryRef = useRef<Array<"map" | "office" | "tickets" | "settings" | "analytics">>([]);

  const navigateView = useCallback((next: "map" | "office" | "tickets" | "settings" | "analytics") => {
    setView((prev) => {
      if (prev === next) return prev;
      viewHistoryRef.current.push(prev);
      if (viewHistoryRef.current.length > 20) {
        viewHistoryRef.current.shift();
      }
      return next;
    });
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
        e.preventDefault();
        e.stopPropagation();
        setCmdPaletteOpen((prev) => !prev);
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement ||
        target?.isContentEditable
      ) {
        return;
      }
      const k = e.key.toLowerCase();
      if (cmdPaletteOpen) {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          setCmdPaletteOpen(false);
        }
        return;
      }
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
        setView((prev) => {
          const next = prev === "settings" ? "office" : "settings";
          viewHistoryRef.current.push(prev);
          return next;
        });
      } else if (e.key === "Escape") {
        setShowMyTasks(false);
        setShowTicketForm(false);
      } else if (e.key === "ArrowLeft") {
        if (showTicketForm) {
          e.preventDefault();
          e.stopPropagation();
          setShowTicketForm(false);
        } else if (showMyTasks) {
          e.preventDefault();
          e.stopPropagation();
          setShowMyTasks(false);
        } else if (view !== "office") {
          e.preventDefault();
          e.stopPropagation();
          if (selectedId) {
            selectId(null);
          } else {
            const prevView = viewHistoryRef.current.pop() ?? "office";
            setView(prevView);
          }
        }
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [cmdPaletteOpen, selectedId, showMyTasks, showTicketForm, view]);

  useEffect(() => {
    fetchMe().then(setMe).catch(() => setMe(null));
    const onUnauth = () => setMe(null);
    window.addEventListener("agentos:unauthorized", onUnauth);
    return () => window.removeEventListener("agentos:unauthorized", onUnauth);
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

  // Gates chờ duyệt — poll riêng 5s; fail im lặng (orca không với tới → bar biến mất)
  useEffect(() => {
    if (me === null) return undefined;
    const tick = () => {
      fetchGates().then((g) => setGates(g.gates ?? [])).catch(() => setGates([]));
      fetchWatchdog().then(setFindings).catch(() => setFindings([]));
    };
    tick();
    const iv = setInterval(tick, 5000);
    return () => clearInterval(iv);
  }, [me]);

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
        if (prev === "tickets" || prev === "settings") {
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

  if (me === undefined) return null;
  if (me === null) return <Login onSuccess={setMe} />;

  const showTopBar = view !== "office" || topBarVisible;

  return (
    <div className="flex h-screen w-screen flex-col">
      {showTopBar && (
      <div className="agentos-topbar-enter relative z-10 flex h-12 shrink-0 items-center gap-2 px-4">
        <div className="flex min-w-0 items-center gap-2 overflow-hidden">
          {/* brand: tên sản phẩm, không phải copy dịch được */}
          {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
          <span className="bbgo-brand">AgentOS</span>
          <span className="bbgo-divider" aria-hidden />
          {FILTERS.map((f) => (
            <button key={f} onClick={() => setFilter(f)}
                    className={`bbgo-chip ${filter === f ? "is-active" : ""} ${f !== "all" && count(f) === 0 ? "is-empty" : ""}`}
                    data-testid={`filter-button-${f}`}>
              {f === "all" ? t(msgs.all, { n: data?.bots.length ?? 0 }) : `${f} ${count(f)}`}
            </button>
          ))}
          {data?.source === "orca" && (
            <span className="bbgo-chip bbgo-chip-orca" data-testid="orca-badge">{t(msgs.orcaBadge)}</span>
          )}
          {data?.source === "mock" && (
            <span className="bbgo-chip bbgo-chip-mock" data-testid="mock-badge">{t(msgs.mockBadge)}</span>
          )}
          {data?.degraded && (
            <span className="bbgo-chip bbgo-chip-degraded" title={data.degraded}>
              {t(msgs.degraded)}
            </span>
          )}
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <select value={activeOrgId} onChange={(e) => setActiveOrgId(e.target.value)}
                  className="bbgo-chip" aria-label={t(msgs.orgPick)} data-testid="org-switcher">
            {orgs.map((o) => (
              <option key={o.id} value={o.id}>{o.name}</option>
            ))}
          </select>
          {orgs.length === 0 && (
            <span className="bbgo-chip bbgo-chip-degraded" data-testid="no-org-hint">
              {t(msgs.noOrgHint)}
            </span>
          )}
          {activeOrg && (
            <button onClick={() => setShowTicketForm(true)} className="bbgo-chip"
                    data-testid="new-ticket-btn">
              {t(msgs.newTicket)}
            </button>
          )}
          <button onClick={() => setShowMyTasks(true)} className="bbgo-chip" data-testid="my-tasks-btn">
            {t(msgs.myTasks)}
          </button>
          <button
            type="button"
            onClick={() => setCmdPaletteOpen(true)}
            className="bbgo-chip"
            data-testid="cmdk-trigger"
          >
            {t(msgs.cmdk)} <span className="ml-1 font-mono text-[10px] opacity-75" aria-hidden>{KEYCAP_CMDK}</span>
          </button>
          <span className="bbgo-divider" aria-hidden />
          {view !== "map" && (
            <button onClick={() => navigateView("map")} className="bbgo-chip" data-testid="map-nav-btn">
              {t(msgs.backToMap)}
            </button>
          )}
          {view !== "office" && (
            <button onClick={() => navigateView("office")} className="bbgo-chip" data-testid="office-nav-btn">
              {t(msgs.office)}
            </button>
          )}
          {view !== "tickets" && (
            <button onClick={() => navigateView("tickets")} className="bbgo-chip" data-testid="tickets-nav-btn">
              {t(msgs.tickets)}
            </button>
          )}
          {view !== "settings" && (
            <button onClick={() => navigateView("settings")} className="bbgo-chip" data-testid="settings-nav-btn">
              {t(msgs.settings)}
            </button>
          )}
          <span className="bbgo-divider" aria-hidden />
          {me.email && (
            <span className="bbgo-muted hidden text-xs tabular-nums md:inline" data-testid="auth-identity" title={me.role}>
              {me.email}
            </span>
          )}
          <button onClick={() => logout().then(() => setMe(null))} className="bbgo-chip">
            {t(msgs.logout)}
          </button>
        </div>
      </div>
      )}

      {showMyTasks && <MyTasksDrawer onClose={() => setShowMyTasks(false)} orgId={activeOrg?.id} />}
      {showTicketForm && activeOrg && (
        <TicketForm org={activeOrg} onClose={() => setShowTicketForm(false)} />
      )}

      {view === "office" ? (
        <div key="office" className="agentos-view-enter flex min-h-0 flex-1">
          <div className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
            <GatesBar
              gates={unassignedGates}
              sentIds={sentGateIds}
              gateDeliveries={gateDeliveries}
              findings={scopedFindings}
              unassigned
              onSelectBot={handleSelectBot}
              onSelectTicket={openTicket}
              onResolve={handleResolveGate}
            />
            <div className="relative min-h-0 flex-1">
              <VirtualOffice
                bots={data?.bots ?? []}
                source={data?.source}
                selectedBotId={selectedId}
                gates={scopedGates}
                gateCounts={gateCounts}
                topBarVisible={topBarVisible}
                onToggleTopBar={() => setTopBarVisible((prev) => !prev)}
                onNavigateView={(next) => navigateView(next)}
                onOpenCommandPalette={() => setCmdPaletteOpen(true)}
                onOpenChat={(botId) => openBotChat(botId)}
                onCloseChat={() => handleSelectBot(null)}
                onOpenSettings={() => navigateView("settings")}
              />
            </div>
          </div>
          {selected && (
            <div className="flex shrink-0 items-stretch p-4">
              <div className="flex min-w-0 flex-col">
                {selectedGates.length > 0 && (
                  <div className="mb-2">
                    <GatesBar
                      gates={selectedGates}
                      sentIds={sentGateIds}
                      gateDeliveries={gateDeliveries}
                      onSelectBot={() => {}}
                      onSelectTicket={openTicket}
                      onResolve={handleResolveGate}
                    />
                  </div>
                )}
                <SessionPanel
                  bot={selected}
                  onClose={() => handleSelectBot(null)}
                  orgId={activeOrg?.id}
                  gates={selectedGates}
                  sentGateIds={sentGateIds}
                  gateDeliveries={gateDeliveries}
                  onResolveGate={handleResolveGate}
                  initialComposerMode={panelInitMode}
                  initialFocusTaskId={panelFocusTaskId}
                  panelIntentKey={panelIntentKey}
                  onOpenTicket={openTicket}
                />
              </div>
            </div>
          )}
        </div>
      ) : view === "tickets" ? (
        <div key="tickets" className="agentos-view-enter min-h-0 flex-1 overflow-hidden px-4 pb-4">
          <TicketBoard
            orgId={activeOrg?.id}
            bots={data?.bots ?? []}
            findings={scopedFindings}
            initialTicketId={focusedTicketId}
            onOpenBotChat={(botId, opts) => openBotChat(botId, { focusTaskId: opts?.focusTaskId ?? null })}
            onCreateTicket={activeOrg ? () => setShowTicketForm(true) : undefined}
          />
        </div>
      ) : view === "analytics" ? (
        <div key="analytics" className="agentos-view-enter min-h-0 flex-1 overflow-auto">
          <AnalyticsDashboard bots={data?.bots ?? []} findings={scopedFindings} />
        </div>
      ) : view === "settings" ? (
        <div key="settings" className="agentos-view-enter min-h-0 flex-1 overflow-auto">
          <Settings me={me} orgId={activeOrg?.id} />
        </div>
      ) : (
      /* map + panel bot: hai vùng nằm cạnh nhau, không chồng lấn */
      <div key="map" className="agentos-view-enter flex min-h-0 flex-1">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <GatesBar
            gates={unassignedGates}
            sentIds={sentGateIds}
            gateDeliveries={gateDeliveries}
            findings={scopedFindings}
            unassigned
            onSelectBot={handleSelectBot}
            onSelectTicket={openTicket}
            onResolve={handleResolveGate}
          />
          <div className="relative min-h-0 flex-1">
            {data && (
              <CompanyMap
                snapshot={data}
                filter={filter}
                selectedId={selectedId}
                onSelect={handleSelectBot}
                onQuickTask={handleQuickTask}
                onOpenSettings={() => navigateView("settings")}
                gateCounts={gateCounts}
              />
            )}
          </div>
        </div>
        {selected && (
          <div className="flex shrink-0 items-stretch p-4">
            <div className="flex min-w-0 flex-col">
              {/* (tk_9dee3b2bac) gates của bot nằm trong panel chat — trên hội thoại */}
              {selectedGates.length > 0 && (
                <div className="mb-2">
                  <GatesBar
                    gates={selectedGates}
                    sentIds={sentGateIds}
                    gateDeliveries={gateDeliveries}
                    onSelectBot={() => {}}
                    onSelectTicket={openTicket}
                    onResolve={handleResolveGate}
                  />
                </div>
              )}
              <SessionPanel
                bot={selected}
                onClose={() => handleSelectBot(null)}
                orgId={activeOrg?.id}
                gates={selectedGates}
                sentGateIds={sentGateIds}
                gateDeliveries={gateDeliveries}
                onResolveGate={handleResolveGate}
                initialComposerMode={panelInitMode}
                initialFocusTaskId={panelFocusTaskId}
                panelIntentKey={panelIntentKey}
                onOpenTicket={openTicket}
              />
            </div>
          </div>
        )}
      </div>
      )}

      <CommandPalette
        open={cmdPaletteOpen}
        onClose={() => setCmdPaletteOpen(false)}
        bots={data?.bots ?? []}
        gates={scopedGates}
        findings={scopedFindings}
        orgId={activeOrg?.id}
        sessionToBotId={sessionToBotId}
        onSelectBot={(botId, opts) => openBotChat(botId, opts)}
        onSelectTicket={openTicket}
        onNavigateView={navigateView}
        onOpenNewTicket={activeOrg ? () => setShowTicketForm(true) : undefined}
        onOpenMyTasks={() => setShowMyTasks(true)}
      />

      <ActivityToastFeed
        bots={data?.bots ?? []}
        gates={scopedGates}
        findings={scopedFindings}
        enabled={Boolean(me)}
        sessionToBotId={sessionToBotId}
        onSelectBot={(botId, opts) => openBotChat(botId, opts)}
        onSelectTicket={openTicket}
      />

      <TelemetryPiP bots={data?.bots ?? []} activeOrgsCount={orgs.length} />

      {/* Floating triggers */}
      <div className="fixed bottom-4 left-4 z-40 flex items-center gap-2">
        <button
          type="button"
          onClick={() => setShowSimulation(true)}
          className="flex items-center gap-2 rounded-full border border-cyan-500/30 bg-[#0d1424]/90 px-3 py-1.5 text-xs font-mono text-cyan-300 shadow-xl backdrop-blur-md hover:bg-cyan-500/20"
          data-testid="open-simulation-btn"
        >
          <span>🤖 {t(msgs.simTrigger)}</span>
        </button>
        <button
          type="button"
          onClick={() => navigateView(view === "analytics" ? "office" : "analytics")}
          className="flex items-center gap-2 rounded-full border border-emerald-500/30 bg-[#0d1424]/90 px-3 py-1.5 text-xs font-mono text-emerald-300 shadow-xl backdrop-blur-md hover:bg-emerald-500/20"
          data-testid="open-analytics-btn"
        >
          <span>📊 Analytics</span>
        </button>
        <button
          type="button"
          onClick={() => setShowWatchdogModal(true)}
          className="flex items-center gap-2 rounded-full border border-amber-500/30 bg-[#0d1424]/90 px-3 py-1.5 text-xs font-mono text-amber-300 shadow-xl backdrop-blur-md hover:bg-amber-500/20"
          data-testid="open-watchdog-btn"
        >
          <span>🛡️ Self-Heal</span>
        </button>
      </div>

      {showSimulation && (
        <SimulationOrchestrator
          bots={data?.bots ?? []}
          onClose={() => setShowSimulation(false)}
        />
      )}

      {showWatchdogModal && (
        <SelfHealingWatchdogPanel
          bots={data?.bots ?? []}
          findings={scopedFindings}
          onClose={() => setShowWatchdogModal(false)}
        />
      )}
    </div>
  );
}

