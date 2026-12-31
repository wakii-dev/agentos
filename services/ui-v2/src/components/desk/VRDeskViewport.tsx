import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import type { Me, TicketBoardRow, WatchFinding } from "@/lib/session";
import type { DeskState } from "@/lib/devDesk";
import { deskOsMsgs } from "./deskMessages";
import {
  DEFAULT_USER_PREFS,
  expandQuickPrompt,
  fetchRemoteDeskProfile,
  loadDeskNotes,
  loadDeskTodos,
  loadLocalProfileUpdatedAt,
  loadQuickPrompts,
  loadUserPreferences,
  pushRemoteDeskProfile,
  saveDeskNotes,
  saveDeskTodos,
  saveLocalProfileUpdatedAt,
  saveQuickPrompts,
  saveUserPreferences,
  type DeskQuickPrompt,
  type DeskTodoItem,
  type DeskUserPreferences,
  type DeskUserProfileBundle,
} from "./vrDeskTools";
import { focusAudio, type FocusSoundId } from "./vrFocusAudio";
import { VRDeskPromptLibraryModal } from "./VRDeskPromptLibraryModal";
import { VRDeskBriefingModal } from "./VRDeskBriefingModal";
import { VRCommandPalette, type PaletteAction } from "./VRCommandPalette";
import { VRBulkCommandLauncher } from "./VRBulkCommandLauncher";
import {
  loadCustomWidgetDefs,
  MAX_CUSTOM_WIDGET_DEFS,
  sanitizeCustomWidgetDefs,
  saveCustomWidgetDefs,
  type CustomWidgetDefinition,
} from "./vrWidgets";
import { VRDeskOSWorkspace } from "./VRDeskOSWorkspace";
import {
  loadHomeDesktopConfig,
  loadTaskChatPanels,
  loadTaskChatPresets,
  sanitizeHomeDesktopConfig,
  sanitizeTaskChatPanels,
  sanitizeTaskChatPresets,
  saveHomeDesktopConfig,
  saveTaskChatPanels,
  saveTaskChatPresets,
  type HomeDesktopConfig,
  type TaskChatPanelItem,
  type TaskChatPreset,
} from "./vrTaskChatGrid";

function formatClock(d: Date): string {
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export interface VRDeskViewportProps {
  me: Me;
  orgId?: string;
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  companyTasks: BotTask[];
  tickets: TicketBoardRow[];
  pinnedBotIds: string[];
  sentGateIds: Set<string>;
  gateDeliveries: Record<string, GateDeliveryState>;
  sessionToBotId: Map<string, string>;
  deskState: DeskState;
  userPrefs?: DeskUserPreferences;
  onChangeUserPrefs?: (
    updater: (prev: DeskUserPreferences) => DeskUserPreferences,
    options?: { bumpLocalTimestamp?: boolean },
  ) => void;
  backupVersion?: number;
  busyTaskId?: string | null;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  onTogglePinBot?: (botId: string) => void;
  onResolveGate: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onTaskAction?: (kind: "retry" | "force" | "cancel", task: BotTask) => Promise<void>;
  onDispatchTask?: (opts: { title?: string; spec: string; botId: string }) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
  onJumpBot: (botId: string, openInNew?: boolean) => void;
  onJump3D: (botId: string) => void;
  onJumpMap: (botId: string) => void;
  onOpenSelfHeal: () => void;
  onOpenDeskSettings?: () => void;
}

export function VRDeskViewport({
  me,
  orgId,
  bots,
  gates,
  findings,
  companyTasks,
  tickets,
  sentGateIds,
  gateDeliveries,
  sessionToBotId,
  userPrefs: controlledUserPrefs,
  onChangeUserPrefs: onControlledUserPrefsChange,
  backupVersion = 0,
  onResolveGate,
  onTaskAction,
  onDispatchTask,
  onOpenTicket,
  onJumpBot,
  onOpenSelfHeal,
  onOpenDeskSettings,
}: VRDeskViewportProps) {
  useLocale();
  const viewportRef = useRef<HTMLDivElement>(null);
  const prevGateCountRef = useRef(gates.length);
  const remoteHydratedRef = useRef(false);
  const skipNextSyncPushRef = useRef(true);

  const [localUserPrefs, setLocalUserPrefs] = useState<DeskUserPreferences>(() => loadUserPreferences(me.email));
  const userPrefs = controlledUserPrefs ?? localUserPrefs;
  const setUserPrefs = useCallback(
    (updater: (prev: DeskUserPreferences) => DeskUserPreferences, options?: { bumpLocalTimestamp?: boolean }) => {
      if (onControlledUserPrefsChange) {
        onControlledUserPrefsChange(updater, options);
      } else {
        setLocalUserPrefs((prev) => {
          const next = updater(prev);
          saveUserPreferences(me.email, next);
          if (options?.bumpLocalTimestamp !== false) {
            saveLocalProfileUpdatedAt(me.email, new Date().toISOString());
          }
          return next;
        });
      }
    },
    [me.email, onControlledUserPrefsChange],
  );
  const [todos, setTodos] = useState<DeskTodoItem[]>(() => loadDeskTodos(me.email));
  const [notes, setNotes] = useState<string>(() => loadDeskNotes(me.email));
  const [quickPrompts, setQuickPrompts] = useState<DeskQuickPrompt[]>(() => loadQuickPrompts(me.email));
  const [customWidgetDefs, setCustomWidgetDefs] = useState<CustomWidgetDefinition[]>(() =>
    loadCustomWidgetDefs(me.email),
  );
  const [panels, setPanels] = useState<TaskChatPanelItem[]>(() => loadTaskChatPanels(me.email));
  const [taskChatPresets, setTaskChatPresets] = useState<TaskChatPreset[]>(() =>
    loadTaskChatPresets(me.email),
  );
  const [homeConfig, setHomeConfig] = useState<HomeDesktopConfig>(() =>
    loadHomeDesktopConfig(me.email),
  );

  // Re-hydrate from localStorage when JSON backup is imported from Settings
  useEffect(() => {
    if (backupVersion === 0) return;
    setLocalUserPrefs(loadUserPreferences(me.email));
    setTodos(loadDeskTodos(me.email));
    setNotes(loadDeskNotes(me.email));
    setQuickPrompts(loadQuickPrompts(me.email));
    setCustomWidgetDefs(loadCustomWidgetDefs(me.email));
    setPanels(loadTaskChatPanels(me.email));
    setTaskChatPresets(loadTaskChatPresets(me.email));
    setHomeConfig(loadHomeDesktopConfig(me.email));
  }, [backupVersion, me.email]);

  const [clockText, setClockText] = useState(() => formatClock(new Date()));
  const [timerDurationMin, setTimerDurationMin] = useState(25);
  const [timerSeconds, setTimerSeconds] = useState(25 * 60);
  const [timerRunning, setTimerRunning] = useState(false);

  const [paletteOpen, setPaletteOpen] = useState(false);
  const [bulkLauncherOpen, setBulkLauncherOpen] = useState(false);
  const [promptLibraryOpen, setPromptLibraryOpen] = useState(false);
  const [briefingOpen, setBriefingOpen] = useState(false);
  const [widgetPickerSignal, setWidgetPickerSignal] = useState(0);
  const [externalOpenRequest, setExternalOpenRequest] = useState<{
    panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">;
    prefill?: string;
    version: number;
  } | null>(null);
  const [breakAlertDue, setBreakAlertDue] = useState(false);
  const [, setWorkMinutesElapsed] = useState(0);
  const [toast, setToast] = useState<{
    id: number;
    text: string;
    actionLabel?: string;
    onAction?: () => void;
  } | null>(null);

  const botMap = useMemo(() => new Map(bots.map((b) => [b.id, b])), [bots]);
  const primaryBot = bots[0] ?? null;

  const showToast = useCallback((text: string, actionLabel?: string, onAction?: () => void) => {
    setToast({ id: Date.now(), text, actionLabel, onAction });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const id = window.setTimeout(() => setToast(null), 5000);
    return () => window.clearTimeout(id);
  }, [toast]);

  // Live clock tick
  useEffect(() => {
    const syncClock = () => setClockText(formatClock(new Date()));
    syncClock();
    const id = window.setInterval(syncClock, 30000);
    return () => window.clearInterval(id);
  }, []);

  // Gentle break reminder tracker
  useEffect(() => {
    const id = window.setInterval(() => {
      setWorkMinutesElapsed((prev) => {
        const next = prev + 1;
        if (next >= userPrefs.breakIntervalMin) {
          setBreakAlertDue(true);
          if (userPrefs.chimeEnabled) {
            focusAudio.playChime(userPrefs.focusVolume || 0.3);
          }
          return 0;
        }
        return next;
      });
    }, 60000);
    return () => window.clearInterval(id);
  }, [userPrefs.breakIntervalMin, userPrefs.chimeEnabled, userPrefs.focusVolume]);

  useEffect(() => {
    return () => {
      focusAudio.stop();
    };
  }, []);

  // Pomodoro countdown
  useEffect(() => {
    if (!timerRunning) return undefined;
    const id = window.setInterval(() => {
      setTimerSeconds((prev) => {
        if (prev <= 1) {
          setTimerRunning(false);
          if (userPrefs.chimeEnabled) {
            focusAudio.playChime(userPrefs.focusVolume || 0.3);
          }
          showToast(t(deskOsMsgs.toastPomodoroDone));
          return timerDurationMin * 60;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [showToast, timerDurationMin, timerRunning, userPrefs.chimeEnabled, userPrefs.focusVolume]);

  // New incoming gate toast notification
  useEffect(() => {
    if (gates.length > prevGateCountRef.current) {
      const newest = gates[0];
      if (userPrefs.chimeEnabled) focusAudio.playChime(userPrefs.focusVolume || 0.25);
      showToast(
        t(deskOsMsgs.toastNewGate, {
          question: newest?.question ?? t(deskOsMsgs.toastNewGateFallback),
        }),
        t(deskOsMsgs.toastNewGateAction),
        () => setBulkLauncherOpen(true),
      );
    }
    prevGateCountRef.current = gates.length;
  }, [gates, showToast, userPrefs.chimeEnabled, userPrefs.focusVolume]);

  // Initial cross-device cloud profile hydration
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const res = await fetchRemoteDeskProfile();
      if (cancelled) return;
      remoteHydratedRef.current = true;
      if (!res.ok) return;
      const remote = res.profile;
      const localTs = Date.parse(loadLocalProfileUpdatedAt(me.email) ?? "") || 0;
      const remoteTs = remote?.updatedAt ? Date.parse(remote.updatedAt) || 0 : 0;
      if (remote && remote.version === 1 && remoteTs > localTs) {
        skipNextSyncPushRef.current = true;
        if (remote.userPrefs) {
          const mergedPrefs = { ...DEFAULT_USER_PREFS, ...remote.userPrefs };
          setUserPrefs(() => mergedPrefs, { bumpLocalTimestamp: false });
          saveUserPreferences(me.email, mergedPrefs);
        }
        if (Array.isArray(remote.quickPrompts) && remote.quickPrompts.length > 0) {
          setQuickPrompts(remote.quickPrompts);
          saveQuickPrompts(me.email, remote.quickPrompts);
        }
        if (Array.isArray(remote.customWidgets)) {
          const nextDefs = sanitizeCustomWidgetDefs(remote.customWidgets);
          setCustomWidgetDefs(nextDefs);
          saveCustomWidgetDefs(me.email, nextDefs);
        }
        if (remote.homeConfig && typeof remote.homeConfig === "object") {
          const nextHome = sanitizeHomeDesktopConfig(remote.homeConfig);
          setHomeConfig(nextHome);
          saveHomeDesktopConfig(me.email, nextHome);
        }
        if (Array.isArray(remote.taskChatPanels)) {
          const nextPanels = sanitizeTaskChatPanels(remote.taskChatPanels);
          setPanels(nextPanels);
          saveTaskChatPanels(me.email, nextPanels);
        }
        if (Array.isArray(remote.taskChatPresets)) {
          const nextPresets = sanitizeTaskChatPresets(remote.taskChatPresets);
          setTaskChatPresets(nextPresets);
          saveTaskChatPresets(me.email, nextPresets);
        }
        if (Array.isArray(remote.todos)) {
          setTodos(remote.todos);
          saveDeskTodos(me.email, remote.todos);
        }
        if (typeof remote.notes === "string") {
          setNotes(remote.notes);
          saveDeskNotes(me.email, remote.notes);
        }
        if (remote.updatedAt) saveLocalProfileUpdatedAt(me.email, remote.updatedAt);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [me.email, setUserPrefs]);

  const buildCurrentBundle = useCallback((): DeskUserProfileBundle => {
    const nowIso = new Date().toISOString();
    return {
      version: 1,
      exportedAt: nowIso,
      updatedAt: nowIso,
      userKey: me.email,
      userPrefs,
      quickPrompts,
      customWidgets: customWidgetDefs,
      homeConfig,
      taskChatPanels: panels,
      taskChatPresets,
      todos,
      notes,
    };
  }, [customWidgetDefs, homeConfig, me.email, notes, panels, quickPrompts, taskChatPresets, todos, userPrefs]);

  // Persist local homeConfig, panels, and customWidgetDefs
  useEffect(() => {
    const tid = window.setTimeout(() => saveHomeDesktopConfig(me.email, homeConfig), 180);
    return () => window.clearTimeout(tid);
  }, [homeConfig, me.email]);

  useEffect(() => {
    const tid = window.setTimeout(() => saveTaskChatPanels(me.email, panels), 180);
    return () => window.clearTimeout(tid);
  }, [me.email, panels]);

  useEffect(() => {
    const tid = window.setTimeout(() => saveTaskChatPresets(me.email, taskChatPresets), 180);
    return () => window.clearTimeout(tid);
  }, [me.email, taskChatPresets]);

  useEffect(() => {
    const tid = window.setTimeout(() => saveCustomWidgetDefs(me.email, customWidgetDefs), 180);
    return () => window.clearTimeout(tid);
  }, [customWidgetDefs, me.email]);

  // Debounced auto-sync to server whenever account customization changes
  useEffect(() => {
    if (!remoteHydratedRef.current) return undefined;
    if (skipNextSyncPushRef.current) {
      skipNextSyncPushRef.current = false;
      return undefined;
    }
    const timerId = window.setTimeout(() => {
      const bundle = buildCurrentBundle();
      void pushRemoteDeskProfile(bundle).then((res) => {
        if (res.ok && res.updatedAt) {
          saveLocalProfileUpdatedAt(me.email, res.updatedAt);
        }
      });
    }, 900);
    return () => window.clearTimeout(timerId);
  }, [buildCurrentBundle, me.email]);

  const handleChangeHomeConfig = useCallback(
    (updater: (prev: HomeDesktopConfig) => HomeDesktopConfig) => {
      setHomeConfig((prev) => {
        const next = updater(prev);
        saveHomeDesktopConfig(me.email, next);
        return next;
      });
    },
    [me.email],
  );

  const handleChangePanels = useCallback(
    (updater: (prev: TaskChatPanelItem[]) => TaskChatPanelItem[]) => {
      setPanels((prev) => {
        const next = updater(prev);
        saveTaskChatPanels(me.email, next);
        return next;
      });
    },
    [me.email],
  );

  const handleChangeTaskChatPresets = useCallback(
    (updater: (prev: TaskChatPreset[]) => TaskChatPreset[]) => {
      setTaskChatPresets((prev) => {
        const next = updater(prev);
        saveTaskChatPresets(me.email, next);
        return next;
      });
    },
    [me.email],
  );

  const handleChangeFocusSound = useCallback(
    (sound: FocusSoundId) => {
      setUserPrefs((prev) => {
        const next = { ...prev, focusSound: sound };
        focusAudio.start(sound, next.focusVolume);
        return next;
      });
    },
    [setUserPrefs],
  );

  const handleChangeFocusVolume = useCallback(
    (volume: number) => {
      const clamped = Math.max(0, Math.min(1, Number.isFinite(volume) ? volume : 0.3));
      setUserPrefs((prev) => {
        const next = { ...prev, focusVolume: clamped };
        focusAudio.setVolume(clamped);
        return next;
      });
    },
    [setUserPrefs],
  );

  const handleCreateCustomWidgetDef = useCallback(
    (def: CustomWidgetDefinition, mountNow: boolean) => {
      if (customWidgetDefs.length >= MAX_CUSTOM_WIDGET_DEFS) {
        showToast(t(deskOsMsgs.toastMaxCustom, { max: MAX_CUSTOM_WIDGET_DEFS }));
        return;
      }
      setCustomWidgetDefs((prev) => [def, ...prev]);
      if (!mountNow) {
        showToast(t(deskOsMsgs.customCreatedToast, { title: def.title }));
      }
    },
    [customWidgetDefs.length, showToast],
  );

  const handleUpdateCustomWidgetDef = useCallback(
    (defId: string, updater: (prev: CustomWidgetDefinition) => CustomWidgetDefinition) => {
      setCustomWidgetDefs((prev) => prev.map((d) => (d.id === defId ? updater(d) : d)));
    },
    [],
  );

  const handleDeleteCustomWidgetDef = useCallback(
    (defId: string) => {
      setCustomWidgetDefs((prev) => prev.filter((d) => d.id !== defId));
      showToast(t(deskOsMsgs.toastCustomDeleted));
    },
    [showToast],
  );

  const handleSaveQuickPrompts = useCallback(
    (next: DeskQuickPrompt[]) => {
      setQuickPrompts(next);
      saveQuickPrompts(me.email, next);
    },
    [me.email],
  );

  const handleAddTodo = (text: string) => {
    const next = [{ id: `t_${Date.now()}`, text, done: false }, ...todos];
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleToggleTodo = (id: string) => {
    const next = todos.map((x) => (x.id === id ? { ...x, done: !x.done } : x));
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleDeleteTodo = (id: string) => {
    const next = todos.filter((x) => x.id !== id);
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleClearDoneTodos = () => {
    const next = todos.filter((x) => !x.done);
    setTodos(next);
    saveDeskTodos(me.email, next);
  };
  const handleChangeNotes = (text: string) => {
    setNotes(text);
    saveDeskNotes(me.email, text);
  };

  const handleResolveGateInline = async (gate: PendingGate, resolution: string) => {
    await onResolveGate(gate, resolution);
    showToast(t(resolution === "approve" ? deskOsMsgs.toastGateApproved : deskOsMsgs.toastGateRejected));
  };

  const requestOpenAiPanel = useCallback(
    (bot: BotBubble, prefill?: string) => {
      onJumpBot(bot.id, true);
      setExternalOpenRequest((prev) => ({
        panel: {
          id: `ai_${bot.id}`,
          source: "ai",
          title: bot.name,
          botId: bot.id,
        },
        prefill,
        version: (prev?.version ?? 0) + 1,
      }));
    },
    [onJumpBot],
  );

  const openUnifiedWidgetPicker = useCallback(() => {
    setWidgetPickerSignal((n) => n + 1);
  }, []);

  // Workstation keyboard shortcuts (Ctrl+K / /, Esc, Alt+B, Alt+W)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inField = Boolean(
        target &&
          (target.tagName === "INPUT" ||
            target.tagName === "TEXTAREA" ||
            target.tagName === "SELECT" ||
            target.isContentEditable),
      );
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
        return;
      }
      if (e.key === "Escape") {
        if (paletteOpen) setPaletteOpen(false);
        else if (promptLibraryOpen) setPromptLibraryOpen(false);
        else if (briefingOpen) setBriefingOpen(false);
        else if (bulkLauncherOpen) setBulkLauncherOpen(false);
        return;
      }
      if (inField) return;
      if (e.key === "/" && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        setPaletteOpen(true);
        return;
      }
      if (e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey && (e.code === "KeyB" || e.key.toLowerCase() === "b")) {
        e.preventDefault();
        setBulkLauncherOpen((v) => !v);
        return;
      }
      if (e.altKey && !e.shiftKey && !e.metaKey && !e.ctrlKey && (e.code === "KeyW" || e.key.toLowerCase() === "w")) {
        e.preventDefault();
        openUnifiedWidgetPicker();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [briefingOpen, bulkLauncherOpen, openUnifiedWidgetPicker, paletteOpen, promptLibraryOpen]);

  const paletteActions = useMemo<PaletteAction[]>(
    () => [
      {
        id: "act-widgets",
        group: t(deskOsMsgs.actGroupOps),
        title: t(deskOsMsgs.actWidgets),
        run: openUnifiedWidgetPicker,
      },
      {
        id: "act-bulk-launcher",
        group: t(deskOsMsgs.actGroupOps),
        title: t(bulkLauncherOpen ? deskOsMsgs.actBulkClose : deskOsMsgs.actBulkOpen),
        run: () => setBulkLauncherOpen((v) => !v),
      },
      {
        id: "act-prompts",
        group: t(deskOsMsgs.actGroupOps),
        title: t(deskOsMsgs.actPrompts),
        run: () => setPromptLibraryOpen(true),
      },
      {
        id: "act-briefing",
        group: t(deskOsMsgs.actGroupOps),
        title: t(deskOsMsgs.actBriefing),
        run: () => setBriefingOpen(true),
      },
      {
        id: "act-pomo",
        group: t(deskOsMsgs.actGroupOps),
        title: t(deskOsMsgs.actPomo),
        run: () => {
          setTimerDurationMin(25);
          setTimerSeconds(25 * 60);
          setTimerRunning(true);
          showToast(t(deskOsMsgs.toastPomoStarted));
        },
      },
      {
        id: "act-selfheal",
        group: t(deskOsMsgs.actGroupSys),
        title: t(deskOsMsgs.actSelfHeal),
        run: onOpenSelfHeal,
      },
    ],
    [bulkLauncherOpen, onOpenSelfHeal, openUnifiedWidgetPicker, showToast],
  );

  const displayUserName = userPrefs.displayName.trim() || me.email?.split("@")[0] || "User";

  return (
    <div
      ref={viewportRef}
      className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-[#070b14]"
      data-testid="vr-desk-viewport"
    >
      {/* Floating Toast Notification */}
      {toast && (
        <div
          role="status"
          className="fixed left-1/2 top-14 z-50 flex -translate-x-1/2 items-center gap-2.5 rounded-xl border border-cyan-400/40 bg-[#0a1224]/95 px-3.5 py-2 text-xs text-slate-100 shadow-2xl"
          data-testid="vr-toast"
        >
          <span>{toast.text}</span>
          {toast.actionLabel && toast.onAction && (
            <button
              type="button"
              onClick={() => {
                toast.onAction?.();
                setToast(null);
              }}
              className="rounded-md border border-cyan-400/50 bg-cyan-500/20 px-2 py-0.5 text-[11px] font-medium text-white hover:bg-cyan-500/30"
            >
              {toast.actionLabel}
            </button>
          )}
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label={t(deskOsMsgs.toastCloseAria)}
            className="text-slate-400 hover:text-white"
          >
            {"×"}
          </button>
        </div>
      )}

      {/* Gentle Break Reminder Banner */}
      {breakAlertDue && (
        <div
          role="status"
          className="fixed right-4 top-20 z-50 flex items-center gap-2.5 rounded-xl border border-amber-400/35 bg-[#0e1526]/95 px-3.5 py-2 text-xs text-slate-100 shadow-2xl"
          data-testid="vr-break-banner"
        >
          <span>{t(deskOsMsgs.breakBanner, { m: userPrefs.breakIntervalMin })}</span>
          <button
            type="button"
            onClick={() => {
              setBreakAlertDue(false);
              setTimerDurationMin(5);
              setTimerSeconds(5 * 60);
              setTimerRunning(true);
            }}
            className="rounded-md border border-amber-400/45 bg-amber-500/20 px-2 py-0.5 text-[11px] font-medium text-amber-50 hover:bg-amber-500/30"
          >
            {t(deskOsMsgs.breakRest)}
          </button>
          <button
            type="button"
            onClick={() => setBreakAlertDue(false)}
            className="text-slate-400 hover:text-white"
          >
            {t(deskOsMsgs.breakLater)}
          </button>
        </div>
      )}

      <VRDeskOSWorkspace
        userKey={me.email}
        displayUserName={displayUserName}
        orgId={orgId}
        clockText={clockText}
        bots={bots}
        gates={gates}
        companyTasks={companyTasks}
        findings={findings}
        tickets={tickets}
        gateWarnMin={userPrefs.gateWarnMin}
        gateSlaMin={userPrefs.gateSlaMin}
        sentGateIds={sentGateIds}
        gateDeliveries={gateDeliveries}
        sessionToBotId={sessionToBotId}
        onResolveGate={handleResolveGateInline}
        onOpenTicket={onOpenTicket}
        todos={todos}
        onAddTodo={handleAddTodo}
        onToggleTodo={handleToggleTodo}
        onDeleteTodo={handleDeleteTodo}
        onClearDoneTodos={handleClearDoneTodos}
        notes={notes}
        onChangeNotes={handleChangeNotes}
        timerSeconds={timerSeconds}
        timerRunning={timerRunning}
        timerDurationMin={timerDurationMin}
        onSelectTimerDuration={(min) => {
          setTimerDurationMin(min);
          setTimerSeconds(min * 60);
          setTimerRunning(false);
        }}
        onToggleTimer={() => setTimerRunning((v) => !v)}
        onResetTimer={() => {
          setTimerRunning(false);
          setTimerSeconds(timerDurationMin * 60);
        }}
        focusSound={userPrefs.focusSound}
        focusVolume={userPrefs.focusVolume}
        onChangeFocusSound={handleChangeFocusSound}
        onChangeFocusVolume={handleChangeFocusVolume}
        customWidgetDefs={customWidgetDefs}
        onCreateCustomWidgetDef={handleCreateCustomWidgetDef}
        onUpdateCustomWidgetDef={handleUpdateCustomWidgetDef}
        onDeleteCustomWidgetDef={handleDeleteCustomWidgetDef}
        panels={panels}
        onChangePanels={handleChangePanels}
        taskChatPresets={taskChatPresets}
        onChangeTaskChatPresets={handleChangeTaskChatPresets}
        homeConfig={homeConfig}
        onChangeHomeConfig={handleChangeHomeConfig}
        openWidgetPickerSignal={widgetPickerSignal}
        externalOpenRequest={externalOpenRequest}
        onOpenBulkLauncher={() => setBulkLauncherOpen(true)}
        onOpenBriefing={() => setBriefingOpen(true)}
        onOpenPalette={() => setPaletteOpen(true)}
        onOpenDeskSettings={onOpenDeskSettings}
        onNotify={(msg) => showToast(msg)}
      />

      {/* Floating Spotlight Command Palette (Ctrl+K / /) */}
      <VRCommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        bots={bots}
        tasks={companyTasks}
        gates={gates}
        tickets={tickets}
        actions={paletteActions}
        onSelectBot={(botId) => {
          const target = botMap.get(botId);
          if (target) requestOpenAiPanel(target);
        }}
        onSelectGate={() => setBulkLauncherOpen(true)}
        onSelectTicket={(ticketId) => onOpenTicket(ticketId)}
        onSelectTask={(tk) => {
          const target = (tk.botId ? botMap.get(tk.botId) : null) ?? primaryBot;
          if (target) requestOpenAiPanel(target);
        }}
      />

      {/* Editable Per-User Quick Prompt Library */}
      <VRDeskPromptLibraryModal
        open={promptLibraryOpen}
        prompts={quickPrompts}
        onClose={() => setPromptLibraryOpen(false)}
        onSavePrompts={handleSaveQuickPrompts}
        onUsePrompt={(template) => {
          const expanded = expandQuickPrompt(template, {
            botName: primaryBot?.name,
            taskTitle: primaryBot?.activeTask?.title,
            userName: displayUserName,
          });
          if (primaryBot) {
            requestOpenAiPanel(primaryBot, expanded);
          } else {
            showToast(t(deskOsMsgs.toastNoAiPrompt));
          }
        }}
      />

      {/* Start-of-Shift Briefing & End-of-Day Summary */}
      <VRDeskBriefingModal
        open={briefingOpen}
        userName={displayUserName}
        bots={bots}
        gates={gates}
        companyTasks={companyTasks}
        tickets={tickets}
        todos={todos}
        notes={notes}
        onClose={() => setBriefingOpen(false)}
        onSendToCenter={(text) => {
          if (primaryBot) {
            requestOpenAiPanel(primaryBot, text);
          } else {
            showToast(t(deskOsMsgs.toastNoAiBriefing));
          }
        }}
        onCopySuccess={(msg) => showToast(msg)}
      />

      {/* Quick-Action Bulk Command Launcher (Alt+B) */}
      {bulkLauncherOpen && (
        <VRBulkCommandLauncher
          open={bulkLauncherOpen}
          onToggleOpen={() => setBulkLauncherOpen((v) => !v)}
          onClose={() => setBulkLauncherOpen(false)}
          userKey={me.email}
          userName={displayUserName}
          uiOpacity={0.94}
          containerRef={viewportRef}
          bots={bots}
          companyTasks={companyTasks}
          gates={gates}
          quickPrompts={quickPrompts}
          onResolveGate={handleResolveGateInline}
          onTaskAction={onTaskAction}
          onDispatchTask={onDispatchTask}
          onSpawnActiveBotGrid={(botIds) => {
            const firstBot = bots.find((b) => botIds.includes(b.id));
            if (firstBot) requestOpenAiPanel(firstBot);
          }}
          onStartQuickFocus={() => {
            setTimerDurationMin(25);
            setTimerSeconds(25 * 60);
            setTimerRunning(true);
            setBulkLauncherOpen(false);
            showToast(t(deskOsMsgs.toastPomoStarted));
          }}
          onAfterBulkAction={(msg) => showToast(msg)}
        />
      )}
    </div>
  );
}
