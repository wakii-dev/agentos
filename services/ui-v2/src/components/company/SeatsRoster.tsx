import { defineMessages, t } from "@/lib/i18n";
import { fetchChatSeats, type ChatSeat } from "@/lib/chatSeats";
import { useEffect, useState } from "react";

/**
 * (tk_9b24ee448f/V4) Seats roster — presence bot trong epic rooms (Epic C data
 * feed): poll 3s theo spec. Nguồn panes = registration workers (team-chat,
 * read-only); pane chết phản ánh chậm 1 nhịp so runtime — giới hạn hiển thị ở
 * đây thay vì giả "realtime tuyệt đối". Room identity đọc trực tiếp rooms.id.
 */
const msgs = defineMessages({
  title: { id: "shell.seats.title", defaultMessage: "Seats", description: "Tiêu đề seats roster" },
  live: { id: "shell.seats.live", defaultMessage: "live", description: "Seat đang chạy" },
  stall: { id: "shell.seats.stall", defaultMessage: "stall", description: "Seat live nhưng room im hoạt động quá lâu" },
  ended: { id: "shell.seats.ended", defaultMessage: "ended", description: "Seat đã kết thúc" },
  empty: { id: "shell.seats.empty", defaultMessage: "Chưa có seat nào trong các room của org", description: "Rỗng" },
  staleNote: {
    id: "shell.seats.stale-note",
    defaultMessage: "Pane chết phản ánh chậm một nhịp (nguồn registration, không phải runtime).",
    description: "Ghi chú giới hạn nguồn panes",
  },
});

export function SeatsRoster({ orgId }: { orgId: string | null }) {
  const [seats, setSeats] = useState<ChatSeat[]>([]);
  // GatesBar poll 5s; spec V4 verify poll 3s cho seats (spawn/stop nhìn thấy gần realtime)
  useEffect(() => {
    if (orgId === null) return undefined;
    const tick = () => {
      fetchChatSeats(orgId).then(setSeats).catch(() => setSeats([]));
    };
    tick();
    const iv = setInterval(tick, 3000);
    return () => clearInterval(iv);
  }, [orgId]);
  if (orgId === null || seats.length === 0) return null;
  return (
    <div className="bbgo-seats" title={t(msgs.staleNote)}>
      <span className="bbgo-seats-title">{t(msgs.title)}</span>
      {seats.map((s) => (
        <span key={s.pane} className={`bbgo-seat bbgo-seat-${s.status}`}>
          {s.name || s.pane}#{s.room}
          {" · "}
          {t(msgs[s.status])}
        </span>
      ))}
    </div>
  );
}
