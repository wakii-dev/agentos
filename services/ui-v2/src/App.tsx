import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { createOrg, fetchGates, fetchMe, fetchOrgs, fetchWatchdog, logout, resolveGate, type Me, type OrgRow, type WatchFinding } from "@/lib/session";
import { useCompanySnapshot } from "@/lib/useCompanySnapshot";
import { CompanyMap } from "@/components/company/CompanyMap";
import { GatesBar } from "@/components/company/GatesBar";
import { SeatsRoster } from "@/components/company/SeatsRoster";
import { MyTasksDrawer } from "@/components/company/MyTasksDrawer";
import { SessionPanel } from "@/components/company/SessionPanel";
import { TicketForm } from "@/components/company/TicketForm";
import type { OrcaStatus, PendingGate } from "@/lib/companyTypes";
import { Login } from "@/pages/Login";
import { Settings } from "@/pages/Settings";
import { ChatRooms } from "@/pages/ChatRooms";

const msgs = defineMessages({
  logout: { id: "shell.logout", defaultMessage: "Đăng xuất", description: "Nút đăng xuất" },
  mockBadge: { id: "shell.map.mock", defaultMessage: "MOCK", description: "Badge nguồn mock" },
  orcaBadge: { id: "shell.map.orca", defaultMessage: "ORCA LIVE", description: "Badge nguồn thật từ orca" },
  degraded: { id: "shell.map.degraded", defaultMessage: "Orca không với tới", description: "Badge lỗi nguồn thật" },
  all: { id: "shell.map.filter-all", defaultMessage: "Tất cả ({n})", description: "Filter tất cả trạng thái, kèm số đảo" },
  settings: { id: "shell.settings.nav", defaultMessage: "Cài đặt", description: "Nút mở phần cài đặt" },
  myTasks: { id: "shell.mytasks.nav", defaultMessage: "Việc của tôi", description: "Nút mở drawer việc của tôi" },
  chat: { id: "shell.chat.nav", defaultMessage: "Team chat", description: "Nút mở chat team trong portal" },
  orgPick: { id: "shell.orgs.pick", defaultMessage: "Chọn dự án", description: "Aria-label org switcher" },
  backToMap: { id: "shell.map.back", defaultMessage: "Bản đồ", description: "Nút quay lại bản đồ" },
  newTicket: { id: "shell.ticket.new", defaultMessage: "Tạo ticket", description: "Nút mở form tạo ticket harness" },
  defaultOrgName: { id: "shell.orgs.default-name", defaultMessage: "Dự án chính", description: "Tên org mặc định tự tạo khi admin chưa có org nào" },
  noOrgHint: { id: "shell.orgs.none", defaultMessage: "chưa có dự án — liên hệ quản trị", description: "Member chưa thuộc org nào" },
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
  const [view, setView] = useState<"map" | "settings" | "chat">("map");
  const [showMyTasks, setShowMyTasks] = useState(false);
  const [showTicketForm, setShowTicketForm] = useState(false);
  const [gates, setGates] = useState<PendingGate[]>([]);
  const [findings, setFindings] = useState<WatchFinding[]>([]);
  const [sentGateIds, setSentGateIds] = useState<Set<string>>(new Set());
  const [orgs, setOrgs] = useState<OrgRow[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string>("");
  const snap = useCompanySnapshot();

  useEffect(() => {
    fetchMe().then(setMe).catch(() => setMe(null));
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

  return (
    <div className="flex h-screen w-screen flex-col">
      {/* hàng điều khiển — trái: brand + filter + badge; phải: org + hành động.
          z-10 + overflow-hidden nhóm trái: chip tràn (viewport hẹp) bị cắt trong
          biên nhóm trái, không vẽ đè dropdown org bên phải (bug EPIC-UI-BUGS) */}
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
          <button onClick={() => setView(view === "map" ? "settings" : "map")} className="bbgo-chip">
            {t(view === "map" ? msgs.settings : msgs.backToMap)}
          </button>
          <button onClick={() => setView("chat")} className="bbgo-chip" data-testid="chat-nav-btn">
            {t(msgs.chat)}
          </button>
          {view === "chat" && (
            <button onClick={() => setView("map")} className="bbgo-chip">
              {t(msgs.backToMap)}
            </button>
          )}
          <button onClick={() => logout().then(() => setMe(null))} className="bbgo-chip">
            {t(msgs.logout)}
          </button>
        </div>
      </div>

      {showMyTasks && <MyTasksDrawer onClose={() => setShowMyTasks(false)} orgId={activeOrg?.id} />}
      {showTicketForm && activeOrg && (
        <TicketForm org={activeOrg} onClose={() => setShowTicketForm(false)} />
      )}

      {view === "chat" ? (
        <div className="min-h-0 flex-1 overflow-hidden px-4 pb-4">
          <ChatRooms />
        </div>
      ) : view === "settings" ? (
        <div className="min-h-0 flex-1 overflow-auto">
          <Settings me={me} />
        </div>
      ) : (
      /* map + panel bot: hai vùng nằm cạnh nhau, không chồng lấn */
      <div className="flex min-h-0 flex-1">
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          {/* (tk_9dee3b2bac) gates chuyển vào panel chat theo bot — chỉ findings
              + gate chưa gán bot mới còn ở đây (fallback) */}
          <SeatsRoster orgId={activeOrg?.id ?? null} />
          <GatesBar gates={scopedGates.filter((g) => !g.botId)}
                    sentIds={sentGateIds} findings={scopedFindings}
                    unassigned
                    onSelectBot={selectId} onResolve={handleResolveGate} />
          <div className="relative min-h-0 flex-1">
            {data && (
              <CompanyMap snapshot={data} filter={filter} selectedId={selectedId} onSelect={selectId}
                          onOpenSettings={() => setView("settings")} gateCounts={gateCounts} />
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
