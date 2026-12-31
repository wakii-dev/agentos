import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { t, useLocale } from "@/lib/i18n";
import minhAvatar from "@/assets/images/minh_dev_avatar.jpg";
import {
  buildShowcaseStateForChapter,
  getShowcaseChapters,
  SHOWCASE_COMMITS,
  SHOWCASE_DEV_NAME,
  SHOWCASE_SNIPPETS,
  SHOWCASE_WORKSPACE_TITLE,
  type ShowcaseGate,
  type ShowcasePanelTab,
  type ShowcaseSnippetGroup,
  type ShowcaseState,
  type ShowcaseTask,
  type ShowcaseView,
} from "./showcaseData";
import { showcaseMsgs } from "./showcaseMessages";

const SNIPPET_GROUPS: ShowcaseSnippetGroup[] = ["all", "test", "git", "db", "deploy"];
const SEPARATOR = " · ";
const DASH_ICON = "—";
const COPY_FEEDBACK_MS = 1800;

export function DeveloperShowcase() {
  useLocale();
  const chapters = useMemo(() => getShowcaseChapters(), []);
  const [chapterIndex, setChapterIndex] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState<1 | 2>(1);
  const [view, setView] = useState<ShowcaseView>("home");
  const [focusPanelId, setFocusPanelId] = useState<string | null>(null);
  const [simState, setSimState] = useState<ShowcaseState>(() => buildShowcaseStateForChapter(0));
  const [toast, setToast] = useState<string | null>(null);
  const [avatarFailed, setAvatarFailed] = useState(false);

  const [snippetQuery, setSnippetQuery] = useState("");
  const [snippetGroup, setSnippetGroup] = useState<ShowcaseSnippetGroup>("all");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [standupCopied, setStandupCopied] = useState(false);
  const [newTodoText, setNewTodoText] = useState("");
  const [chatDrafts, setChatDrafts] = useState<Record<string, string>>({});

  const currentChapter = chapters[chapterIndex] ?? chapters[0];

  const applyChapter = useCallback(
    (nextIndex: number) => {
      const safeIdx = Math.max(0, Math.min(chapters.length - 1, nextIndex));
      const ch = chapters[safeIdx];
      setChapterIndex(safeIdx);
      setView(ch.view);
      setFocusPanelId(ch.focusPanelId);
      setSimState(buildShowcaseStateForChapter(safeIdx));
    },
    [chapters],
  );

  useEffect(() => {
    if (!playing) return undefined;
    const ms = speed === 2 ? 2800 : 5200;
    const id = window.setInterval(() => {
      setChapterIndex((prev) => {
        const next = (prev + 1) % chapters.length;
        const ch = chapters[next];
        setView(ch.view);
        setFocusPanelId(ch.focusPanelId);
        setSimState(buildShowcaseStateForChapter(next));
        return next;
      });
    }, ms);
    return () => window.clearInterval(id);
  }, [chapters, playing, speed]);

  useEffect(() => {
    if (!toast) return undefined;
    const id = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(id);
  }, [toast]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target instanceof HTMLSelectElement ||
        target?.isContentEditable
      ) {
        return;
      }
      if (e.key === "Escape" && focusPanelId) {
        e.preventDefault();
        setFocusPanelId(null);
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setPlaying(false);
        applyChapter(chapterIndex + 1);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setPlaying(false);
        applyChapter(chapterIndex - 1);
      } else if (e.key === " ") {
        e.preventDefault();
        setPlaying((p) => !p);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [applyChapter, chapterIndex, focusPanelId]);

  const handleGateDecision = (gate: ShowcaseGate, decision: "approved" | "rejected") => {
    setPlaying(false);
    setSimState((prev) => ({
      ...prev,
      gates: prev.gates.map((g) => (g.id === gate.id ? { ...g, status: decision } : g)),
      resolvedCount: prev.resolvedCount + 1,
    }));
    setToast(t(decision === "approved" ? showcaseMsgs.toastApproved : showcaseMsgs.toastRejected));
  };

  const handleRetryTask = (task: ShowcaseTask) => {
    setPlaying(false);
    setSimState((prev) => ({
      ...prev,
      tasks: prev.tasks.map((tk) => (tk.id === task.id ? { ...tk, bucket: "active" } : tk)),
      resolvedCount: prev.resolvedCount + 1,
    }));
    setToast(t(showcaseMsgs.toastRetried));
  };

  const handleOpenPanel = (panelId?: string) => {
    if (!panelId) return;
    setPlaying(false);
    setView("work");
    setFocusPanelId(null);
  };

  const handleSwitchPanelTab = (panelId: string, tab: ShowcasePanelTab) => {
    setPlaying(false);
    setSimState((prev) => ({
      ...prev,
      panels: prev.panels.map((p) => (p.id === panelId ? { ...p, activeTab: tab } : p)),
    }));
  };

  const handleToggleChecklist = (panelId: string, itemId: string) => {
    setPlaying(false);
    setSimState((prev) => ({
      ...prev,
      panels: prev.panels.map((p) =>
        p.id === panelId
          ? {
              ...p,
              checklist: p.checklist.map((c) => (c.id === itemId ? { ...c, done: !c.done } : c)),
            }
          : p,
      ),
    }));
  };

  const handleChangeScratchpad = (panelId: string, value: string) => {
    setPlaying(false);
    setSimState((prev) => ({
      ...prev,
      panels: prev.panels.map((p) => (p.id === panelId ? { ...p, scratchpad: value } : p)),
    }));
  };

  const handleSendChat = (e: FormEvent, panelId: string) => {
    e.preventDefault();
    const draft = (chatDrafts[panelId] ?? "").trim();
    if (!draft) return;
    setPlaying(false);
    const nowTime = currentChapter.time;
    setChatDrafts((prev) => ({ ...prev, [panelId]: "" }));
    setSimState((prev) => ({
      ...prev,
      panels: prev.panels.map((p) =>
        p.id === panelId
          ? {
              ...p,
              messages: [
                ...p.messages,
                { id: `u-${Date.now()}`, sender: "dev", author: SHOWCASE_DEV_NAME, time: nowTime, text: draft },
                { id: `w-${Date.now() + 1}`, sender: "worker", author: p.botName, time: nowTime, text: t(showcaseMsgs.chatAutoReply) },
              ],
            }
          : p,
      ),
    }));
  };

  const handleToggleTodo = (todoId: string) => {
    setPlaying(false);
    setSimState((prev) => ({
      ...prev,
      todos: prev.todos.map((td) => (td.id === todoId ? { ...td, done: !td.done } : td)),
    }));
  };

  const handleAddTodo = (e: FormEvent) => {
    e.preventDefault();
    const text = newTodoText.trim();
    if (!text) return;
    setPlaying(false);
    setNewTodoText("");
    setSimState((prev) => ({
      ...prev,
      todos: [...prev.todos, { id: `td-${Date.now()}`, text, done: false }],
    }));
  };

  const copyText = (text: string, onDone: () => void) => {
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(text).catch(() => undefined);
    }
    onDone();
  };

  const filteredSnippets = useMemo(() => {
    const q = snippetQuery.trim().toLowerCase();
    return SHOWCASE_SNIPPETS.filter((s) => {
      if (snippetGroup !== "all" && s.group !== snippetGroup) return false;
      if (!q) return true;
      return s.label.toLowerCase().includes(q) || s.command.toLowerCase().includes(q);
    });
  }, [snippetGroup, snippetQuery]);

  const pendingGates = simState.gates.filter((g) => g.status === "pending");
  const failedTasks = simState.tasks.filter((tk) => tk.bucket === "failed");
  const activeTasks = simState.tasks.filter((tk) => tk.bucket === "active");
  const queuedTasks = simState.tasks.filter((tk) => tk.bucket === "queued");
  const doneTasks = simState.tasks.filter((tk) => tk.bucket === "done");
  const blockedPanels = simState.panels.filter((p) => p.status === "blocked");
  const attentionCount = pendingGates.length + failedTasks.length + blockedPanels.length;

  const visiblePanels = focusPanelId
    ? simState.panels.filter((p) => p.id === focusPanelId)
    : simState.panels;

  const buildStandupMarkdown = () => {
    const doneLines = doneTasks.length > 0 ? doneTasks.map((tk) => `- ${tk.title}`).join("\n") : `- ${t(showcaseMsgs.standupEmptyItem)}`;
    const activeLines = activeTasks.length > 0 ? activeTasks.map((tk) => `- ${tk.title}`).join("\n") : `- ${t(showcaseMsgs.standupEmptyItem)}`;
    const blockerLines =
      pendingGates.length + failedTasks.length > 0
        ? [
            ...pendingGates.map((g) => `- ${g.question}`),
            ...failedTasks.map((tk) => `- ${tk.title}`),
          ].join("\n")
        : `- ${t(showcaseMsgs.standupEmptyItem)}`;
    return [
      `## Standup ${DASH_ICON} ${SHOWCASE_DEV_NAME}`,
      `### ${t(showcaseMsgs.standupDone)}`,
      doneLines,
      `### ${t(showcaseMsgs.standupActive)}`,
      activeLines,
      `### ${t(showcaseMsgs.standupBlockers)}`,
      blockerLines,
      `### ${t(showcaseMsgs.standupNoteLabel)}`,
      simState.standupNote || DASH_ICON,
    ].join("\n\n");
  };

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#060a14] text-slate-100">
      {/* Top Bar Contract: 3 zones */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-8 border-b border-white/[0.08] bg-[#060a14]/95 px-6 backdrop-blur-md">
        <a
          href="/showcase"
          className="text-base font-bold tracking-tight text-slate-100 whitespace-nowrap shrink-0"
        >
          {SHOWCASE_WORKSPACE_TITLE}
        </a>

        <nav className="flex items-center gap-6 text-sm font-medium">
          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setView("home");
              setFocusPanelId(null);
            }}
            className={`whitespace-nowrap shrink-0 pb-0.5 transition-colors ${
              view === "home"
                ? "border-b border-cyan-400 text-white"
                : "text-slate-400 hover:text-slate-100"
            }`}
          >
            {t(showcaseMsgs.navHome)}
          </button>
          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setView("work");
              setFocusPanelId(null);
            }}
            className={`whitespace-nowrap shrink-0 pb-0.5 transition-colors ${
              view === "work" && !focusPanelId
                ? "border-b border-cyan-400 text-white"
                : "text-slate-400 hover:text-slate-100"
            }`}
          >
            {t(showcaseMsgs.navWork)}
          </button>
          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setView("work");
              setFocusPanelId("auth-189");
            }}
            className={`whitespace-nowrap shrink-0 pb-0.5 transition-colors ${
              view === "work" && Boolean(focusPanelId)
                ? "border-b border-cyan-400 text-white"
                : "text-slate-400 hover:text-slate-100"
            }`}
          >
            {t(showcaseMsgs.navFocus)}
          </button>
          <a
            href="/"
            className="whitespace-nowrap shrink-0 text-slate-400 transition-colors hover:text-slate-100"
          >
            {t(showcaseMsgs.exitLink)}
          </a>
        </nav>

        <div className="flex shrink-0 items-center">
          <button
            type="button"
            onClick={() => setPlaying((p) => !p)}
            data-testid="showcase-play-toggle"
            className="whitespace-nowrap shrink-0 rounded-lg bg-cyan-400 px-4 py-2 text-xs font-semibold text-slate-950 transition-colors hover:bg-cyan-300"
          >
            {t(playing ? showcaseMsgs.pauseBtn : showcaseMsgs.playBtn)}
          </button>
        </div>
      </header>

      {/* Main Scrollable Viewport */}
      <main className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto flex w-full max-w-[1360px] flex-col gap-5">
          {/* Simulated Engineer Identity + Timeline Director */}
          <section className="rounded-xl border border-white/[0.08] bg-[#0b1220] p-4">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex min-w-0 items-center gap-3.5">
                {avatarFailed ? (
                  <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-slate-800 text-sm font-semibold text-cyan-200">
                    {SHOWCASE_DEV_NAME.slice(0, 1)}
                  </div>
                ) : (
                  <img
                    src={minhAvatar}
                    alt={SHOWCASE_DEV_NAME}
                    referrerPolicy="no-referrer"
                    onError={() => setAvatarFailed(true)}
                    className="h-12 w-12 shrink-0 rounded-full object-cover object-top"
                  />
                )}
                <div className="min-w-0">
                  <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                    <h1 className="text-base font-semibold text-slate-100">{SHOWCASE_DEV_NAME}</h1>
                    <span className="text-xs text-slate-400" aria-hidden="true">{SEPARATOR}</span>
                    <span className="text-xs text-slate-400">{t(showcaseMsgs.devRole)}</span>
                  </div>
                  <div className="mt-0.5 text-xs text-slate-400">
                    <span>{t(showcaseMsgs.modeTag)}</span>
                    <span aria-hidden="true">{SEPARATOR}</span>
                    <span>{t(showcaseMsgs.isolatedNote)}</span>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-semibold tabular-nums text-cyan-300">
                  {currentChapter.time}
                </span>
                <span className="text-xs text-slate-500" aria-hidden="true">{SEPARATOR}</span>
                <span className="font-mono text-xs tabular-nums text-slate-400">
                  {t(showcaseMsgs.stepCounter, { current: chapterIndex + 1, total: chapters.length })}
                </span>
                <div className="ml-2 flex items-center gap-1 rounded-lg bg-white/[0.04] p-1">
                  <button
                    type="button"
                    onClick={() => {
                      setPlaying(false);
                      applyChapter(chapterIndex - 1);
                    }}
                    disabled={chapterIndex === 0}
                    className="whitespace-nowrap rounded-md px-2.5 py-1 text-xs text-slate-300 hover:bg-white/[0.08] disabled:opacity-40"
                  >
                    {t(showcaseMsgs.prevBtn)}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPlaying(false);
                      applyChapter(chapterIndex + 1);
                    }}
                    disabled={chapterIndex === chapters.length - 1}
                    className="whitespace-nowrap rounded-md px-2.5 py-1 text-xs text-slate-300 hover:bg-white/[0.08] disabled:opacity-40"
                  >
                    {t(showcaseMsgs.nextBtn)}
                  </button>
                  <button
                    type="button"
                    onClick={() => setSpeed((s) => (s === 1 ? 2 : 1))}
                    className="whitespace-nowrap rounded-md px-2.5 py-1 font-mono text-xs tabular-nums text-slate-300 hover:bg-white/[0.08]"
                  >
                    {t(showcaseMsgs.speedLabel, { rate: `${speed}x` })}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPlaying(false);
                      applyChapter(0);
                    }}
                    className="whitespace-nowrap rounded-md px-2.5 py-1 text-xs text-slate-300 hover:bg-white/[0.08]"
                  >
                    {t(showcaseMsgs.resetBtn)}
                  </button>
                </div>
              </div>
            </div>

            {/* Horizontal Chapter Scrubber */}
            <div className="mt-4 grid grid-cols-2 gap-1.5 border-t border-white/[0.07] pt-3 sm:grid-cols-4 lg:grid-cols-7">
              {chapters.map((ch) => {
                const isActive = ch.index === chapterIndex;
                const isDone = ch.index < chapterIndex;
                return (
                  <button
                    key={ch.index}
                    type="button"
                    onClick={() => {
                      setPlaying(false);
                      applyChapter(ch.index);
                    }}
                    data-testid={`showcase-step-${ch.index + 1}`}
                    className={`rounded-lg px-2.5 py-2 text-left transition-colors ${
                      isActive
                        ? "bg-cyan-500/15 text-cyan-200 ring-1 ring-cyan-400/45"
                        : isDone
                          ? "bg-white/[0.04] text-slate-200 hover:bg-white/[0.07]"
                          : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-200"
                    }`}
                  >
                    <div className="font-mono text-[11px] tabular-nums opacity-80">{ch.time}</div>
                    <div className="mt-0.5 truncate text-xs font-medium">{ch.title}</div>
                  </button>
                );
              })}
            </div>

            <p className="mt-3 text-sm leading-relaxed text-slate-200">
              {currentChapter.description}
            </p>
          </section>

          {toast && (
            <div className="rounded-lg border border-emerald-400/35 bg-emerald-500/12 px-4 py-2.5 text-xs font-medium text-emerald-100">
              {toast}
            </div>
          )}

          {/* Simulated Desk OS Workspace Canvas */}
          {view === "home" ? (
            <div className="flex flex-col gap-5">
              {/* Today Triage Band */}
              <section className="rounded-xl border border-white/[0.08] bg-[#0b1220] p-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-white/[0.07] pb-3">
                  <h2 className="text-sm font-semibold text-slate-100">
                    {t(showcaseMsgs.triageHeading)}
                  </h2>
                  <div className="font-mono text-xs tabular-nums text-slate-400">
                    <span>
                      {t(showcaseMsgs.triageSummary, {
                        attention: attentionCount,
                        active: activeTasks.length,
                        queued: queuedTasks.length,
                      })}
                    </span>
                    {simState.resolvedCount > 0 && (
                      <>
                        <span aria-hidden="true">{SEPARATOR}</span>
                        <span className="text-emerald-300">
                          {t(showcaseMsgs.triageResolvedNote, { n: simState.resolvedCount })}
                        </span>
                      </>
                    )}
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-3">
                  {/* Column 1: Needs you */}
                  <div className="min-w-0 space-y-2">
                    <div className="font-mono text-xs font-semibold tabular-nums text-amber-300">
                      {t(showcaseMsgs.triageColAction, { n: attentionCount })}
                    </div>
                    {attentionCount === 0 ? (
                      <p className="py-2 text-xs text-slate-400">{t(showcaseMsgs.triageEmptyAction)}</p>
                    ) : (
                      <div className="divide-y divide-white/[0.06]">
                        {pendingGates.map((gate) => (
                          <div key={gate.id} className="py-2.5">
                            <div className="text-xs font-medium leading-snug text-slate-100">
                              {gate.question}
                            </div>
                            <div className="mt-1 text-[11px] text-amber-300/90">
                              <span>{t(showcaseMsgs.triageTagGate)}</span>
                              <span aria-hidden="true">{SEPARATOR}</span>
                              <span>{gate.botName}</span>
                            </div>
                            <div className="mt-2 flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => handleGateDecision(gate, "approved")}
                                className="whitespace-nowrap rounded-md border border-emerald-400/40 bg-emerald-500/20 px-3 py-1 text-xs font-medium text-emerald-100 hover:bg-emerald-500/30"
                              >
                                {t(showcaseMsgs.triageApprove)}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleGateDecision(gate, "rejected")}
                                className="whitespace-nowrap rounded-md border border-rose-400/35 bg-rose-500/15 px-3 py-1 text-xs font-medium text-rose-100 hover:bg-rose-500/25"
                              >
                                {t(showcaseMsgs.triageReject)}
                              </button>
                            </div>
                          </div>
                        ))}
                        {failedTasks.map((tk) => (
                          <div key={tk.id} className="py-2.5">
                            <div className="text-xs font-medium text-slate-100">{tk.title}</div>
                            <div className="mt-1 text-[11px] text-rose-300">
                              <span>{t(showcaseMsgs.triageTagFailed)}</span>
                              <span aria-hidden="true">{SEPARATOR}</span>
                              <span>{tk.repo}</span>
                            </div>
                            <div className="mt-2 flex items-center gap-2">
                              <button
                                type="button"
                                onClick={() => handleRetryTask(tk)}
                                className="whitespace-nowrap rounded-md border border-sky-400/35 bg-sky-500/20 px-3 py-1 text-xs font-medium text-sky-100 hover:bg-sky-500/30"
                              >
                                {t(showcaseMsgs.triageRetry)}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleOpenPanel(tk.panelId)}
                                className="whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-3 py-1 text-xs text-slate-200 hover:bg-white/[0.1]"
                              >
                                {t(showcaseMsgs.triageOpen)}
                              </button>
                            </div>
                          </div>
                        ))}
                        {blockedPanels.map((p) => (
                          <div key={p.id} className="flex items-start justify-between gap-3 py-2.5">
                            <div className="min-w-0">
                              <div className="truncate text-xs font-medium text-slate-100">{p.title}</div>
                              <div className="mt-1 text-[11px] text-amber-300">
                                <span>{t(showcaseMsgs.triageTagBlocked)}</span>
                                <span aria-hidden="true">{SEPARATOR}</span>
                                <span>{p.repo}</span>
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => handleOpenPanel(p.id)}
                              className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-3 py-1 text-xs text-slate-200 hover:bg-white/[0.1]"
                            >
                              {t(showcaseMsgs.triageOpen)}
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Column 2: Active */}
                  <div className="min-w-0 space-y-2 border-t border-white/[0.07] pt-3 lg:border-l lg:border-t-0 lg:pl-5 lg:pt-0">
                    <div className="font-mono text-xs font-semibold tabular-nums text-sky-300">
                      {t(showcaseMsgs.triageColActive, { n: activeTasks.length })}
                    </div>
                    <div className="divide-y divide-white/[0.06]">
                      {activeTasks.map((tk) => (
                        <div key={tk.id} className="flex items-start justify-between gap-3 py-2.5">
                          <div className="min-w-0">
                            <div className="truncate text-xs font-medium text-slate-100">{tk.title}</div>
                            <div className="mt-1 text-[11px] text-slate-400">
                              <span>{t(showcaseMsgs.triageTagActive)}</span>
                              <span aria-hidden="true">{SEPARATOR}</span>
                              <span>{tk.repo}</span>
                            </div>
                          </div>
                          {tk.panelId && (
                            <button
                              type="button"
                              onClick={() => handleOpenPanel(tk.panelId)}
                              className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-3 py-1 text-xs text-slate-200 hover:bg-white/[0.1]"
                            >
                              {t(showcaseMsgs.triageOpen)}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Column 3: Next */}
                  <div className="min-w-0 space-y-2 border-t border-white/[0.07] pt-3 lg:border-l lg:border-t-0 lg:pl-5 lg:pt-0">
                    <div className="font-mono text-xs font-semibold tabular-nums text-slate-300">
                      {t(showcaseMsgs.triageColNext, { n: queuedTasks.length })}
                    </div>
                    <div className="divide-y divide-white/[0.06]">
                      {queuedTasks.map((tk) => (
                        <div key={tk.id} className="py-2.5">
                          <div className="truncate text-xs font-medium text-slate-200">{tk.title}</div>
                          <div className="mt-1 text-[11px] text-slate-400">
                            <span>{t(showcaseMsgs.triageTagQueued)}</span>
                            <span aria-hidden="true">{SEPARATOR}</span>
                            <span>{tk.repo}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </section>

              {/* Compact Widget Grid */}
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                {/* Command Snippets Widget */}
                <section className="flex flex-col gap-3 rounded-xl border border-white/[0.08] bg-[#0b1220] p-5">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="text-sm font-semibold text-slate-100">
                      {t(showcaseMsgs.snippetsTitle)}
                    </h2>
                    <input
                      value={snippetQuery}
                      onChange={(e) => setSnippetQuery(e.target.value)}
                      placeholder={t(showcaseMsgs.snippetsSearchPh)}
                      className="w-44 rounded-lg border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/50"
                    />
                  </div>
                  <div className="flex flex-wrap items-center gap-1 rounded-lg bg-white/[0.03] p-1">
                    {SNIPPET_GROUPS.map((g) => (
                      <button
                        key={g}
                        type="button"
                        onClick={() => setSnippetGroup(g)}
                        className={`whitespace-nowrap rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                          snippetGroup === g
                            ? "bg-white/[0.12] text-white"
                            : "text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {g === "all" ? t(showcaseMsgs.snippetAll) : g}
                      </button>
                    ))}
                  </div>
                  {filteredSnippets.length === 0 ? (
                    <p className="py-4 text-xs text-slate-400">{t(showcaseMsgs.snippetsEmpty)}</p>
                  ) : (
                    <div className="divide-y divide-white/[0.06]">
                      {filteredSnippets.map((sn) => {
                        const isCopied = copiedId === sn.id;
                        return (
                          <div key={sn.id} className="flex items-center justify-between gap-3 py-2.5">
                            <div className="min-w-0 flex-1">
                              <div className="text-xs font-medium text-slate-100">
                                <span>{sn.label}</span>
                                <span className="text-slate-500" aria-hidden="true">{SEPARATOR}</span>
                                <span className="text-slate-400">{sn.group}</span>
                              </div>
                              <code className="mt-1 block truncate font-mono text-[11px] text-cyan-200/90">
                                {sn.command}
                              </code>
                            </div>
                            <button
                              type="button"
                              onClick={() =>
                                copyText(sn.command, () => {
                                  setCopiedId(sn.id);
                                  window.setTimeout(() => setCopiedId((cur) => (cur === sn.id ? null : cur)), COPY_FEEDBACK_MS);
                                })
                              }
                              className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/[0.1]"
                            >
                              {t(isCopied ? showcaseMsgs.snippetCopied : showcaseMsgs.snippetCopy)}
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </section>

                {/* Standup Summary Widget */}
                <section className="flex flex-col gap-3 rounded-xl border border-white/[0.08] bg-[#0b1220] p-5">
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-100">
                        {t(showcaseMsgs.standupTitle)}
                      </h2>
                      <div className="mt-0.5 font-mono text-[11px] tabular-nums text-slate-400">
                        {t(showcaseMsgs.standupCommitsCount, { n: SHOWCASE_COMMITS.length })}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        copyText(buildStandupMarkdown(), () => {
                          setStandupCopied(true);
                          window.setTimeout(() => setStandupCopied(false), COPY_FEEDBACK_MS);
                        })
                      }
                      className="shrink-0 whitespace-nowrap rounded-md border border-cyan-400/35 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/25"
                    >
                      {t(standupCopied ? showcaseMsgs.standupCopied : showcaseMsgs.standupCopyMd)}
                    </button>
                  </div>

                  <div className="grid grid-cols-1 gap-3 border-y border-white/[0.06] py-3 text-xs sm:grid-cols-3">
                    <div>
                      <div className="font-semibold text-emerald-300">{t(showcaseMsgs.standupDone)}</div>
                      <ul className="mt-1 space-y-1 text-slate-300">
                        {doneTasks.length === 0 ? (
                          <li className="text-slate-500">{t(showcaseMsgs.standupEmptyItem)}</li>
                        ) : (
                          doneTasks.map((tk) => (
                            <li key={tk.id} className="truncate">{tk.title}</li>
                          ))
                        )}
                      </ul>
                    </div>
                    <div>
                      <div className="font-semibold text-sky-300">{t(showcaseMsgs.standupActive)}</div>
                      <ul className="mt-1 space-y-1 text-slate-300">
                        {activeTasks.length === 0 ? (
                          <li className="text-slate-500">{t(showcaseMsgs.standupEmptyItem)}</li>
                        ) : (
                          activeTasks.map((tk) => (
                            <li key={tk.id} className="truncate">{tk.title}</li>
                          ))
                        )}
                      </ul>
                    </div>
                    <div>
                      <div className="font-semibold text-amber-300">{t(showcaseMsgs.standupBlockers)}</div>
                      <ul className="mt-1 space-y-1 text-slate-300">
                        {pendingGates.length + failedTasks.length === 0 ? (
                          <li className="text-slate-500">{t(showcaseMsgs.standupEmptyItem)}</li>
                        ) : (
                          <>
                            {pendingGates.map((g) => (
                              <li key={g.id} className="truncate">{g.question}</li>
                            ))}
                            {failedTasks.map((tk) => (
                              <li key={tk.id} className="truncate">{tk.title}</li>
                            ))}
                          </>
                        )}
                      </ul>
                    </div>
                  </div>

                  <label className="space-y-1">
                    <span className="text-xs font-medium text-slate-400">
                      {t(showcaseMsgs.standupNoteLabel)}
                    </span>
                    <textarea
                      rows={2}
                      value={simState.standupNote}
                      onChange={(e) => {
                        setPlaying(false);
                        setSimState((prev) => ({ ...prev, standupNote: e.target.value }));
                      }}
                      className="w-full resize-none rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-xs text-slate-100 outline-none focus:border-cyan-400/50"
                    />
                  </label>
                </section>

                {/* Git Commits Widget */}
                <section className="rounded-xl border border-white/[0.08] bg-[#0b1220] p-5">
                  <h2 className="text-sm font-semibold text-slate-100">
                    {t(showcaseMsgs.commitsTitle)}
                  </h2>
                  <div className="mt-3 divide-y divide-white/[0.06]">
                    {SHOWCASE_COMMITS.map((c) => (
                      <div key={c.sha} className="flex items-start justify-between gap-3 py-2.5">
                        <div className="min-w-0">
                          <div className="truncate text-xs font-medium text-slate-100">{c.message}</div>
                          <div className="mt-1 font-mono text-[11px] tabular-nums text-slate-400">
                            <span>{c.sha}</span>
                            <span aria-hidden="true">{SEPARATOR}</span>
                            <span>{c.repo}</span>
                          </div>
                        </div>
                        <span className="shrink-0 font-mono text-xs tabular-nums text-slate-400">
                          {c.time}
                        </span>
                      </div>
                    ))}
                  </div>
                </section>

                {/* Personal Checklist Widget */}
                <section className="flex flex-col gap-3 rounded-xl border border-white/[0.08] bg-[#0b1220] p-5">
                  <h2 className="text-sm font-semibold text-slate-100">
                    {t(showcaseMsgs.todoTitle)}
                  </h2>
                  <div className="divide-y divide-white/[0.06]">
                    {simState.todos.map((td) => (
                      <label
                        key={td.id}
                        className="flex cursor-pointer items-center gap-2.5 py-2 text-xs"
                      >
                        <input
                          type="checkbox"
                          checked={td.done}
                          onChange={() => handleToggleTodo(td.id)}
                          className="h-4 w-4 rounded accent-cyan-400"
                        />
                        <span className={td.done ? "text-slate-500 line-through" : "text-slate-200"}>
                          {td.text}
                        </span>
                      </label>
                    ))}
                  </div>
                  <form onSubmit={handleAddTodo} className="mt-auto flex items-center gap-2">
                    <input
                      value={newTodoText}
                      onChange={(e) => setNewTodoText(e.target.value)}
                      placeholder={t(showcaseMsgs.todoAddPh)}
                      className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/50"
                    />
                    <button
                      type="submit"
                      className="shrink-0 whitespace-nowrap rounded-lg border border-white/12 bg-white/[0.06] px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-white/[0.12]"
                    >
                      {t(showcaseMsgs.todoAddBtn)}
                    </button>
                  </form>
                </section>
              </div>
            </div>
          ) : (
            /* Work View & Focus Mode: 3-Tab Task Chat Panels */
            <div
              className={`grid gap-5 ${
                focusPanelId ? "grid-cols-1" : "grid-cols-1 lg:grid-cols-2"
              }`}
            >
              {visiblePanels.map((panel) => {
                const doneCount = panel.checklist.filter((c) => c.done).length;
                const isFocused = focusPanelId === panel.id;
                const statusLabel =
                  panel.status === "done"
                    ? t(showcaseMsgs.statusDone)
                    : panel.status === "blocked"
                      ? t(showcaseMsgs.statusBlocked)
                      : t(showcaseMsgs.statusActive);
                const statusClass =
                  panel.status === "done"
                    ? "text-emerald-300"
                    : panel.status === "blocked"
                      ? "text-amber-300"
                      : "text-sky-300";

                return (
                  <article
                    key={panel.id}
                    className="flex min-h-[540px] flex-col rounded-xl border border-white/[0.08] bg-[#0b1220] p-4"
                  >
                    {/* Panel Header */}
                    <div className="flex items-start justify-between gap-3 border-b border-white/[0.07] pb-3">
                      <div className="min-w-0">
                        <h2 className="truncate text-sm font-semibold text-slate-100">
                          {panel.title}
                        </h2>
                        <div className="mt-1 text-xs text-slate-400">
                          <span>{t(panel.taskType === "feat" ? showcaseMsgs.typeFeat : showcaseMsgs.typeBug)}</span>
                          <span aria-hidden="true">{SEPARATOR}</span>
                          <span className={statusClass}>{statusLabel}</span>
                          <span aria-hidden="true">{SEPARATOR}</span>
                          <span className="font-mono">{panel.botName}</span>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setPlaying(false);
                          setFocusPanelId(isFocused ? null : panel.id);
                        }}
                        className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-white/[0.12]"
                      >
                        {t(isFocused ? showcaseMsgs.focusExit : showcaseMsgs.focusEnter)}
                      </button>
                    </div>

                    {/* Wave 1 3-Tab Switcher */}
                    <div
                      role="tablist"
                      className="mt-3 flex items-center gap-1 rounded-lg bg-white/[0.04] p-1"
                    >
                      {(["chat", "context", "diff"] as ShowcasePanelTab[]).map((tabId) => {
                        const active = panel.activeTab === tabId;
                        const label =
                          tabId === "chat"
                            ? t(showcaseMsgs.tabChat)
                            : tabId === "context"
                              ? t(showcaseMsgs.tabContext)
                              : t(showcaseMsgs.tabDiff);
                        return (
                          <button
                            key={tabId}
                            type="button"
                            role="tab"
                            aria-selected={active}
                            onClick={() => handleSwitchPanelTab(panel.id, tabId)}
                            className={`flex-1 whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
                              active
                                ? "bg-cyan-500/20 text-cyan-100"
                                : "text-slate-400 hover:text-slate-100"
                            }`}
                          >
                            {label}
                          </button>
                        );
                      })}
                    </div>

                    {/* Panel Tab Body */}
                    {panel.activeTab === "chat" ? (
                      <div className="mt-3 flex min-h-0 flex-1 flex-col gap-3">
                        <div className="flex-1 space-y-3 overflow-y-auto pr-1">
                          {panel.messages.map((msg) => (
                            <div
                              key={msg.id}
                              className={`flex flex-col gap-1 ${
                                msg.sender === "dev" ? "items-end" : "items-start"
                              }`}
                            >
                              <div className="font-mono text-[11px] tabular-nums text-slate-400">
                                <span>{msg.author}</span>
                                <span aria-hidden="true">{SEPARATOR}</span>
                                <span>{msg.time}</span>
                              </div>
                              <div
                                className={`max-w-[88%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                                  msg.sender === "dev"
                                    ? "bg-cyan-500/18 text-cyan-50"
                                    : "border border-white/[0.08] bg-white/[0.04] text-slate-200"
                                }`}
                              >
                                {msg.text}
                              </div>
                            </div>
                          ))}
                        </div>
                        <form
                          onSubmit={(e) => handleSendChat(e, panel.id)}
                          className="flex items-center gap-2 border-t border-white/[0.07] pt-3"
                        >
                          <input
                            value={chatDrafts[panel.id] ?? ""}
                            onChange={(e) =>
                              setChatDrafts((prev) => ({ ...prev, [panel.id]: e.target.value }))
                            }
                            placeholder={t(showcaseMsgs.chatPlaceholder)}
                            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-cyan-400/50"
                          />
                          <button
                            type="submit"
                            className="shrink-0 whitespace-nowrap rounded-lg bg-cyan-400 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-300"
                          >
                            {t(showcaseMsgs.chatSend)}
                          </button>
                        </form>
                      </div>
                    ) : panel.activeTab === "context" ? (
                      <div className="mt-4 flex flex-1 flex-col gap-4 overflow-y-auto text-xs">
                        <dl className="grid grid-cols-1 gap-3 border-b border-white/[0.07] pb-4 sm:grid-cols-2">
                          <div>
                            <dt className="text-[11px] text-slate-400">{t(showcaseMsgs.ctxRepo)}</dt>
                            <dd className="mt-0.5 font-mono text-slate-100">{panel.repo}</dd>
                          </div>
                          <div>
                            <dt className="text-[11px] text-slate-400">{t(showcaseMsgs.ctxBranch)}</dt>
                            <dd className="mt-0.5 font-mono text-cyan-200">{panel.branch}</dd>
                          </div>
                          <div className="sm:col-span-2">
                            <dt className="text-[11px] text-slate-400">{t(showcaseMsgs.ctxPr)}</dt>
                            <dd className="mt-0.5 font-mono text-slate-300">
                              <span>{panel.prLabel}</span>
                              <span className="text-slate-500" aria-hidden="true">{SEPARATOR}</span>
                              <span className="text-slate-400">{panel.prUrl}</span>
                            </dd>
                          </div>
                        </dl>

                        <div>
                          <div className="font-mono text-xs font-semibold tabular-nums text-slate-200">
                            {t(showcaseMsgs.ctxChecklist, {
                              done: doneCount,
                              total: panel.checklist.length,
                            })}
                          </div>
                          <div className="mt-2 divide-y divide-white/[0.06]">
                            {panel.checklist.map((c) => (
                              <label
                                key={c.id}
                                className="flex cursor-pointer items-center gap-2.5 py-2"
                              >
                                <input
                                  type="checkbox"
                                  checked={c.done}
                                  onChange={() => handleToggleChecklist(panel.id, c.id)}
                                  className="h-4 w-4 rounded accent-cyan-400"
                                />
                                <span className={c.done ? "text-slate-500 line-through" : "text-slate-200"}>
                                  {c.text}
                                </span>
                              </label>
                            ))}
                          </div>
                        </div>

                        <label className="mt-auto space-y-1.5">
                          <div className="flex items-baseline justify-between gap-2">
                            <span className="font-semibold text-slate-200">
                              {t(showcaseMsgs.ctxScratchpad)}
                            </span>
                            <span className="text-[11px] text-slate-500">
                              {t(showcaseMsgs.ctxScratchpadHint)}
                            </span>
                          </div>
                          <textarea
                            rows={4}
                            value={panel.scratchpad}
                            onChange={(e) => handleChangeScratchpad(panel.id, e.target.value)}
                            className="w-full resize-none rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2 text-xs leading-relaxed text-slate-100 outline-none focus:border-cyan-400/50"
                          />
                        </label>
                      </div>
                    ) : (
                      <div className="mt-4 flex flex-1 flex-col gap-4 overflow-y-auto text-xs">
                        <div>
                          <div className="mb-2 flex items-baseline justify-between gap-2">
                            <span className="font-semibold text-slate-200">
                              {t(showcaseMsgs.diffHeading)}
                            </span>
                            <code className="font-mono text-[11px] text-cyan-200">
                              {panel.diffFile}
                            </code>
                          </div>
                          <div className="overflow-x-auto rounded-lg border border-white/[0.08] bg-[#060a14] font-mono text-[11px] leading-5">
                            {panel.diffLines.map((line, idx) => (
                              <div
                                key={`${line.type}-${idx}`}
                                className={`flex gap-3 px-3 py-0.5 whitespace-pre ${
                                  line.type === "add"
                                    ? "bg-emerald-500/12 text-emerald-200"
                                    : line.type === "del"
                                      ? "bg-rose-500/12 text-rose-200"
                                      : "text-slate-300"
                                }`}
                              >
                                <span className="w-6 shrink-0 select-none text-right tabular-nums text-slate-500">
                                  {line.oldNo ?? ""}
                                </span>
                                <span className="w-6 shrink-0 select-none text-right tabular-nums text-slate-500">
                                  {line.newNo ?? ""}
                                </span>
                                <span className="w-3 shrink-0 select-none">
                                  {line.type === "add" ? "+" : line.type === "del" ? "-" : " "}
                                </span>
                                <span>{line.text}</span>
                              </div>
                            ))}
                          </div>
                        </div>

                        <div>
                          <div className="mb-2 font-semibold text-slate-200">
                            {t(showcaseMsgs.logHeading)}
                          </div>
                          <div className="space-y-1 rounded-lg border border-white/[0.08] bg-[#060a14] p-3 font-mono text-[11px] leading-5">
                            {panel.logs.map((entry, idx) => (
                              <div key={idx} className="flex items-start gap-2.5">
                                <span className="shrink-0 tabular-nums text-slate-500">
                                  {entry.time}
                                </span>
                                <span
                                  className={`shrink-0 font-semibold ${
                                    entry.level === "pass"
                                      ? "text-emerald-300"
                                      : entry.level === "fail"
                                        ? "text-rose-300"
                                        : "text-slate-400"
                                  }`}
                                >
                                  {entry.level === "pass"
                                    ? t(showcaseMsgs.logPassTag)
                                    : entry.level === "fail"
                                      ? t(showcaseMsgs.logFailTag)
                                      : t(showcaseMsgs.logInfoTag)}
                                </span>
                                <span className="text-slate-200">{entry.text}</span>
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
