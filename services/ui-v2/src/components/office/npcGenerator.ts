import { BOT_PERSONALITIES, type BotPersonality } from "./personalities";

export type NpcGroup = "boss" | "hr" | "client" | "gardener" | "staff";

export interface NpcProfile {
  id: string;
  name: string;
  role: string;
  repo: string;
  status: "working" | "waiting" | "done";
  activity: string;
  skin: number;
  shirt: number;
  pants: number;
  hair: number;
  hairStyle: "short" | "bun" | "bob" | "wavy" | "cap";
  personality: BotPersonality;
  npcGroup: NpcGroup;
  groupLabel: string;
  badgeColor: string;
}

const SURNAMES = [
  "Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ", "Võ", "Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương",
] as const;

const MIDDLES = [
  "Minh", "Hoàng", "Anh", "Gia", "Thanh", "Ngọc", "Khánh", "Quốc", "Tuấn", "Thu", "Hải", "Đức", "Bảo", "Phương", "Thảo",
] as const;

const FIRSTS = [
  "An", "Bình", "Châu", "Dũng", "Giang", "Hà", "Hùng", "Huy", "Khoa", "Lan", "Linh", "Long", "Mai", "Nam",
  "Ngân", "Nhi", "Phong", "Phúc", "Quân", "Quỳnh", "Sơn", "Tâm", "Trang", "Trung", "Tú", "Uyên", "Việt", "Vy",
] as const;

const ROLES = [
  { role: "Frontend Engineer", repo: "ui-v2", task: "Đang tinh chỉnh giao diện & hoạt ảnh" },
  { role: "Backend Engineer", repo: "api-core", task: "Đang tối ưu API & truy vấn dữ liệu" },
  { role: "AI Engineer", repo: "agent-runtime", task: "Đang thử nghiệm luồng xử lý bot" },
  { role: "QA Automation", repo: "e2e-suite", task: "Đang kiểm tra hồi quy bản build" },
  { role: "DevOps Engineer", repo: "infra", task: "Đang theo dõi hiệu năng cụm máy chủ" },
  { role: "UI/UX Designer", repo: "design-system", task: "Đang phác thảo layout không gian mới" },
  { role: "Security Engineer", repo: "sec-ops", task: "Đang rà soát phân quyền & log" },
  { role: "Data Analyst", repo: "analytics", task: "Đang tổng hợp biểu đồ tuần" },
  { role: "Product Manager", repo: "roadmap", task: "Đang chuẩn bị nội dung họp sprint" },
  { role: "Tech Lead", repo: "platform", task: "Đang review kiến trúc hệ thống" },
] as const;

const SKINS = [0xf5d1b5, 0xf1c7a5, 0xe8b892, 0xe0ae86, 0xf7d6ba, 0xd8a178] as const;
const SHIRTS = [
  0x2563eb, 0x0f766e, 0x4f46e5, 0xbe185d, 0xb45309, 0x0284c7, 0x3f6212, 0x334155,
  0xc2410c, 0x6d28d9, 0x0e7490, 0x9f1239, 0x1d4ed8, 0x047857,
] as const;
const PANTS = [0x1e293b, 0x334155, 0x1f2937, 0x27272a, 0x0f172a] as const;
const HAIRS = [0x1f242b, 0x271e1a, 0x171717, 0x332018, 0x3b2316] as const;
const HAIR_STYLES = ["short", "bun", "bob", "wavy", "cap"] as const;

function mulberry32(seed: number) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function findPersonality(id: string): BotPersonality {
  return BOT_PERSONALITIES.find((p) => p.id === id) ?? BOT_PERSONALITIES[0];
}

export function generateRandomNpcs(count: number, seed: number): NpcProfile[] {
  if (count <= 0) return [];
  const rand = mulberry32(seed);
  const pick = <T,>(arr: readonly T[]): T => arr[Math.floor(rand() * arr.length)];
  const usedNames = new Set<string>();
  const uniqueName = (fallback: string): string => {
    for (let attempt = 0; attempt < 25; attempt++) {
      const candidate = `${pick(SURNAMES)} ${pick(MIDDLES)} ${pick(FIRSTS)}`;
      if (!usedNames.has(candidate)) {
        usedNames.add(candidate);
        return candidate;
      }
    }
    return fallback;
  };

  const result: NpcProfile[] = [];

  // Special leadership & visitor NPCs always spawned first when count > 0
  const bossName = uniqueName("Trần Quốc Việt");
  result.push({
    id: `npc-boss-${seed}`,
    name: bossName,
    role: "Giám đốc / CEO (Boss)",
    repo: "executive",
    status: "working",
    activity: "Đang thuyết trình chiến lược quý & tiếp khách VIP",
    skin: 0xf1c7a5,
    shirt: 0x0f172a, // Sharp executive suit
    pants: 0x0f172a,
    hair: 0x171717,
    hairStyle: "short",
    personality: findPersonality("calm"),
    npcGroup: "boss",
    groupLabel: "BOSS",
    badgeColor: "#f59e0b",
  });

  if (count >= 2) {
    result.push({
      id: `npc-hr-${seed}`,
      name: uniqueName("Nguyễn Thảo Linh"),
      role: "Trưởng phòng Nhân sự (HR)",
      repo: "people-ops",
      status: "working",
      activity: "Đang dạo quanh hỏi thăm đội ngũ & đón khách",
      skin: 0xf7d6ba,
      shirt: 0xbe185d, // Warm approachable HR magenta
      pants: 0x1e293b,
      hair: 0x271e1a,
      hairStyle: "bob",
      personality: findPersonality("mentor"),
      npcGroup: "hr",
      groupLabel: "HR",
      badgeColor: "#f472b6",
    });
  }

  const clientCount = count >= 4 ? 2 : count >= 3 ? 1 : 0;
  const clientShirts = [0x0e7490, 0xb45309] as const;
  for (let c = 0; c < clientCount; c++) {
    result.push({
      id: `npc-client-${seed}-${c}`,
      name: uniqueName(c === 0 ? "Phạm Hoàng Nam" : "Lê Ngọc Mai"),
      role: c === 0 ? "Khách hàng VIP • Đối tác" : "Khách hàng • Giám đốc dự án",
      repo: "client-vip",
      status: "waiting",
      activity: c === 0 ? "Đang trao đổi tiến độ & demo sản phẩm tại phòng họp" : "Đang nghe trình bày lộ trình hợp tác",
      skin: pick(SKINS),
      shirt: clientShirts[c % clientShirts.length],
      pants: 0x1e293b,
      hair: pick(HAIRS),
      hairStyle: c === 0 ? "wavy" : "bun",
      personality: findPersonality(c === 0 ? "curious" : "perfectionist"),
      npcGroup: "client",
      groupLabel: "KHÁCH HÀNG",
      badgeColor: "#22d3ee",
    });
  }

  if (count >= 5) {
    result.push({
      id: `npc-gardener-${seed}`,
      name: uniqueName("Đặng Minh Tâm"),
      role: "Chăm sóc cây xanh",
      repo: "facility",
      status: "working",
      activity: "Đang tưới nước và tỉa lá cho các chậu cây trong văn phòng",
      skin: 0xe8b892,
      shirt: 0x15803d, // Botanical green uniform
      pants: 0x334155,
      hair: 0x1f242b,
      hairStyle: "cap",
      personality: findPersonality("calm"),
      npcGroup: "gardener",
      groupLabel: "CÂY XANH",
      badgeColor: "#4ade80",
    });
  }

  // Remaining randomized engineering / product / ops NPC staff
  const staffStart = result.length;
  for (let i = staffStart; i < count; i++) {
    const name = uniqueName(`Nhân viên #${i + 1}`);
    const roleEntry = pick(ROLES);
    const statusRoll = rand();
    const status: NpcProfile["status"] =
      statusRoll < 0.72 ? "working" : statusRoll < 0.9 ? "waiting" : "done";
    const activity =
      status === "working"
        ? roleEntry.task
        : status === "waiting"
          ? "Đang suy nghĩ hướng xử lý tiếp theo"
          : "Đã hoàn thành đầu việc, đang nghỉ nhẹ";

    result.push({
      id: `npc-staff-${seed}-${i}`,
      name,
      role: roleEntry.role,
      repo: roleEntry.repo,
      status,
      activity,
      skin: pick(SKINS),
      shirt: pick(SHIRTS),
      pants: pick(PANTS),
      hair: pick(HAIRS),
      hairStyle: pick(HAIR_STYLES),
      personality: pick(BOT_PERSONALITIES),
      npcGroup: "staff",
      groupLabel: "NPC",
      badgeColor: "#818cf8",
    });
  }

  return result;
}
