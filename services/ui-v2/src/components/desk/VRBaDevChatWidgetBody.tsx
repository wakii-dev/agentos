import { Component, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import { t, useLocale } from "@/lib/i18n";
import { baDevChatMsgs } from "./deskWidgetMessages";
import {
  auth,
  authorizeGoogleMeetToken,
  clearGoogleAccessToken,
  getGoogleAccessToken,
  signInWithGoogleDesk,
  signOutDesk,
  testConnection,
} from "@/lib/firebase";
import { createGoogleMeetSpace, extractMeetUrl, MeetAuthExpiredError } from "@/lib/googleMeet";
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
  updateThreadStatus,
  updateUserRole,
  type BaDevDeskSummary,
  type BaDevMessage,
  type BaDevThread,
  type MessageKind,
  type ResolutionOption,
  type TeamRole,
  type UserPublicProfile,
} from "./vrBaDevSync";
import {
  BA_DEV_QA_TEMPLATES,
  buildJiraDecisionMarkdown,
  deriveThreadWorkflowPhase,
  BA_DEV_WORKFLOW_PHASES,
} from "./vrBaDevWorkflow";
import { BaDevPhaseStepper, BaDevWorkflowBlueprint } from "./VRBaDevWorkflowView";
import {
  TaskProgressBar,
  extractMarkdownChecklist,
  toggleMarkdownChecklistItem,
} from "@/components/company/TaskProgressBar";

export interface ExternalTeamPrefill {
  version: number;
  kind: MessageKind;
  body: string;
  severity?: "blocker" | "non_blocker";
  optionA?: string;
  optionB?: string;
  suggestedTitle?: string;
  suggestedJiraKey?: string;
}

export interface VRBaDevChatWidgetBodyProps {
  defaultJiraKey?: string;
  defaultTitle?: string;
  initialThreadId?: string | null;
  externalPrefill?: ExternalTeamPrefill | null;
  onThreadsLoaded?: (threads: BaDevThread[]) => void;
  onMessagesLoaded?: (threadId: string, messages: BaDevMessage[]) => void;
  onThreadCreated?: (threadId: string, title: string, jiraKey: string) => void;
  onSendContextToCenter?: (prompt: string, thread: BaDevThread) => void;
  onForwardToAi?: (prompt: string, thread: BaDevThread | null, message?: BaDevMessage | null) => void;
  onQuestionSubmitted?: (thread: BaDevThread, messageId: string, body: string) => void;
  onSummaryChange?: (summary: BaDevDeskSummary) => void;
}

function formatTeamMessageForAi(thread: BaDevThread | null, msg: BaDevMessage): string {
  if (thread && (msg.kind === "decision" || (msg.kind === "question" && msg.resolutionStatus === "resolved"))) {
    return formatDecisionContextForBot(thread, msg);
  }
  const tag = thread?.jiraKey ? `[${thread.jiraKey}] ` : thread?.title ? `[${thread.title}] ` : "";
  const header = `${tag}${msg.senderName} (${msg.senderRole.toUpperCase()})`;
  if (msg.kind === "question") {
    const opts = [msg.optionA ? `A: ${msg.optionA}` : null, msg.optionB ? `B: ${msg.optionB}` : null]
      .filter(Boolean)
      .join(" | ");
    return opts
      ? t(baDevChatMsgs.aiPromptQuestionOpts, { header, body: msg.body, opts })
      : t(baDevChatMsgs.aiPromptQuestion, { header, body: msg.body });
  }
  return t(baDevChatMsgs.aiPromptChat, { header, body: msg.body });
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

const MSG_CHECKLIST_LINE_RE = /^\s*(?:[-*+]|\d+\.)\s+\[([ xX])\]\s+(.+)$/;

function loadMessageBodyOverrides(threadId: string): Record<string, string> {
  try {
    const raw = window.localStorage.getItem(`agentos.badev.msg_checks.${threadId}`);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (typeof v === "string") out[k] = v;
    }
    return out;
  } catch {
    return {};
  }
}

function saveMessageBodyOverrides(threadId: string, next: Record<string, string>): void {
  try {
    window.localStorage.setItem(`agentos.badev.msg_checks.${threadId}`, JSON.stringify(next));
  } catch {
    /* ignore storage quota failures */
  }
}

interface ParsedMessageLine {
  line: string;
  checklist?: {
    itemIdx: number;
    checked: boolean;
    text: string;
  };
}

function parseInteractiveMessageLines(body: string): { hasChecklist: boolean; parsed: ParsedMessageLine[] } {
  let checkIdx = 0;
  const parsed = body.split(/\r?\n/).map((line) => {
    const match = MSG_CHECKLIST_LINE_RE.exec(line);
    if (!match) return { line };
    const itemIdx = checkIdx;
    checkIdx += 1;
    return {
      line,
      checklist: {
        itemIdx,
        checked: match[1].toLowerCase() === "x",
        text: match[2],
      },
    };
  });
  return { hasChecklist: checkIdx > 0, parsed };
}

function InteractiveMessageBody({
  msgId,
  body,
  onToggleChecklist,
  textClassName = "text-slate-100",
}: {
  msgId: string;
  body: string;
  onToggleChecklist: (itemIndex: number) => void;
  textClassName?: string;
}) {
  const { hasChecklist, parsed } = parseInteractiveMessageLines(body);
  if (!hasChecklist) {
    return <div className={`whitespace-pre-wrap text-[11px] ${textClassName}`}>{body}</div>;
  }
  return (
    <div className={`space-y-0.5 text-[11px] ${textClassName}`}>
      {parsed.map((entry, i) => {
        const cl = entry.checklist;
        if (!cl) {
          return (
            <div key={i} className="whitespace-pre-wrap">
              {entry.line || "\u00A0"}
            </div>
          );
        }
        return (
          <label
            key={i}
            className="flex cursor-pointer items-start gap-1.5 rounded px-1 py-0.5 hover:bg-white/[0.06]"
          >
            <input
              type="checkbox"
              checked={cl.checked}
              onChange={() => onToggleChecklist(cl.itemIdx)}
              data-testid={`badev-msg-check-${msgId}-${cl.itemIdx}`}
              className="mt-0.5 h-3.5 w-3.5 shrink-0 accent-sky-400"
            />
            <span className={cl.checked ? "text-slate-500 line-through" : textClassName}>
              {cl.text}
            </span>
          </label>
        );
      })}
    </div>
  );
}

function formatReadableError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  if (raw.startsWith("{")) {
    try {
      const parsed = JSON.parse(raw) as { error?: string };
      if (parsed.error?.includes("permission-denied") || parsed.error?.includes("Missing or insufficient permissions")) {
        return t(baDevChatMsgs.errFirestorePerm);
      }
      if (parsed.error) return parsed.error;
    } catch {
      /* fallback */
    }
  }
  if (raw.includes("popup-closed-by-user")) return t(baDevChatMsgs.errPopupClosed);
  if (raw.includes("popup-blocked")) return t(baDevChatMsgs.errPopupBlocked);
  if (raw.includes("permission-denied")) return t(baDevChatMsgs.errFirestorePermShort);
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
          <span className="font-semibold text-rose-200">{t(baDevChatMsgs.errBoundaryTitle)}</span>
          <span className="text-slate-400">{this.state.message || t(baDevChatMsgs.errBoundarySub)}</span>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, message: "" })}
            className="rounded-lg border border-sky-400/40 bg-sky-500/20 px-3 py-1 text-[11px] font-medium text-white hover:bg-sky-500/30"
          >
            {t(baDevChatMsgs.retry)}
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
  defaultTitle = "",
  initialThreadId = null,
  externalPrefill = null,
  onThreadsLoaded,
  onMessagesLoaded,
  onThreadCreated,
  onSendContextToCenter,
  onForwardToAi,
  onQuestionSubmitted,
  onSummaryChange,
}: VRBaDevChatWidgetBodyProps) {
  useLocale();
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [profile, setProfile] = useState<UserPublicProfile | null>(null);
  const [signingIn, setSigningIn] = useState(false);
  const [uiError, setUiError] = useState("");
  const [copiedUid, setCopiedUid] = useState(false);

  const [threads, setThreads] = useState<BaDevThread[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(initialThreadId);
  const [messages, setMessages] = useState<BaDevMessage[]>([]);
  const [memberProfiles, setMemberProfiles] = useState<Record<string, UserPublicProfile>>({});

  const hasTaskContext = Boolean(defaultTitle.trim() || defaultJiraKey.trim());
  const [createOpen, setCreateOpen] = useState(hasTaskContext && !initialThreadId);
  const [listView, setListView] = useState<"threads" | "workflow">("threads");
  const [signedOutWorkflow, setSignedOutWorkflow] = useState(false);
  const [exportedMd, setExportedMd] = useState(false);
  const [newTitle, setNewTitle] = useState(defaultTitle);
  const [newJiraKey, setNewJiraKey] = useState(defaultJiraKey);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteUid, setInviteUid] = useState("");
  const [meetConfirmOpen, setMeetConfirmOpen] = useState(false);
  const [creatingMeet, setCreatingMeet] = useState(false);
  const [copiedMeetUrl, setCopiedMeetUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [filter, setFilter] = useState<FeedFilter>("all");
  const [composerKind, setComposerKind] = useState<MessageKind>("chat");
  const [severity, setSeverity] = useState<"blocker" | "non_blocker">("blocker");
  const [optionA, setOptionA] = useState("");
  const [optionB, setOptionB] = useState("");
  const [draft, setDraft] = useState("");
  const [quotedForward, setQuotedForward] = useState<{ body: string; kind: MessageKind } | null>(null);

  const [resolvingMsgId, setResolvingMsgId] = useState<string | null>(null);
  const [resolveOption, setResolveOption] = useState<ResolutionOption>("A");
  const [resolveNote, setResolveNote] = useState("");
  const [msgBodyOverrides, setMsgBodyOverrides] = useState<Record<string, string>>(() =>
    initialThreadId ? loadMessageBodyOverrides(initialThreadId) : {},
  );

  const streamEndRef = useRef<HTMLDivElement>(null);
  const draftInputRef = useRef<HTMLTextAreaElement>(null);
  const lastPrefillVersionRef = useRef(0);

  useEffect(() => {
    if (initialThreadId && !activeThreadId) {
      setActiveThreadId(initialThreadId);
    }
  }, [initialThreadId, activeThreadId]);

  useEffect(() => {
    if (!externalPrefill || externalPrefill.version <= lastPrefillVersionRef.current) return;
    lastPrefillVersionRef.current = externalPrefill.version;
    setComposerKind(externalPrefill.kind);
    if (externalPrefill.severity) {
      setSeverity(externalPrefill.severity);
    }
    setOptionA(externalPrefill.optionA ?? "");
    setOptionB(externalPrefill.optionB ?? "");
    setQuotedForward({ body: externalPrefill.body, kind: externalPrefill.kind });

    if (!activeThreadId) {
      const targetJira = (externalPrefill.suggestedJiraKey || defaultJiraKey || "").trim().toUpperCase();
      const matched =
        (targetJira ? threads.find((t) => t.jiraKey?.toUpperCase() === targetJira) : undefined) ??
        threads[0];
      if (matched) {
        setActiveThreadId(matched.id);
      } else {
        setListView("threads");
        setCreateOpen(true);
        if (externalPrefill.suggestedTitle && !newTitle.trim()) {
          setNewTitle(externalPrefill.suggestedTitle);
        }
        if (externalPrefill.suggestedJiraKey && !newJiraKey.trim()) {
          setNewJiraKey(externalPrefill.suggestedJiraKey.toUpperCase());
        }
      }
    }
    draftInputRef.current?.focus();
  }, [activeThreadId, defaultJiraKey, externalPrefill, newJiraKey, newTitle, threads]);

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
        onThreadsLoaded?.(list);
        onSummaryChange?.(summarizeThreads(list));
      },
      (err) => {
        setUiError(formatReadableError(err));
      },
    );
    return () => unsub();
  }, [user, onSummaryChange, onThreadsLoaded]);

  const activeThread = useMemo(
    () => threads.find((t) => t.id === activeThreadId) ?? null,
    [threads, activeThreadId],
  );

  useEffect(() => {
    if (!activeThreadId) {
      setMsgBodyOverrides({});
      return;
    }
    setMsgBodyOverrides(loadMessageBodyOverrides(activeThreadId));
  }, [activeThreadId]);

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

  const effectiveMessages = useMemo(
    () =>
      messages.map((m) =>
        msgBodyOverrides[m.id] !== undefined ? { ...m, body: msgBodyOverrides[m.id] } : m,
      ),
    [messages, msgBodyOverrides],
  );

  useEffect(() => {
    if (activeThreadId && user) {
      onMessagesLoaded?.(activeThreadId, effectiveMessages);
    }
  }, [activeThreadId, effectiveMessages, onMessagesLoaded, user]);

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

  const handleToggleMessageChecklist = (msg: BaDevMessage, itemIdx: number) => {
    if (!activeThreadId) return;
    const nextBody = toggleMarkdownChecklistItem(msg.body, itemIdx);
    setMsgBodyOverrides((prev) => {
      const updated = { ...prev, [msg.id]: nextBody };
      saveMessageBodyOverrides(activeThreadId, updated);
      return updated;
    });
  };

  const lockedDecisionCount = useMemo(
    () =>
      effectiveMessages.filter(
        (m) => m.kind === "decision" || (m.kind === "question" && m.resolutionStatus === "resolved"),
      ).length,
    [effectiveMessages],
  );

  const threadChecklistProgress = useMemo(() => {
    let completed = 0;
    let total = 0;
    for (const m of effectiveMessages) {
      const cl = extractMarkdownChecklist(m.body);
      completed += cl.completed;
      total += cl.total;
    }
    if (total <= 0) return null;
    return {
      completed,
      total,
      percent: Math.round((completed / total) * 100),
    };
  }, [effectiveMessages]);

  const filteredMessages = useMemo(() => {
    if (filter === "open_qa") {
      return effectiveMessages.filter((m) => m.kind === "question" && m.resolutionStatus === "open");
    }
    if (filter === "decisions") {
      return effectiveMessages.filter((m) => m.kind === "decision" || (m.kind === "question" && m.resolutionStatus === "resolved"));
    }
    return effectiveMessages;
  }, [effectiveMessages, filter]);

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
      setUiError(t(baDevChatMsgs.errUidFallback, { uid: user.uid }));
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
    const cleanTitle = newTitle.trim();
    const cleanJiraKey = newJiraKey.trim().toUpperCase();
    if (!cleanTitle) return;
    if (!hasTaskContext && !cleanJiraKey) {
      setUiError(t(baDevChatMsgs.taskRequiredErr));
      return;
    }
    setBusy(true);
    setUiError("");
    try {
      const id = await createBaDevThread({
        user,
        title: cleanTitle,
        jiraKey: cleanJiraKey,
      });
      setNewTitle("");
      setCreateOpen(false);
      setActiveThreadId(id);
      onThreadCreated?.(id, cleanTitle, cleanJiraKey);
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

  const handleSetThreadStatus = async (status: "open" | "resolved") => {
    if (!activeThread || !profile) return;
    setBusy(true);
    setUiError("");
    try {
      await updateThreadStatus(activeThread, status, profile.displayName);
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleExportJiraMarkdown = async () => {
    if (!activeThread) return;
    const md = buildJiraDecisionMarkdown(activeThread, effectiveMessages);
    try {
      await window.navigator.clipboard?.writeText(md);
      setExportedMd(true);
      window.setTimeout(() => setExportedMd(false), 1800);
    } catch {
      setUiError(t(baDevChatMsgs.errClipboard));
    }
  };

  const handleCopyMeetLink = async (url: string) => {
    try {
      await window.navigator.clipboard?.writeText(url);
      setCopiedMeetUrl(url);
      window.setTimeout(() => setCopiedMeetUrl((prev) => (prev === url ? null : prev)), 1600);
    } catch {
      setUiError(t(baDevChatMsgs.errMeetFallback, { url }));
    }
  };

  const handleCreateAndShareMeet = async () => {
    if (!user || !profile || !activeThread) return;
    setCreatingMeet(true);
    setUiError("");
    try {
      let token = getGoogleAccessToken();
      if (!token) {
        token = await authorizeGoogleMeetToken();
      }
      let space;
      try {
        space = await createGoogleMeetSpace(token);
      } catch (err) {
        if (err instanceof MeetAuthExpiredError) {
          clearGoogleAccessToken();
          const freshToken = await authorizeGoogleMeetToken();
          space = await createGoogleMeetSpace(freshToken);
        } else {
          throw err;
        }
      }
      const topic = activeThread.jiraKey
        ? `[${activeThread.jiraKey}] ${activeThread.title}`
        : activeThread.title;
      await sendBaDevChatMessage({
        thread: activeThread,
        user,
        profile,
        body: `${t(baDevChatMsgs.meetInviteBody, { topic })}\n${space.meetingUri}`,
      });
      setMeetConfirmOpen(false);
    } catch (err) {
      setUiError(formatReadableError(err));
    } finally {
      setCreatingMeet(false);
    }
  };

  const handleSend = async (e?: React.FormEvent) => {
    e?.preventDefault();
    const finalBody = [quotedForward?.body?.trim(), draft.trim()].filter(Boolean).join("\n\n");
    if (!user || !profile || !activeThread || !finalBody) return;
    setBusy(true);
    setUiError("");
    try {
      if (composerKind === "chat") {
        await sendBaDevChatMessage({ thread: activeThread, user, profile, body: finalBody });
      } else if (composerKind === "question") {
        const sentBody = finalBody;
        const msgId = await sendBaDevQuestion({
          thread: activeThread,
          user,
          profile,
          body: sentBody,
          severity,
          optionA,
          optionB,
        });
        setOptionA("");
        setOptionB("");
        onQuestionSubmitted?.(activeThread, msgId, sentBody);
      } else {
        await sendBaDevDecision({
          thread: activeThread,
          user,
          profile,
          body: finalBody,
          decisionNote: finalBody,
        });
      }
      setDraft("");
      setQuotedForward(null);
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
        {t(baDevChatMsgs.connecting)}
      </div>
    );
  }

  if (!user) {
    if (signedOutWorkflow) {
      return (
        <div className="flex h-full min-h-0 flex-col gap-1.5 text-[11px]" data-testid="badev-signedout-workflow">
          <div className="flex shrink-0 items-center justify-between border-b border-white/10 pb-1">
            <span className="font-semibold text-slate-100">{t(baDevChatMsgs.wfHeader)}</span>
            <button
              type="button"
              onClick={() => setSignedOutWorkflow(false)}
              className="rounded border border-white/12 px-1.5 py-0.5 text-[9.5px] text-slate-300 hover:bg-white/10"
            >
              {t(baDevChatMsgs.backToLogin)}
            </button>
          </div>
          <BaDevWorkflowBlueprint onStartThread={() => void handleSignIn()} />
        </div>
      );
    }
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 px-3 text-center">
        <div className="space-y-1">
          <div className="text-[12px] font-semibold text-slate-100">{t(baDevChatMsgs.loginTitle)}</div>
          <p className="text-[10.5px] leading-relaxed text-slate-400">
            {t(baDevChatMsgs.loginDesc)}
          </p>
        </div>
        {uiError && (
          <div className="w-full rounded-lg border border-rose-400/35 bg-rose-500/12 px-2.5 py-1.5 text-[10.5px] text-rose-200">
            {uiError}
          </div>
        )}
        <div className="flex flex-wrap items-center justify-center gap-1.5">
          <button
            type="button"
            disabled={signingIn}
            onClick={() => void handleSignIn()}
            data-testid="badev-google-signin"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300/70 bg-white px-3 py-1.5 text-[11.5px] font-medium text-[#1f1f1f] shadow-sm transition-colors hover:bg-slate-100 disabled:opacity-60"
          >
            <svg viewBox="0 0 48 48" className="h-4 w-4 shrink-0" aria-hidden="true">
              <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
              <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
              <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
              <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
            </svg>
            <span>{signingIn ? t(baDevChatMsgs.openingGoogle) : t(baDevChatMsgs.googleSignIn)}</span>
          </button>
          <button
            type="button"
            onClick={() => setSignedOutWorkflow(true)}
            data-testid="badev-open-workflow-guest"
            className="rounded-lg border border-white/15 bg-white/[0.05] px-2.5 py-1.5 text-[11px] font-medium text-slate-200 hover:bg-white/12"
          >
            {t(baDevChatMsgs.viewWorkflow)}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-1.5 text-[11px]" data-testid="badev-live-widget">
      {!activeThread && (
        <div className="flex shrink-0 items-center justify-between gap-1 border-b border-white/10 pb-1.5">
          <div className="flex min-w-0 items-center gap-1.5">
            <span className="truncate font-semibold text-slate-100">{profile?.displayName || t(baDevChatMsgs.meLabel)}</span>
            <select
              aria-label={t(baDevChatMsgs.roleAria)}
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
              title={t(baDevChatMsgs.copyUidTitle, { uid: user.uid })}
              onClick={() => void handleCopyUid()}
              className="rounded border border-white/12 bg-white/[0.04] px-1.5 py-0.5 font-mono text-[9.5px] text-slate-300 hover:bg-white/10 hover:text-white"
            >
              {copiedUid ? t(baDevChatMsgs.copiedShort) : t(baDevChatMsgs.deskCode)}
            </button>
            <button
              type="button"
              title={t(baDevChatMsgs.signOutTitle)}
              onClick={() => void signOutDesk()}
              className="rounded border border-white/10 px-1.5 py-0.5 text-[9.5px] text-slate-400 hover:bg-rose-500/15 hover:text-rose-200"
            >
              {t(baDevChatMsgs.signOut)}
            </button>
          </div>
        </div>
      )}

      {uiError && (
        <div className="flex shrink-0 items-center justify-between gap-2 rounded-md border border-rose-400/35 bg-rose-500/12 px-2 py-1 text-[10px] text-rose-200">
          <span className="min-w-0 truncate">{uiError}</span>
          <button type="button" onClick={() => setUiError("")} className="shrink-0 text-rose-300 hover:text-white">
            {"×"}
          </button>
        </div>
      )}

      {/* Thread List / Workflow Blueprint View */}
      {!activeThread ? (
        <div className="flex min-h-0 flex-1 flex-col gap-1.5">
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-white/10">
            <div className="flex items-center gap-3 text-[10.5px]">
              <button
                type="button"
                onClick={() => setListView("threads")}
                className={`border-b-2 pb-1 font-medium transition-colors ${
                  listView === "threads"
                    ? "border-sky-400 text-white"
                    : "border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                {t(baDevChatMsgs.threadsTab, { n: threads.length })}
              </button>
              <button
                type="button"
                onClick={() => setListView("workflow")}
                data-testid="badev-workflow-tab"
                className={`border-b-2 pb-1 font-medium transition-colors ${
                  listView === "workflow"
                    ? "border-sky-400 text-white"
                    : "border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                {t(baDevChatMsgs.workflowTab)}
              </button>
            </div>
            {listView === "threads" && (
              <button
                type="button"
                onClick={() => setCreateOpen((v) => !v)}
                className="mb-1 rounded border border-sky-400/40 bg-sky-500/20 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-sky-500/30"
              >
                {createOpen ? t(baDevChatMsgs.close) : t(baDevChatMsgs.createThreadBtn)}
              </button>
            )}
          </div>

          {listView === "workflow" ? (
            <BaDevWorkflowBlueprint
              onStartThread={() => {
                setListView("threads");
                setCreateOpen(true);
              }}
            />
          ) : (
            <>
              {createOpen && (
                <form onSubmit={(e) => void handleCreateThread(e)} className="flex shrink-0 flex-col gap-1 rounded-lg border border-white/12 bg-white/[0.03] p-2">
                  <input
                    value={newTitle}
                    onChange={(e) => setNewTitle(e.target.value)}
                    maxLength={120}
                    placeholder={t(baDevChatMsgs.newTitlePh)}
                    data-testid="badev-new-title-input"
                    className="rounded border border-white/12 bg-[#0d1527] px-2 py-1 text-[10.5px] text-slate-100 outline-none"
                  />
                  <div className="flex gap-1">
                    <input
                      value={newJiraKey}
                      onChange={(e) => setNewJiraKey(e.target.value.toUpperCase())}
                      maxLength={32}
                      placeholder={t(baDevChatMsgs.newJiraPh)}
                      data-testid="badev-new-jira-input"
                      className="min-w-0 flex-1 rounded border border-white/12 bg-[#0d1527] px-2 py-1 font-mono text-[10px] uppercase text-slate-100 outline-none"
                    />
                    <button
                      type="submit"
                      disabled={busy || !newTitle.trim() || (!hasTaskContext && !newJiraKey.trim())}
                      data-testid="badev-create-submit"
                      className="rounded border border-emerald-400/40 bg-emerald-500/20 px-2.5 py-1 text-[10.5px] font-semibold text-emerald-100 disabled:opacity-50"
                    >
                      {t(baDevChatMsgs.createSubmit)}
                    </button>
                  </div>
                  {!hasTaskContext && !newJiraKey.trim() && (
                    <div className="text-[9.5px] text-amber-300/90" data-testid="badev-jira-required-hint">
                      {t(baDevChatMsgs.jiraRequiredHint)}
                    </div>
                  )}
                </form>
              )}

              <div className="min-h-0 flex-1 space-y-1 overflow-y-auto pr-0.5">
                {threads.length === 0 ? (
                  <div className="flex h-full flex-col items-center justify-center gap-1 py-6 text-center text-[10.5px] text-slate-400">
                    <span>{t(baDevChatMsgs.emptyThreads)}</span>
                    <span className="text-[10px] text-slate-500">{t(baDevChatMsgs.emptyThreadsHint)}</span>
                  </div>
                ) : (
                  threads.map((th) => {
                    const phase = deriveThreadWorkflowPhase(th);
                    const phaseMeta = BA_DEV_WORKFLOW_PHASES.find((p) => p.id === phase);
                    return (
                      <button
                        key={th.id}
                        type="button"
                        onClick={() => {
                          setActiveThreadId(th.id);
                          setInviteOpen(false);
                        }}
                        className="flex w-full flex-col gap-0.5 rounded-lg border border-white/10 bg-white/[0.03] px-2 py-1.5 text-left hover:border-sky-400/45 hover:bg-sky-500/10"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <div className="flex min-w-0 items-center gap-1">
                            {th.jiraKey && (
                              <span className="shrink-0 rounded bg-sky-500/18 px-1 font-mono text-[9.5px] font-semibold text-sky-200">
                                {th.jiraKey}
                              </span>
                            )}
                            <span className="truncate font-medium text-slate-100">{th.title}</span>
                          </div>
                          {th.openBlockerCount > 0 ? (
                            <span className="shrink-0 rounded bg-rose-500/25 px-1 font-mono text-[9px] font-semibold text-rose-200">
                              {t(baDevChatMsgs.blockerBadge, { n: th.openBlockerCount })}
                            </span>
                          ) : th.status === "resolved" ? (
                            <span className="shrink-0 rounded bg-emerald-500/20 px-1 font-mono text-[9px] font-semibold text-emerald-200">
                              {t(baDevChatMsgs.gate2Done)}
                            </span>
                          ) : phaseMeta ? (
                            <span className="shrink-0 rounded bg-white/[0.06] px-1 font-mono text-[8.5px] text-slate-300">
                              {`${phaseMeta.step}.${phaseMeta.shortLabel.split(" ")[0]}`}
                            </span>
                          ) : null}
                        </div>
                        <div className="flex items-center justify-between gap-2 text-[9.5px] text-slate-400">
                          <span className="truncate">{th.lastMessagePreview || t(baDevChatMsgs.startChatHint)}</span>
                          <span className="shrink-0 font-mono">{t(baDevChatMsgs.memberShort, { n: th.memberUids.length })}</span>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            </>
          )}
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
                {"←"}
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
            <div className="flex shrink-0 items-center gap-1">
              <select
                aria-label={t(baDevChatMsgs.roleAria)}
                value={profile?.role ?? "dev"}
                disabled={busy}
                onChange={(e) => void handleRoleChange(e.target.value as TeamRole)}
                className="rounded border border-white/12 bg-[#0d1527] px-1 py-0.5 text-[9.5px] font-semibold text-sky-200 outline-none"
              >
                {TEAM_ROLES.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                title={t(baDevChatMsgs.copyUidTitle, { uid: user.uid })}
                onClick={() => void handleCopyUid()}
                className="rounded border border-white/12 bg-white/[0.04] px-1.5 py-0.5 font-mono text-[9.5px] text-slate-300 hover:bg-white/10 hover:text-white"
              >
                {copiedUid ? t(baDevChatMsgs.copiedShort) : t(baDevChatMsgs.deskCode)}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMeetConfirmOpen((v) => !v);
                  setInviteOpen(false);
                }}
                title={t(baDevChatMsgs.meetBtnTitle)}
                data-testid="badev-meet-button"
                className="rounded border border-emerald-400/40 bg-emerald-500/18 px-1.5 py-0.5 text-[9.5px] font-semibold text-emerald-100 hover:bg-emerald-500/30"
              >
                {t(baDevChatMsgs.meetBtn)}
              </button>
              <button
                type="button"
                onClick={() => {
                  setInviteOpen((v) => !v);
                  setMeetConfirmOpen(false);
                }}
                className="rounded border border-white/12 bg-white/[0.04] px-1.5 py-0.5 text-[9.5px] text-slate-200 hover:bg-white/10"
              >
                {t(baDevChatMsgs.inviteBtn, { n: activeThread.memberUids.length })}
              </button>
            </div>
          </div>

          {/* Explicit confirmation before creating Google Meet & posting invite to thread */}
          {meetConfirmOpen && (
            <div
              className="shrink-0 space-y-1.5 rounded-lg border border-emerald-400/35 bg-emerald-500/10 p-2 text-[10px]"
              data-testid="badev-meet-confirm"
            >
              <div className="text-emerald-100">
                {t(baDevChatMsgs.meetConfirmText)}
              </div>
              <div className="flex gap-1">
                <button
                  type="button"
                  disabled={creatingMeet}
                  onClick={() => void handleCreateAndShareMeet()}
                  data-testid="badev-meet-confirm-submit"
                  className="flex-1 rounded border border-emerald-400/50 bg-emerald-500/28 py-1 font-semibold text-white hover:bg-emerald-500/40 disabled:opacity-50"
                >
                  {creatingMeet ? t(baDevChatMsgs.meetCreating) : t(baDevChatMsgs.meetConfirmBtn)}
                </button>
                <button
                  type="button"
                  disabled={creatingMeet}
                  onClick={() => setMeetConfirmOpen(false)}
                  className="rounded border border-white/15 px-2.5 py-1 text-slate-200 hover:bg-white/10"
                >
                  {t(baDevChatMsgs.cancel)}
                </button>
              </div>
            </div>
          )}

          {/* Interactive 5-phase · 2-Gate Workflow Stepper */}
          <BaDevPhaseStepper
            thread={activeThread}
            messageCount={effectiveMessages.length}
            busy={busy}
            exported={exportedMd}
            onMarkResolved={() => void handleSetThreadStatus("resolved")}
            onReopen={() => void handleSetThreadStatus("open")}
            onExportMarkdown={() => void handleExportJiraMarkdown()}
          />

          {/* Member Invite Panel */}
          {inviteOpen && (
            <div className="shrink-0 space-y-1.5 rounded-lg border border-white/12 bg-white/[0.03] p-2">
              {activeThread.ownerId === user.uid ? (
                <form onSubmit={(e) => void handleInviteMember(e)} className="flex gap-1">
                  <input
                    value={inviteUid}
                    onChange={(e) => setInviteUid(e.target.value)}
                    placeholder={t(baDevChatMsgs.inviteUidPh)}
                    className="min-w-0 flex-1 rounded border border-white/12 bg-[#0d1527] px-2 py-1 font-mono text-[10px] text-slate-100 outline-none"
                  />
                  <button
                    type="submit"
                    disabled={busy || !inviteUid.trim() || activeThread.memberUids.length >= MAX_THREAD_MEMBERS}
                    className="rounded border border-sky-400/40 bg-sky-500/20 px-2 py-1 text-[10px] font-semibold text-white disabled:opacity-50"
                  >
                    {t(baDevChatMsgs.add)}
                  </button>
                </form>
              ) : (
                <div className="text-[10px] text-slate-400">{t(baDevChatMsgs.ownerOnly)}</div>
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
                          {"×"}
                        </button>
                      )}
                    </span>
                  );
                })}
              </div>
            </div>
          )}

          {/* Underline Filter Tabs + Decision Log bundle action */}
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-white/10 text-[10px]">
            <div className="flex items-center gap-3">
              {(
                [
                  { id: "all", label: t(baDevChatMsgs.filterAll) },
                  { id: "open_qa", label: t(baDevChatMsgs.filterOpenQa, { n: activeThread.openBlockerCount }) },
                  { id: "decisions", label: t(baDevChatMsgs.filterDecisions, { n: activeThread.decisionCount }) },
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
            <div className="mb-1 flex shrink-0 items-center gap-2">
              {threadChecklistProgress && (
                <TaskProgressBar
                  completed={threadChecklistProgress.completed}
                  total={threadChecklistProgress.total}
                  percent={threadChecklistProgress.percent}
                  compact
                  testId="badev-thread-checklist-progress"
                />
              )}
              {(onForwardToAi || onSendContextToCenter) && lockedDecisionCount > 0 && (
                <button
                  type="button"
                  data-testid="badev-forward-decision-log"
                  title={t(baDevChatMsgs.forwardDecisionLogTitle)}
                  onClick={() => {
                    const md = buildJiraDecisionMarkdown(activeThread, messages);
                    const prompt = `Ngữ cảnh Decision Log đã chốt từ Team:\n${md}\n\nHãy bám sát các quyết định trên khi triển khai và báo ngay nếu còn thiếu thông tin.`;
                    if (onForwardToAi) {
                      onForwardToAi(prompt, activeThread, null);
                    } else {
                      onSendContextToCenter?.(prompt, activeThread);
                    }
                  }}
                  className="shrink-0 rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] font-medium text-sky-200 transition-colors hover:bg-sky-500/28"
                >
                  {t(baDevChatMsgs.forwardDecisionLog)}
                </button>
              )}
            </div>
          </div>

          {/* Message & Q&A Stream */}
          <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-0.5">
            {filteredMessages.length === 0 ? (
              <div className="py-6 text-center text-[10.5px] text-slate-500">
                {t(baDevChatMsgs.emptyMessages)}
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
                            {isResolved
                              ? t(baDevChatMsgs.statusResolved)
                              : isBlocker
                                ? t(baDevChatMsgs.statusBlocker)
                                : t(baDevChatMsgs.statusQuestion)}
                          </span>
                        </div>
                        <span className="text-slate-500">{formatBaDevTimestamp(msg.createdAt)}</span>
                      </div>
                      <InteractiveMessageBody
                        msgId={msg.id}
                        body={msg.body}
                        onToggleChecklist={(idx) => handleToggleMessageChecklist(msg, idx)}
                      />
                      {(msg.optionA || msg.optionB) && (
                        <div className="grid grid-cols-1 gap-0.5 text-[10px] text-slate-300">
                          {msg.optionA && (
                            <div className={`rounded px-1.5 py-0.5 ${msg.selectedOption === "A" ? "bg-emerald-500/20 text-emerald-100" : "bg-white/[0.04]"}`}>
                              {["A", msg.optionA].join(": ")}
                            </div>
                          )}
                          {msg.optionB && (
                            <div className={`rounded px-1.5 py-0.5 ${msg.selectedOption === "B" ? "bg-emerald-500/20 text-emerald-100" : "bg-white/[0.04]"}`}>
                              {["B", msg.optionB].join(": ")}
                            </div>
                          )}
                        </div>
                      )}
                      {isResolved ? (
                        <div className="space-y-1 border-t border-white/10 pt-1 text-[10px]">
                          <div className="text-emerald-200">{t(baDevChatMsgs.decidedPrefix, { note: msg.decisionNote ?? "" })}</div>
                          <div className="flex items-center justify-between text-[9.5px] text-slate-400">
                            <span>{t(baDevChatMsgs.decidedBy, { name: msg.resolvedByName ?? "" })}</span>
                            {(onForwardToAi || onSendContextToCenter) && (
                              <button
                                type="button"
                                data-testid={`badev-forward-ai-${msg.id}`}
                                onClick={() => {
                                  const prompt = formatTeamMessageForAi(activeThread, msg);
                                  if (onForwardToAi) {
                                    onForwardToAi(prompt, activeThread, msg);
                                  } else {
                                    onSendContextToCenter?.(prompt, activeThread);
                                  }
                                }}
                                className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] text-sky-200 hover:bg-sky-500/28"
                              >
                                {t(baDevChatMsgs.forwardAi)}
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
                                {opt === "custom" ? t(baDevChatMsgs.pickOther) : t(baDevChatMsgs.pickOpt, { opt })}
                              </button>
                            ))}
                          </div>
                          <input
                            value={resolveNote}
                            onChange={(e) => setResolveNote(e.target.value)}
                            maxLength={600}
                            placeholder={t(baDevChatMsgs.resolveNotePh)}
                            className="w-full rounded border border-white/15 bg-[#0d1527] px-2 py-1 text-[10px] text-slate-100 outline-none"
                          />
                          <div className="flex gap-1">
                            <button
                              type="button"
                              disabled={busy || !resolveNote.trim()}
                              onClick={() => void handleResolveSubmit(msg)}
                              className="flex-1 rounded border border-emerald-400/45 bg-emerald-500/25 py-0.5 text-[10px] font-semibold text-white disabled:opacity-50"
                            >
                              {t(baDevChatMsgs.lockDecision)}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setResolvingMsgId(null);
                                setResolveNote("");
                              }}
                              className="rounded border border-white/12 px-2 py-0.5 text-[10px] text-slate-300"
                            >
                              {t(baDevChatMsgs.cancel)}
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex flex-wrap items-center justify-between gap-1">
                          <button
                            type="button"
                            onClick={() => {
                              setResolvingMsgId(msg.id);
                              setResolveOption(msg.optionA ? "A" : "custom");
                            }}
                            className="rounded border border-emerald-400/35 bg-emerald-500/15 px-2 py-0.5 text-[9.5px] font-medium text-emerald-200 hover:bg-emerald-500/28"
                          >
                            {t(baDevChatMsgs.resolveAnswer)}
                          </button>
                          {(onForwardToAi || onSendContextToCenter) && (
                            <button
                              type="button"
                              data-testid={`badev-forward-ai-${msg.id}`}
                              onClick={() => {
                                const prompt = formatTeamMessageForAi(activeThread, msg);
                                if (onForwardToAi) {
                                  onForwardToAi(prompt, activeThread, msg);
                                } else {
                                  onSendContextToCenter?.(prompt, activeThread);
                                }
                              }}
                              className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] text-sky-200 hover:bg-sky-500/28"
                            >
                              {t(baDevChatMsgs.forwardAi)}
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  );
                }

                if (msg.kind === "decision") {
                  return (
                    <div key={msg.id} className="space-y-1 rounded-lg border border-emerald-400/35 bg-emerald-500/10 p-2">
                      <div className="flex items-center justify-between text-[9.5px]">
                        <span className="font-semibold text-emerald-200">{t(baDevChatMsgs.decisionHeader, { name: msg.senderName })}</span>
                        <span className="text-slate-500">{formatBaDevTimestamp(msg.createdAt)}</span>
                      </div>
                      <InteractiveMessageBody
                        msgId={msg.id}
                        body={msg.body}
                        onToggleChecklist={(idx) => handleToggleMessageChecklist(msg, idx)}
                        textClassName="text-emerald-50"
                      />
                      {(onForwardToAi || onSendContextToCenter) && (
                        <div className="flex justify-end">
                          <button
                            type="button"
                            data-testid={`badev-forward-ai-${msg.id}`}
                            onClick={() => {
                              const prompt = formatTeamMessageForAi(activeThread, msg);
                              if (onForwardToAi) {
                                onForwardToAi(prompt, activeThread, msg);
                              } else {
                                onSendContextToCenter?.(prompt, activeThread);
                              }
                            }}
                            className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] text-sky-200 hover:bg-sky-500/28"
                          >
                            {t(baDevChatMsgs.forwardAi)}
                          </button>
                        </div>
                      )}
                    </div>
                  );
                }

                const meetUrl = extractMeetUrl(msg.body);
                return (
                  <div
                    key={msg.id}
                    data-testid={`badev-chat-msg-${msg.id}`}
                    className={`group rounded-lg border px-2 py-1.5 ${
                      isMine ? "ml-6" : "mr-6"
                    } ${
                      meetUrl
                        ? "border-emerald-400/35 bg-emerald-500/10"
                        : isMine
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
                    <InteractiveMessageBody
                      msgId={msg.id}
                      body={msg.body}
                      onToggleChecklist={(idx) => handleToggleMessageChecklist(msg, idx)}
                    />
                    {meetUrl && (
                      <div className="mt-1.5 flex items-center gap-1.5 border-t border-emerald-400/20 pt-1.5">
                        <a
                          href={meetUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded border border-emerald-400/50 bg-emerald-500/28 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-emerald-500/40"
                        >
                          <span>{t(baDevChatMsgs.joinMeet)}</span>
                        </a>
                        <button
                          type="button"
                          onClick={() => void handleCopyMeetLink(meetUrl)}
                          className="rounded border border-white/15 bg-white/[0.05] px-2 py-0.5 text-[9.5px] text-slate-200 hover:bg-white/12"
                        >
                          {copiedMeetUrl === meetUrl ? t(baDevChatMsgs.copiedShort) : t(baDevChatMsgs.copy)}
                        </button>
                      </div>
                    )}
                    {(onForwardToAi || onSendContextToCenter) && (
                      <div className="mt-1 flex justify-end opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100">
                        <button
                          type="button"
                          data-testid={`badev-forward-ai-${msg.id}`}
                          onClick={() => {
                            const prompt = formatTeamMessageForAi(activeThread, msg);
                            if (onForwardToAi) {
                              onForwardToAi(prompt, activeThread, msg);
                            } else {
                              onSendContextToCenter?.(prompt, activeThread);
                            }
                          }}
                          className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] text-sky-200 hover:bg-sky-500/28"
                        >
                          {t(baDevChatMsgs.forwardAi)}
                        </button>
                      </div>
                    )}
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
                    { id: "chat", label: t(baDevChatMsgs.composerChat) },
                    { id: "question", label: t(baDevChatMsgs.composerQuestion) },
                    { id: "decision", label: t(baDevChatMsgs.composerDecision) },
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
                  {severity === "blocker" ? t(baDevChatMsgs.sevBlocker) : t(baDevChatMsgs.sevNonBlocker)}
                </button>
              )}
            </div>

            {composerKind === "question" && (
              <div className="space-y-1">
                <div className="flex flex-wrap gap-1">
                  {BA_DEV_QA_TEMPLATES.map((tpl) => (
                    <button
                      key={tpl.id}
                      type="button"
                      onClick={() => {
                        setSeverity(tpl.severity);
                        setDraft(tpl.prompt);
                        setOptionA(tpl.optionA);
                        setOptionB(tpl.optionB);
                      }}
                      className="rounded border border-white/10 bg-white/[0.04] px-1.5 py-0.5 text-[9px] text-slate-300 hover:border-sky-400/40 hover:bg-sky-500/12 hover:text-white"
                    >
                      {tpl.label}
                    </button>
                  ))}
                </div>
                <div className="grid grid-cols-2 gap-1">
                  <input
                    value={optionA}
                    onChange={(e) => setOptionA(e.target.value)}
                    maxLength={200}
                    placeholder={t(baDevChatMsgs.optAPh)}
                    className="rounded border border-white/12 bg-[#0d1527] px-1.5 py-0.5 text-[10px] text-slate-100 outline-none"
                  />
                  <input
                    value={optionB}
                    onChange={(e) => setOptionB(e.target.value)}
                    maxLength={200}
                    placeholder={t(baDevChatMsgs.optBPh)}
                    className="rounded border border-white/12 bg-[#0d1527] px-1.5 py-0.5 text-[10px] text-slate-100 outline-none"
                  />
                </div>
              </div>
            )}

            {quotedForward && (
              <div
                data-testid="badev-quoted-context"
                className="flex items-start justify-between gap-2 rounded-md border border-sky-400/35 bg-sky-500/10 px-2 py-1 text-[10px]"
              >
                <div className="min-w-0 flex-1">
                  <div className="text-[9px] font-semibold uppercase tracking-wider text-sky-300">
                    {t(baDevChatMsgs.quotedLabel)}
                  </div>
                  <div className="line-clamp-2 whitespace-pre-wrap text-slate-200">
                    {quotedForward.body}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <button
                    type="button"
                    data-testid="badev-quoted-insert"
                    onClick={() => {
                      setDraft((prev) => (prev.trim() ? `${quotedForward.body}\n\n${prev}` : quotedForward.body));
                      setQuotedForward(null);
                      draftInputRef.current?.focus();
                    }}
                    className="rounded border border-sky-400/35 bg-sky-500/15 px-1.5 py-0.5 text-[9.5px] font-medium text-sky-200 hover:bg-sky-500/25"
                  >
                    {t(baDevChatMsgs.quotedInsert)}
                  </button>
                  <button
                    type="button"
                    data-testid="badev-quoted-clear"
                    aria-label={t(baDevChatMsgs.quotedClear)}
                    onClick={() => setQuotedForward(null)}
                    className="rounded border border-white/12 px-1.5 py-0.5 text-[9.5px] text-slate-400 hover:text-white"
                  >
                    {"×"}
                  </button>
                </div>
              </div>
            )}

            <div className="flex gap-1">
              <textarea
                ref={draftInputRef}
                data-testid="badev-draft-input"
                rows={Math.min(5, Math.max(1, draft.split("\n").length, draft.length > 80 ? 2 : 1))}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    void handleSend();
                  }
                }}
                maxLength={2000}
                placeholder={
                  composerKind === "question"
                    ? t(baDevChatMsgs.draftQuestionPh)
                    : composerKind === "decision"
                      ? t(baDevChatMsgs.draftDecisionPh)
                      : t(baDevChatMsgs.draftChatPh)
                }
                className="min-w-0 flex-1 resize-none rounded-md border border-white/12 bg-[#0d1527] px-2 py-1 text-[10.5px] leading-snug text-slate-100 outline-none"
              />
              <button
                type="submit"
                data-testid="badev-send-btn"
                disabled={busy || (!draft.trim() && !quotedForward)}
                className="shrink-0 self-end rounded-md border border-sky-400/45 bg-sky-500/25 px-2.5 py-1.5 text-[10.5px] font-semibold text-white hover:bg-sky-500/35 disabled:opacity-50"
              >
                {t(baDevChatMsgs.send)}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
