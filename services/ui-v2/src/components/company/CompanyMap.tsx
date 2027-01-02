// Các chữ trong file này là label dữ liệu (trạng thái/tên bot vẽ trong SVG)
// hoặc đã qua t(); copy người dùng thật đi qua defineMessages ở dưới.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { memo, useEffect, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { SessionGhosts } from "@/components/company/SessionGhosts";
import type { BotBubble, BotStatus, CompanyMapData } from "@/lib/companyTypes";
import { BotSettingsModal } from "@/components/company/BotSettingsModal";
import { BotDetail } from "@/components/company/BotDetail";

/**
 * Bản đồ BUBBLE = BOT (B chốt 2026-12-22: chỉ show bot, mỗi session orca 1
 * bubble) — cầu kính crypto-bubbles: to nhỏ theo weight (working + hoạt động),
 * pack khít viewport, trôi physics nhẹ, hover phồng, click mở chat panel.
 * Kind phân biệt: 💬 chat (nhắn được) vs ⌘ terminal (chỉ xem).
 * Pan/zoom world + menu chuột phải render NGOÀI world (transform → fixed lệch).
 */

const STATUS: Record<BotStatus, { fill: string; glow: string }> = {
  working: { fill: "#4ade80", glow: "rgba(74, 222, 128, 0.55)" },
  blocked: { fill: "#fb7185", glow: "rgba(251, 113, 133, 0.55)" },
  waiting: { fill: "#fbbf24", glow: "rgba(251, 191, 36, 0.55)" },
  done: { fill: "#22d3ee", glow: "rgba(34, 211, 238, 0.5)" },
  idle: { fill: "#94a3b8", glow: "rgba(148, 163, 184, 0.4)" },
};

const msgs = defineMessages({
  ctxSettings: { id: "shell.map.ctx-settings", defaultMessage: "Cài đặt chung", description: "Menu chuột phải nền: mở cài đặt" },
  ctxBotSettings: { id: "shell.map.ctx-bot-settings", defaultMessage: "Cài đặt bot", description: "Menu chuột phải bubble: cài đặt bot này" },
  ctxBotDetail: { id: "shell.map.ctx-bot-detail", defaultMessage: "Chi tiết bot", description: "Menu chuột phải bubble: tasks/lịch sử bot này" },
  ctxShowAll: { id: "shell.map.ctx-show-all", defaultMessage: "Hiện lại các đảo đã ẩn", description: "Menu chuột phải: hiện lại đảo" },
  empty: { id: "shell.map.empty", defaultMessage: "Chưa có digital worker nào", description: "Empty state khi orca không có bot" },
  emptyHint: { id: "shell.map.empty-hint", defaultMessage: "Khởi động Orca ở máy cục bộ để xem agent theo thời gian thực, hoặc theo dõi công việc trên Ticket Board.", description: "Gợi ý empty state" }, // naming-ignore: tên field/key của orca // lint-copy-jargon-ignore: agent = tên tính năng orca
  emptyTickets: { id: "shell.map.empty-tickets", defaultMessage: "Mở Ticket Board", description: "Nút mở Ticket Board từ trạng thái trống của bản đồ" },
  idleLabel: { id: "shell.map.idle", defaultMessage: "CHƯA NỐI", description: "Nhãn bot chưa có binding orca" },
  repoLabel: { id: "shell.map.repo-label", defaultMessage: "repo", description: "Nhãn phụ bubble: repo/workspace" },
  quickChat: { id: "shell.map.quick-chat", defaultMessage: "Chat", description: "Nút mở nhanh chat từ bubble bot" },
  quickTask: { id: "shell.map.quick-task", defaultMessage: "+ Task", description: "Nút giao nhanh task từ bubble bot" },
  quickGate: { id: "shell.map.quick-gate", defaultMessage: "Gate", description: "Nút mở nhanh gate chờ duyệt từ bubble bot" },
  drainingLabel: { id: "shell.map.draining", defaultMessage: "DRAINING", description: "Nhãn bot đang tạm ngưng nhận task mới" },
  standbyLabel: { id: "shell.map.standby", defaultMessage: "STANDBY", description: "Nhãn bot đang ở trạng thái chờ khởi chạy phiên" },
});

const BUBBLE_GAP = 26;

function hashStr(s: string): number {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) | 0;
  return Math.abs(h);
}

/**
 * WEIGHTED PACKING: bubble TO NHỎ KHÁC NHAU — bot working + hoạt động gần
 * nhất to hơn. Pack khít: to nhất vào tâm, bubble sau bám sát bubble đã xếp
 * (20°/ứng viên, chọn chỗ gần tâm nhất). Scale cluster vừa viewport.
 */
function layoutBubbles(
  bots: BotBubble[],
  vw: number,
  vh: number,
  gateCounts: Record<string, number> = {},
): Record<string, { x: number; y: number; size: number }> {
  if (bots.length === 0 || vw <= 0 || vh <= 0) return {};
  const weight = (b: BotBubble): number => {
    const hot = b.status === "working" ? 1.6 : 0;
    // khối lượng việc trong ngày: đổi status + tin gửi/nhận → bubble to hơn
    const work = b.work ? b.work.changes + b.work.chats + b.work.replies : 0;
    // gate chờ duyệt: bot kẹt cần owner nổi lên trước
    const gate = Math.min(gateCounts[b.id] ?? 0, 3) * 0.8;
    return (
      1 + (b.status === "idle" ? -0.2 : 0.4) + hot + gate +
      Math.min((b.since ?? 0) / 3.6e6, 1.2) + Math.min(work / 20, 1.4)
    );
  };
  const raw = bots.map((b) => Math.min(420, Math.max(160, 190 * weight(b) ** 0.55)));
  const order = bots.map((_, i) => i).sort((a, b) => raw[b] - raw[a]);

  const areaSum = order.reduce((s, i) => s + Math.PI * (raw[i] / 2) ** 2, 0);
  const clusterR = Math.sqrt(areaSum / 0.72 / Math.PI);
  const targetR = (Math.min(vw, vh) / 2) * 0.95;
  const k = Math.min(targetR / clusterR, 2.2);
  const sizes = order.map((i) => raw[i] * k);

  const placed: { x: number; y: number; r: number }[] = [];
  const pos: Record<string, { x: number; y: number; size: number }> = {};
  const inView = (x: number, y: number, r: number): boolean =>
    Math.abs(x) <= vw / 2 - r * 0.6 && Math.abs(y) <= vh / 2 - r * 0.6;
  const noHit = (x: number, y: number, r: number): boolean =>
    placed.every((p) => Math.hypot(x - p.x, y - p.y) >= p.r + r + BUBBLE_GAP);

  order.forEach((botIdx, seq) => {
    const r = sizes[seq] / 2;
    const id = bots[botIdx].id;
    if (seq === 0) {
      placed.push({ x: 0, y: 0, r });
      pos[id] = { x: 0, y: 0, size: sizes[seq] };
      return;
    }
    let best: { x: number; y: number } | null = null;
    let bestDist = Infinity;
    for (const p of placed) {
      for (let a = 0; a < 360; a += 20) {
        const ang = (a * Math.PI) / 180 + ((hashStr(id + a) % 9) - 4) * 0.01;
        const cx = p.x + Math.cos(ang) * (p.r + r + BUBBLE_GAP);
        const cy = p.y + Math.sin(ang) * (p.r + r + BUBBLE_GAP);
        const d = Math.hypot(cx, cy);
        if (d < bestDist && inView(cx, cy, r) && noHit(cx, cy, r)) {
          best = { x: cx, y: cy };
          bestDist = d;
        }
      }
    }
    const at = best ?? { x: 0, y: 0 };
    placed.push({ x: at.x, y: at.y, r });
    pos[id] = { x: at.x, y: at.y, size: sizes[seq] };
  });
  return pos;
}

/** Card bot trong bubble: 1 bot / bubble. */
function BotCard({ bot, selected, glowId, onSelect }: {
  bot: BotBubble;
  selected: boolean;
  glowId: string;
  onSelect: (id: string | null) => void;
}) {
  const s = STATUS[bot.status] ?? STATUS.idle; // orca có thể trả state ngoài enum (failed/interrupted) — fallback idle
  const unbound = bot.bound === false;
  const w = 96;
  const h = 104;
  return (
    <g
      transform={`translate(${(220 - w) / 2}, 10)`}
      onClick={(e) => {
        e.stopPropagation();
        onSelect(selected ? null : bot.id);
      }}
      className={`bbgo-node ${selected ? "is-selected" : ""} st-${bot.status}`}
      data-bot={bot.id}
    >
      <rect width={w} height={h} rx="14" fill="rgba(255,255,255,0.045)"
            stroke={selected ? s.fill : "rgba(255,255,255,0.14)"} strokeWidth={selected ? 1.8 : 1} />
      <rect width={w} height={h} rx="14" fill="none" stroke={s.fill} strokeOpacity={selected ? 0.9 : 0.35}
            filter={`url(#glow-${glowId})`} />
      <rect x={w / 2 - 21} y="10" width="42" height="42" rx="12"
            fill="rgba(255,255,255,0.06)" stroke={s.fill} strokeOpacity="0.55" />
      <text x={w / 2} y="40" textAnchor="middle" fontSize="22">
        {bot.kind === "terminal" ? "⌘" : "🧑‍💻"}
      </text>
      <rect x="12" y="56" width={w - 24} height="18" rx="9" fill={s.fill} fillOpacity="0.18"
            stroke={s.fill} strokeOpacity="0.8" filter={`url(#glow-${glowId})`} />
      <circle cx="21" cy="65" r="3" fill={s.fill} />
      <text x={w / 2 + 4} y="69" textAnchor="middle" fontSize="9.5" fontWeight="800" fill={s.fill}>
        {unbound ? t(msgs.idleLabel) : bot.status.toUpperCase()}
      </text>
      <text x={w / 2} y="90" textAnchor="middle" fontSize="11.5" fontWeight="600" fill="#e5e7eb">
        {bot.kind === "terminal" ? "terminal" : "chat"}
      </text>
    </g>
  );
}

/** Bubble = bot (memo — poll không re-render). */ const Bubble = memo(function Bubble({ bot, accent, size, selected, gates, onSelect, onQuickTask }: {
  bot: BotBubble;
  accent: string;
  size: number;
  selected: boolean;
  gates: number;
  onSelect: (id: string | null) => void;
  onQuickTask?: (botId: string) => void;
}) {
  return (
    <section
      className={`bbgo-team-box st-${bot.status} ${selected ? "is-selected" : ""}`}
      data-bot-bubble={bot.id}
      style={{ "--team-accent": accent, width: size, height: size } as React.CSSProperties}
    >
      {gates > 0 && (
        <span className="bbgo-gate-badge" data-testid={`gate-badge-${bot.id}`}>{gates}</span>
      )}
      <h3 className="bbgo-title bbgo-team-title" title={bot.name}>
        {bot.kind === "terminal" ? "⌘" : "💬"} {bot.name}
      </h3>
      {(bot.role || bot.draining || bot.standby) && (
        <div className="flex flex-wrap items-center justify-center gap-1 text-[9px] font-bold uppercase tracking-wider">
          {bot.role && (
            <span className="bbgo-chip py-0 px-1.5 text-[9px]" data-testid={`bot-role-${bot.id}`}>
              {bot.role}
            </span>
          )}
          {bot.draining && (
            <span className="bbgo-chip bbgo-chip-degraded py-0 px-1.5 text-[9px]" data-testid={`bot-draining-${bot.id}`}>
              {t(msgs.drainingLabel)}
            </span>
          )}
          {bot.standby && !bot.draining && (
            <span className="bbgo-chip bbgo-chip-mock py-0 px-1.5 text-[9px]" data-testid={`bot-standby-${bot.id}`}>
              {t(msgs.standbyLabel)}
            </span>
          )}
        </div>
      )}
      {bot.repo && <p className="bbgo-repo-url">{bot.repo}</p>}
      {bot.activeTask && (
        <p className="bbgo-bubble-active-task" data-testid={`active-task-${bot.id}`} title={bot.activeTask.title}>
          ▸ {bot.activeTask.title}
        </p>
      )}
      <SessionGhosts bot={bot} />
      {bot.taskCounts && (bot.taskCounts.active > 0 || bot.taskCounts.queued > 0) && (
        <span className="bbgo-task-count-pill tabular-nums" data-testid={`task-count-${bot.id}`}>
          {bot.taskCounts.active}⚡ · {bot.taskCounts.queued}⏳
        </span>
      )}
      <div
        className="bbgo-bubble-actions"
        data-testid={`bubble-actions-${bot.id}`}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          className="bbgo-bubble-action-btn"
          onClick={() => onSelect(bot.id)}
          data-testid={`quick-chat-${bot.id}`}
        >
          {t(msgs.quickChat)}
        </button>
        {bot.kind !== "terminal" && onQuickTask && (
          <button
            type="button"
            className="bbgo-bubble-action-btn is-accent"
            onClick={() => onQuickTask(bot.id)}
            data-testid={`quick-task-${bot.id}`}
          >
            {t(msgs.quickTask)}
          </button>
        )}
        {gates > 0 && (
          <button
            type="button"
            className="bbgo-bubble-action-btn is-gate"
            onClick={() => onSelect(bot.id)}
            data-testid={`quick-gate-${bot.id}`}
          >
            {t(msgs.quickGate)} ({gates})
          </button>
        )}
      </div>
      <div className="bbgo-card-slot">
        <svg viewBox="0 0 220 126" className="bbgo-team-svg" preserveAspectRatio="xMidYMid meet"
             role="group" aria-label={`bot-${bot.id}`}>
        <defs>
          <filter id={`glow-${bot.id}`} x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="2.6" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <BotCard bot={bot} selected={selected} glowId={bot.id} onSelect={onSelect} />
        </svg>
      </div>
    </section>
  );
}, (a, b) =>
  a.size === b.size && a.accent === b.accent && a.selected === b.selected &&
  a.gates === b.gates && a.bot.id === b.bot.id && a.bot.name === b.bot.name &&
  a.bot.repo === b.bot.repo && a.bot.status === b.bot.status &&
  a.bot.role === b.bot.role && a.bot.draining === b.bot.draining && a.bot.standby === b.bot.standby &&
  a.bot.activeTask?.taskId === b.bot.activeTask?.taskId &&
  a.bot.activeTask?.title === b.bot.activeTask?.title &&
  a.bot.activeTask?.status === b.bot.activeTask?.status &&
  a.bot.taskCounts?.active === b.bot.taskCounts?.active &&
  a.bot.taskCounts?.queued === b.bot.taskCounts?.queued &&
  a.onQuickTask === b.onQuickTask &&
  (a.bot.sessions?.length ?? 0) === (b.bot.sessions?.length ?? 0));

const Z_MIN = 0.5;
const Z_MAX = 2.5;
// HUB = tâm world canvas (transform-origin 0 0) — mọi toạ độ bubble quanh tâm
const WORLD_W = 2400;
const WORLD_H = 1700;
const HUB = { x: WORLD_W / 2, y: WORLD_H / 2 };
const ACCENTS = ["#22d3ee", "#a78bfa", "#f472b6", "#fbbf24", "#4ade80"];

/**
 * Fullscreen world: pan = kéo nền biển, zoom wheel, bubble kéo riêng (physics
 * ghi transform thẳng DOM — không setState 60fps).
 */
export function CompanyMap({
  snapshot,
  filter,
  selectedId,
  onSelect,
  onQuickTask,
  onOpenSettings,
  onOpenTickets,
  gateCounts = {},
}: {
  snapshot: CompanyMapData;
  filter: string;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
  onQuickTask?: (botId: string) => void;
  onOpenSettings: () => void;
  onOpenTickets?: () => void;
  gateCounts?: Record<string, number>;
}) {
  const [view, setView] = useState({ x: 0, y: 0, z: 1 });
  const [dragging, setDragging] = useState(false);
  const [ctx, setCtx] = useState<{ x: number; y: number } | null>(null);
  const [ctxBot, setCtxBot] = useState<string | null>(null);
  const [modalBot, setModalBot] = useState<string | null>(null);
  const [detailBot, setDetailBot] = useState<string | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [bubbleDragging, setBubbleDragging] = useState<string | null>(null);
  const [wheelZooming, setWheelZooming] = useState(false);
  const drag = useRef<{ px: number; py: number; vx: number; vy: number; moved: boolean } | null>(null);
  const bubbleDrag = useRef<{ id: string; px: number; py: number; ox: number; oy: number; lx: number; ly: number; lt: number } | null>(null);
  const worldRef = useRef<HTMLDivElement>(null);
  const userPannedRef = useRef(false);
  const wheelTimerRef = useRef<number | null>(null);

  const bots = snapshot.bots;
  const botKey = bots.map((b) => b.id).join("|");

  // ── physics: drift + separation + containment viewport, GHI DOM THẲNG ──
  type Phys = { x: number; y: number; vx: number; vy: number; r: number; ax: number; ay: number };
  const physRef = useRef<Map<string, Phys>>(new Map());
  const draggingRef = useRef<string | null>(null);
  const bubbleRefs = useRef<Map<string, HTMLElement>>(new Map());
  const rootSizeRef = useRef<{ w: number; h: number }>({ w: 0, h: 0 });
  const viewRef = useRef(view);
  useEffect(() => {
    viewRef.current = view;
  }, [view]);

  const [layout, setLayout] = useState<Record<string, { x: number; y: number; size: number }>>({});
  useEffect(() => {
    const root = worldRef.current?.parentElement;
    if (!root) return;
    const relayout = () => {
      const vw = root.clientWidth;
      const vh = root.clientHeight;
      rootSizeRef.current = { w: vw, h: vh };
      setLayout(layoutBubbles(bots, vw, vh, gateCounts));
      if (!drag.current && !userPannedRef.current) {
        setView((v) => ({ ...v, x: vw / 2 - HUB.x * v.z, y: vh / 2 - HUB.y * v.z }));
      }
    };
    relayout();
    // ResizeObserver: panel mở/đóng làm root co giãn → xếp lại ngay + căn giữa êm
    // jsdom không có ResizeObserver — guard để test chạy được
    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(relayout);
      ro.observe(root);
      return () => ro.disconnect();
    }
    return () => undefined;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [botKey]);

  // Căn giữa ban đầu & khi viewport đổi kích thước
  useEffect(() => {
    const root = worldRef.current?.parentElement;
    if (!root) return;
    const fit = () => {
      userPannedRef.current = false;
      setView({ x: root.clientWidth / 2 - HUB.x, y: root.clientHeight / 2 - HUB.y, z: 1 });
    };
    fit();
    window.addEventListener("resize", fit);
    return () => {
      window.removeEventListener("resize", fit);
      if (wheelTimerRef.current !== null) window.clearTimeout(wheelTimerRef.current);
    };
  }, []);

  useEffect(() => {
    const map = physRef.current;
    Object.entries(layout).forEach(([id, l]) => {
      const e = map.get(id);
      if (e) {
        e.r = l.size / 2;
        e.ax = l.x;
        e.ay = l.y;
      } else {
        // Bắt đầu hơi co vào tâm rồi nở ra vị trí đích để tạo entrance mượt
        map.set(id, {
          x: l.x * 0.68,
          y: l.y * 0.68,
          vx: 0,
          vy: 0,
          r: l.size / 2,
          ax: l.x,
          ay: l.y,
        });
      }
    });
    for (const id of [...map.keys()]) {
      if (!layout[id]) map.delete(id);
    }
    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      const es = [...map.values()];
      for (const e of es) {
        e.vx += (Math.random() - 0.5) * 14 * dt;
        e.vy += (Math.random() - 0.5) * 14 * dt;
        e.vx += (e.ax - e.x) * 2.1 * dt;
        e.vy += (e.ay - e.y) * 2.1 * dt;
        const damp = Math.exp(-1.9 * dt);
        e.vx *= damp;
        e.vy *= damp;
      }
      const { w: vw, h: vh } = rootSizeRef.current;
      const z = viewRef.current.z || 1;
      const limX = Math.max((vw * 0.47) / z, 160);
      const limY = Math.max((vh * 0.47) / z, 160);
      for (const e of es) {
        if (Math.abs(e.x) > limX - e.r) {
          const lim = limX - e.r;
          e.vx += ((lim * Math.sign(e.x || 1)) - e.x) * 5 * dt;
          if (Math.abs(e.x) > lim) e.x = lim * Math.sign(e.x);
        }
        if (Math.abs(e.y) > limY - e.r) {
          const lim = limY - e.r;
          e.vy += ((lim * Math.sign(e.y || 1)) - e.y) * 5 * dt;
          if (Math.abs(e.y) > lim) e.y = lim * Math.sign(e.y);
        }
      }
      for (let i = 0; i < es.length; i++) {
        for (let j = i + 1; j < es.length; j++) {
          const a = es[i];
          const b = es[j];
          const dx = b.x - a.x;
          const dy = b.y - a.y;
          const dist = Math.hypot(dx, dy) || 1;
          const min = a.r + b.r + BUBBLE_GAP;
          if (dist < min) {
            const push = ((min - dist) / dist) * Math.min(dt * 8, 0.6);
            a.x -= dx * push;
            a.y -= dy * push;
            b.x += dx * push;
            b.y += dy * push;
          }
        }
      }
      map.forEach((e, id) => {
        if (draggingRef.current !== id) {
          e.x += e.vx * dt;
          e.y += e.vy * dt;
        }
        const el = bubbleRefs.current.get(id);
        if (el) el.style.transform = `translate(${e.x}px, ${e.y}px)`;
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [layout]);

  // Esc đóng context menu
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setCtx(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function onPointerDown(e: React.PointerEvent) {
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { px: e.clientX, py: e.clientY, vx: view.x, vy: view.y, moved: false };
    setDragging(true);
  }
  function onPointerMove(e: React.PointerEvent) {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.px;
    const dy = e.clientY - d.py;
    if (Math.abs(dx) + Math.abs(dy) > 4) {
      d.moved = true;
      userPannedRef.current = true;
    }
    setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
  }
  function onPointerUp() {
    const d = drag.current;
    drag.current = null;
    setDragging(false);
    if (d && !d.moved) {
      setCtx(null);
      onSelect(null);
    }
  }
  function onWheel(e: React.WheelEvent) {
    userPannedRef.current = true;
    setWheelZooming(true);
    if (wheelTimerRef.current !== null) window.clearTimeout(wheelTimerRef.current);
    wheelTimerRef.current = window.setTimeout(() => {
      setWheelZooming(false);
      wheelTimerRef.current = null;
    }, 160);
    const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
    setView((v) => {
      const z = Math.min(Z_MAX, Math.max(Z_MIN, v.z * factor));
      const rect = worldRef.current?.getBoundingClientRect();
      if (!rect) return { ...v, z };
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;
      const k = z / v.z;
      return { z, x: cx - (cx - v.x) * k, y: cy - (cy - v.y) * k };
    });
  }

  return (
    <div
      aria-label="company-map"
      className={`bbgo-root bbgo-stage-enter absolute inset-0 cursor-grab touch-none overflow-hidden active:cursor-grabbing ${dragging ? "is-dragging" : ""}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onWheel={onWheel}
      onContextMenu={(e) => {
        e.preventDefault();
        setCtxBot(null);
        setCtx({ x: e.clientX, y: e.clientY });
      }}
    >
      <div
        ref={worldRef}
        className={`bbgo-world ${dragging || wheelZooming ? "is-world-dragging" : ""}`}
        style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.z})`,
                 transformOrigin: "0 0" }}
      >
        {hidden.size > 0 && (
          <button onClick={() => setHidden(new Set())}
                  className="bbgo-chip bbgo-show-all"
                  style={{ left: HUB.x, top: 24 - HUB.y }}>
            {t(msgs.ctxShowAll)} ({hidden.size})
          </button>
        )}
        {bots.length === 0 ? (
          <div className="bbgo-empty" style={{ left: HUB.x, top: HUB.y }}>
            <div className="bbgo-empty-icon" aria-hidden>🫧</div>
            <p className="bbgo-empty-title">{t(msgs.empty)}</p>
            <p className="bbgo-empty-hint">{t(msgs.emptyHint)}</p>
            <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
              {onOpenTickets && (
                <button type="button" onClick={onOpenTickets} className="bbgo-chip is-active">
                  {t(msgs.emptyTickets)}
                </button>
              )}
              <button type="button" onClick={onOpenSettings} className="bbgo-chip bbgo-empty-cta">
                {t(msgs.ctxSettings)}
              </button>
            </div>
          </div>
        ) : (
          <>
            {bots.map((b, i) => {
              if (hidden.has(b.id)) return null;
              const base = layout[b.id] ?? { x: 0, y: 0, size: 260 };
              const accent = ACCENTS[i % ACCENTS.length];
              const dimmed = filter !== "all" && b.status !== filter;
              const dur = 8 + (hashStr(b.id) % 50) / 10;
              const delay = -((hashStr(b.name) % 90) / 10);
              return (
                <div
                  key={b.id}
                  ref={(el) => {
                    if (el) bubbleRefs.current.set(b.id, el);
                    else bubbleRefs.current.delete(b.id);
                  }}
                  className={`bbgo-island bbgo-island-enter ${dimmed ? "is-filtered" : ""} ${bubbleDragging === b.id ? "is-being-dragged" : ""}`}
                  style={{ left: HUB.x, top: HUB.y,
                           transform: `translate(${base.x}px, ${base.y}px)`,
                           "--team-accent": accent,
                           "--bubble-size": `${base.size}px`,
                           "--drift-dur": `${dur}s`,
                           "--drift-delay": `${delay}s`,
                           "--enter-delay": `${Math.min(i, 12) * 38}ms` } as React.CSSProperties}
                  onContextMenu={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setCtxBot(b.id);
                    setCtx({ x: e.clientX, y: e.clientY });
                  }}
                  onPointerDown={(e) => {
                    if (dimmed) return;
                    e.stopPropagation();
                    bubbleDrag.current = {
                      id: b.id, px: e.clientX, py: e.clientY,
                      ox: physRef.current.get(b.id)?.x ?? base.x,
                      oy: physRef.current.get(b.id)?.y ?? base.y,
                      lx: e.clientX, ly: e.clientY, lt: performance.now(),
                    };
                    draggingRef.current = b.id;
                  }}
                  onPointerMove={(e) => {
                    const d = bubbleDrag.current;
                    if (!d || d.id !== b.id) return;
                    if (Math.hypot(e.clientX - d.px, e.clientY - d.py) <= 6) return;
                    if (!bubbleDragging) {
                      (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
                      setBubbleDragging(b.id);
                    }
                    const pe = physRef.current.get(b.id);
                    if (!pe) return;
                    pe.x = d.ox + (e.clientX - d.px);
                    pe.y = d.oy + (e.clientY - d.py);
                    const now = performance.now();
                    const dt = Math.max((now - d.lt) / 1000, 0.008);
                    pe.vx = ((e.clientX - d.lx) / dt) * 0.4;
                    pe.vy = ((e.clientY - d.ly) / dt) * 0.4;
                    d.lx = e.clientX;
                    d.ly = e.clientY;
                    d.lt = now;
                  }}
                  onPointerUp={() => {
                    bubbleDrag.current = null;
                    draggingRef.current = null;
                    setBubbleDragging(null);
                  }}
                  // click nền bubble (title/mép, không phải card) → chọn session mới nhất
                  onClick={(e) => {
                    if ((e.target as HTMLElement).closest("[data-bot]")) return;
                    onSelect(selectedId === b.id ? null : b.id);
                  }}
                >
                  <Bubble bot={b} accent={accent} size={base.size}
                          selected={selectedId === b.id} gates={gateCounts[b.id] ?? 0}
                          onSelect={onSelect} onQuickTask={onQuickTask} />
                </div>
              );
            })}
          </>
        )}
      </div>

      {modalBot && (
        <BotSettingsModal botId={modalBot} bot={bots.find((b) => b.id === modalBot) ?? null}
                          onClose={() => setModalBot(null)} />
      )}

      {detailBot && (
        <BotDetail botId={detailBot} bot={bots.find((b) => b.id === detailBot) ?? null}
                   onClose={() => setDetailBot(null)} />
      )}

      {ctx && (
        <div className="bbgo-ctx-menu" style={{ left: ctx.x, top: ctx.y }} role="menu"
             onPointerDown={(e) => e.stopPropagation()}
             onClick={(e) => e.stopPropagation()}>
          <div className="bbgo-ctx-title">{ctxBot ? (bots.find((b) => b.id === ctxBot)?.name ?? "Wakii") : "Wakii"}</div>
          {ctxBot && (
            <button role="menuitem" className="bbgo-ctx-item"
                    onClick={() => { setDetailBot(ctxBot); setCtx(null); }}>
              {t(msgs.ctxBotDetail)}
            </button>
          )}
          {ctxBot && (
            <button role="menuitem" className="bbgo-ctx-item"
                    onClick={() => { setModalBot(ctxBot); setCtx(null); }}>
              {t(msgs.ctxBotSettings)}
            </button>
          )}
          {!ctxBot && (
            <button role="menuitem" className="bbgo-ctx-item"
                    onClick={() => { setCtx(null); onOpenSettings(); }}>
              {t(msgs.ctxSettings)}
            </button>
          )}
          {hidden.size > 0 && (
            <button role="menuitem" className="bbgo-ctx-item"
                    onClick={() => { setHidden(new Set()); setCtx(null); }}>
              {t(msgs.ctxShowAll)} ({hidden.size})
            </button>
          )}
        </div>
      )}
    </div>
  );
}
