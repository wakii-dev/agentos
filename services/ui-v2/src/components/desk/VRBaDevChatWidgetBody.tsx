/* eslint-disable formatjs/no-literal-string-in-jsx */
import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import { auth, signInWithGoogleDesk, signOutDesk, testConnection } from "@/lib/firebase";
import {
  addThreadMember,
  createBaDevThread,
  fetchUserPublicProfile,
  formatBaDevTimestamp,
  formatDecisionContextForBot,
  MAX_THREAD_MEMBERS,
  removeThreadMember,
  resolveBaDevQuestion,
  sendBaDevChatMessage,
  sendBaDevDecision,
  sendBaDevQuestion,
  subscribeThreadMessages,
  subscribeUserThreads,
  summarizeThreads,
  syncUserProfiles,
  TEAM_ROLES,
  updateUserRole,
  type BaDevDeskSummary,
  type BaDevMessage,
  type BaDevThread,
  type MessageKind,
  type ResolutionOption,
  type TeamRole,
  type UserPublicProfile,
} from "./vrBaDevSync";

export interface VRBaDevChatWidgetBodyProps {
  defaultJiraKey?: string;
  onSendContextToCenter?: (prompt: string, thread: BaDevThread) => void;
  onSummaryChange?: (summary: BaDevDeskSummary) => void;
}

type FeedFilter = "all" | "open_qa" | "decisions";

function roleBadgeClass(role: TeamRole): string {
  switch (role) {
    case "ba":
      return "bg-violet-500/20 text-violet-200 border-violet-400/30";
    case "dev":
      return "bg-sky-500/20 text-sky-200 border-sky-400/30";
    case "pm":
      return "bg-amber-500/20 text-amber-200 border-amber-400/30";
    case "qa":
      return "bg-emerald-500/20 text-emerald-200 border-emerald-400/30";
  }
}

function formatReadableError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  if (raw.startsWith("{")) {
    try {
      const parsed = JSON.parse(raw) as { error?: string };
      if (parsed.error?.includes("permission-denied") || parsed.error?.includes("Missing or insufficient permissions")) {
        return "Không đủ quyền truy cập dữ liệu này trên Firestore.";
      }
      if (parsed.error) return parsed.error;
    } catch {
      /* fallback */
    }
  }
  if (raw.includes("popup-closed-by-user")) return "Bạn đã đóng cửa sổ đăng nhập Google.";
  if (raw.includes("popup-blocked")) return "Trình duyệt đã chặn cửa sổ đăng nhập. Vui lòng cho phép popup.";
  if (raw.includes("permission-denied")) return "Không đủ quyền truy cập Firestore.";
  return raw.slice(0, 180);
}

class BaDevErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean; message: string }
> {
  constructor(props: { children: ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): { hasError: boolean; message: string } {
    return { hasError: true, message: formatReadableError(error) };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full flex-col items-center justify-center gap-2 p-3 text-center text-[11px]">
          <span className="font-semibold text-rose-200">Kết nối BA ↔ DEV gặp lỗi</span>
          <span className="text-slate-400">{this.state.message || "Vui lòng thử tải lại widget."}</span>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, message: "" })}
            className="rounded-lg border border-sky-400/40 bg-sky-500/20 px-3 py-1 text-[11px] font-medium text-white hover:bg-sky-500/30"
          >
            Thử lại
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function VRBaDevChatWidgetBody(props: VRBaDevChatWidgetBodyProps) {
  return (
    <BaDevErrorBoundary>
      <VRBaDevChatInner {...props} />
    </BaDevErrorBoundary>
  );
}

function VRBaDevChatInner({
  defaultJiraKey = "",
  onSendContextToCenter,
  onSummaryChange,
}: VRBaDevChatWidgetBodyProps) {
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<UserPublicProfile | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const [uiError, setUiError] = useState("");
  const [copiedUid, setCopiedUid] = useState(false);

  const [threads, setThreads] = useState<BaDevThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(null);
  const [messages, setMessages] = useState<BaDevMessage[]>([]);
  const [memberProfiles, setMemberProfiles] = useState<Record<string, UserPublicProfile>>({});

  const [createOpen, setCreateOpen] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newJiraKey, setNewJiraKey] = useState(defaultJiraKey);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteUid, setInviteUid] = useState("");
  const [busy, setBusy] = useState(false);

  const [filter, setFilter] = useState<FeedFilter>("all");
  const [composerKind, setComposerKind] = useState<MessageKind>("chat");
  const [severity, setSeverity] = useState<"blocker" | "non_blocker">("blocker");
  const [optionA, setOptionA] = useState("");
  const [optionB, setOptionB] = useState("");
  const [draft, setDraft] = useState("");

  const [resolvingMsgId, setResolvingMsgId] = useState<string | null>(null);
  const [resolveOption, setResolveOption] = useState<ResolutionOption>("A");
  const [resolveNote, setResolveNote] = useState("");

  const streamEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    void testConnection();
    const unsub = onAuthStateChanged(auth, async (nextUser) => {
      setUser(nextUser);
      setUiError("");
      if (!nextUser) {
        setProfile(null);
        setThreads([]);
        setMessages([]);
        setActiveThreadId(null);
        setAuthReady(true);
        return;
      }
      try {
        const synced = await syncUserProfiles(nextUser);
        setProfile(synced);
      } catch (err) {
        setUiError(formatReadableError(err));
      } finally {
        setAuthReady(true);
      }
    });
    return () => unsub();
  }, []);

  useEffect(() => {
    if (!user) {
      onSummaryChange?.({ threadCount: 0, openBlockers: 0, decisionCount: 0 });
      return undefined;
    }
    const unsub = subscribeUserThreads(
      user.uid,
      (list) => {
        setThreads(list);
        onSummaryChange?.(summarizeThreads(list));
      },
      (err) => {
        setUiError(formatReadableError(err));
      },
    );
    return () => unsub();
  }, [user, onSummaryChange]);

  const activeThread = useMemo(
    () => threads.find((t) => t.id === activeThreadId) ?? null,
    [threads, activeThreadId],
  );

  useEffect(() => {
    if (!activeThreadId || !user) {
      setMessages([]);
      return undefined;
    }
    const unsub = subscribeThreadMessages(
      activeThreadId,
      (list) => {
        setMessages(list);
      },
      (err) => {
        setUiError(formatReadableError(err));
      },
    );
    return () => unsub();
  }, [activeThreadId, user]);

  useEffect(() => {
    streamEndRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length, activeThreadId]);

  useEffect(() => {
    if (!inviteOpen || !activeThread) return;
    let cancelled = false;
    void (async () => {
      const missing = activeThread.memberUids.filter((id) => !memberProfiles[id]);
      if (missing.length === 0) return;
      const loaded: Record<string, UserPublicProfile> = {};
      for (const uid of missing) {
        try {
          const p = await fetchUserPublicProfile(uid);
          if (p) loaded[uid] = p;
        } catch {
          /* ignore individual lookup failure */
        }
      }
      if (!cancelled && Object.keys(loaded).length > 0) {
        setMemberProfiles((prev) => ({ ...prev, ...loaded }));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [inviteOpen, activeThread, memberProfiles]);

  const filteredMessages = useMemo(() => {
    if (filter === "open_qa") {
      return messages.filter((m) => m.kind === "question" && m.resolutionStatus === "open");
    }
    if (filter === "decisions") {
      return messages.filter((m) => m.kind === "decision" || (m.kind === "question" && m.resolutionStatus === "resolved"));
    }
    return messages;
  }, [messages, filter]);

  const handleSignIn = async () => {
    setSigningIn(true);
    setUiError("");
    try {
      await signInWithGoogleDesk();
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setSigningIn(false);
    }
  };

  const handleCopyUid = async () => {
    if (!user) return;
    try {
      await window.navigator.clipboard?.writeText(user.uid);
      setCopiedUid(true);
      window.setTimeout(() => setCopiedUid(false), 1600);
    } catch {
      setUiError(`UID của bạn: ${user.uid}`);
    }
  };

  const handleRoleChange = async (role: TeamRole) => {
    if (!user || !profile || profile.role === role) return;
    setBusy(true);
    setUiError("");
    try {
      const updated = await updateUserRole(user, profile, role);
      setProfile(updated);
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleCreateThread = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    setBusy(true);
    setUiError("");
    try {
      const id = await createBaDevThread({
        user,
        title: newTitle,
        jiraKey: newJiraKey,
      });
      setNewTitle("");
      setCreateOpen(false);
      setActiveThreadId(id);
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleInviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeThread) return;
    setBusy(true);
    setUiError("");
    try {
      await addThreadMember(activeThread, inviteUid);
      setInviteUid("");
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveMember = async (memberUid: string) => {
    if (!activeThread) return;
    setBusy(true);
    setUiError("");
    try {
      await removeThreadMember(activeThread, memberUid);
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSend = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!user || !profile || !activeThread || !draft.trim()) return;
    setBusy(true);
    setUiError("");
    try {
      if (composerKind === "chat") {
        await sendBaDevChatMessage({ thread: activeThread, user, profile, body: draft });
      } else if (composerKind === "question") {
        await sendBaDevQuestion({
          thread: activeThread,
          user,
          profile,
          body: draft,
          severity,
          optionA,
          optionB,
        });
        setOptionA("");
        setOptionB("");
      } else {
        await sendBaDevDecision({
          thread: activeThread,
          user,
          profile,
          body: draft,
          decisionNote: draft,
        });
      }
      setDraft("");
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleResolveSubmit = async (msg: BaDevMessage) => {
    if (!user || !profile || !activeThread) return;
    setBusy(true);
    setUiError("");
    try {
      await resolveBaDevQuestion({
        thread: activeThread,
        message: msg,
        user,
        profile,
        selectedOption: resolveOption,
        decisionNote: resolveNote,
      });
      setResolvingMsgId(null);
      setResolveNote("");
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  if (!authReady) {
    return (
      <div className="flex h-full items-center justify-center text-[11px] text-slate-400">
        Đang kết nối kênh BA ↔ DEV…
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 px-3 text-center">
        <div className="space-y-1">
          <div className="text-[12px] font-semibold text-slate-100">Giao tiếp BA ↔ DEV trực tiếp</div>
          <p className="text-[10.5px] leading-relaxed text-slate-400">
            Đăng nhập Google để mở kênh hỏi đáp theo task Jira, đánh dấu Blocker/Non-blocker và lưu Decision Log thời gian thực.
          </p>
        </div>
        {uiError && (
          <div className="w-full rounded-lg border border-rose-400/35 bg-rose-500/12 px-2.5 py-1.5 text-[10.5px] text-rose-200">
            {uiError}
          </div>
        )}
        <button
          type="button"
          disabled={signingIn}
          onClick={() => void handleSignIn()}
          data-testid="badev-google-signin"
          className="rounded-lg border border-sky-400/45 bg-sky-500/25 px-3.5 py-1.5 text-[11.5px] font-semibold text-white hover:bg-sky-500/35 disabled:opacity-50"
        >
          {signingIn ? "Đang mở Google…" : "Đăng nhập bằng Google"}
        </button>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-1.5 text-[11px]" data-testid="badev-live-widget">
      {/* Compact User & Role Bar */}
      <div className="flex shrink-0 items-center justify-between gap-1 border-b border-white/10 pb-1.5">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="truncate font-semibold text-slate-100">{profile?.displayName || "Tôi"}</span>
          <select
            aria-label="Vai trò trên bàn làm việc"
            value={profile?.role ?? "dev"}
            disabled={busy}
            onChange={(e) => void handleRoleChange(e.target.value as TeamRole)}
            className="rounded border border-white/12 bg-[#0d1527] px-1 py-0.5 text-[10px] font-semibold text-sky-200 outline-none"
          >
            {TEAM_ROLES.map((r) => (
              <option key={r.id} value={r.id}>
                {r.label}
              </option>
            ))}
          </select>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            title={`Sao chép mã bàn để đồng nghiệp mời vào thread: ${user.uid}`}
            onClick={() => void handleCopyUid()}
            className="rounded border border-white/12 bg-white/[0.04] px-1.5 py-0.5 font-mono text-[9.5px] text-slate-300 hover:bg-white/10 hover:text-white"
          >
            {copiedUid ? "Đã chép" : "Mã bàn"}
          </button>
          <button
            type="button"
            title="Đăng xuất kênh BA ↔ DEV"
            onClick={() => void signOutDesk()}
            className="rounded border border-white/10 px-1.5 py-0.5 text-[9.5px] text-slate-400 hover:bg-rose-500/15 hover:text-rose-200"
          >
            Thoát
          </button>
        </div>
      </div>

      {uiError && (
        <div className="flex shrink-0 items-center justify-between gap-2 rounded-md border border-rose-400/35 bg-rose-500/12 px-2 py-1 text-[10px] text-rose-200">
          <span className="min-w-0 truncate">{uiError}</span>
          <button type="button" onClick={() => setUiError("")} className="shrink-0 text-rose-300 hover:text-white">
            ×
          </button>
        </div>
      )}

      {/* Thread List View */}
      {!activeThread ? (
        <div className="flex min-h-0 flex-1 flex-col gap-1.5">
          <div className="flex shrink-0 items-center justify-between">
            <span className="text-[10px] font-medium text-slate-400">{`${threads.length} kênh task`}</span>
            <button
              type="button"
              onClick={() => setCreateOpen((v) => !v)}
              className="rounded border border-sky-400/40 bg-sky-500/20 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-sky-500/30"
            >
              {createOpen ? "Đóng" : "+ Tạo kênh"}
            </button>
          </div>

          {createOpen && (
            <form onSubmit={(e) => void handleCreateThread(e)} className="flex shrink-0 flex-col gap-1 rounded-lg border border-white/12 bg-white/[0.03] p-2">
              <input
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                maxLength={120}
                placeholder="Tiêu đề (vd: Chốt luồng hủy đơn)"
                className="rounded border border-white/12 bg-[#0d1527] px-2 py-1 text-[10.5px] text-slate-100 outline-none"
              />
              <div className="flex gap-1">
                <input
                  value={newJiraKey}
                  onChange={(e) => setNewJiraKey(e.target.value.toUpperCase())}
                  maxLength={32}
                  placeholder="Mã Jira (vd: PROJ-123)"
                  className="min-w-0 flex-1 rounded border border-white/12 bg-[#0d1527] px-2 py-1 font-mono text-[10px] uppercase text-slate-100 outline-none"
                />
                <button
                  type="submit"
                  disabled={busy || !newTitle.trim()}
                  className="rounded border border-emerald-400/40 bg-emerald-500/20 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-100 disabled:opacity-50"
                >
                  Tạo
                </button>
              </div>
            </form>
          )}

          <div className="min-h-0 flex-1 space-y-1 overflow-y-auto pr-0.5">
            {threads.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-1 py-6 text-center text-[10.5px] text-slate-400">
                <span>Chưa có kênh BA ↔ DEV nào.</span>
                <span className="text-[10px] text-slate-500">Tạo kênh mới hoặc gửi Mã bàn cho cộng sự mời vào.</span>
              </div>
            ) : (
              threads.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => {
                    setActiveThreadId(t.id);
                    setInviteOpen(false);
                  }}
                  className="flex w-full flex-col gap-0.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 py-1.5 text-left hover:border-sky-400/45 hover:bg-sky-500/10"
                >
                  <div className="flex items-center justify-between gap-1">
                    <div className="flex min-w-0 items-center gap-1">
                      {t.jiraKey && (
                        <span className="shrink-0 rounded bg-sky-500/18 px-1 font-mono text-[9.5px] font-semibold text-sky-200">
                          {t.jiraKey}
                        </span>
                      )}
                      <span className="truncate font-medium text-slate-100">{t.title}</span>
                    </div>
                    {t.openBlockerCount > 0 ? (
                      <span className="shrink-0 rounded bg-rose-500/25 px-1 font-mono text-[9px] font-semibold text-rose-200">
                        {`${t.openBlockerCount} block`}
                      </span>
                    ) : t.decisionCount > 0 ? (
                      <span className="shrink-0 rounded bg-emerald-500/20 px-1 font-mono text-[9px] font-semibold text-emerald-200">
                        {`${t.decisionCount} chốt`}
                      </span>
                    ) : null}
                  </div>
                  <div className="flex items-center justify-between gap-2 text-[9.5px] text-slate-400">
                    <span className="truncate">{t.lastMessagePreview || "Bắt đầu trao đổi…"}</span>
                    <span className="shrink-0 font-mono">{`${t.memberUids.length} TV`}</span>
                  </div>
                </button>
              ))
            )}
          </div>
        </div>
      ) : (
        /* Active Thread Conversation View */
        <div className="flex min-h-0 flex-1 flex-col gap-1.5">
          {/* Thread Header */}
          <div className="flex shrink-0 items-center justify-between gap-1">
            <div className="flex min-w-0 items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  setActiveThreadId(null);
                  setInviteOpen(false);
                }}
                className="shrink-0 rounded border border-white/12 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-white/10"
              >
                ←
              </button>
              {activeThread.jiraKey && (
                <span className="shrink-0 rounded bg-sky-500/18 px-1 font-mono text-[9.5px] font-semibold text-sky-200">
                  {activeThread.jiraKey}
                </span>
              )}
              <span className="truncate font-semibold text-slate-100" title={activeThread.title}>
                {activeThread.title}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setInviteOpen((v) => !v)}
              className="shrink-0 rounded border border-white/12 bg-white/[0.04] px-1.5 py-0.5 text-[9.5px] text-slate-200 hover:bg-white/10"
            >
              {`Mời (${activeThread.memberUids.length})`}
            </button>
          </div>

          {/* Member Invite Panel */}
          {inviteOpen && (
            <div className="shrink-0 space-y-1.5 rounded-lg border border-white/12 bg-white/[0.03] p-2">
              {activeThread.ownerId === user.uid ? (
                <form onSubmit={(e) => void handleInviteMember(e)} className="flex gap-1">
                  <input
                    value={inviteUid}
                    onChange={(e) => setInviteUid(e.target.value)}
                    placeholder="Dán Mã bàn (UID) của cộng sự…"
                    className="min-w-0 flex-1 rounded border border-white/12 bg-[#0d1527] px-2 py-1 font-mono text-[10px] text-slate-100 outline-none"
                  />
                  <button
                    type="submit"
                    disabled={busy || !inviteUid.trim() || activeThread.memberUids.length >= MAX_THREAD_MEMBERS}
                    className="rounded border border-sky-400/40 bg-sky-500/20 px-2 py-1 text-[10px] font-semibold text-white disabled:opacity-50"
                  >
                    Thêm
                  </button>
                </form>
              ) : (
                <div className="text-[10px] text-slate-400">Chỉ người tạo kênh mới thêm/gỡ thành viên.</div>
              )}
              <div className="flex max-h-20 flex-wrap gap-1 overflow-y-auto">
                {activeThread.memberUids.map((uid) => {
                  const mp = memberProfiles[uid];
                  const isOwner = uid === activeThread.ownerId;
                  return (
                    <span
                      key={uid}
                      className="inline-flex items-center gap-1 rounded border border-white/10 bg-white/[0.04] px-1.5 py-0.5 text-[9.5px] text-slate-200"
                    >
                      <span className="truncate max-w-[110px]" title={uid}>
                        {mp ? `${mp.displayName} (${mp.role.toUpperCase()})` : `${uid.slice(0, 8)}…`}
                      </span>
                      {activeThread.ownerId === user.uid && !isOwner && (
                        <button
                          type="button"
                          onClick={() => void handleRemoveMember(uid)}
                          className="text-slate-400 hover:text-rose-300"
                        >
                          ×
                        </button>
                      )}
                    </span>
                  );
                })}
              </div>
            </div>
          )}

          {/* Underline Filter Tabs */}
          <div className="flex shrink-0 items-center gap-3 border-b border-white/10 text-[10px]">
            {(
              [
                { id: "all", label: "Tất cả" },
                { id: "open_qa", label: `Q&A Mở (${activeThread.openBlockerCount})` },
                { id: "decisions", label: `Decision (${activeThread.decisionCount})` },
              ] as Array<{ id: FeedFilter; label: string }>
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilter(tab.id)}
                className={`border-b-2 pb-1 font-medium transition-colors ${
                  filter === tab.id
                    ? "border-sky-400 text-white"
                    : "border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* Message & Q&A Stream */}
          <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-0.5">
            {filteredMessages.length === 0 ? (
              <div className="py-6 text-center text-[10.5px] text-slate-500">
                Chưa có nội dung trong mục này.
              </div>
            ) : (
              filteredMessages.map((msg) => {
                const isMine = msg.senderUid === user.uid;
                if (msg.kind === "question") {
                  const isBlocker = msg.severity === "blocker";
                  const isResolved = msg.resolutionStatus === "resolved";
                  return (
                    <div
                      key={msg.id}
                      className={`space-y-1 rounded-lg border p-2 ${
                        isResolved
                          ? "border-emerald-400/30 bg-emerald-500/8"
                          : isBlocker
                            ? "border-rose-400/40 bg-rose-500/10"
                            : "border-amber-400/35 bg-amber-500/8"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 text-[9.5px]">
                        <div className="flex items-center gap-1">
                          <span className={`rounded border px-1 font-semibold uppercase ${roleBadgeClass(msg.senderRole)}`}>
                            {msg.senderRole}
                          </span>
                          <span className="font-medium text-slate-200">{msg.senderName}</span>
                          <span className={`font-semibold ${isResolved ? "text-emerald-300" : isBlocker ? "text-rose-300" : "text-amber-300"}`}>
                            {isResolved ? "ĐÃ CHỐT" : isBlocker ? "BLOCKER" : "HỎI"}
                          </span>
                        </div>
                        <span className="text-slate-500">{formatBaDevTimestamp(msg.createdAt)}</span>
                      </div>
                      <div className="whitespace-pre-wrap text-[11px] text-slate-100">{msg.body}</div>
                      {(msg.optionA || msg.optionB) && (
                        <div className="grid grid-cols-1 gap-0.5 text-[10px] text-slate-300">
                          {msg.optionA && (
                            <div className={`rounded px-1.5 py-0.5 ${msg.selectedOption === "A" ? "bg-emerald-500/20 text-emerald-100" : "bg-white/[0.04]"}`}>
                              {`A: ${msg.optionA}`}
                            </div>
                          )}
                          {msg.optionB && (
                            <div className={`rounded px-1.5 py-0.5 ${msg.selectedOption === "B" ? "bg-emerald-500/20 text-emerald-100" : "bg-white/[0.04]"}`}>
                              {`B: ${msg.optionB}`}
                            </div>
                          )}
                        </div>
                      )}
                      {isResolved ? (
                        <div className="space-y-1 border-t border-white/10 pt-1 text-[10px]">
                          <div className="text-emerald-200">{`Chốt: ${msg.decisionNote}`}</div>
                          <div className="flex items-center justify-between text-[9.5px] text-slate-400">
                            <span>{`bởi ${msg.resolvedByName}`}</span>
                            {onSendContextToCenter && (
                              <button
                                type="button"
                                onClick={() => onSendContextToCenter(formatDecisionContextForBot(activeThread, msg), activeThread)}
                                className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] text-sky-200 hover:bg-sky-500/28"
                              >
                                Gửi vào AI
                              </button>
                            )}
                          </div>
                        </div>
                      ) : resolvingMsgId === msg.id ? (
                        <div className="space-y-1 border-t border-white/10 pt-1.5">
                          <div className="flex gap-1 text-[9.5px]">
                            {(["A", "B", "custom"] as ResolutionOption[]).map((opt) => (
                              <button
                                key={opt}
                                type="button"
                                onClick={() => setResolveOption(opt)}
                                className={`rounded border px-1.5 py-0.5 ${
                                  resolveOption === opt
                                    ? "border-emerald-400/50 bg-emerald-500/25 text-white"
                                    : "border-white/12 text-slate-300"
                                }`}
                              >
                                {opt === "custom" ? "Khác" : `Chọn ${opt}`}
                              </button>
                            ))}
                          </div>
                          <input
                            value={resolveNote}
                            onChange={(e) => setResolveNote(e.target.value)}
                            maxLength={600}
                            placeholder="Ghi chú chốt cuối cùng…"
                            className="w-full rounded border border-white/15 bg-[#0d1527] px-2 py-1 text-[10px] text-slate-100 outline-none"
                          />
                          <div className="flex gap-1">
                            <button
                              type="button"
                              disabled={busy || !resolveNote.trim()}
                              onClick={() => void handleResolveSubmit(msg)}
                              className="flex-1 rounded border border-emerald-400/45 bg-emerald-500/25 py-0.5 text-[10px] font-semibold text-white disabled:opacity-50"
                            >
                              Khóa quyết định
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setResolvingMsgId(null);
                                setResolveNote("");
                              }}
                              className="rounded border border-white/12 px-2 py-0.5 text-[10px] text-slate-300"
                            >
                              Hủy
                            </button>
                          </div>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setResolvingMsgId(msg.id);
                            setResolveOption(msg.optionA ? "A" : "custom");
                          }}
                          className="rounded border border-emerald-400/35 bg-emerald-500/15 px-2 py-0.5 text-[9.5px] font-medium text-emerald-200 hover:bg-emerald-500/28"
                        >
                          Chốt câu trả lời
                        </button>
                      )}
                    </div>
                  );
                }

                if (msg.kind === "decision") {
                  return (
                    <div key={msg.id} className="space-y-1 rounded-lg border border-emerald-400/35 bg-emerald-500/10 p-2">
                      <div className="flex items-center justify-between text-[9.5px]">
                        <span className="font-semibold text-emerald-200">{`DECISION · ${msg.senderName}`}</span>
                        <span className="text-slate-500">{formatBaDevTimestamp(msg.createdAt)}</span>
                      </div>
                      <div className="whitespace-pre-wrap text-[11px] text-emerald-50">{msg.body}</div>
                      {onSendContextToCenter && (
                        <div className="flex justify-end">
                          <button
                            type="button"
                            onClick={() => onSendContextToCenter(formatDecisionContextForBot(activeThread, msg), activeThread)}
                            className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] text-sky-200 hover:bg-sky-500/28"
                          >
                            Gửi vào AI
                          </button>
                        </div>
                      )}
                    </div>
                  );
                }

                return (
                  <div
                    key={msg.id}
                    className={`rounded-lg border px-2 py-1.5 ${
                      isMine
                        ? "border-sky-400/25 bg-sky-500/12"
                        : "border-white/8 bg-white/[0.03]"
                    }`}
                  >
                    <div className="mb-0.5 flex items-center justify-between gap-1 text-[9.5px]">
                      <div className="flex items-center gap-1">
                        <span className={`rounded border px-1 font-semibold uppercase ${roleBadgeClass(msg.senderRole)}`}>
                          {msg.senderRole}
                        </span>
                        <span className="font-medium text-slate-200">{msg.senderName}</span>
                      </div>
                      <span className="text-slate-500">{formatBaDevTimestamp(msg.createdAt)}</span>
                    </div>
                    <div className="whitespace-pre-wrap text-[11px] text-slate-100">{msg.body}</div>
                  </div>
                );
              })
            )}
            <div ref={streamEndRef} />
          </div>

          {/* Composer */}
          <form onSubmit={(e) => void handleSend(e)} className="shrink-0 space-y-1 border-t border-white/10 pt-1.5">
            <div className="flex items-center justify-between gap-1 text-[9.5px]">
              <div className="flex gap-1">
                {(
                  [
                    { id: "chat", label: "Chat" },
                    { id: "question", label: "Hỏi Q&A" },
                    { id: "decision", label: "Decision" },
                  ] as Array<{ id: MessageKind; label: string }>
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setComposerKind(m.id)}
                    className={`rounded border px-1.5 py-0.5 font-medium ${
                      composerKind === m.id
                        ? "border-sky-400/50 bg-sky-500/25 text-white"
                        : "border-white/10 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
              {composerKind === "question" && (
                <button
                  type="button"
                  onClick={() => setSeverity((s) => (s === "blocker" ? "non_blocker" : "blocker"))}
                  className={`rounded border px-1.5 py-0.5 font-semibold ${
                    severity === "blocker"
                      ? "border-rose-400/45 bg-rose-500/20 text-rose-200"
                      : "border-amber-400/40 bg-amber-500/18 text-amber-200"
                  }`}
                >
                  {severity === "blocker" ? "Blocker" : "Non-blocker"}
                </button>
              )}
            </div>

            {composerKind === "question" && (
              <div className="grid grid-cols-2 gap-1">
                <input
                  value={optionA}
                  onChange={(e) => setOptionA(e.target.value)}
                  maxLength={200}
                  placeholder="Option A (tùy chọn)"
                  className="rounded border border-white/12 bg-[#0d1527] px-1.5 py-0.5 text-[10px] text-slate-100 outline-none"
                />
                <input
                  value={optionB}
                  onChange={(e) => setOptionB(e.target.value)}
                  maxLength={200}
                  placeholder="Option B (tùy chọn)"
                  className="rounded border border-white/12 bg-[#0d1527] px-1.5 py-0.5 text-[10px] text-slate-100 outline-none"
                />
              </div>
            )}

            <div className="flex gap-1">
              <textarea
                rows={2}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleSend();
                  }
                }}
                maxLength={2000}
                placeholder={
                  composerKind === "question"
                    ? "Đặt câu hỏi cần làm rõ…"
                    : composerKind === "decision"
                      ? "Ghi nhận quyết định đã chốt…"
                      : "Nhắn nhanh BA/DEV…"
                }
                className="min-w-0 flex-1 resize-none rounded-md border border-white/12 bg-[#0d1527] px-2 py-1 text-[10.5px] text-slate-100 outline-none"
              />
              <button
                type="submit"
                disabled={busy || !draft.trim()}
                className="shrink-0 self-end rounded-md border border-sky-400/45 bg-sky-500/25 px-2.5 py-1.5 text-[10.5px] font-semibold text-white hover:bg-sky-500/35 disabled:opacity-50"
              >
                Gửi
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
