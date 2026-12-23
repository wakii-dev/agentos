import { useEffect, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  fetchChatRooms,
  fetchGates,
  fetchRoomMessages,
  resolveGate,
  sendRoomMessage,
  type ChatMessage,
  type ChatRoom,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.chat.title", defaultMessage: "Team chat", description: "Tiêu đề trang chat" },
  empty: { id: "shell.chat.empty", defaultMessage: "Chưa có room nào", description: "Empty rooms" },
  sendPh: { id: "shell.chat.send-ph", defaultMessage: "Nhập tin…", description: "Placeholder ô gửi tin" },
  send: { id: "shell.chat.send", defaultMessage: "Gửi", description: "Nút gửi" },
  loadErr: { id: "shell.chat.load-err", defaultMessage: "Không tải được chat", description: "Lỗi tải chat" },
  gatePending: {
    id: "shell.chat.gate-pending",
    defaultMessage: "Gate chờ duyệt",
    description: "Hàng gate [PLAN] pending trong chat",
  },
  gateApprove: {
    id: "shell.chat.gate-approve",
    defaultMessage: "Duyệt",
    description: "Nút duyệt gate trong chat",
  },
  gateReject: {
    id: "shell.chat.gate-reject",
    defaultMessage: "Từ chối",
    description: "Nút từ chối gate trong chat",
  },
});

function fmtTs(ts: number | null): string {
  if (!ts) return "";
  const d = new Date(ts);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export function ChatRooms() {
  const [rooms, setRooms] = useState<ChatRoom[] | null>(null);
  const [active, setActive] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState("");
  const [err, setErr] = useState("");
  const [pendingGateIds, setPendingGateIds] = useState<string[]>([]);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadRooms = () => {
    fetchChatRooms().then(setRooms).catch(() => setRooms([]));
  };
  useEffect(loadRooms, []);

  useEffect(() => {
    if (!active) return;
    let stop = false;
    const load = () => {
      fetchRoomMessages(active)
        .then((m) => {
          if (!stop) setMessages(m);
        })
        .catch(() => {
          if (!stop) setErr(t(msgs.loadErr));
        });
      fetchGates()
        .then((g) => {
          if (!stop) setPendingGateIds(g.gates.map((x) => x.gateId));
        })
        .catch(() => undefined);
    };
    load();
    const iv = setInterval(load, 4000);
    return () => {
      stop = true;
      clearInterval(iv);
    };
  }, [active]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  const onSend = () => {
    const body = text.trim();
    if (!body || !active) return;
    setText("");
    sendRoomMessage(active, body)
      .then(() => fetchRoomMessages(active).then(setMessages))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };

  const act = (gateId: string, resolution: string) => {
    resolveGate(gateId, resolution)
      .then(() => fetchGates().then((g) => setPendingGateIds(g.gates.map((x) => x.gateId))))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };

  return (
    <div className="flex h-[70vh] w-full gap-4">
      <aside className="bbgo-card flex w-72 shrink-0 flex-col overflow-hidden p-3">
        <h2 className="bbgo-text mb-2 text-sm font-semibold">{t(msgs.title)}</h2>
        <div className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto">
          {rooms === null && <p className="bbgo-muted text-xs">…</p>}
          {rooms?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.empty)}</p>}
          {rooms?.map((r) => (
            <button key={r.id} onClick={() => setActive(r.id)}
                    className={`bbgo-settings-item text-left ${active === r.id ? "is-active" : ""}`}
                    data-testid={`chat-room-${r.id}`}>
              <span className="bbgo-text text-xs font-semibold">#{r.id}</span>
              <span className="bbgo-muted block truncate text-xs">
                {(r.lastText ?? "").slice(0, 60) || r.worktree || ""}
              </span>
            </button>
          ))}
        </div>
      </aside>
      <section className="bbgo-card flex min-w-0 flex-1 flex-col overflow-hidden p-3">
        {err && <p className="bbgo-gates-error mb-2" role="alert">{err}</p>}
        <div className="flex min-h-0 flex-1 flex-col gap-1.5 overflow-y-auto pr-1">
          {messages.map((m, i) => {
            const gateId = m.text.match(/\[PLAN\] \(gate ([a-z0-9-]+)\)/)?.[1];
            return (
              <div key={i} className="bbgo-item-row flex flex-col">
                <span className="bbgo-muted text-xs">
                  {m.sender} · {fmtTs(m.ts)}
                </span>
                <span className="bbgo-text whitespace-pre-wrap text-sm">{m.text}</span>
                {gateId && pendingGateIds.includes(gateId) && (
                  <div className="bbgo-chip flex gap-2" data-testid={`gate-${gateId}`}>
                    <span className="bbgo-muted text-xs">{t(msgs.gatePending)}</span>
                    <button className="bbgo-chip" data-testid={`gate-approve-${gateId}`}
                            onClick={() => void act(gateId, "approve")}>
                      {t(msgs.gateApprove)}
                    </button>
                    <button className="bbgo-chip" data-testid={`gate-reject-${gateId}`}
                            onClick={() => void act(gateId, "reject")}>
                      {t(msgs.gateReject)}
                    </button>
                  </div>
                )}
              </div>
            );
          })}
          <div ref={bottomRef} />
        </div>
        {active && (
          <form className="mt-2 flex gap-2" onSubmit={(e) => {
            e.preventDefault();
            onSend();
          }}>
            <input value={text} onChange={(e) => setText(e.target.value)}
                   placeholder={t(msgs.sendPh)} aria-label={t(msgs.send)}
                   className="bbgo-chip min-w-0 flex-1" />
            <button type="submit" className="bbgo-chip">{t(msgs.send)}</button>
          </form>
        )}
      </section>
    </div>
  );
}
