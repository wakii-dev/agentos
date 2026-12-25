/**
 * (tk_9b24ee448f/V4) Chat seats API client — tách khỏi session.ts cho đúng
 * 500-LOC budget. Nguồn panes = registration workers (team-chat, read-only).
 */
const API_BASE = "/api";

export type ChatSeat = {
  pane: string;
  name: string;
  room: string;
  roomStatus: string;
  worktree: string;
  feature: string;
  task: string;
  hiredAt: number;
  endedAt: number | null;
  lastActivityAt: number | null;
  status: "live" | "stall" | "ended";
};

export async function fetchChatSeats(orgId: string): Promise<ChatSeat[]> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/chat/workers`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(`chat-workers ${res.status}`);
  const body = (await res.json()) as { seats: ChatSeat[] };
  return body.seats ?? [];
}
