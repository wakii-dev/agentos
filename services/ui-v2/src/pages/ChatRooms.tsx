import { useEffect, useRef, useState } from "react";
import { GatesBar } from "@/components/company/GatesBar";
import { defineMessages, t } from "@/lib/i18n";
import {
  fetchChatRooms,
  fetchRoomGates,
  fetchLiveBots,
  fetchRoomMessages,
  resolveGate,
  sendRoomMessage,
  setRoomCaptain,
  fetchWatchdog,
  type ChatMessage,
  type ChatRoom,
  type WatchFinding,
  type LiveBot,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.chat.title", defaultMessage: "Team chat", description: "Tiêu đề trang chat" },
  empty: { id: "shell.chat.empty", defaultMessage: "Chưa có room nào", description: "Empty rooms" },
  sendPh: { id: "shell.chat.send-ph", defaultMessage: "Nhập tin…", description: "Placeholder ô gửi tin" },
  send: { id: "shell.chat.send", defaultMessage: "Gửi", description: "Nút gửi" },
  loadErr: { id: "shell.chat.load-err", defaultMessage: "Không tải được chat", description: "Lỗi tải chat" },
  captain: { id: "shell.chat.captain", defaultMessage: "Captain", description: "Nhãn captain trực room" },
  captainNone: { id: "shell.chat.captain-none", defaultMessage: "— trống —", description: "Captain chưa gắn" },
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
  answered: {
    id: "shell.chat.answered",
    defaultMessage: "đã trả lời",
    description: "Card option đã có người trả lời",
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
  const [roomGateIds, setRoomGateIds] = useState<string[]>([]);
  const [bots, setBots] = useState<LiveBot[]>([]);
  const [findings, setFindings] = useState<WatchFinding[]>([]);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const loadRooms = () => {
    fetchChatRooms().then(setRooms).catch(() => setRooms([]));
  };
  useEffect(loadRooms, []);
  useEffect(() => {
    fetchLiveBots().then(setBots).catch(() => setBots([]));
  }, []);

  const onCaptain = (roomId: string, sessionId: string) => {
    setRoomCaptain(roomId, sessionId)
      .then(loadRooms)
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };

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
      fetchWatchdog()
        .then((f) => {
          if (!stop) setFindings(f);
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
      .then(() => fetchRoomGates(active).then(setRoomGateIds))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };

  return (
    <div className="flex h-full min-h-0 w-full gap-4">
      <aside className="bbgo-card flex w-72 shrink-0 flex-col overflow-hidden p-3">
        <h2 className="bbgo-text mb-2 text-sm font-semibold">{t(msgs.title)}</h2>
        <div className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto">
          {rooms === null && <p className="bbgo-muted text-xs">…</p>}
          {rooms?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.empty)}</p>}
          {rooms?.map((r) => (
            <div key={r.id} className={active === r.id ? "is-active" : ""}>
            <button onClick={() => setActive(r.id)}
                    className="bbgo-settings-item text-left"
                    data-testid={`chat-room-${r.id}`}>
              <span className="bbgo-text text-xs font-semibold">#{r.id}</span>
              <span className="bbgo-muted block truncate text-xs">
                {(r.lastText ?? "").slice(0, 60) || r.worktree || ""}
              </span>
            </button>
            <div className="flex items-center gap-1 px-2 pb-1" data-testid={`captain-${r.id}`}>
              <span className="bbgo-muted text-[10px]">{t(msgs.captain)}:</span>
              <select value={r.captainSessionId ?? ""}
                      onChange={(e) => void onCaptain(r.id, e.target.value)}
                      className="bbgo-chip min-w-0 flex-1 text-[10px]"
                      aria-label={`${t(msgs.captain)} #${r.id}`}>
                <option value="">{t(msgs.captainNone)}</option>
                {bots.map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </div>
            </div>
          ))}
        </div>
      </aside>
      <section className="bbgo-card flex min-w-0 flex-1 flex-col overflow-hidden p-3">
        {err && <p className="bbgo-gates-error mb-2" role="alert">{err}</p>}
        <GatesBar gates={[]} sentIds={new Set<string>()} findings={findings}
                  onSelectBot={() => {}}
                  onResolve={(g, res) => resolveGate(g.gateId, res).then(() =>
                    fetchRoomGates(active).then(setRoomGateIds))}
                  unassigned />
        <div className="flex min-h-0 flex-1 flex-col gap-1.5 overflow-y-auto pr-1">
          {messages.map((m, i) => {
            const gateId = m.text.match(/\[PLAN\] \(gate ([a-z0-9-]+)\)/)?.[1];
            // (owner 27/12) card option: [OPTIONS:<id>] câu hỏi \n - lựa chọn 1 \n - lựa chọn 2
            const optMatch = m.text.match(/\[OPTIONS:([a-z0-9-]+)\] *([^\n]*)\n((?:- .*\n?)+)/);
            const optId = optMatch?.[1];
            const optQ = optMatch?.[2]?.trim() || "";
            const optList = optMatch?.[3]?.trim().split("\n").map((l) => l.replace(/^-\s*/, "")).filter(Boolean) || [];
            const answered = optId && messages.some((x) => x.text.includes(`[OPTIONS:${optId}]`) && x.sender !== m.sender);
            return (
              <div key={i} className="bbgo-item-row flex flex-col">
                <span className="bbgo-muted text-xs">
                  {m.sender} · {fmtTs(m.ts)}
                </span>
                <span className="bbgo-text whitespace-pre-wrap text-sm">
                  {optMatch ? m.text.split("\n")[0].replace(/\[OPTIONS:[a-z0-9-]+\]\s*/, "") : m.text}
                </span>
                {optMatch && (
                  <div className="bbgo-chip flex flex-col gap-1" data-testid={`options-${optId}`}>
                    {optQ && <span className="bbgo-muted text-xs">{optQ}</span>}
                    {optList.map((o) => (
                      <button key={o} disabled={!!answered}
                              className="bbgo-chip text-left"
                              data-testid={`option-${optId}-${o.slice(0, 12)}`}
                              onClick={() => {
                                if (!active) return;
                                sendRoomMessage(active, `[OPTIONS:${optId}] ${o}`)
                                  .then(() => fetchRoomMessages(active).then(setMessages))
                                  .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
                              }}>
                        {answered ? "✓ " : "○ "}{o}
                      </button>
                    ))}
                    {answered && <span className="bbgo-muted text-[10px]" data-testid="options-answered">{t(msgs.answered)}</span>}
                  </div>
                )}
                {gateId && roomGateIds.includes(gateId) && (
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
