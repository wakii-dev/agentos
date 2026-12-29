import { useCallback, useEffect, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { createOrg, fetchGates, fetchMe, fetchOrgs, fetchWatchdog, logout, resolveGate, type Me, type OrgRow, type WatchFinding } from "@/lib/session";
import { useCompanySnapshot } from "@/lib/useCompanySnapshot";
import { CompanyMap } from "@/components/company/CompanyMap";
import { GatesBar } from "@/components/company/GatesBar";
import { MyTasksDrawer } from "@/components/company/MyTasksDrawer";
import { PairHostPanel } from "@/components/company/PairHostPanel";
import { SessionPanel } from "@/components/company/SessionPanel";
import { TicketForm } from "@/components/company/TicketForm";
import type { OrcaStatus, PendingGate } from "@/lib/companyTypes";
import { Login } from "@/pages/Login";
import { Settings } from "@/pages/Settings";
import { TicketBoard } from "@/pages/TicketBoard";
import { VirtualOffice } from "@/components/office/VirtualOffice";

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
  defaultOrgName: { id: "shell.orgs.default-name", defaultMessage: "Dự án chính", description: "Tên org mặc định tự tạo khi admin chưa có org nào" },
  noOrgHint: { id: "shell.orgs.none", defaultMessage: "chưa có dự án — liên hệ quản trị", description: "Member chưa thuộc org nào" },
  addPair: { id: "shell.pair.nav", defaultMessage: "+ Add Pair", description: "Nút mở modal pair host Orca" },
  pairModalTitle: { id: "shell.pair.modal-title", defaultMessage: "Add Pair — Kết nối Host Orca", description: "Tiêu đề modal Add Pair" },
  pairModalHint: { id: "shell.pair.modal-hint", defaultMessage: "Nhấn Esc hoặc ← để đóng", description: "Gợi ý phím đóng modal Add Pair" },
  closeModal: { id: "shell.pair.close", defaultMessage: "Đóng", description: "Nút đóng modal" },
});

const FILTERS: (OrcaStatus | "all")[] = ["all", "working", "blocked", "waiting", "done"];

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
  const [view, setView] = useState<"map" | "office" | "tickets" | "settings">("office");
  const [showMyTasks, setShowMyTasks] = useState(false);
  const [showTicketForm, setShowTicketForm] = useState(false);
  const [showPairModal, setShowPairModal] = useState(false);
  const [topBarVisible, setTopBarVisible] = useState(false);
  const [gates, setGates] = useState<PendingGate[]>([]);
  const [findings, setFindings] = useState<WatchFinding[]>([]);
  const [sentGateIds, setSentGateIds] = useState<Set<string>>(new Set());
  const [orgs, setOrgs] = useState<OrgRow[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string>("");
  const snap = useCompanySnapshot();
  const viewHistoryRef = useRef<Array<"map" | "office" | "tickets" | "settings">>([]);

  const navigateView = useCallback((next: "map" | "office" | "tickets" | "settings") => {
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
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "Escape" && showPairModal) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        setShowPairModal(false);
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
        setView((prev) => {
          const next = prev === "settings" ? "office" : "settings";
          viewHistoryRef.current.push(prev);
          return next;
        });
      } else if (k === "y" && me?.role === "admin") {
        e.preventDefault();
        setShowPairModal((prev) => !prev);
      } else if (e.key === "Escape") {
        if (showPairModal) {
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          setShowPairModal(false);
          return;
        }
        setShowMyTasks(false);
        setShowTicketForm(false);
      } else if (e.key === "ArrowLeft") {
        if (showPairModal) {
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          setShowPairModal(false);
        } else if (showTicketForm) {
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          setShowTicketForm(false);
        } else if (showMyTasks) {
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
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
  }, [me?.role, selectedId, showMyTasks, showPairModal, showTicketForm, view]);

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

  const handleResolveGate = async (gate: PendingGate, resolution: string) => {
    await resolveGate(gate.gateId, resolution);
    setSentGateIds((prev) => new Set(prev).add(gate.gateId));
    fetchGates().then((g) => setGates(g.gates ?? [])).catch(() => undefined);
  };

  const data = snap.data ?? null;
  const selected = data?.bots.find((b) => b.id === selectedId) ?? null;
  const count = (s: OrcaStatus) => data?.bots.filter((b) => b.status === s).length ?? 0;
  // org chọn → gates lọc theo run chính của org (dữ liệu vẫn toàn cục từ orca)
  const scopedGates = activeOrg?.run_id
    ? gates.filter((g) => !g.runId || g.runId === activeOrg.run_id)
    : gates;
  // watchdog findings lọc theo org đang chọn (finding không gắn org → hiện mọi org)
  const scopedFindings = activeOrg?.id
    ? findings.filter((f) => !f.orgId || f.orgId === activeOrg.id)
    : findings;
  const gateCounts: Record<string, number> = {};
  for (const g of scopedGates) {
    if (g.botId) gateCounts[g.botId] = (gateCounts[g.botId] ?? 0) + 1;
  }

  if (me === undefined) return null;
  if (me === null) return <Login onSuccess={setMe} />;

  const showTopBar = view !== "office" || topBarVisible;

  return (
    <div className="flex h-screen w-screen flex-col">
      {showTopBar && (
      <div className="relative z-10 flex h-12 shrink-0 items-center gap-2 px-4">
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
          {me.role === "admin" && (
            <button
              onClick={() => setShowPairModal(true)}
              className="bbgo-chip bbgo-chip-orca"
              data-testid="add-pair-nav-btn"
            >
              {t(msgs.addPair)}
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
      {showPairModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-hud-bg/80 p-4 backdrop-blur-sm"
          onClick={() => setShowPairModal(false)}
          data-testid="add-pair-modal"
        >
          <div
            className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-white/10 bg-hud-bg p-5 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-4 flex items-center justify-between gap-3 border-b border-white/10 pb-3">
              <div>
                <h2 className="text-base font-semibold bbgo-text">{t(msgs.pairModalTitle)}</h2>
                <p className="text-xs bbgo-muted">{t(msgs.pairModalHint)}</p>
              </div>
              <button
                type="button"
                onClick={() => setShowPairModal(false)}
                className="bbgo-chip text-xs"
                data-testid="close-pair-modal-btn"
              >
                {t(msgs.closeModal)}
              </button>
            </div>
            <PairHostPanel autoFocus />
          </div>
        </div>
      )}

      {view === "office" ? (
        <div className="flex min-h-0 flex-1">
          <div className="relative min-h-0 min-w-0 flex-1 overflow-hidden">
            <VirtualOffice
              bots={data?.bots ?? []}
              source={data?.source}
              selectedBotId={selectedId}
              onOpenChat={(botId) => selectId(botId)}
              onCloseChat={() => selectId(null)}
              onOpenSettings={() => navigateView("settings")}
            />
          </div>
          {selected && (
            <div className="flex shrink-0 items-stretch p-4">
              <div className="flex min-w-0 flex-col">
                {scopedGates.filter((g) => g.botId === selected.id).length > 0 && (
                  <div className="mb-2">
                    <GatesBar gates={scopedGates.filter((g) => g.botId === selected.id)}
                              sentIds={sentGateIds} onSelectBot={() => {}}
                              onResolve={handleResolveGate} />
                  </div>
                )}
                <SessionPanel bot={selected} onClose={() => selectId(null)} orgId={activeOrg?.id} />
              </div>
            </div>
          )}
        </div>
      ) : view === "tickets" ? (
        <div className="min-h-0 flex-1 overflow-hidden px-4 pb-4">
          <TicketBoard
            orgId={activeOrg?.id}
            onCreateTicket={activeOrg ? () => setShowTicketForm(true) : undefined}
          />
        </div>
      ) : view === "settings" ? (
        <div className="min-h-0 flex-1 overflow-auto">
          <Settings me={me} orgId={activeOrg?.id} />
        </div>
      ) : (
      /* map + panel bot: hai vùng nằm cạnh nhau, không chồng lấn */
      <div className="flex min-h-0 flex-1">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          <GatesBar gates={scopedGates.filter((g) => !g.botId)}
                    sentIds={sentGateIds} findings={scopedFindings}
                    unassigned
                    onSelectBot={selectId} onResolve={handleResolveGate} />
          <div className="relative min-h-0 flex-1">
            {data && (
              <CompanyMap snapshot={data} filter={filter} selectedId={selectedId} onSelect={selectId}
                          onOpenSettings={() => navigateView("settings")} gateCounts={gateCounts} />
            )}
          </div>
        </div>
        {selected && (
          <div className="flex shrink-0 items-stretch p-4">
            <div className="flex min-w-0 flex-col">
              {/* (tk_9dee3b2bac) gates của bot nằm trong panel chat — trên hội thoại */}
              {scopedGates.filter((g) => g.botId === selected.id).length > 0 && (
                <div className="mb-2">
                  <GatesBar gates={scopedGates.filter((g) => g.botId === selected.id)}
                            sentIds={sentGateIds} onSelectBot={() => {}}
                            onResolve={handleResolveGate} />
                </div>
              )}
              <SessionPanel bot={selected} onClose={() => selectId(null)} orgId={activeOrg?.id} />
            </div>
          </div>
        )}
      </div>
      )}
    </div>
  );
}
