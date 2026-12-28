// Copy người dùng đi qua defineMessages; các chữ còn lại là label dữ liệu/tooltip.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { dispatchTask, fetchBotTasks, fetchChatHistory, getChat, sendChat, type ChatInfo } from "@/lib/session";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { ChatMessage, MarkdownText, classify } from "@/components/company/ChatMessage";

const msgs = defineMessages({
  session: { id: "shell.session.title", defaultMessage: "Phiên làm việc", description: "Tiêu đề panel session" },
  chatHere: { id: "shell.session.chat-here", defaultMessage: "Nhắn tin cho worker…", description: "Placeholder chat session" },
  send: { id: "shell.session.send", defaultMessage: "Gửi", description: "Nút gửi tin nhắn" },
  chatSoon: { id: "shell.session.chat-soon", defaultMessage: "Repo chưa nối orca — chat mở khi binding sẵn sàng", description: "Chú thích chat chưa nối" },
  terminal: { id: "shell.session.terminal", defaultMessage: "Worker terminal — chỉ xem. Nhắn tin qua captain trong Phase giao việc.", description: "Worker terminal chỉ xem qua portal" },
  transcript: { id: "shell.session.transcript", defaultMessage: "Transcript", description: "Nhãn transcript" },
  empty: { id: "shell.session.empty", defaultMessage: "Chưa có tin nhắn — nói chuyện với worker tại đây.", description: "Chat rỗng" },
  replying: { id: "shell.session.replying", defaultMessage: "đang trả lời", description: "Chỉ báo worker đang soạn trả lời" },
  tabChat: { id: "shell.session.tab-chat", defaultMessage: "Chat", description: "Tab chat trong panel" },
  tabTasks: { id: "shell.session.tab-tasks", defaultMessage: "Tasks", description: "Tab tasks trong panel" },
  tabInfo: { id: "shell.session.tab-info", defaultMessage: "Info", description: "Tab thông tin trong panel" },
  noTasks: { id: "shell.session.no-tasks", defaultMessage: "Chưa có task orca nào gắn với bot này", description: "Empty state tasks trong panel" },
  taskResult: { id: "shell.session.task-result", defaultMessage: "kết quả", description: "Nhãn kết quả task" },
  taskDeps: { id: "shell.session.task-deps", defaultMessage: "chờ", description: "Deps DAG của task trong panel" },
  taskRequestedBy: { id: "shell.session.task-requested-by", defaultMessage: "yêu cầu bởi", description: "Bot đã đề ra task" },
  tsCreated: { id: "shell.session.ts-created", defaultMessage: "tạo", description: "Mốc tạo task" },
  tsDispatched: { id: "shell.session.ts-dispatched", defaultMessage: "giao", description: "Mốc giao task" },
  tsDone: { id: "shell.session.ts-done", defaultMessage: "xong", description: "Mốc hoàn thành task" },
  dispatchPlaceholder: { id: "shell.session.dispatch-spec", defaultMessage: "Mô tả việc cần giao…", description: "Placeholder spec giao việc" },
  dispatchTitlePlaceholder: { id: "shell.session.dispatch-title", defaultMessage: "Tiêu đề (tuỳ chọn)", description: "Placeholder title giao việc" },
  dispatchCta: { id: "shell.session.dispatch-cta", defaultMessage: "Giao task", description: "Nút giao việc vào DAG" },
  infoKind: { id: "shell.session.info-kind", defaultMessage: "Loại", description: "Nhãn loại session" },
  infoState: { id: "shell.session.info-state", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  infoRepo: { id: "shell.session.info-repo", defaultMessage: "Repo/Workspace", description: "Nhãn repo" },
  infoLast: { id: "shell.session.info-last", defaultMessage: "Tin nhắn cuối", description: "Nhãn tin nhắn cuối" },
});

export type Msg = { who: "me" | "worker" | "system"; text: string; kind?: "text" | "gate" | "error" | "system" };

/**
 * Panel phiên — Phase 2B CHAT THẬT: POST /chat/{id} → RPC agent.send tới // naming-ignore: tên field/key của orca
 * worker; poll GET /chat/{id} 2.5s để bóc lastAssistantMessage mới. Worker
 * chưa nối orca (bound=false) → giữ placeholder trung thực.
 */
export function SessionPanel({ bot, onClose, orgId }: { bot: BotBubble; onClose: () => void; orgId?: string }) {
  const [chatMsgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [live, setLive] = useState<ChatInfo | null>(null);
  const [tab, setTab] = useState<"chat" | "tasks" | "info">("chat");
  const [tasks, setTasks] = useState<BotTask[] | null>(null);
  const [dispatchSpec, setDispatchSpec] = useState("");
  const [dispatchTitle, setDispatchTitle] = useState("");
  const [dispatching, setDispatching] = useState(false);
  const [dispatchError, setDispatchError] = useState<string | null>(null);
  const [width, setWidth] = useState(384);
  const resizing = useRef<{ px: number; startW: number } | null>(null);
  const lastSeen = useRef<string | null>(null);
  const lastSig = useRef<string>("");
  const pendingMe = useRef<string | null>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const bound = bot.bound !== false;
  const isTerminal = live?.kind === "terminal";

  // History: nạp transcript gốc khi mở panel (trước poll; terminal cũng có)
  useEffect(() => {
    let alive = true;
    lastSig.current = "";
    pendingMe.current = null;
    fetchChatHistory(bot.id, 200)
      .then((hist) => {
        if (!alive || hist.length === 0) return;
        const mapped = hist.map((m) => ({ who: m.who, text: m.text, kind: classify(m.text) }));
        lastSig.current = JSON.stringify(hist.map((m) => [m.who, m.text]));
        setMsgs(mapped);
        const lastWorker = [...hist].reverse().find((m) => m.who === "worker");
        if (lastWorker) lastSeen.current = lastWorker.text; // poll không nhắc lại tin cũ
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [bot.id]);

  // Tasks orca của bot — nạp lần đầu khi mở tab
  useEffect(() => {
    if (tab === "tasks" && tasks === null) {
      fetchBotTasks(bot.id).then(setTasks).catch(() => setTasks([]));
    }
  }, [tab, tasks, bot.id]);

  // poll phản hồi — chỉ khi bot nối orca thật
  useEffect(() => {
    if (!bound) return;
    let alive = true;
    const tick = async () => {
      try {
        const info = await getChat(bot.id);
        if (!alive) return;
        setLive(info);
        if (Array.isArray(info.messages) && info.messages.length > 0) {
          const hasPending = pendingMe.current
            ? info.messages.some((m) => m.who === "me" && m.text.trim() === pendingMe.current)
            : true;
          if (hasPending) {
            pendingMe.current = null;
            const sig = JSON.stringify(info.messages.map((m) => [m.who, m.text]));
            if (sig !== lastSig.current) {
              lastSig.current = sig;
              setMsgs(info.messages.map((m) => ({ who: m.who, text: m.text, kind: classify(m.text) })));
            }
          }
          const lastMsg = info.messages[info.messages.length - 1];
          const lastWorker = [...info.messages].reverse().find((m) => m.who === "worker");
          if (lastWorker) lastSeen.current = lastWorker.text;
          if (info.state !== "working" && lastMsg?.who === "worker" && !pendingMe.current) {
            setWaiting(false);
          } else if (info.state === "working") {
            setWaiting(true);
          }
          return;
        }
        const msg = info.lastAssistantMessage;
        if (msg && msg !== lastSeen.current) {
          lastSeen.current = msg;
          setWaiting(false);
          setMsgs((prev) => [...prev, { who: "worker", text: msg, kind: classify(msg) }]);
        }
      } catch {
        /* poll lỗi: giữ phiên, thử tick sau */
      }
    };
    tick();
    const iv = setInterval(tick, 2500);
    return () => {
      alive = false;
      clearInterval(iv);
    };
  }, [bot.id, bound]);

  // Chat behavior chuẩn: mở panel = nằm dưới cùng; tin mới tự dính đáy TRỪ KHI
  // user đang đọc lên trên (scroll cách đáy > 40px thì không kéo xuống).
  const pinned = useRef(true);
  useEffect(() => {
    if (!pinned.current) return;
    // 2 frame: chờ history/markdown layout xong rồi mới neo đáy
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const el = listRef.current;
        if (el) el.scrollTop = el.scrollHeight;
      });
    });
  }, [chatMsgs.length, tab]);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || sending || !bound) return;
    setSending(true);
    pendingMe.current = text;
    setMsgs((prev) => [...prev, { who: "me", text }]);
    setDraft("");
    try {
      await sendChat(bot.id, text);
      setWaiting(true);
    } catch {
      pendingMe.current = null;
      setMsgs((prev) => [...prev, { who: "worker", text: "(gửi lỗi — thử lại; nếu lặp lại xem log api)", kind: "error" }]);
    } finally {
      setSending(false);
    }
  }

  return (
    <aside className="bbgo-card relative flex min-h-0 flex-1 shrink-0 flex-col p-4" style={{ width }} data-testid="session-panel">
      {/* tay cầm resize mép trái */}
      <div
        role="separator"
        aria-orientation="vertical"
        className="absolute inset-y-0 -left-1 w-2 cursor-col-resize touch-none"
        onPointerDown={(e) => {
          e.stopPropagation();
          (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
          resizing.current = { px: e.clientX, startW: width };
        }}
        onPointerMove={(e) => {
          const r = resizing.current;
          if (!r) return;
          // kéo sang trái (clientX giảm) → panel rộng ra
          setWidth(Math.min(640, Math.max(300, r.startW + (r.px - e.clientX))));
        }}
        onPointerUp={() => {
          resizing.current = null;
        }}
      />
      <div className="flex items-center">
        <h2 className="text-base font-semibold bbgo-text">
          {bot.name} <span className="bbgo-muted">· {t(msgs.session)}</span>
        </h2>
        <button onClick={onClose} aria-label="close" className="bbgo-muted ml-auto text-lg hover:text-white">×</button>
      </div>
      <p className="mt-1 text-sm">
        <span className="font-mono text-hud-amber">{live?.state ?? bot.status}</span>
      </p>

      {/* Tab kiểu app orca: Chat / Tasks / Info — mọi thông tin của bot 1 chỗ */}
      <div className="mt-2 flex gap-1" role="tablist">
        {(["chat", "tasks", "info"] as const).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k}
                  data-testid={`panel-tab-${k}`}
                  className={`bbgo-chip ${tab === k ? "is-active" : ""}`}
                  onClick={() => setTab(k)}>
            {k === "chat" ? t(msgs.tabChat) : k === "tasks" ? t(msgs.tabTasks) : t(msgs.tabInfo)}
          </button>
        ))}
      </div>

      {tab === "info" ? (
        <dl className="mt-3 flex flex-col gap-2 text-sm">
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.infoKind)}</dt>
            <dd className="bbgo-text font-mono text-xs">{live?.kind ?? bot.kind}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.infoState)}</dt>
            <dd className="bbgo-text font-mono text-xs">{live?.state ?? bot.status}</dd>
          </div>
          {bot.repo && (
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.infoRepo)}</dt>
              <dd className="bbgo-text font-mono text-xs">{bot.repo}</dd>
            </div>
          )}
          {live?.lastAssistantMessage && (
            <div className="flex flex-col gap-1">
              <dt className="bbgo-muted">{t(msgs.infoLast)}</dt>
              <dd className="bbgo-card-row px-2 py-1.5 text-xs bbgo-text">
                <MarkdownText text={live.lastAssistantMessage} />
              </dd>
            </div>
          )}
        </dl>
      ) : tab === "tasks" ? (
        <>
          {/* Giao việc mới → DAG of orca (runUse + taskCreate qua api) */}
          <form className="mt-3 flex flex-col gap-2" data-testid="dispatch-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  const spec = dispatchSpec.trim();
                  if (!spec || dispatching) return;
                  setDispatching(true);
                  setDispatchError(null);
                  dispatchTask({ spec, title: dispatchTitle.trim() || undefined, botId: bot.id, orgId })
                    .then(() => {
                      setDispatchSpec("");
                      setDispatchTitle("");
                      setTasks(null); // refetch lần mở tab sau
                    })
                    .catch((err: unknown) => {
                      setDispatchError(err instanceof Error ? err.message : String(err));
                    })
                    .finally(() => setDispatching(false));
                }}>
            <textarea
              value={dispatchSpec}
              onChange={(e) => setDispatchSpec(e.target.value)}
              placeholder={t(msgs.dispatchPlaceholder)}
              rows={2}
              className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              data-testid="dispatch-spec"
            />
            <div className="flex gap-2">
              <input
                value={dispatchTitle}
                onChange={(e) => setDispatchTitle(e.target.value)}
                placeholder={t(msgs.dispatchTitlePlaceholder)}
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              />
              <button type="submit" disabled={dispatching || !dispatchSpec.trim()} className="bbgo-chip">
                {t(msgs.dispatchCta)}
              </button>
            </div>
            {dispatchError && (
              <p className="text-xs" role="alert" data-testid="dispatch-error"
                 style={{ color: "#fb7185" }}>{dispatchError}</p>
            )}
          </form>
          <div className="bbgo-botd-list mt-3" data-testid="panel-tasks">
          {tasks === null && <p className="bbgo-muted text-xs">…</p>}
          {tasks?.length === 0 && <p className="bbgo-muted text-xs">{t(msgs.noTasks)}</p>}
          {tasks?.map((task) => (
            <div key={task.taskId} className="bbgo-botd-task" data-status={task.status}>
              <div className="flex items-center gap-2">
                <span className={`bbgo-task-pill st-${task.status}`}>{task.status}</span>
                <span className="bbgo-text text-xs font-semibold">{task.title}</span>
              </div>
              {task.spec && task.spec !== task.title && (
                <p className="bbgo-muted mt-1 text-xs">
                  {task.spec.length > 200 ? `${task.spec.slice(0, 200)}…` : task.spec}
                </p>
              )}
              {task.depTitles && task.depTitles.length > 0 && (
                <p className="bbgo-muted mt-1 text-xs">
                  {t(msgs.taskDeps)}: {task.depTitles.join(" → ")}
                </p>
              )}
              {task.requestedBy && (
                <p className="bbgo-muted mt-1 text-xs">
                  {t(msgs.taskRequestedBy)}: {task.requestedBy}
                </p>
              )}
              {(task.createdAt || task.dispatchedAt || task.completedAt) && (
                <p className="bbgo-muted mt-1 text-xs font-mono">
                  {[
                    task.createdAt ? `${t(msgs.tsCreated)} ${task.createdAt.slice(0, 16).replace("T", " ")}` : null,
                    task.dispatchedAt ? `${t(msgs.tsDispatched)} ${task.dispatchedAt.slice(5, 16).replace("T", " ")}` : null,
                    task.completedAt ? `${t(msgs.tsDone)} ${task.completedAt.slice(5, 16).replace("T", " ")}` : null,
                  ].filter(Boolean).join(" · ")}
                </p>
              )}
              {task.result && (
                <p className="bbgo-muted mt-1 text-xs">{t(msgs.taskResult)}: {task.result}</p>
              )}
            </div>
          ))}
          </div>
        </>
      ) : bound && isTerminal ? (
        <>
          <h3 className="mt-3 text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
          <p className="mt-2 text-sm bbgo-muted">{t(msgs.terminal)}</p>
          {chatMsgs.length === 0 ? (
            live?.lastAssistantMessage ? (
              <div className="bbgo-card-row mt-2 px-2 py-1.5 text-sm">
                <span className="mr-2 font-mono text-xs text-hud-amber">{bot.name}</span>
                <div className="bbgo-text"><MarkdownText text={live.lastAssistantMessage} /></div>
              </div>
            ) : (
              <p className="mt-2 text-sm bbgo-muted">{t(msgs.empty)}</p>
            )
          ) : (
            <ul ref={listRef} className="bbgo-chat-list mt-2 flex flex-col gap-2 overflow-auto text-sm"
                    onScroll={(e) => {
                      const el = e.currentTarget;
                      pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
                    }}>
              {chatMsgs.map((m, i) => (
                <ChatMessage key={i} msg={m} botName={bot.name} />
              ))}
            </ul>
          )}
          <form onSubmit={onSubmit} className="mt-3">
            <button type="submit" disabled className="bbgo-chip w-full opacity-50">
              {t(msgs.terminal)}
            </button>
          </form>
        </>
      ) : bound ? (
        <>
          <h3 className="mt-3 text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
          {chatMsgs.length === 0 ? (
            <p className="mt-2 text-sm bbgo-muted">{t(msgs.empty)}</p>
          ) : (
            <ul ref={listRef} className="bbgo-chat-list mt-2 flex flex-col gap-2 overflow-auto text-sm"
                    onScroll={(e) => {
                      const el = e.currentTarget;
                      pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
                    }}>
              {chatMsgs.map((m, i) => (
                <ChatMessage key={i} msg={m} botName={bot.name} />
              ))}
            </ul>
          )}
          {waiting && (
            <p className="mt-2 flex items-center gap-2 text-sm bbgo-muted" data-testid="replying">
              <span className="bbgo-typing" aria-hidden><i /><i /><i /></span>
              {t(msgs.replying)}…
            </p>
          )}
          <form onSubmit={onSubmit} className="mt-3 flex gap-2">
            {isTerminal ? (
              <p className="min-w-0 flex-1 text-sm bbgo-muted">{t(msgs.terminal)}</p>
            ) : (
              <input
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder={t(msgs.chatHere)}
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text"
              />
            )}
            <button type="submit" disabled={sending || isTerminal || !draft.trim()} className="bbgo-chip">
              {t(msgs.send)}
            </button>
          </form>
        </>
      ) : (
        <>
          <h3 className="mt-3 text-xs font-bold uppercase tracking-widest bbgo-muted">{t(msgs.transcript)}</h3>
          <p className="mt-2 text-sm bbgo-muted">{t(msgs.chatSoon)}</p>
        </>
      )}
    </aside>
  );
}
