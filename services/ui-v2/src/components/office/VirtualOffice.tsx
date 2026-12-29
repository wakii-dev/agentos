/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { BotBubble, MapSource } from "@/lib/companyTypes";
import {
  VirtualOfficeController,
  type CameraPresetId,
  type EmployeeInfo,
  type LightingMoodId,
} from "./officeScene";
import { BOT_PERSONALITIES } from "./personalities";

const navMsgs = defineMessages({
  map: { id: "shell.office.nav-map", defaultMessage: "Bản đồ", description: "Nút chuyển sang Bản đồ từ thanh nổi Văn phòng 3D" },
  desk: { id: "shell.office.nav-desk", defaultMessage: "Bàn Dev", description: "Nút chuyển sang Bàn làm việc Dev từ thanh nổi Văn phòng 3D" },
  tickets: { id: "shell.office.nav-tickets", defaultMessage: "Tickets", description: "Nút chuyển sang Ticket Board từ thanh nổi Văn phòng 3D" },
  analytics: { id: "shell.office.nav-analytics", defaultMessage: "Analytics", description: "Nút mở bảng thống kê Analytics từ thanh nổi Văn phòng 3D" },
  selfHeal: { id: "shell.office.nav-self-heal", defaultMessage: "Self-Heal", description: "Nút mở bảng tự phục hồi Watchdog từ thanh nổi Văn phòng 3D" },
  bots: { id: "shell.office.nav-bots", defaultMessage: "Bots", description: "Nút mở danh sách nhanh Bot từ thanh nổi Văn phòng 3D" },
  settings: { id: "shell.office.nav-settings", defaultMessage: "Cài đặt", description: "Nút mở Cài đặt từ thanh nổi Văn phòng 3D" },
  inbox: { id: "shell.office.nav-inbox", defaultMessage: "Cảnh báo", description: "Nút mở hộp cảnh báo từ thanh nổi Văn phòng 3D" },
  muteSound: { id: "shell.office.nav-mute", defaultMessage: "Tắt âm", description: "Tắt chuông cảnh báo từ thanh nổi Văn phòng 3D" },
  unmuteSound: { id: "shell.office.nav-unmute", defaultMessage: "Bật âm", description: "Bật chuông cảnh báo từ thanh nổi Văn phòng 3D" },
  showBar: { id: "shell.office.nav-show-bar", defaultMessage: "Thanh trên", description: "Nút bật thanh điều hướng trên cùng" },
  hideBar: { id: "shell.office.nav-hide-bar", defaultMessage: "Ẩn thanh trên", description: "Nút ẩn thanh điều hướng trên cùng" },
  cmdk: { id: "shell.office.nav-cmdk", defaultMessage: "Tìm nhanh", description: "Nút mở bảng lệnh Ctrl+K từ thanh nổi Văn phòng 3D" },
});

interface VirtualOfficeProps {
  bots: BotBubble[];
  source?: MapSource;
  selectedBotId?: string | null;
  gateCounts?: Record<string, number>;
  selfHealCount?: number;
  unreadAlertsCount?: number;
  soundMuted?: boolean;
  topBarVisible?: boolean;
  onToggleTopBar?: () => void;
  onNavigateView?: (view: "desk" | "map" | "tickets" | "analytics" | "settings") => void;
  onOpenSelfHeal?: () => void;
  onOpenInbox?: () => void;
  onToggleSound?: () => void;
  onOpenCommandPalette?: () => void;
  onOpenChat: (botId: string) => void;
  onCloseChat?: () => void;
  onOpenSettings: () => void;
}

const CAMERA_PRESETS: Array<{ id: CameraPresetId; label: string; keycap: string }> = [
  { id: "overview", label: "Toàn cảnh", keycap: "1" },
  { id: "dev", label: "Khu Dev", keycap: "2" },
  { id: "ai", label: "Khu AI", keycap: "3" },
  { id: "meeting", label: "Phòng họp", keycap: "4" },
  { id: "cafe", label: "Quầy café", keycap: "5" },
  { id: "follow", label: "Theo dõi", keycap: "6" },
];

const MOOD_PRESETS: Array<{ id: LightingMoodId; label: string; keycap: string }> = [
  { id: "day", label: "Ban ngày", keycap: "7" },
  { id: "sunset", label: "Hoàng hôn", keycap: "8" },
  { id: "night", label: "Đêm 24/7", keycap: "9" },
];

const SPEEDS = [0.5, 1, 2] as const;
const NPC_COUNTS = [0, 12, 18, 28] as const;

const SHORTCUT_GROUPS: Array<{
  title: string;
  items: Array<{ keys: string; desc: string }>;
}> = [
  {
    title: "Góc nhìn Camera",
    items: [
      { keys: "1", desc: "Toàn cảnh văn phòng" },
      { keys: "2", desc: "Khu Dev & Backend" },
      { keys: "3", desc: "Khu AI & Data" },
      { keys: "4", desc: "Phòng họp kính" },
      { keys: "5", desc: "Quầy café & Lounge" },
      { keys: "6", desc: "Theo dõi nhân vật đang chọn" },
    ],
  },
  {
    title: "Ánh sáng & Mô phỏng",
    items: [
      { keys: "7 / 8 / 9", desc: "Sáng / Hoàng hôn / Đêm 24/7" },
      { keys: "L", desc: "Chuyển vòng chế độ ánh sáng" },
      { keys: "Space", desc: "Tạm dừng / Chạy tiếp mô phỏng" },
      { keys: "S", desc: "Đổi tốc độ (0.5× → 1× → 2×)" },
      { keys: "N", desc: "Bật / tắt nhãn tên nhân vật" },
    ],
  },
  {
    title: "Nhân vật & Tương tác",
    items: [
      { keys: "[ / ]", desc: "Chọn nhân vật trước / tiếp theo" },
      { keys: "P", desc: "Chọc đồng nghiệp gần bên" },
      { keys: "K", desc: "Đi lấy café" },
      { keys: "W", desc: "Đi lấy nước mát" },
      { keys: "E / V", desc: "Vươn vai / Vẫy tay" },
      { keys: "T", desc: "Đổi tính cách nhân vật đang chọn" },
      { keys: "Enter", desc: "Mở Chat với bot đang chọn" },
    ],
  },
  {
    title: "NPC, Phòng họp & Hệ thống",
    items: [
      { keys: "R / Tab", desc: "Mở / đóng danh sách Đội ngũ" },
      { keys: "Ctrl + P", desc: "Tìm & mở danh sách Bot (1–9 mở chat)" },
      { keys: "C", desc: "Đổi số lượng NPC (0 / 12 / 18 / 28)" },
      { keys: "X", desc: "Random lại đội ngũ NPC & chỗ ngồi" },
      { keys: "A", desc: "Cả phòng họp vỗ tay hoan hô" },
      { keys: "U", desc: "Hiện / ẩn thanh điều hướng trên cùng" },
      { keys: "M / B / G", desc: "Bản đồ / Ticket Board / Cài đặt" },
      { keys: "? / H", desc: "Mở / đóng bảng phím tắt này" },
      { keys: "← / Esc", desc: "Quay lại / Đóng bảng & khung chat" },
    ],
  },
];

function statusBadge(status: string | null): { label: string; dot: string; chip: string } {
  if (status === "working") {
    return {
      label: "Đang làm",
      dot: "bg-emerald-400",
      chip: "border-emerald-400/40 bg-emerald-500/15 text-emerald-300",
    };
  }
  if (status === "waiting") {
    return {
      label: "Chờ phản hồi",
      dot: "bg-amber-400",
      chip: "border-amber-400/40 bg-amber-500/15 text-amber-300",
    };
  }
  if (status === "blocked") {
    return {
      label: "Bị chặn",
      dot: "bg-red-400",
      chip: "border-red-400/40 bg-red-500/15 text-red-300",
    };
  }
  if (status === "done") {
    return {
      label: "Hoàn thành",
      dot: "bg-sky-400",
      chip: "border-sky-400/40 bg-sky-500/15 text-sky-300",
    };
  }
  return {
    label: "Chưa nối",
    dot: "bg-slate-400",
    chip: "border-white/15 bg-slate-500/15 text-slate-300",
  };
}

function npcBadgeStyle(group?: string): { chip: string; dot: string; note: string } {
  if (group === "boss") {
    return {
      chip: "border-amber-400/55 bg-amber-500/20 text-amber-200",
      dot: "bg-amber-400",
      note: "Sếp (Boss) đang điều hành cuộc họp & trình bày tại phòng kính",
    };
  }
  if (group === "hr") {
    return {
      chip: "border-pink-400/50 bg-pink-500/20 text-pink-200",
      dot: "bg-pink-400",
      note: "Nhân sự (HR) đang kết nối đội ngũ quanh khu Café & sảnh chính",
    };
  }
  if (group === "client") {
    return {
      chip: "border-cyan-400/50 bg-cyan-500/20 text-cyan-200",
      dot: "bg-cyan-400",
      note: "Khách hàng VIP đang trao đổi tiến độ & xem demo trong phòng họp",
    };
  }
  if (group === "gardener") {
    return {
      chip: "border-green-400/50 bg-green-500/20 text-green-200",
      dot: "bg-green-400",
      note: "Nhân viên chăm sóc cây đang tưới nước & tỉa lá quanh văn phòng",
    };
  }
  return {
    chip: "border-indigo-400/40 bg-indigo-500/15 text-indigo-200",
    dot: "bg-indigo-400",
    note: "Nhân viên NPC ngẫu nhiên giúp văn phòng thêm sinh động",
  };
}

function normalizeSearch(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d");
}

export function VirtualOffice({
  bots,
  source = "db",
  selectedBotId,
  gateCounts = {},
  selfHealCount = 0,
  unreadAlertsCount = 0,
  soundMuted = false,
  topBarVisible = false,
  onToggleTopBar,
  onNavigateView,
  onOpenSelfHeal,
  onOpenInbox,
  onToggleSound,
  onOpenCommandPalette,
  onOpenChat,
  onCloseChat,
  onOpenSettings,
}: VirtualOfficeProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const controllerRef = useRef<VirtualOfficeController | null>(null);
  const botsRef = useRef<BotBubble[]>(bots);
  const gateCountsRef = useRef<Record<string, number>>(gateCounts);
  const toastTimerRef = useRef<number | null>(null);
  const botSearchRef = useRef<HTMLInputElement | null>(null);

  const [selected, setSelected] = useState<EmployeeInfo | null>(null);
  const [roster, setRoster] = useState<EmployeeInfo[]>([]);
  const [rosterOpen, setRosterOpen] = useState(false);
  const [botListOpen, setBotListOpen] = useState(false);
  const [botQuery, setBotQuery] = useState("");
  const [botCursor, setBotCursor] = useState(0);
  const [helpOpen, setHelpOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const [labelsVisible, setLabelsVisible] = useState(true);
  const [mood, setMood] = useState<LightingMoodId>("day");
  const [paused, setPaused] = useState(false);
  const [speed, setSpeed] = useState<number>(1);
  const [npcCount, setNpcCount] = useState<number>(18);
  const [sceneReady, setSceneReady] = useState(false);
  const [contextLost, setContextLost] = useState(false);

  const filteredBots = useMemo(() => {
    const q = normalizeSearch(botQuery.trim());
    const matched = !q
      ? bots
      : bots.filter((bot) => {
          const hay = normalizeSearch(
            `${bot.name} ${bot.repo} ${bot.kind} ${statusBadge(bot.status).label} ${(gateCounts[bot.id] ?? 0) > 0 ? "can ban gate" : ""}`,
          );
          return hay.includes(q);
        });
    return [...matched].sort((a, b) => (gateCounts[b.id] ?? 0) - (gateCounts[a.id] ?? 0));
  }, [bots, botQuery, gateCounts]);

  useEffect(() => {
    if (!botListOpen) return;
    const raf = requestAnimationFrame(() => {
      botSearchRef.current?.focus();
    });
    return () => cancelAnimationFrame(raf);
  }, [botListOpen]);

  const showToast = useCallback((msg: string, ms = 2200) => {
    setToast(msg);
    if (toastTimerRef.current !== null) {
      window.clearTimeout(toastTimerRef.current);
    }
    toastTimerRef.current = window.setTimeout(() => {
      setToast(null);
      toastTimerRef.current = null;
    }, ms);
  }, []);

  const onOpenChatRef = useRef(onOpenChat);
  useEffect(() => {
    onOpenChatRef.current = onOpenChat;
  }, [onOpenChat]);

  useEffect(() => {
    botsRef.current = bots;
    controllerRef.current?.syncBots(bots);
  }, [bots]);

  useEffect(() => {
    gateCountsRef.current = gateCounts;
    controllerRef.current?.setGateCounts(gateCounts);
  }, [gateCounts]);

  useEffect(() => {
    if (selectedBotId) {
      controllerRef.current?.focusEmployee(selectedBotId, false);
    }
  }, [selectedBotId]);

  useEffect(() => {
    const el = mountRef.current;
    if (!el) return undefined;
    setSceneReady(false);
    setContextLost(false);
    const fallbackReady = window.setTimeout(() => setSceneReady(true), 450);
    const ctrl = new VirtualOfficeController(el, {
      onSelectEmployee: (emp, fromUser) => {
        setSelected(emp);
        if (fromUser && emp && !emp.isNpc) {
          onOpenChatRef.current(emp.botId);
        }
      },
      onRosterChange: (list) => setRoster(list),
      onReady: () => {
        window.clearTimeout(fallbackReady);
        setSceneReady(true);
      },
      onContextLost: (lost) => setContextLost(lost),
    });
    controllerRef.current = ctrl;
    ctrl.syncBots(botsRef.current);
    ctrl.setGateCounts(gateCountsRef.current);
    showToast("Nhấn ? xem phím tắt • Ctrl+P mở list Bot • 1-6 góc nhìn", 4600);

    return () => {
      window.clearTimeout(fallbackReady);
      if (toastTimerRef.current !== null) {
        window.clearTimeout(toastTimerRef.current);
      }
      ctrl.dispose();
      controllerRef.current = null;
    };
  }, [showToast]);

  // Keep latest reactive values accessible inside single keydown listener
  const stateRef = useRef({
    selected,
    selectedBotId,
    roster,
    filteredBots,
    rosterOpen,
    botListOpen,
    botCursor,
    helpOpen,
    labelsVisible,
    mood,
    paused,
    speed,
    npcCount,
  });
  useEffect(() => {
    stateRef.current = {
      selected,
      selectedBotId,
      roster,
      filteredBots,
      rosterOpen,
      botListOpen,
      botCursor,
      helpOpen,
      labelsVisible,
      mood,
      paused,
      speed,
      npcCount,
    };
  }, [
    selected,
    selectedBotId,
    roster,
    filteredBots,
    rosterOpen,
    botListOpen,
    botCursor,
    helpOpen,
    labelsVisible,
    mood,
    paused,
    speed,
    npcCount,
  ]);

  useEffect(() => {
    const triggerEmpAction = (
      kind: "poke" | "coffee" | "water" | "stretch" | "wave",
      actionLabel: string,
      keycap: string,
    ) => {
      const { selected: sel, roster: list } = stateRef.current;
      const isWalkAction = kind === "poke" || kind === "coffee" || kind === "water";
      if (isWalkAction && sel && !sel.isNpc) {
        showToast(`${sel.name} là bot thật — luôn ngồi làm việc tại chỗ`);
        return;
      }
      const npcPool = list.filter((e) => e.isNpc);
      const pool = isWalkAction ? npcPool : list;
      const target =
        sel ??
        pool.find((e) => e.zone.includes("Bàn")) ??
        pool[Math.floor(Math.random() * Math.max(1, pool.length))];
      if (!target) {
        showToast(isWalkAction ? "Chưa có NPC nào để đi lại" : "Chưa có nhân viên nào trong văn phòng");
        return;
      }
      controllerRef.current?.triggerAction(target.id, kind);
      showToast(`${target.name}: ${actionLabel} [${keycap}]`);
    };

    const openBotChatAt = (bot: BotBubble, hintKey?: string) => {
      setBotListOpen(false);
      setBotQuery("");
      controllerRef.current?.focusEmployee(bot.id);
      onOpenChat(bot.id);
      showToast(`Mở chat: ${bot.name}${hintKey ? ` [${hintKey}]` : ""}`);
    };

    const onKey = (e: KeyboardEvent) => {
      // Ctrl+P (or Cmd+P) opens quick bot list anytime, overriding browser print
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "p") {
        e.preventDefault();
        setHelpOpen(false);
        setBotQuery("");
        setBotCursor(0);
        setBotListOpen((prev) => !prev);
        return;
      }

      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const targetEl = e.target as HTMLElement | null;
      if (
        targetEl instanceof HTMLInputElement ||
        targetEl instanceof HTMLTextAreaElement ||
        targetEl instanceof HTMLSelectElement ||
        targetEl?.isContentEditable
      ) {
        return;
      }

      const key = e.key;
      const lower = key.toLowerCase();
      const s = stateRef.current;

      // When Ctrl+P Quick Bot List is open (and input isn't focused), number keys 1-9/0 and arrows pick a bot directly
      if (s.botListOpen) {
        if (key === "Escape" || key === "ArrowLeft") {
          e.preventDefault();
          setBotListOpen(false);
          if (key === "ArrowLeft") showToast("Quay lại [←]");
          return;
        }
        if (/^[0-9]$/.test(key)) {
          e.preventDefault();
          const idx = key === "0" ? 9 : Number(key) - 1;
          const picked = s.filteredBots[idx];
          if (picked) {
            openBotChatAt(picked, key);
          } else {
            showToast(`Không có bot số ${key}`);
          }
          return;
        }
        if (key === "ArrowDown") {
          e.preventDefault();
          if (s.filteredBots.length > 0) setBotCursor((c) => (c + 1) % s.filteredBots.length);
          return;
        }
        if (key === "ArrowUp") {
          e.preventDefault();
          if (s.filteredBots.length > 0) {
            setBotCursor((c) => (c - 1 + s.filteredBots.length) % s.filteredBots.length);
          }
          return;
        }
        if (key === "Enter") {
          e.preventDefault();
          const picked = s.filteredBots[s.botCursor] ?? s.filteredBots[0];
          if (picked) openBotChatAt(picked, "Enter");
          return;
        }
        return;
      }

      // Help modal (? or H or /)
      if (key === "?" || key === "/" || lower === "h") {
        e.preventDefault();
        setHelpOpen((prev) => !prev);
        return;
      }

      if (key === "ArrowLeft") {
        e.preventDefault();
        if (s.helpOpen) {
          setHelpOpen(false);
          showToast("Quay lại [←]");
        } else if (s.rosterOpen) {
          setRosterOpen(false);
          showToast("Quay lại [←]");
        } else if (s.selectedBotId && onCloseChat) {
          onCloseChat();
          showToast("Đóng khung chat [←]");
        } else if (s.selected) {
          controllerRef.current?.clearSelection();
          controllerRef.current?.setPreset("overview");
          showToast("Quay lại toàn cảnh [←]");
        } else {
          controllerRef.current?.setPreset("overview");
          showToast("Quay lại toàn cảnh [←]");
        }
        return;
      }

      if (key === "Escape") {
        if (s.helpOpen) {
          setHelpOpen(false);
        } else if (s.rosterOpen) {
          setRosterOpen(false);
        } else if (s.selected) {
          controllerRef.current?.clearSelection();
        }
        return;
      }

      // Camera presets 1-6
      const camMatch = CAMERA_PRESETS.find((c) => c.keycap === key);
      if (camMatch) {
        controllerRef.current?.setPreset(camMatch.id);
        showToast(`Góc nhìn: ${camMatch.label} [${camMatch.keycap}]`);
        return;
      }

      // Lighting 7-9
      const moodMatch = MOOD_PRESETS.find((m) => m.keycap === key);
      if (moodMatch) {
        setMood(moodMatch.id);
        controllerRef.current?.applyMood(moodMatch.id);
        showToast(`Ánh sáng: ${moodMatch.label} [${moodMatch.keycap}]`);
        return;
      }

      if (lower === "l") {
        const idx = MOOD_PRESETS.findIndex((m) => m.id === s.mood);
        const next = MOOD_PRESETS[(idx + 1) % MOOD_PRESETS.length];
        setMood(next.id);
        controllerRef.current?.applyMood(next.id);
        showToast(`Ánh sáng: ${next.label} [L]`);
        return;
      }

      if (key === " ") {
        e.preventDefault();
        const next = !s.paused;
        setPaused(next);
        controllerRef.current?.setPaused(next);
        showToast(next ? "Đã tạm dừng mô phỏng [Space]" : "Tiếp tục mô phỏng [Space]");
        return;
      }

      if (lower === "s") {
        const idx = SPEEDS.indexOf(s.speed as (typeof SPEEDS)[number]);
        const next = SPEEDS[(idx + 1) % SPEEDS.length];
        setSpeed(next);
        controllerRef.current?.setSpeed(next);
        showToast(`Tốc độ: ${next}× [S]`);
        return;
      }

      if (lower === "n") {
        const next = !s.labelsVisible;
        setLabelsVisible(next);
        controllerRef.current?.setLabelsVisible(next);
        showToast(next ? "Đã bật nhãn tên [N]" : "Đã ẩn nhãn tên [N]");
        return;
      }

      if (key === "Tab" || lower === "r") {
        e.preventDefault();
        setRosterOpen((prev) => !prev);
        return;
      }

      if (lower === "c") {
        const idx = NPC_COUNTS.indexOf(s.npcCount as (typeof NPC_COUNTS)[number]);
        const next = NPC_COUNTS[(idx + 1) % NPC_COUNTS.length];
        setNpcCount(next);
        controllerRef.current?.setNpcCount(next);
        showToast(`Số lượng NPC: ${next} người [C]`);
        return;
      }

      if (lower === "x") {
        if (s.npcCount === 0) {
          setNpcCount(18);
          controllerRef.current?.setNpcCount(18);
          showToast("Đã bật 18 NPC ngẫu nhiên [X]");
        } else {
          controllerRef.current?.randomizeNpcs();
          showToast("Đã random lại toàn bộ NPC & chỗ ngồi [X]");
        }
        return;
      }

      if (lower === "a") {
        controllerRef.current?.sparkMeetingApplause();
        showToast("Phòng họp vỗ tay hoan hô! [A]");
        return;
      }

      if (lower === "p") {
        triggerEmpAction("poke", "Chọc đồng nghiệp", "P");
        return;
      }
      if (lower === "k") {
        triggerEmpAction("coffee", "Đi lấy café", "K");
        return;
      }
      if (lower === "w") {
        triggerEmpAction("water", "Đi lấy nước mát", "W");
        return;
      }
      if (lower === "e") {
        triggerEmpAction("stretch", "Vươn vai thư giãn", "E");
        return;
      }
      if (lower === "v") {
        triggerEmpAction("wave", "Vẫy tay chào", "V");
        return;
      }

      if (lower === "t" && s.selected) {
        const curIdx = BOT_PERSONALITIES.findIndex((p) => p.id === s.selected?.personality.id);
        const nextP = BOT_PERSONALITIES[(curIdx + 1) % BOT_PERSONALITIES.length];
        controllerRef.current?.setBotPersonality(s.selected.id, nextP.id);
        showToast(`Tính cách ${s.selected.name}: ${nextP.name} [T]`);
        return;
      }

      if (key === "[" || key === "]") {
        if (s.roster.length === 0) return;
        const curIdx = s.selected ? s.roster.findIndex((emp) => emp.id === s.selected?.id) : -1;
        const delta = key === "]" ? 1 : -1;
        const nextIdx =
          curIdx === -1
            ? key === "]"
              ? 0
              : s.roster.length - 1
            : (curIdx + delta + s.roster.length) % s.roster.length;
        const nextEmp = s.roster[nextIdx];
        controllerRef.current?.focusEmployee(nextEmp.id);
        showToast(`Đang xem: ${nextEmp.name} [${key}]`);
        return;
      }

      if (key === "Enter" && s.selected && !s.selected.isNpc) {
        onOpenChat(s.selected.botId);
      }
    };

    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCloseChat, onOpenChat, showToast]);

  const workingCount = bots.filter((b) => b.status === "working").length;
  const blockedCount = bots.filter((b) => b.status === "blocked").length;
  const totalBots = bots.length;
  const totalPendingGates = Object.values(gateCounts).reduce((sum, n) => sum + n, 0);
  const sourceLabel = source === "orca" ? "ORCA LIVE" : source === "mock" ? "MOCK" : "DB";

  return (
    <div className="relative h-full w-full overflow-hidden bg-[#111827]" data-testid="virtual-office-view">
      {/* Isolated WebGL canvas mount container (zero permanent control bars) */}
      <div
        ref={mountRef}
        className={`absolute inset-0 transition-opacity duration-500 ease-out ${
          sceneReady && !contextLost ? "opacity-100" : "opacity-0"
        }`}
      />

      {/* Brief auto-fading shortcut confirmation toast */}
      {toast && (
        <div className="office-hud-toast pointer-events-none absolute bottom-14 left-1/2 z-20 -translate-x-1/2 rounded-lg border border-white/15 bg-[#0d1320]/90 px-3.5 py-1.5 text-xs font-medium text-slate-100 shadow-xl backdrop-blur-sm">
          {toast}
        </div>
      )}

      {/* Subtle floating quick-navigation pill (accessible even when top bar is hidden) */}
      <nav
        aria-label="Office quick navigation"
        className="office-nav-pill absolute bottom-3 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1 rounded-full border border-white/12 bg-[#0b1220]/78 px-2 py-1 text-xs text-slate-200 shadow-xl backdrop-blur-md"
        data-testid="office-nav-pill"
      >
        {onNavigateView && (
          <>
            <button
              type="button"
              onClick={() => onNavigateView("desk")}
              className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
              data-testid="office-nav-desk"
            >
              {t(navMsgs.desk)}
            </button>
            <button
              type="button"
              onClick={() => onNavigateView("map")}
              className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
              data-testid="office-nav-map"
            >
              {t(navMsgs.map)} <span className="ml-0.5 font-mono text-[10px] text-slate-400">M</span>
            </button>
            <button
              type="button"
              onClick={() => onNavigateView("tickets")}
              className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
              data-testid="office-nav-tickets"
            >
              {t(navMsgs.tickets)} <span className="ml-0.5 font-mono text-[10px] text-slate-400">B</span>
            </button>
            <button
              type="button"
              onClick={() => onNavigateView("analytics")}
              className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
              data-testid="office-nav-analytics"
            >
              {t(navMsgs.analytics)}
            </button>
          </>
        )}
        <button
          type="button"
          onClick={() => {
            setHelpOpen(false);
            setBotQuery("");
            setBotCursor(0);
            setBotListOpen((prev) => !prev);
          }}
          className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
          data-testid="office-nav-bots"
        >
          {t(navMsgs.bots)}
          {totalPendingGates > 0 && (
            <span className="ml-1.5 inline-flex items-center gap-1 rounded-full bg-rose-500/25 px-1.5 py-0.5 font-mono text-[10px] font-bold text-rose-200">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-rose-400" aria-hidden />
              {totalPendingGates}
            </span>
          )}
        </button>
        {onOpenSelfHeal && (
          <button
            type="button"
            onClick={onOpenSelfHeal}
            className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
            data-testid="office-nav-selfheal"
          >
            {t(navMsgs.selfHeal)}
            {selfHealCount > 0 && (
              <span className="ml-1.5 inline-flex items-center gap-1 rounded-full bg-amber-500/25 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-200">
                {selfHealCount}
              </span>
            )}
          </button>
        )}
        <button
          type="button"
          onClick={onOpenSettings}
          className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
          data-testid="office-nav-settings"
        >
          {t(navMsgs.settings)} <span className="ml-0.5 font-mono text-[10px] text-slate-400">G</span>
        </button>
        {onOpenInbox && (
          <button
            type="button"
            onClick={onOpenInbox}
            className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-slate-200 transition-colors hover:bg-white/10 hover:text-white"
            data-testid="office-nav-inbox"
            title={t(navMsgs.inbox)}
          >
            <span aria-hidden>🔔</span>
            {unreadAlertsCount > 0 && (
              <span className="ml-1 inline-flex min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[10px] font-bold text-white tabular-nums">
                {unreadAlertsCount > 99 ? "99+" : unreadAlertsCount}
              </span>
            )}
          </button>
        )}
        {onToggleSound && (
          <button
            type="button"
            onClick={onToggleSound}
            className={`cursor-pointer rounded-full px-2 py-1 font-medium transition-colors hover:bg-white/10 ${
              soundMuted ? "text-slate-400" : "text-slate-200 hover:text-white"
            }`}
            data-testid="office-nav-sound"
            aria-label={t(soundMuted ? navMsgs.unmuteSound : navMsgs.muteSound)}
            title={t(soundMuted ? navMsgs.unmuteSound : navMsgs.muteSound)}
          >
            {soundMuted ? "🔇" : "🔊"}
          </button>
        )}
        {onOpenCommandPalette && (
          <button
            type="button"
            onClick={onOpenCommandPalette}
            className="cursor-pointer rounded-full px-2.5 py-1 font-medium text-cyan-200 transition-colors hover:bg-cyan-500/15 hover:text-white"
            data-testid="office-nav-cmdk"
            title={t(navMsgs.cmdk)}
          >
            <span className="font-mono text-[10px]">⌘K</span>
          </button>
        )}
        {onToggleTopBar && (
          <>
            <span className="h-3.5 w-px bg-white/12" aria-hidden />
            <button
              type="button"
              onClick={onToggleTopBar}
              className={`cursor-pointer rounded-full px-2.5 py-1 font-medium transition-colors ${
                topBarVisible ? "bg-cyan-500/20 text-cyan-200" : "text-slate-300 hover:bg-white/10 hover:text-white"
              }`}
              data-testid="office-nav-topbar"
            >
              {t(topBarVisible ? navMsgs.hideBar : navMsgs.showBar)} <span className="ml-0.5 font-mono text-[10px] text-slate-400">U</span>
            </button>
          </>
        )}
      </nav>

      {/* Quick Bot List modal (Ctrl+P): search bots + press 1-9/0 or Enter to open chat immediately */}
      {botListOpen && (
        <div
          className="office-hud-backdrop absolute inset-0 z-30 flex items-center justify-center bg-black/55 p-4 backdrop-blur-[2px]"
          data-testid="office-bot-quicklist"
          onClick={() => setBotListOpen(false)}
        >
          <div
            className="office-hud-modal flex max-h-[82vh] w-[min(94vw,500px)] flex-col overflow-hidden rounded-2xl border border-white/15 bg-[#0f1624]/98 text-slate-100 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="border-b border-white/10 px-4 py-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
                    Tìm & mở Bot ({filteredBots.length}/{totalBots})
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-400">
                    Gõ tên/repo để tìm • Nhấn <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[10px] text-amber-200">1–9</kbd> hoặc <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[10px] text-amber-200">Enter</kbd> để mở chat
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setBotListOpen(false)}
                  className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
                >
                  Esc
                </button>
              </div>
              <div className="mt-2.5 flex items-center gap-2">
                <input
                  ref={botSearchRef}
                  type="text"
                  value={botQuery}
                  onChange={(e) => {
                    setBotQuery(e.target.value);
                    setBotCursor(0);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Escape" || (e.key === "ArrowLeft" && botQuery === "")) {
                      e.preventDefault();
                      e.stopPropagation();
                      setBotListOpen(false);
                      if (e.key === "ArrowLeft") showToast("Quay lại [←]");
                      return;
                    }
                    if (e.key === "ArrowDown") {
                      e.preventDefault();
                      e.stopPropagation();
                      if (filteredBots.length > 0) {
                        setBotCursor((c) => (c + 1) % filteredBots.length);
                      }
                      return;
                    }
                    if (e.key === "ArrowUp") {
                      e.preventDefault();
                      e.stopPropagation();
                      if (filteredBots.length > 0) {
                        setBotCursor((c) => (c - 1 + filteredBots.length) % filteredBots.length);
                      }
                      return;
                    }
                    if (e.key === "Enter") {
                      e.preventDefault();
                      e.stopPropagation();
                      const picked = filteredBots[botCursor] ?? filteredBots[0];
                      if (picked) {
                        setBotListOpen(false);
                        setBotQuery("");
                        controllerRef.current?.focusEmployee(picked.id);
                        onOpenChat(picked.id);
                        showToast(`Mở chat: ${picked.name} [Enter]`);
                      }
                      return;
                    }
                    if (/^[0-9]$/.test(e.key) && (botQuery === "" || e.altKey)) {
                      e.preventDefault();
                      e.stopPropagation();
                      const idx = e.key === "0" ? 9 : Number(e.key) - 1;
                      const picked = filteredBots[idx];
                      if (picked) {
                        setBotListOpen(false);
                        setBotQuery("");
                        controllerRef.current?.focusEmployee(picked.id);
                        onOpenChat(picked.id);
                        showToast(`Mở chat: ${picked.name} [${e.key}]`);
                      } else {
                        showToast(`Không có bot số ${e.key}`);
                      }
                    }
                  }}
                  placeholder="Tìm bot theo tên, repo, chat / terminal..."
                  data-testid="office-bot-search-input"
                  className="w-full rounded-lg border border-white/15 bg-[#161f33] px-3 py-1.5 text-xs text-white placeholder-slate-400 outline-none focus:border-sky-400/70"
                />
                {botQuery && (
                  <button
                    type="button"
                    onClick={() => {
                      setBotQuery("");
                      setBotCursor(0);
                      botSearchRef.current?.focus();
                    }}
                    className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2 py-1.5 text-xs text-slate-300 hover:bg-white/15"
                  >
                    Xoá
                  </button>
                )}
              </div>
            </div>
            <div className="flex-1 divide-y divide-white/8 overflow-y-auto">
              {bots.length === 0 ? (
                <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
                  <p className="text-sm font-medium text-slate-200">Chưa có bot thật nào đang chạy</p>
                  <p className="text-xs text-slate-400">
                    Nhấn <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[10px] text-white">G</kbd> để vào Cài đặt tạo hoặc kết nối bot.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setBotListOpen(false);
                      onOpenSettings();
                    }}
                    className="mt-1 cursor-pointer rounded-md border border-sky-400/50 bg-sky-500/20 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/30"
                  >
                    Mở Cài đặt Bot [G]
                  </button>
                </div>
              ) : filteredBots.length === 0 ? (
                <div className="px-4 py-8 text-center text-xs text-slate-400">
                  Không tìm thấy bot nào khớp với “{botQuery}”.
                </div>
              ) : (
                filteredBots.map((bot, idx) => {
                  const st = statusBadge(bot.status);
                  const shortcutNum = idx < 9 ? String(idx + 1) : idx === 9 ? "0" : null;
                  const isHighlighted = idx === botCursor;
                  const isChatOpen = bot.id === selectedBotId;
                  return (
                    <button
                      key={bot.id}
                      type="button"
                      onClick={() => {
                        setBotListOpen(false);
                        setBotQuery("");
                        controllerRef.current?.focusEmployee(bot.id);
                        onOpenChat(bot.id);
                        showToast(`Mở chat: ${bot.name}`);
                      }}
                      className={`flex w-full cursor-pointer items-center justify-between gap-3 px-4 py-2.5 text-left transition-colors hover:bg-white/8 ${
                        isHighlighted ? "bg-sky-500/14" : ""
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        {shortcutNum ? (
                          <kbd className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-amber-400/45 bg-amber-500/15 font-mono text-xs font-bold text-amber-200">
                            {shortcutNum}
                          </kbd>
                        ) : (
                          <span className="flex h-6 w-6 shrink-0 items-center justify-center text-[11px] text-slate-500">
                            #{idx + 1}
                          </span>
                        )}
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className={`h-2 w-2 shrink-0 rounded-full ${st.dot}`} />
                            <span className="truncate text-xs font-semibold text-white">{bot.name}</span>
                            <span className="rounded border border-white/15 bg-white/6 px-1.5 py-0.5 text-[10px] text-slate-300">
                              {bot.kind}
                            </span>
                          </div>
                          <p className="mt-0.5 truncate text-[11px] text-slate-400">{bot.repo}</p>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {(gateCounts[bot.id] ?? 0) > 0 && (
                          <span className="inline-flex items-center gap-1 rounded border border-rose-400/60 bg-rose-500/25 px-1.5 py-0.5 text-[10px] font-bold text-rose-200">
                            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-rose-400" aria-hidden />
                            {gateCounts[bot.id]} Cần bạn
                          </span>
                        )}
                        {(bot.sessions?.length ?? 0) > 1 && (
                          <span className="rounded border border-cyan-400/40 bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-medium text-cyan-200">
                            {bot.sessions?.length} phiên
                          </span>
                        )}
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${st.chip}`}>
                          {st.label}
                        </span>
                        {isChatOpen && (
                          <span className="rounded border border-emerald-400/50 bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-200">
                            Đang mở
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>
        </div>
      )}

      {/* Honest empty state when there are 0 real bots AND 0 NPCs */}
      {totalBots === 0 && npcCount === 0 && (
        <div className="absolute bottom-14 left-1/2 z-10 flex w-[min(92vw,420px)] -translate-x-1/2 flex-col items-center gap-2 rounded-xl border border-white/15 bg-[#101622]/94 p-4 text-center text-slate-100 shadow-xl">
          <p className="text-sm font-semibold text-white">Chưa có bot hay NPC nào</p>
          <p className="text-xs text-slate-400">
            Nhấn phím <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[11px] text-white">C</kbd> để thêm NPC hoặc{" "}
            <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[11px] text-white">G</kbd> để mở Cài đặt Bot.
          </p>
          <button
            type="button"
            onClick={onOpenSettings}
            className="mt-1 cursor-pointer rounded-md border border-sky-400/50 bg-sky-500/20 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/30"
          >
            Mở Cài đặt Bot [G]
          </button>
        </div>
      )}

      {/* Keyboard shortcuts reference modal (? / H) */}
      {helpOpen && (
        <div
          className="office-hud-backdrop absolute inset-0 z-30 flex items-center justify-center bg-black/55 p-4 backdrop-blur-[2px]"
          data-testid="office-shortcuts-modal"
          onClick={() => setHelpOpen(false)}
        >
          <div
            className="office-hud-modal max-h-[86vh] w-[min(94vw,720px)] overflow-y-auto rounded-2xl border border-white/15 bg-[#0f1624]/98 p-5 text-slate-100 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-white/10 pb-3">
              <div>
                <h2 className="text-sm font-semibold uppercase tracking-wide text-white">
                  Hệ thống phím tắt Văn phòng 3D
                </h2>
                <p className="mt-0.5 text-xs text-slate-400">
                  {totalBots} bot thật • {npcCount} NPC • {sourceLabel} • Nhấn{" "}
                  <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[10px] text-slate-200">Esc</kbd> hoặc{" "}
                  <kbd className="rounded border border-white/20 bg-white/10 px-1.5 py-0.5 text-[10px] text-slate-200">?</kbd> để đóng
                </p>
              </div>
              <button
                type="button"
                onClick={() => setHelpOpen(false)}
                className="cursor-pointer rounded-md border border-white/15 bg-white/8 px-2.5 py-1 text-xs text-slate-200 hover:bg-white/15"
              >
                Đóng [Esc]
              </button>
            </div>

            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              {SHORTCUT_GROUPS.map((grp) => (
                <div key={grp.title} className="rounded-xl border border-white/10 bg-white/3 p-3">
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-sky-300">
                    {grp.title}
                  </h3>
                  <div className="space-y-1.5">
                    {grp.items.map((item) => (
                      <div key={item.keys} className="flex items-center justify-between gap-3 text-xs">
                        <span className="text-slate-300">{item.desc}</span>
                        <kbd className="shrink-0 rounded border border-white/20 bg-[#182236] px-2 py-0.5 font-mono text-[11px] font-semibold text-amber-200">
                          {item.keys}
                        </kbd>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Collapsible roster drawer (toggled via R or Tab) */}
      {rosterOpen && (
        <div
          className="office-hud-drawer absolute bottom-4 left-4 z-20 flex max-h-[68vh] w-[min(92vw,340px)] flex-col overflow-hidden rounded-xl border border-white/15 bg-[#101622]/96 text-slate-100 shadow-2xl backdrop-blur-md"
          data-testid="office-roster-panel"
        >
          <div className="flex items-center justify-between border-b border-white/10 px-3 py-2">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-200">
                Đội ngũ ({totalBots} bot{npcCount > 0 ? ` + ${npcCount} NPC` : ""})
              </h3>
              <p className="text-[11px] text-slate-400">
                {totalBots > 0
                  ? `${workingCount} đang làm • ${blockedCount} bị chặn • ${sourceLabel}`
                  : `0 bot thật • ${npcCount} NPC ngẫu nhiên`}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setRosterOpen(false)}
              className="cursor-pointer rounded-md border border-white/15 bg-[#1b2435] px-2 py-0.5 text-[11px] font-medium text-slate-200 hover:bg-[#263248]"
            >
              Đóng [Esc]
            </button>
          </div>
          <div className="flex-1 divide-y divide-white/8 overflow-y-auto">
            {roster.length === 0 ? (
              <div className="px-3 py-5 text-center text-xs text-slate-400">
                Không có nhân vật nào đang hiển thị.
              </div>
            ) : (
              roster.map((emp) => {
                const st = statusBadge(emp.botStatus);
                const isSelected = selected?.id === emp.id;
                const isChatOpen = emp.botId === selectedBotId;
                return (
                  <div
                    key={emp.id}
                    onClick={() => {
                      controllerRef.current?.focusEmployee(emp.id);
                    }}
                    className={`flex cursor-pointer items-center justify-between gap-2 px-3 py-2 transition-colors hover:bg-white/6 ${
                      isSelected ? "bg-sky-500/12" : ""
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className={`h-2 w-2 shrink-0 rounded-full ${emp.isNpc ? npcBadgeStyle(emp.npcGroup).dot : st.dot}`} />
                        <span className="truncate text-xs font-semibold text-white">
                          {emp.name}
                        </span>
                      </div>
                      <p className="truncate text-[11px] text-slate-400">
                        {emp.personality.shortLabel} • {emp.repo}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {!emp.isNpc && (gateCounts[emp.botId] ?? 0) > 0 && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenChat(emp.botId);
                          }}
                          className="inline-flex cursor-pointer items-center gap-1 rounded border border-rose-400/60 bg-rose-500/25 px-1.5 py-0.5 text-[10px] font-bold text-rose-200 hover:bg-rose-500/40"
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-rose-400" aria-hidden />
                          {gateCounts[emp.botId]} Cần bạn
                        </button>
                      )}
                      <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${emp.isNpc ? npcBadgeStyle(emp.npcGroup).chip : st.chip}`}>
                        {emp.isNpc ? (emp.npcGroupLabel ?? "NPC") : st.label}
                      </span>
                      {!emp.isNpc && emp.botKind === "chat" && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenChat(emp.botId);
                          }}
                          className={`cursor-pointer rounded-md border px-2 py-0.5 text-[11px] font-medium ${
                            isChatOpen
                              ? "border-emerald-400/70 bg-emerald-500/25 text-emerald-200"
                              : "border-sky-400/50 bg-sky-500/20 text-sky-200 hover:bg-sky-500/35"
                          }`}
                        >
                          Chat
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Selected employee card (appears when clicking a 3D character or cycling with [ / ]) */}
      {selected && (
        <div
          className="office-hud-card absolute bottom-4 right-4 z-10 w-[min(92vw,390px)] rounded-xl border border-white/15 bg-[#101622]/96 p-3 text-slate-100 shadow-xl backdrop-blur-md"
          data-testid="office-employee-card"
        >
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className={`h-2 w-2 rounded-full ${selected.isNpc ? npcBadgeStyle(selected.npcGroup).dot : statusBadge(selected.botStatus).dot}`} />
                <h3 className="truncate text-sm font-semibold text-white">{selected.name}</h3>
                <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${selected.isNpc ? npcBadgeStyle(selected.npcGroup).chip : statusBadge(selected.botStatus).chip}`}>
                  {selected.isNpc ? (selected.npcGroupLabel ?? "NPC") : statusBadge(selected.botStatus).label}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-slate-400">
                {selected.role} • {selected.zone}
              </p>
            </div>
            <button
              type="button"
              onClick={() => controllerRef.current?.clearSelection()}
              className="cursor-pointer rounded-md border border-white/15 bg-[#1b2435] px-2 py-0.5 text-[11px] font-medium text-slate-200 hover:bg-[#263248]"
            >
              Esc
            </button>
          </div>
          <div className="mt-2 space-y-1.5 border-t border-white/10 pt-2 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-400">Trạng thái:</span>
              <span className="truncate text-right font-medium text-emerald-300">{selected.activity}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-400">Tính cách [T]:</span>
              <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${selected.personality.accentClass}`}>
                {selected.personality.name}
              </span>
            </div>
            <p className="text-[11px] italic text-slate-300">“{selected.personality.quote}”</p>
            <p className="text-[11px] text-slate-400">
              {selected.isNpc ? (
                <>
                  Phím nhanh: <span className="text-amber-200">[P] Chọc</span> •{" "}
                  <span className="text-orange-200">[K] Café</span> •{" "}
                  <span className="text-cyan-200">[W] Nước</span> •{" "}
                  <span className="text-emerald-200">[E] Vươn vai</span> •{" "}
                  <span className="text-sky-200">[V] Vẫy tay</span> •{" "}
                  <span className="text-slate-200">[6] Theo dõi</span>
                </>
              ) : (
                <>
                  Bot thật ngồi làm việc tại chỗ •{" "}
                  <span className="text-emerald-200">[E] Vươn vai</span> •{" "}
                  <span className="text-sky-200">[V] Vẫy tay</span> •{" "}
                  <span className="text-slate-200">[6] Theo dõi</span>
                </>
              )}
            </p>
          </div>
          {!selected.isNpc && (
            <div className="mt-2.5 space-y-2 border-t border-white/10 pt-2">
              {(gateCounts[selected.botId] ?? 0) > 0 && (
                <div className="flex items-center justify-between rounded-lg border border-rose-400/45 bg-rose-500/15 px-2.5 py-1.5 text-[11px] text-rose-200">
                  <span>Đang có {gateCounts[selected.botId]} gate chờ duyệt</span>
                  <button
                    type="button"
                    onClick={() => onOpenChat(selected.botId)}
                    className="cursor-pointer font-semibold underline hover:text-white"
                  >
                    Mở chat để duyệt
                  </button>
                </div>
              )}
              <button
                type="button"
                onClick={() => onOpenChat(selected.botId)}
                className="w-full cursor-pointer rounded-md border border-emerald-400/60 bg-emerald-500/20 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/30"
                data-testid="office-open-chat-btn"
              >
                {selected.botKind === "chat"
                  ? `Mở Chat với ${selected.name} [Enter]`
                  : `Xem thông tin Terminal Bot [Enter]`}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
