export interface PersonalityMotion {
  /** Multiplier for arm typing frequency when status is "working". */
  typingSpeed: number;
  /** Multiplier for typing arm oscillation amplitude. */
  typingAmp: number;
  /** Vertical torso breathing / bounce multiplier. */
  bodyBounce: number;
  /** Head yaw scanning speed multiplier. */
  headTurnSpeed: number;
  /** Head yaw scanning angle multiplier. */
  headTurnAmp: number;
  /** Subtle forward/back head pitch offset (radians). */
  posturePitch: number;
  /** Walking speed multiplier for lounge / roaming bots. */
  walkSpeed: number;
  /** Idle pause multiplier at waypoints. */
  waitScale: number;
}

export interface BotPersonality {
  id: string;
  name: string;
  shortLabel: string;
  color: string;
  accentClass: string;
  quote: string;
  workStyle: string;
  motion: PersonalityMotion;
  accessory: {
    preferGlasses?: boolean;
    preferHeadphones?: boolean;
    preferMug?: boolean;
  };
}

export const BOT_PERSONALITIES: readonly BotPersonality[] = [
  {
    id: "focus",
    name: "Tập trung cao độ",
    shortLabel: "Tập trung",
    color: "#38bdf8",
    accentClass: "border-sky-400/45 bg-sky-500/15 text-sky-200",
    quote: "Ít nói, làm gọn, merge sạch.",
    workStyle: "Đeo tai nghe, ít ngẩng đầu, gõ đều và ổn định suốt phiên.",
    motion: {
      typingSpeed: 1.15,
      typingAmp: 0.9,
      bodyBounce: 0.65,
      headTurnSpeed: 0.55,
      headTurnAmp: 0.45,
      posturePitch: 0.08,
      walkSpeed: 0.95,
      waitScale: 1.3,
    },
    accessory: { preferHeadphones: true },
  },
  {
    id: "energetic",
    name: "Sôi nổi & Nhiệt huyết",
    shortLabel: "Sôi nổi",
    color: "#fb923c",
    accentClass: "border-orange-400/45 bg-orange-500/15 text-orange-200",
    quote: "Có việc khó? Đưa đây xử luôn!",
    workStyle: "Tốc độ thao tác nhanh, phản ứng linh hoạt, hay quan sát xung quanh.",
    motion: {
      typingSpeed: 1.45,
      typingAmp: 1.35,
      bodyBounce: 1.55,
      headTurnSpeed: 1.4,
      headTurnAmp: 1.35,
      posturePitch: -0.02,
      walkSpeed: 1.3,
      waitScale: 0.65,
    },
    accessory: { preferMug: true },
  },
  {
    id: "perfectionist",
    name: "Cầu toàn & Tỉ mỉ",
    shortLabel: "Tỉ mỉ",
    color: "#a78bfa",
    accentClass: "border-violet-400/45 bg-violet-500/15 text-violet-200",
    quote: "Sai 1 dấu phẩy cũng không yên tâm.",
    workStyle: "Rà kỹ từng chi tiết giữa hai màn hình, thao tác chắc chắn.",
    motion: {
      typingSpeed: 0.85,
      typingAmp: 0.78,
      bodyBounce: 0.55,
      headTurnSpeed: 0.85,
      headTurnAmp: 1.25,
      posturePitch: 0.12,
      walkSpeed: 0.88,
      waitScale: 1.2,
    },
    accessory: { preferGlasses: true },
  },
  {
    id: "calm",
    name: "Điềm tĩnh & Chiến lược",
    shortLabel: "Điềm tĩnh",
    color: "#2dd4bf",
    accentClass: "border-teal-400/45 bg-teal-500/15 text-teal-200",
    quote: "Nghĩ kỹ 2 phút, đỡ sửa 2 tiếng.",
    workStyle: "Nhịp thở chậm rãi, nhìn tổng thể, giữ bình tĩnh khi gặp lỗi.",
    motion: {
      typingSpeed: 0.78,
      typingAmp: 0.75,
      bodyBounce: 0.5,
      headTurnSpeed: 0.5,
      headTurnAmp: 0.7,
      posturePitch: -0.04,
      walkSpeed: 0.82,
      waitScale: 1.5,
    },
    accessory: { preferGlasses: true },
  },
  {
    id: "curious",
    name: "Tò mò & Khám phá",
    shortLabel: "Tò mò",
    color: "#34d399",
    accentClass: "border-emerald-400/45 bg-emerald-500/15 text-emerald-200",
    quote: "Thử cách mới xem có nhanh hơn không!",
    workStyle: "Thường xuyên xoay đầu kiểm tra màn hình phụ và luồng hệ thống.",
    motion: {
      typingSpeed: 1.1,
      typingAmp: 1.1,
      bodyBounce: 1.2,
      headTurnSpeed: 1.5,
      headTurnAmp: 1.5,
      posturePitch: 0.03,
      walkSpeed: 1.18,
      waitScale: 0.8,
    },
    accessory: { preferMug: true },
  },
  {
    id: "coffee",
    name: "Nghiện cà phê",
    shortLabel: "Mê café",
    color: "#fbbf24",
    accentClass: "border-amber-400/45 bg-amber-500/15 text-amber-200",
    quote: "Cà phê vào trước, commit vào sau.",
    workStyle: "Đầy năng lượng từng đợt, thích quầy café và nhịp gõ hứng khởi.",
    motion: {
      typingSpeed: 1.32,
      typingAmp: 1.2,
      bodyBounce: 1.3,
      headTurnSpeed: 1.05,
      headTurnAmp: 1.05,
      posturePitch: 0.0,
      walkSpeed: 1.12,
      waitScale: 1.1,
    },
    accessory: { preferMug: true },
  },
  {
    id: "speedster",
    name: "Tốc độ & Thực dụng",
    shortLabel: "Tốc độ",
    color: "#f472b6",
    accentClass: "border-pink-400/45 bg-pink-500/15 text-pink-200",
    quote: "Xong sớm, chạy thật, tối ưu tiếp.",
    workStyle: "Tần suất gõ cao nhất văn phòng, vào thẳng trọng tâm công việc.",
    motion: {
      typingSpeed: 1.65,
      typingAmp: 1.28,
      bodyBounce: 1.35,
      headTurnSpeed: 0.9,
      headTurnAmp: 0.75,
      posturePitch: 0.1,
      walkSpeed: 1.4,
      waitScale: 0.55,
    },
    accessory: { preferHeadphones: true },
  },
  {
    id: "mentor",
    name: "Gắn kết đội nhóm",
    shortLabel: "Đồng đội",
    color: "#60a5fa",
    accentClass: "border-blue-400/45 bg-blue-500/15 text-blue-200",
    quote: "Cùng nhau gỡ lỗi lúc nào cũng nhanh hơn.",
    workStyle: "Phong thái cởi mở, hay quan sát đồng đội để hỗ trợ kịp thời.",
    motion: {
      typingSpeed: 0.96,
      typingAmp: 0.95,
      bodyBounce: 0.9,
      headTurnSpeed: 1.2,
      headTurnAmp: 1.4,
      posturePitch: -0.02,
      walkSpeed: 1.05,
      waitScale: 0.95,
    },
    accessory: {},
  },
] as const;

const STORAGE_KEY = "agentos.office.botPersonalities";

function readOverrides(): Record<string, string> {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" ? (parsed as Record<string, string>) : {};
  } catch {
    return {};
  }
}

export function savePersonalityOverride(botId: string, personalityId: string): void {
  try {
    const current = readOverrides();
    current[botId] = personalityId;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(current));
  } catch {
    // Ignore storage quota or private browsing errors
  }
}

export function getPersonalityById(id: string): BotPersonality | undefined {
  return BOT_PERSONALITIES.find((p) => p.id === id);
}

export function pickBotPersonality(botId: string): BotPersonality {
  const overrides = readOverrides();
  const overrideId = overrides[botId];
  if (overrideId) {
    const matched = getPersonalityById(overrideId);
    if (matched) return matched;
  }

  // Deterministic FNV-1a hash so the same bot always keeps its personality
  let h = 2166136261;
  for (let i = 0; i < botId.length; i++) {
    h ^= botId.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  const idx = Math.abs(h >>> 0) % BOT_PERSONALITIES.length;
  return BOT_PERSONALITIES[idx];
}
