/**
 * RAI Cowork main window on the ui-v2 design system: brand bar (portal sidebar
 * gradient), session + sign-out, update banner, then chat | inbox.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { LogOut, UserRound } from "lucide-react";

import { Button, ErrorNote } from "@/components/ui";
import { TimAvatar } from "@/components/kb/TimAvatar";

import { activeTransport, webAuthenticated, webSignOut } from "../api";
import {
  type AuthStatus, authSignOut, authStatus, isDesktopHost, onAuthEvent, onRecordRequest,
  onTeachOpen, recordRequestTake, teachOpenTake,
} from "../ipc";
import { type RecordRequest, describeRefusedLink, readRecordRequest } from "../recordRequest";
import { describeAuthError, describeSession } from "../session";
import { readTeachOpen } from "../teachLive";
import { ASIDE_WIDTH_KEY, ChatAsideSplitter, fitAsideWidth, readAsideWidth } from "./ChatAsideSplitter";
import { AppNotice } from "./AppNotice";
import { ChatPanel } from "./ChatPanel";
import { ConversationSidebar } from "./ConversationSidebar";
import { type InboxHandle, InboxPanel } from "./InboxPanel";
import { LoginCard, SIGNED_OUT } from "./LoginCard";
import { FolderPrompt } from "./FolderPrompt";
import { LoginPrompt } from "./LoginPrompt";
import { MachinePanel } from "./MachinePanel";
import { MyWorkPanel } from "./MyWorkPanel";
import { RunLivePanel } from "./RunLivePanel";
import { type TeachOpenRequest, TeachPanel } from "./TeachPanel";
import { UpdateBanner } from "./UpdateBanner";
import { useConversationResume } from "./useConversationResume";
import { useCoworkChat } from "./useCoworkChat";

/**
 * The right-hand surfaces. Three, not three windows: the inbox is what arrives,
 * "Máy này" is this machine as a tool surface (link, record, resume a shift
 * waiting for a login), "Dạy việc" is teaching a new one. Desktop only — the
 * web bundle has no host to ask, and the portal owns both surfaces there.
 */
const ASIDE_TABS = [
  { id: "inbox", label: "Hộp việc" },
  { id: "machine", label: "Máy này" },
  { id: "teach", label: "Dạy việc" },
  // Shown only while a shift is being watched (R-16): opened from a run card or
  // a waiting job, never an empty tab.
  { id: "run", label: "Lượt chạy" },
  // R-7 (cowork-chat-sessions): the caller's own runs + teach sessions.
  { id: "mine", label: "Việc của tôi" },
] as const;

type AsideTab = (typeof ASIDE_TABS)[number]["id"];

/** Tabs that need no host — all the plain-web bundle shows (it reads them through `/api`). */
const WEB_TABS: readonly AsideTab[] = ["inbox", "mine"];

export function CoworkApp() {
  const desktop = isDesktopHost();
  const transport = useRef(activeTransport()).current;
  const [status, setStatus] = useState<AuthStatus>(() => ({ ...SIGNED_OUT, authenticated: !desktop && webAuthenticated() }));
  const [authError, setAuthError] = useState("");
  const [aside, setAside] = useState<AsideTab>("inbox");
  // R-1 (cowork-teach-ux): người dùng kéo rộng/hẹp cột bên; nhớ qua lần mở sau.
  const [asideWidth, setAsideWidth] = useState<number>(readAsideWidth);
  useEffect(() => {
    try {
      localStorage.setItem(ASIDE_WIDTH_KEY, String(asideWidth));
    } catch {
      /* localStorage không khả dụng (chế độ riêng tư) — bỏ qua, chỉ mất nhớ width */
    }
  }, [asideWidth]);
  const [windowWidth, setWindowWidth] = useState(() => window.innerWidth);
  const asideShown = fitAsideWidth(asideWidth, windowWidth);
  useEffect(() => {
    const fit = () => setWindowWidth(window.innerWidth);
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);
  const inbox = useRef<InboxHandle | null>(null);
  const register = useCallback((handle: InboxHandle) => { inbox.current = handle; }, []);
  // R-6: a finished turn moves its conversation to the top of the sidebar.
  const [turnsDone, setTurnsDone] = useState(0);
  const onTurnDone = useCallback(() => setTurnsDone((n) => n + 1), []);
  const chat = useCoworkChat(transport, () => inbox.current?.refresh(), onTurnDone);
  const resume = useConversationResume(chat, transport);
  // A teach step's recording request (R-4). Held here, not in the panel, so a
  // link that arrives while another tab is open still reaches "Máy này".
  const [recordRequest, setRecordRequest] = useState<RecordRequest | null>(null);
  const [linkError, setLinkError] = useState("");
  // R-1: a `rai-cowork://teach?id=…` link opens that teach session by id.
  const [teachOpen, setTeachOpen] = useState<TeachOpenRequest | null>(null);
  // R-16: the shift watched live in the "Lượt chạy" tab.
  const [liveRunId, setLiveRunId] = useState<string | null>(null);
  const openRun = useCallback((runId: string) => { setLiveRunId(runId); setAside("run"); }, []);
  const openTeach = useCallback((sessionId: string) => {
    setTeachOpen((prev) => ({ sessionId, nonce: (prev?.nonce ?? 0) + 1 }));
    setAside("teach");
  }, []);
  // cowork-teach-record-step R-6: phiên "Dạy việc" đang mở, giữ ở app để khi rời
  // tab (sang "Máy này" ghi) rồi quay lại thì mở LẠI đúng phiên (TeachPanel bị
  // unmount theo tab nên state cục bộ của nó không sống qua lần chuyển). Ref —
  // không phải state — vì nó chỉ cần được ĐỌC khi quay lại, không để render.
  const teachSessionId = useRef<string | null>(null);
  const onTeachSession = useCallback((id: string | null) => { teachSessionId.current = id; }, []);

  // Quay lại tab "Dạy việc": nếu có phiên đang dở mà panel sắp mount trống, mở
  // lại đúng phiên đó (R-6). Chỉ chạy khi VÀO tab teach; `openTeach` tăng nonce
  // nên TeachPanel hydrate lại từ `GET /teach/{id}` — không bịa state cục bộ.
  useEffect(() => {
    if (aside !== "teach") return;
    const id = teachSessionId.current;
    if (id && teachOpen?.sessionId !== id) openTeach(id);
    // Chủ đích chỉ phụ thuộc `aside`: mở lại một lần khi vào tab, không theo dõi
    // teachOpen (tránh vòng lặp với chính onSessionChange).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [aside]);

  useEffect(() => {
    if (!desktop) return;
    const take = (payload: unknown) => {
      const event = readRecordRequest(payload);
      if (event?.kind === "request") {
        setRecordRequest(event.request);
        setLinkError("");
        setAside("machine");
      } else if (event?.kind === "refused") {
        setLinkError(describeRefusedLink());
      }
    };
    const pending = onRecordRequest(take);
    // The link that launched the app arrived before this listener existed.
    void recordRequestTake().then(take).catch(() => {});
    return () => {
      void pending.then((off) => off());
    };
  }, [desktop]);

  useEffect(() => {
    if (!desktop) return;
    const take = (payload: unknown) => {
      const link = readTeachOpen(payload);
      if (link && "sessionId" in link) {
        setTeachOpen((prev) => ({ sessionId: link.sessionId, nonce: (prev?.nonce ?? 0) + 1 }));
        setLinkError("");
        setAside("teach");
      } else if (link) {
        setLinkError("Liên kết mở phiên dạy việc từ Portal không hợp lệ. Mở lại phiên trên Portal rồi bấm “Mở trên Cowork”.");
      }
    };
    const pending = onTeachOpen(take);
    // A host error on the cold-start link is said, not swallowed (review CW-9).
    void teachOpenTake().then(take).catch((e: unknown) =>
      setLinkError(`Không đọc được liên kết mở phiên dạy việc từ Portal (${String(e)}). Mở lại phiên trên Portal rồi bấm “Mở trên Cowork”.`));
    return () => {
      void pending.then((off) => off());
    };
  }, [desktop]);

  useEffect(() => {
    if (!desktop) return;
    void onAuthEvent((event) => {
      setStatus(event.status);
      setAuthError(event.error ? describeAuthError(event.error) : "");
    });
    void authStatus().then(setStatus);
  }, [desktop]);

  // Owner-only threads (R-6): another person signing in on this machine never sees
  // the previous one's open conversation, even one whose load was still in flight.
  const [lastUser, shownUser] = [useRef<string | null>(null), useRef<string | null>(null)];
  const { startNew } = resume;
  useEffect(() => {
    const user = status.authenticated ? status.username : null;
    if (user && lastUser.current && user !== lastUser.current) {
      startNew();
      teachSessionId.current = null; setLiveRunId(null); setAside((tab) => (tab === "run" ? "inbox" : tab));
    }
    // Cleared when someone LEAVES: a link that arrives after that belongs to whoever comes.
    if (shownUser.current && user !== shownUser.current) { setTeachOpen(null); setRecordRequest(null); }
    shownUser.current = user;
    if (user) lastUser.current = user;
  }, [startNew, status.authenticated, status.username]);

  const signOut = () => {
    const done = (next: AuthStatus) => { setStatus(next); resume.startNew(); };
    if (desktop) void authSignOut().then(done).catch((e: unknown) => setAuthError(describeAuthError(e)));
    else { webSignOut(); done(SIGNED_OUT); }
  };

  return (
    // R-1 (cowork-chat-sessions): the window never scrolls — #app is the clipped,
    // positioned root; only the chat feed and the aside scroll inside it.
    <div id="app" data-authenticated={String(status.authenticated)}
      className="relative flex h-screen flex-col overflow-hidden bg-bg text-ink">
      <header className="bg-sidebar-gradient flex items-center justify-between gap-3 px-5 py-3 text-sidebar-ink">
        <div className="flex items-center gap-3">
          <TimAvatar size={32} />
          <div>
            <h1 className="text-base font-semibold leading-tight">RAI Cowork</h1>
            <p className="text-xs text-sidebar-muted">Nhân viên số của anh chị</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <p data-testid="auth-status" className="flex items-center gap-1.5 text-xs text-sidebar-muted">
            <UserRound className="h-3.5 w-3.5" aria-hidden="true" />{describeSession(status.authenticated, status.username)}
          </p>
          {status.authenticated && (
            <Button variant="ghost" data-testid="sign-out" className="px-3 py-1 text-xs" onClick={signOut}>
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />Đăng xuất
            </Button>
          )}
        </div>
      </header>
      <div className="flex min-h-0 flex-1 flex-col gap-4 p-5">
        {/* Every Tauri host — desktop, iOS and Android (`isTauri`); not the plain-web bundle (R-7). */}
        {desktop && <UpdateBanner />}
        {authError && <AppNotice message={authError} onClose={() => setAuthError("")} />}
        {linkError && <AppNotice message={linkError} onClose={() => setLinkError("")} />}
        {resume.error && <div data-testid="conversation-error"><ErrorNote message={resume.error} /></div>}
        {desktop && status.authenticated && <FolderPrompt key={`folder-${status.username ?? ""}`} />}
        {desktop && status.authenticated && <LoginPrompt key={`login-${status.username ?? ""}`} onOpen={() => setAside("machine")} />}
        {!status.authenticated ? (
          <LoginCard desktop={desktop} onDone={(s) => { setStatus(s); setAuthError(""); }} onError={setAuthError} />
        ) : (
          // Keyed by the person: nothing a panel loaded for one is shown to the next (#3301).
          <div key={status.username ?? ""} className="flex min-h-0 flex-1 gap-0">
            <ConversationSidebar transport={transport} activeId={chat.activeConversation} refreshKey={turnsDone}
              onOpen={resume.open} onNew={resume.startNew}
              onHidden={(id) => { if (id === chat.activeConversation) resume.startNew(); }} />
            <ChatPanel chat={chat} onReview={(id) => (desktop
                // A ticket that is gone may have a successor: the inbox must know it.
                ? transport.review(id).catch((e: unknown) => { inbox.current?.refresh(); throw e; })
                : setAside("inbox"))}
              onOpenRun={desktop ? openRun : undefined} onLoadOlder={resume.loadOlder} loadingOlder={resume.loadingOlder} />
            <ChatAsideSplitter width={asideShown} onWidth={setAsideWidth} />
            <aside
              className="flex min-h-0 shrink-0 flex-col gap-3"
              style={{ width: `${asideShown}px` }}
            >
              {/* The web bundle has only the host-free tabs (Hộp việc, Việc của tôi). */}
              <nav aria-label="Bảng bên" className="flex shrink-0 gap-0.5 overflow-x-auto rounded-xl border border-line bg-card-2 p-1">
                {ASIDE_TABS.filter((tab) => (desktop ? tab.id !== "run" || liveRunId : WEB_TABS.includes(tab.id))).map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    data-testid={`aside-tab-${tab.id}`}
                    aria-current={aside === tab.id ? "page" : undefined}
                    className={`flex-auto cursor-pointer whitespace-nowrap rounded-lg px-1.5 py-2 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                      aside === tab.id ? "bg-card text-ink shadow-sm" : "text-muted hover:text-ink"
                    }`}
                    onClick={() => setAside(tab.id)}
                  >
                    {tab.label}
                  </button>
                ))}
              </nav>
              {/* Only what is under the tabs scrolls: a long list must neither squeeze nor carry them away. */}
              <div data-testid="aside-body" className="relative min-h-0 flex-1 overflow-y-auto">
                {aside === "inbox" && (
                  <InboxPanel transport={transport} active={status.authenticated} register={register}
                    onDecided={(row) => chat.resumeRun(row.run_id)} />
                )}
                {aside === "machine" && (
                  <MachinePanel request={recordRequest} onRequestDone={() => setRecordRequest(null)} onOpenRun={openRun} />
                )}
                {aside === "teach" && (
                  <TeachPanel
                    openRequest={teachOpen}
                    onSessionChange={onTeachSession}
                    onRecordStep={(request) => {
                      // R-4 + review P2: đi qua CÙNG validator với đường deep-link
                      // (readRecordRequest) — một bất biến gác cả hai nguồn, không
                      // bind theo payload chưa kiểm. Giá trị từ server luôn hợp lệ;
                      // nếu không, báo lỗi như link hỏng thay vì ghi nhầm bước.
                      const event = readRecordRequest(request);
                      if (event?.kind === "request") {
                        setRecordRequest(event.request);
                        setLinkError("");
                        setAside("machine");
                      } else {
                        setLinkError(describeRefusedLink());
                      }
                    }}
                  />
                )}
                {aside === "mine" && (
                  <MyWorkPanel transport={transport} onOpenRun={desktop ? openRun : undefined}
                    onOpenTeach={desktop ? openTeach : undefined} onOpenConversation={resume.open} />
                )}
                {aside === "run" && liveRunId && (
                  <RunLivePanel runId={liveRunId} chat={chat} onClose={() => { setLiveRunId(null); setAside("inbox"); }} />
                )}
              </div>
            </aside>
          </div>
        )}
      </div>
    </div>
  );
}
