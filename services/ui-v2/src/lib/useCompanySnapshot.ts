/**
 * Hook dữ liệu bản đồ bubble=bot: ưu tiên /api/company/live (agent.list của // naming-ignore: tên field/key của orca
 * orca server, mỗi session 1 bubble) → /api/repos PG (idle placeholder) →
 * mock (badge MOCK + degraded). Poll 3s.
 */
import { useQuery } from "@tanstack/react-query";
import { createMockCompany } from "@/lib/mockCompany";
import type { BotBubble, CompanyMapData, MapSource } from "@/lib/companyTypes";

const POLL_MS = 3000;
const POLL_BACKOFF_MS = 15000; // (tk churn 26/12) api chậm/lỗi → backoff, đỡ pile-up helper

const mock = createMockCompany(20261222);
let mockStep = 0;
let backoff = false;

const ORCA_KINDS = new Set(["terminal", "chat"]);

/** /api/repos (PG) → bubble idle placeholder cho từng repo (chưa nối orca). */
async function fetchReposFallback(): Promise<CompanyMapData> {
  const res = await fetch("/api/repos", { credentials: "include" });
  if (!res.ok) throw new Error(`repos ${res.status}`);
  const body = (await res.json()) as { repos: { id: string; name: string; url: string; bot: string }[] };
  if (!Array.isArray(body.repos)) throw new Error("repos sai shape");
  const bots: BotBubble[] = body.repos.map((r) => ({
    id: r.bot || `${r.name}.bot`,
    name: r.bot || r.name,
    kind: "chat",
    repo: r.name,
    status: "idle",
    bound: false,
  }));
  return { ts: Date.now(), source: "db", bots };
}

async function fetchMapData(): Promise<CompanyMapData> {
  try {
    const res = await fetch("/api/company/live", { credentials: "include" });
    if (!res.ok) throw new Error(`live ${res.status}`);
    const body = (await res.json()) as { bots?: unknown; source?: MapSource };
    if (!Array.isArray(body.bots)) throw new Error("live sai shape");
    const source: MapSource = body.source === "orca" ? "orca" : "db";
    const bots: BotBubble[] = (body.bots as BotBubble[]).map((b) => ({
      ...b,
      kind: ORCA_KINDS.has(b.kind) ? b.kind : "chat",
    }));
    return { ts: Date.now(), source, bots };
  } catch (liveErr) {
    const fallback = await fetchReposFallback();
    return { ...fallback, degraded: liveErr instanceof Error ? liveErr.message : String(liveErr) };
  }
}

export function useCompanySnapshot() {
  return useQuery({
    queryKey: ["company-snapshot"],
    queryFn: async () => {
      try {
        const snap = await fetchMapData();
        backoff = false; // khỏe lại → poll bình thường
        return snap;
      } catch (err) {
        mockStep += 1;
        backoff = true; // (tk churn 26/12) api chậm/lỗi → poll thưa, đỡ pile-up helper
        const snap = mock.snapshot(mockStep);
        return { ...snap, degraded: err instanceof Error ? err.message : String(err) };
      }
    },
    refetchInterval: () => (backoff ? POLL_BACKOFF_MS : POLL_MS),
  });
}
