/**
 * RAI Cowork main window on the ui-v2 design system: brand bar (portal sidebar
 * gradient), session + sign-out, update banner, then chat | inbox.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { LogIn, LogOut, UserRound } from "lucide-react";

import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import { TimAvatar } from "@/components/kb/TimAvatar";

import { activeTransport, devLogin, webAuthenticated, webSignOut } from "../api";
import {
  type AuthStatus, type SsoProvider, authLogin, authProviders, authSignOut, authStatus, isDesktopHost, onAuthEvent, onRecordRequest,
  onTeachOpen, recordRequestTake, teachOpenTake,
} from "../ipc";
import { type RecordRequest, describeRefusedLink, readRecordRequest } from "../recordRequest";
import { describeAuthError, describeSession } from "../session";
import { readTeachOpen } from "../teachLive";
import { ASIDE_WIDTH_KEY, ChatAsideSplitter, readAsideWidth } from "./ChatAsideSplitter";
import { ChatPanel } from "./ChatPanel";
import { type InboxHandle, InboxPanel } from "./InboxPanel";
import { LoginPrompt } from "./LoginPrompt";
import { MachinePanel } from "./MachinePanel";
import { RunLivePanel } from "./RunLivePanel";
import { type TeachOpenRequest, TeachPanel } from "./TeachPanel";
import { UpdateBanner } from "./UpdateBanner";
import { useCoworkChat } from "./useCoworkChat";

const SIGNED_OUT: AuthStatus = { authenticated: false, username: null, expires_in_s: null, flow: "none" };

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
] as const;

type AsideTab = (typeof ASIDE_TABS)[number]["id"];

function LoginCard({ desktop, onDone, onError }: {
  desktop: boolean;
  onDone: (status: AuthStatus) => void;
  onError: (message: string) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  // Company-SSO buttons (R-7). A failed fetch leaves only the realm's own form:
  // the existing login keeps working, it just opens without a hint.
  const [providers, setProviders] = useState<readonly SsoProvider[]>([]);
  useEffect(() => {
    if (desktop) void authProviders().then(setProviders).catch(() => setProviders([]));
  }, [desktop]);
  const submit = (idp?: string) => {
    setBusy(true);
    const run = desktop
      ? authLogin(idp)
      : devLogin(username.trim(), password).then(() => ({ ...SIGNED_OUT, authenticated: true, username: username.trim() }));
    void run.then(onDone).catch((e: unknown) => onError(desktop ? describeAuthError(e) : `Đăng nhập không thành công: ${String(e)}`))
      .finally(() => setBusy(false));
  };
  return (
    <Card className="mx-auto mt-10 w-full max-w-md">
      <div className="flex flex-col items-center text-center">
        <TimAvatar size={56} />
        <h2 className="mt-3 text-xl font-semibold text-ink">Chào anh chị 👋</h2>
        <p className="mt-1 text-sm text-muted">Hỏi quy định, nhờ làm việc, theo dõi và duyệt — trong một cửa sổ.</p>
      </div>
      <form data-testid="login" className="mt-5 flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        {!desktop && (
          <>
            <Field label="Tài khoản" id="login-username">
              <TextInput id="login-username" data-testid="login-username" autoComplete="username"
                value={username} onChange={(e) => setUsername(e.target.value)} />
            </Field>
            <Field label="Mật khẩu" id="login-password">
              <TextInput id="login-password" data-testid="login-password" type="password" autoComplete="current-password"
                value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
          </>
        )}
        <Button type="submit" data-testid="login-submit" disabled={busy}>
          <LogIn className="h-4 w-4" aria-hidden="true" />{desktop ? "Đăng nhập bằng tài khoản công ty" : "Đăng nhập"}
        </Button>
        {desktop && providers.map((p) => (
          <Button key={p.alias} type="button" variant="ghost" data-testid={`login-sso-${p.alias}`} disabled={busy}
            onClick={() => submit(p.alias)}>
            <LogIn className="h-4 w-4" aria-hidden="true" />Đăng nhập bằng {p.label}
          </Button>
        ))}
        {desktop && <p className="text-center text-xs text-muted">Trình duyệt sẽ mở trang đăng nhập của công ty.</p>}
      </form>
    </Card>
  );
}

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
  const inbox = useRef<InboxHandle | null>(null);
  const register = useCallback((handle: InboxHandle) => { inbox.current = handle; }, []);
  const chat = useCoworkChat(transport, () => inbox.current?.refresh());
  // A teach step's recording request (R-4). Held here, not in the panel, so a
  // link that arrives while another tab is open still reaches "Máy này".
  const [recordRequest, setRecordRequest] = useState<RecordRequest | null>(null);
  const [linkError, setLinkError] = useState("");
  // R-1: a `rai-cowork://teach?id=…` link opens that teach session by id.
  const [teachOpen, setTeachOpen] = useState<TeachOpenRequest | null>(null);
  // R-16: the shift watched live in the "Lượt chạy" tab.
  const [liveRunId, setLiveRunId] = useState<string | null>(null);
  const openRun = useCallback((runId: string) => { setLiveRunId(runId); setAside("run"); }, []);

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

  const signOut = () => {
    const done = (next: AuthStatus) => { setStatus(next); chat.reset(); };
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
        {desktop && <UpdateBanner />}
        {authError && <ErrorNote message={authError} />}
        {linkError && <ErrorNote message={linkError} />}
        {desktop && status.authenticated && <LoginPrompt onOpen={() => setAside("machine")} />}
        {!status.authenticated ? (
          <LoginCard desktop={desktop} onDone={(s) => { setStatus(s); setAuthError(""); }} onError={setAuthError} />
        ) : (
          <div className="flex min-h-0 flex-1 gap-0">
            <ChatPanel chat={chat} onReview={(id) => void transport.review(id).catch((e: unknown) => setAuthError(String(e)))}
              onOpenRun={desktop ? openRun : undefined} />
            <ChatAsideSplitter width={asideWidth} onWidth={setAsideWidth} />
            <aside
              className="relative flex min-h-0 shrink-0 flex-col gap-3 overflow-y-auto"
              style={{ width: `${asideWidth}px` }}
            >
              {desktop && (
                <nav aria-label="Bảng bên" className="flex gap-1 rounded-xl border border-line bg-card-2 p-1">
                  {ASIDE_TABS.filter((tab) => tab.id !== "run" || liveRunId).map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      data-testid={`aside-tab-${tab.id}`}
                      aria-current={aside === tab.id ? "page" : undefined}
                      className={`flex-1 rounded-lg px-2 py-1.5 text-xs font-semibold transition ${
                        aside === tab.id ? "bg-card text-ink shadow-sm" : "text-muted hover:text-ink"
                      }`}
                      onClick={() => setAside(tab.id)}
                    >
                      {tab.label}
                    </button>
                  ))}
                </nav>
              )}
              <div className="min-h-0">
                {aside === "inbox" && (
                  <InboxPanel transport={transport} active={status.authenticated} register={register}
                    onDecided={(row) => chat.resumeRun(row.run_id)} />
                )}
                {aside === "machine" && (
                  <MachinePanel request={recordRequest} onRequestDone={() => setRecordRequest(null)} onOpenRun={openRun} />
                )}
                {aside === "teach" && <TeachPanel openRequest={teachOpen} />}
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
