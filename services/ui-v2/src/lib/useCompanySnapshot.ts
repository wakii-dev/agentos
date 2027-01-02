/**
 * Hook dữ liệu bản đồ bubble=bot: chỉ đọc trực tiếp từ /api/company/live
 * (agent.list thật từ Orca daemon cục bộ và các host đã ghép nối).
 * Không dùng mock data hay repo placeholder fallback. Poll 3s.
 */
import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { BotBubble, CompanyMapData } from "@/lib/companyTypes";
import { subscribeLiveEvents } from "@/lib/liveEvents";

const POLL_MS = 10000;
const POLL_BACKOFF_MS = 15000; // api chậm/lỗi → backoff, đỡ pile-up helper

let backoff = false;

const ORCA_KINDS = new Set(["terminal", "chat"]);

async function fetchMapData(): Promise<CompanyMapData> {
  const res = await fetch("/api/company/live", { credentials: "include" });
  const body = (await res.json().catch(() => null)) as {
    bots?: unknown;
    degraded?: unknown;
    detail?: unknown;
    aiMode?: unknown;
  } | null;

  if (!res.ok) {
    const detail =
      typeof body?.detail === "string" && body.detail.trim()
        ? body.detail.trim()
        : `live ${res.status}`;
    throw new Error(detail);
  }
  if (!body || !Array.isArray(body.bots)) {
    throw new Error("live sai shape");
  }
  const bots: BotBubble[] = (body.bots as BotBubble[]).map((b) => ({
    ...b,
    kind: ORCA_KINDS.has(b.kind) ? b.kind : "chat",
  }));
  const degraded =
    typeof body.degraded === "string" && body.degraded.trim()
      ? body.degraded.trim()
      : undefined;
  const aiMode =
    body.aiMode === "offline" || body.aiMode === "orca"
      ? body.aiMode
      : undefined;
  return {
    ts: Date.now(),
    source: "orca",
    ...(aiMode ? { aiMode } : {}),
    bots,
    ...(degraded ? { degraded } : {}),
  };
}

export function useCompanySnapshot() {
  const queryClient = useQueryClient();

  useEffect(() => {
    return subscribeLiveEvents(["bots:updated", "tasks:updated"], () => {
      void queryClient.invalidateQueries({ queryKey: ["company-snapshot"] });
    });
  }, [queryClient]);

  return useQuery({
    queryKey: ["company-snapshot"],
    queryFn: async () => {
      try {
        const snap = await fetchMapData();
        backoff = false;
        return snap;
      } catch (err) {
        backoff = true;
        return {
          ts: Date.now(),
          source: "orca" as const,
          bots: [],
          degraded: err instanceof Error ? err.message : String(err),
        };
      }
    },
    refetchInterval: () => (backoff ? POLL_BACKOFF_MS : POLL_MS),
  });
}
