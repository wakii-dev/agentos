import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import { auth } from "@/lib/firebase";
import { t, useLocale } from "@/lib/i18n";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import type { Me, TicketBoardRow, WatchFinding } from "@/lib/session";
import { normalizeDeskTaskBucket, type DeskState } from "@/lib/devDesk";
import {
  BOT_DOMAINS_EVENT,
  loadBotDomainOverrides,
  saveBotDomainOverrides,
  type TechDomain,
} from "@/lib/taskAutoAssign";
import { BotWorkloadPanel } from "@/components/company/BotWorkloadPanel";
import { deskOsMsgs } from "./deskMessages";
import {
  DEFAULT_USER_PREFS,
  expandQuickPrompt,
  fetchRemoteDeskProfile,
  loadCommandSnippets,
  loadDeskNotes,
  loadDeskTodos,
  loadLocalProfileUpdatedAt,
  loadQuickPrompts,
  loadStandupNotes,
  loadUserPreferences,
  pushRemoteDeskProfile,
  saveCommandSnippets,
  saveDeskNotes,
  saveDeskTodos,
  saveLocalProfileUpdatedAt,
  saveQuickPrompts,
  saveStandupNotes,
  saveUserPreferences,
  type CommandSnippet,
  type DeskQuickPrompt,
  type DeskTodoItem,
  type DeskUserPreferences,
  type DeskUserProfileBundle,
  type StandupNotes,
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
import {
  buildBackupHash,
  createUserDeskBackup,
  hasMeaningfulDeskData,
  hasSeededCloudWorkspace,
  listUserDeskBackups,
  loadCloudBackupMeta,
  markSeededCloudWorkspace,
  mergeRemoteDeskWorkspace,
  restoreDeskBackupToLocal,
  saveCloudBackupMeta,
  saveUserDeskWorkspace,
  serializeDeskSyncSnapshot,
  shouldAutoBackup,
  subscribeUserDeskWorkspace,
  type DeskBackupReason,
  type SyncedDeskWorkspacePayload,
} from "./vrDeskWorkspaceSync";
import { doc, getDoc } from "firebase/firestore";
import { db } from "@/lib/firebase";

function formatClock(d: Date): string {
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function formatCloudSyncError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  const lower = raw.toLowerCase();
  if (lower.includes("quota exceeded") || lower.includes("resource-exhausted")) {
    return "Firestore quota exceeded";
  }
  if (lower.includes("permission-denied") || lower.includes("insufficient permissions")) {
    return "Permission denied";
  }
  if (lower.includes("unavailable") || lower.includes("network") || lower.includes("offline")) {
    return "Network unavailable";
  }
  return raw.slice(0, 120) || "Unknown error";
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
  onOpenQuickMrReview?: (mrRef?: string) => void;
  onNavigateView?: (view: "map" | "office" | "desk" | "tickets" | "settings" | "analytics") => void;
  incomingOpenRequest?: {
    panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">;
    prefill?: string;
    autoOpenWorkbench?: boolean;
    version: number;
  } | null;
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
  deskState,
  onChangeDeskState,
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
  onOpenQuickMrReview,
  onNavigateView,
  incomingOpenRequest = null,
}: VRDeskViewportProps) {
  useLocale();
  const viewportRef = useRef<HTMLDivElement>(null);
  const prevGateCountRef = useRef(gates.length);
  const remoteHydratedRef = useRef(false);
  const skipNextSyncPushRef = useRef(true);
  const [fbUser, setFbUser] = useState<User | null>(null);
  const [cloudSyncStatus, setCloudSyncStatus] = useState<"idle" | "syncing" | "synced" | "error" | "offline">("idle");
  const [cloudSyncError, setCloudSyncError] = useState<string | null>(null);
  const [lastCloudSyncAt, setLastCloudSyncAt] = useState<string | null>(null);
  const firestoreHydratedRef = useRef(false);
  const firestoreExistsRef = useRef(false);
  const lastSyncedSnapshotRef = useRef("");
  const latestLocalSnapshotRef = useRef("");
  const lastPresetSnapshotRef = useRef("");
  const seedAttemptedRef = useRef(false);
  const backfillAttemptedRef = useRef(false);
  const [backfillNonce, setBackfillNonce] = useState(0);
  const latestLocalPayloadRef = useRef<SyncedDeskWorkspacePayload>({
    homeConfig: loadHomeDesktopConfig(me.email),
    customWidgets: loadCustomWidgetDefs(me.email),
    panels: loadTaskChatPanels(me.email),
    taskChatPresets: loadTaskChatPresets(me.email),
    userPrefs: controlledUserPrefs ?? loadUserPreferences(me.email),
    todos: loadDeskTodos(me.email),
    notes: loadDeskNotes(me.email),
    commandSnippets: loadCommandSnippets(me.email),
    standupNotes: loadStandupNotes(me.email),
    quickPrompts: loadQuickPrompts(me.email),
    pinnedBotIds: deskState.pinnedBotIds,
    pinnedRepos: deskState.pinnedRepos,
    deskScope: deskState.scope,
    botDomainOverrides: loadBotDomainOverrides(),
  });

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
  const [commandSnippets, setCommandSnippets] = useState<CommandSnippet[]>(() =>
    loadCommandSnippets(me.email),
  );
  const [standupNotes, setStandupNotes] = useState<StandupNotes>(() =>
    loadStandupNotes(me.email),
  );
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
  const [botDomainOverrides, setBotDomainOverrides] = useState<Record<string, TechDomain[]>>(() =>
    loadBotDomainOverrides(),
  );

  useEffect(() => {
    const onBotDomainsChanged = (ev: Event) => {
      const detail = (ev as CustomEvent<Record<string, TechDomain[]>>).detail;
      setBotDomainOverrides(detail ?? loadBotDomainOverrides());
    };
    window.addEventListener(BOT_DOMAINS_EVENT, onBotDomainsChanged);
    return () => window.removeEventListener(BOT_DOMAINS_EVENT, onBotDomainsChanged);
  }, []);

  // Re-hydrate from localStorage when JSON backup is imported from Settings
  useEffect(() => {
    if (backupVersion === 0) return;
    setLocalUserPrefs(loadUserPreferences(me.email));
    setTodos(loadDeskTodos(me.email));
    setNotes(loadDeskNotes(me.email));
    setCommandSnippets(loadCommandSnippets(me.email));
    setStandupNotes(loadStandupNotes(me.email));
    setQuickPrompts(loadQuickPrompts(me.email));
    setCustomWidgetDefs(loadCustomWidgetDefs(me.email));
    setPanels(loadTaskChatPanels(me.email));
    setTaskChatPresets(loadTaskChatPresets(me.email));
    setHomeConfig(loadHomeDesktopConfig(me.email));
    setBotDomainOverrides(loadBotDomainOverrides());
  }, [backupVersion, me.email]);

  const [clockText, setClockText] = useState(() => formatClock(new Date()));
  const [timerDurationMin, setTimerDurationMin] = useState(25);
  const [timerSeconds, setTimerSeconds] = useState(25 * 60);
  const [timerRunning, setTimerRunning] = useState(false);

  const [paletteOpen, setPaletteOpen] = useState(false);
  const [bulkLauncherOpen, setBulkLauncherOpen] = useState(false);
  const [bulkAutoPlanSeed, setBulkAutoPlanSeed] = useState(false);
  const [workloadOpen, setWorkloadOpen] = useState(false);
  const [promptLibraryOpen, setPromptLibraryOpen] = useState(false);
  const [briefingOpen, setBriefingOpen] = useState(false);
  const [widgetPickerSignal, setWidgetPickerSignal] = useState(0);
  const [externalOpenRequest, setExternalOpenRequest] = useState<{
    panel: Omit<TaskChatPanelItem, "minimized" | "lastActiveAt">;
    prefill?: string;
    autoOpenWorkbench?: boolean;
    version: number;
  } | null>(null);
  const lastIncomingVersionRef = useRef(0);
  useEffect(() => {
    if (!incomingOpenRequest || incomingOpenRequest.version <= 0) return;
    if (incomingOpenRequest.version === lastIncomingVersionRef.current) return;
    lastIncomingVersionRef.current = incomingOpenRequest.version;
    setExternalOpenRequest((prev) => ({
      panel: incomingOpenRequest.panel,
      prefill: incomingOpenRequest.prefill,
      autoOpenWorkbench: incomingOpenRequest.autoOpenWorkbench,
      version: (prev?.version ?? 0) + 1,
    }));
  }, [incomingOpenRequest]);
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
      todos,
      notes,
      commandSnippets,
      standupNotes,
    };
  }, [commandSnippets, customWidgetDefs, homeConfig, me.email, notes, panels, quickPrompts, standupNotes, todos, userPrefs]);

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

  // Keep latest serialized snapshot ref for Firestore echo prevention
  const currentDeskSyncPayload = useMemo(
    () => ({
      homeConfig,
      customWidgets: customWidgetDefs,
      panels,
      taskChatPresets,
      userPrefs,
      todos,
      notes,
      commandSnippets,
      standupNotes,
      quickPrompts,
      pinnedBotIds: deskState.pinnedBotIds,
      pinnedRepos: deskState.pinnedRepos,
      deskScope: deskState.scope,
      botDomainOverrides,
    }),
    [botDomainOverrides, commandSnippets, customWidgetDefs, deskState.pinnedBotIds, deskState.pinnedRepos, deskState.scope, homeConfig, notes, panels, quickPrompts, standupNotes, taskChatPresets, todos, userPrefs],
  );
  const currentDeskSyncSnapshot = useMemo(
    () => serializeDeskSyncSnapshot(currentDeskSyncPayload),
    [currentDeskSyncPayload],
  );
  useEffect(() => {
    latestLocalPayloadRef.current = currentDeskSyncPayload;
    latestLocalSnapshotRef.current = currentDeskSyncSnapshot;
  }, [currentDeskSyncPayload, currentDeskSyncSnapshot]);

  // Track Firebase Auth user for Firestore workspace sync
  useEffect(() => {
    const unsub = onAuthStateChanged(auth, (user) => {
      setFbUser(user);
    });
    return unsub;
  }, []);

  // Subscribe to users/{uid}/deskState/workspace when signed in with verified Firebase account
  useEffect(() => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      firestoreHydratedRef.current = false;
      firestoreExistsRef.current = false;
      lastSyncedSnapshotRef.current = "";
      lastPresetSnapshotRef.current = "";
      setCloudSyncStatus("offline");
      setCloudSyncError(null);
      return undefined;
    }
    firestoreHydratedRef.current = false;
    setCloudSyncStatus("syncing");
    let seedTimerId: number | null = null;
    const unsub = subscribeUserDeskWorkspace(
      fbUser.uid,
      (remote, exists, meta) => {
        firestoreExistsRef.current = exists;
        if (!exists) {
          const localPayload = latestLocalPayloadRef.current;
          lastSyncedSnapshotRef.current = latestLocalSnapshotRef.current;
          lastPresetSnapshotRef.current = JSON.stringify(localPayload.taskChatPresets);
          firestoreHydratedRef.current = true;
          setCloudSyncStatus("synced");
          setCloudSyncError(null);
          // One-time initial auto-backup if local user already has customized presets / Desk OS config
          if (
            !seedAttemptedRef.current &&
            !hasSeededCloudWorkspace(me.email) &&
            hasMeaningfulDeskData(localPayload)
          ) {
            seedAttemptedRef.current = true;
            markSeededCloudWorkspace(me.email);
            seedTimerId = window.setTimeout(() => {
              const snapPayload = latestLocalPayloadRef.current;
              const snapStr = latestLocalSnapshotRef.current;
              setCloudSyncStatus("syncing");
              void saveUserDeskWorkspace(fbUser, snapPayload, false)
                .then(async (ok) => {
                  if (!ok) {
                    setCloudSyncError("Save rejected");
                    setCloudSyncStatus("error");
                    return;
                  }
                  firestoreExistsRef.current = true;
                  lastSyncedSnapshotRef.current = snapStr;
                  lastPresetSnapshotRef.current = JSON.stringify(snapPayload.taskChatPresets);
                  const created = await createUserDeskBackup(fbUser, snapPayload, "auto");
                  if (created) {
                    saveCloudBackupMeta(me.email, {
                      lastHash: buildBackupHash(snapPayload),
                      lastBackupAtMs: Date.now(),
                    });
                  }
                  setLastCloudSyncAt(new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
                  setCloudSyncError(null);
                  setCloudSyncStatus("synced");
                })
                .catch((err) => {
                  const reason = formatCloudSyncError(err);
                  console.warn("[desk-firestore-sync] initial backup error:", err);
                  setCloudSyncError(reason);
                  setCloudSyncStatus("error");
                });
            }, 1800);
          }
          return;
        }

        markSeededCloudWorkspace(me.email);
        const localPayload = latestLocalPayloadRef.current;
        const merged = meta
          ? mergeRemoteDeskWorkspace(localPayload, remote, meta)
          : remote;
        const mergedSnap = serializeDeskSyncSnapshot(merged);
        const alreadyMatches = mergedSnap === latestLocalSnapshotRef.current;
        lastSyncedSnapshotRef.current = mergedSnap;
        lastPresetSnapshotRef.current = JSON.stringify(merged.taskChatPresets);
        firestoreHydratedRef.current = true;
        setCloudSyncStatus("synced");
        setCloudSyncError(null);
        const timeStr = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        setLastCloudSyncAt(timeStr);

        // One-time backfill if a legacy remote doc is missing presets / scope / optional fields that exist locally
        if (
          meta &&
          !backfillAttemptedRef.current &&
          ((!meta.hasTaskChatPresets && localPayload.taskChatPresets.length > 0) ||
            (!meta.hasDeskScope && localPayload.deskScope === "all") ||
            (!meta.hasNotes && localPayload.notes.trim().length > 0) ||
            (!meta.hasCommandSnippets && (localPayload.commandSnippets?.length ?? 0) > 0) ||
            (!meta.hasStandupNotes && Boolean(localPayload.standupNotes?.text.trim())) ||
            (!meta.hasTodos && localPayload.todos.length > 0) ||
            (!meta.hasQuickPrompts && localPayload.quickPrompts.length > 0) ||
            (!meta.hasPinnedBotIds && (localPayload.pinnedBotIds?.length ?? 0) > 0) ||
            (!meta.hasPinnedRepos && (localPayload.pinnedRepos?.length ?? 0) > 0) ||
            (!meta.hasBotDomainOverrides && Object.keys(localPayload.botDomainOverrides ?? {}).length > 0))
        ) {
          backfillAttemptedRef.current = true;
          lastSyncedSnapshotRef.current = "";
          setBackfillNonce((n) => n + 1);
        }

        if (alreadyMatches) return;
        skipNextSyncPushRef.current = true;
        saveLocalProfileUpdatedAt(me.email, new Date().toISOString());
        setHomeConfig(merged.homeConfig);
        saveHomeDesktopConfig(me.email, merged.homeConfig);
        setCustomWidgetDefs(merged.customWidgets);
        saveCustomWidgetDefs(me.email, merged.customWidgets);
        setPanels(merged.panels);
        saveTaskChatPanels(me.email, merged.panels);
        if (!meta || meta.hasTaskChatPresets) {
          setTaskChatPresets(merged.taskChatPresets);
          saveTaskChatPresets(me.email, merged.taskChatPresets);
        }
        if (!meta || meta.hasUserPrefs) {
          setUserPrefs(() => merged.userPrefs, { bumpLocalTimestamp: false });
          saveUserPreferences(me.email, merged.userPrefs);
        }
        if (!meta || meta.hasTodos) {
          setTodos(merged.todos);
          saveDeskTodos(me.email, merged.todos);
        }
        if (!meta || meta.hasNotes) {
          setNotes(merged.notes);
          saveDeskNotes(me.email, merged.notes);
        }
        if ((!meta || meta.hasCommandSnippets) && merged.commandSnippets) {
          setCommandSnippets(merged.commandSnippets);
          saveCommandSnippets(me.email, merged.commandSnippets);
        }
        if ((!meta || meta.hasStandupNotes) && merged.standupNotes) {
          setStandupNotes(merged.standupNotes);
          saveStandupNotes(me.email, merged.standupNotes);
        }
        if (!meta || meta.hasQuickPrompts) {
          setQuickPrompts(merged.quickPrompts);
          saveQuickPrompts(me.email, merged.quickPrompts);
        }
        if (!meta || meta.hasBotDomainOverrides) {
          const nextDomains = merged.botDomainOverrides ?? {};
          setBotDomainOverrides(nextDomains);
          saveBotDomainOverrides(nextDomains);
        }
        if (!meta || meta.hasPinnedBotIds || meta.hasPinnedRepos || meta.hasDeskScope) {
          onChangeDeskState((prev) => ({
            ...prev,
            pinnedBotIds: !meta || meta.hasPinnedBotIds ? (merged.pinnedBotIds ?? []) : prev.pinnedBotIds,
            pinnedRepos: !meta || meta.hasPinnedRepos ? (merged.pinnedRepos ?? []) : prev.pinnedRepos,
            scope: !meta || meta.hasDeskScope ? (merged.deskScope ?? prev.scope) : prev.scope,
          }));
        }
      },
      (err) => {
        const reason = formatCloudSyncError(err);
        console.warn("[desk-firestore-sync] subscribe error:", err);
        setCloudSyncError(reason);
        setCloudSyncStatus("error");
      },
    );
    return () => {
      if (seedTimerId !== null) window.clearTimeout(seedTimerId);
      unsub();
    };
  }, [fbUser, me.email, onChangeDeskState, setUserPrefs]);

  // Debounced (>=1.5s) push to Firestore + automatic versioned backup snapshot
  useEffect(() => {
    if (!fbUser?.uid || !fbUser.emailVerified || !firestoreHydratedRef.current) return undefined;
    if (currentDeskSyncSnapshot === lastSyncedSnapshotRef.current) return undefined;
    const snapToPush = currentDeskSyncSnapshot;
    const payloadToPush = currentDeskSyncPayload;
    const nextPresetSnap = JSON.stringify(payloadToPush.taskChatPresets);
    const reason: DeskBackupReason =
      nextPresetSnap !== lastPresetSnapshotRef.current ? "preset" : "auto";
    const timerId = window.setTimeout(() => {
      if (snapToPush === lastSyncedSnapshotRef.current) return;
      setCloudSyncStatus("syncing");
      void saveUserDeskWorkspace(fbUser, payloadToPush, firestoreExistsRef.current)
        .then(async (ok) => {
          if (ok) {
            firestoreExistsRef.current = true;
            lastSyncedSnapshotRef.current = snapToPush;
            lastPresetSnapshotRef.current = nextPresetSnap;
            const timeStr = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
            setLastCloudSyncAt(timeStr);
            setCloudSyncError(null);
            setCloudSyncStatus("synced");
            // Create immutable Cloud backup snapshot (deduped & throttled)
            const meta = loadCloudBackupMeta(me.email);
            if (
              shouldAutoBackup({
                payload: payloadToPush,
                reason,
                lastHash: meta.lastHash,
                lastBackupAtMs: meta.lastBackupAtMs,
              })
            ) {
              try {
                const created = await createUserDeskBackup(fbUser, payloadToPush, reason);
                if (created) {
                  saveCloudBackupMeta(me.email, {
                    lastHash: buildBackupHash(payloadToPush),
                    lastBackupAtMs: Date.now(),
                  });
                }
              } catch (backupErr) {
                console.warn("[desk-firestore-backup] auto backup error:", backupErr);
              }
            }
          } else {
            setCloudSyncError("Save rejected");
            setCloudSyncStatus("error");
          }
        })
        .catch((err) => {
          const reason = formatCloudSyncError(err);
          console.warn("[desk-firestore-sync] save error:", err);
          setCloudSyncError(reason);
          setCloudSyncStatus("error");
          if (reason.toLowerCase().includes("quota")) {
            showToast(t(deskOsMsgs.presetsCloudQuotaToast));
          } else {
            showToast(t(deskOsMsgs.cloudErrorToast, { reason }));
          }
        });
    }, 1500);
    return () => window.clearTimeout(timerId);
  }, [backfillNonce, currentDeskSyncPayload, currentDeskSyncSnapshot, fbUser, me.email, showToast]);

  const handleManualCloudSync = useCallback(async () => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      showToast(
        t(deskOsMsgs.cloudOfflineToast),
        onOpenDeskSettings ? t(deskOsMsgs.cloudOfflineAction) : undefined,
        onOpenDeskSettings,
      );
      return;
    }
    setCloudSyncStatus("syncing");
    try {
      const ok = await saveUserDeskWorkspace(fbUser, currentDeskSyncPayload, firestoreExistsRef.current);
      if (ok) {
        firestoreExistsRef.current = true;
        lastSyncedSnapshotRef.current = currentDeskSyncSnapshot;
        lastPresetSnapshotRef.current = JSON.stringify(currentDeskSyncPayload.taskChatPresets);
        const created = await createUserDeskBackup(fbUser, currentDeskSyncPayload, "manual");
        if (created) {
          saveCloudBackupMeta(me.email, {
            lastHash: buildBackupHash(currentDeskSyncPayload),
            lastBackupAtMs: Date.now(),
          });
        }
        const timeStr = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
        setLastCloudSyncAt(timeStr);
        setCloudSyncError(null);
        setCloudSyncStatus("synced");
        showToast(t(deskOsMsgs.cloudSyncedToast));
      } else {
        setCloudSyncError("Save rejected");
        setCloudSyncStatus("error");
        showToast(t(deskOsMsgs.cloudErrorToast, { reason: "Save rejected" }));
      }
    } catch (err) {
      const reason = formatCloudSyncError(err);
      setCloudSyncError(reason);
      setCloudSyncStatus("error");
      if (reason.toLowerCase().includes("quota")) {
        showToast(t(deskOsMsgs.presetsCloudQuotaToast));
      } else {
        showToast(t(deskOsMsgs.cloudErrorToast, { reason }));
      }
    }
  }, [currentDeskSyncPayload, currentDeskSyncSnapshot, fbUser, me.email, onOpenDeskSettings, showToast]);

  const handleRestorePresetsFromCloud = useCallback(async () => {
    if (!fbUser?.uid || !fbUser.emailVerified) {
      showToast(
        t(deskOsMsgs.cloudOfflineToast),
        onOpenDeskSettings ? t(deskOsMsgs.cloudOfflineAction) : undefined,
        onOpenDeskSettings,
      );
      return;
    }
    setCloudSyncStatus("syncing");
    try {
      const wsSnap = await getDoc(doc(db, "users", fbUser.uid, "deskState", "workspace"));
      let foundPresets: TaskChatPreset[] = [];
      if (wsSnap.exists()) {
        const wsData = wsSnap.data();
        if (Array.isArray(wsData.taskChatPresets) && wsData.taskChatPresets.length > 0) {
          foundPresets = sanitizeTaskChatPresets(wsData.taskChatPresets);
        }
      }
      if (foundPresets.length === 0) {
        const backups = await listUserDeskBackups(fbUser.uid, 5);
        const withPresets = backups.find((b) => b.payload.taskChatPresets.length > 0);
        if (withPresets) {
          foundPresets = sanitizeTaskChatPresets(withPresets.payload.taskChatPresets);
        }
      }
      if (foundPresets.length === 0) {
        setCloudSyncError(null);
        setCloudSyncStatus("synced");
        showToast(t(deskOsMsgs.presetsCloudEmptyToast));
        return;
      }
      restoreDeskBackupToLocal(
        me.email,
        { ...currentDeskSyncPayload, taskChatPresets: foundPresets },
        "presets",
      );
      setTaskChatPresets(foundPresets);
      lastPresetSnapshotRef.current = JSON.stringify(foundPresets);
      setCloudSyncError(null);
      setCloudSyncStatus("synced");
      showToast(t(deskOsMsgs.presetsCloudRestoredToast, { n: foundPresets.length }));
    } catch (err) {
      const reason = formatCloudSyncError(err);
      setCloudSyncError(reason);
      showToast(
        t(
          reason.toLowerCase().includes("quota")
            ? deskOsMsgs.presetsCloudQuotaToast
            : deskOsMsgs.presetsCloudErrToast,
        ),
      );
      setCloudSyncStatus("error");
    }
  }, [currentDeskSyncPayload, fbUser, me.email, onOpenDeskSettings, showToast]);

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
  const handleChangeCommandSnippets = useCallback(
    (next: CommandSnippet[]) => {
      setCommandSnippets(next);
      saveCommandSnippets(me.email, next);
    },
    [me.email],
  );
  const handleChangeStandupNotes = useCallback(
    (next: StandupNotes) => {
      setStandupNotes(next);
      saveStandupNotes(me.email, next);
    },
    [me.email],
  );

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
        else if (workloadOpen) setWorkloadOpen(false);
        else if (promptLibraryOpen) setPromptLibraryOpen(false);
        else if (briefingOpen) setBriefingOpen(false);
        else if (bulkLauncherOpen) {
          setBulkLauncherOpen(false);
          setBulkAutoPlanSeed(false);
        }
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
  }, [briefingOpen, bulkLauncherOpen, openUnifiedWidgetPicker, paletteOpen, promptLibraryOpen, workloadOpen]);

  const queuedCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "queued").length,
    [companyTasks],
  );

  const paletteActions = useMemo<PaletteAction[]>(
    () => [
      {
        id: "act-auto-assign",
        group: t(deskOsMsgs.actGroupOps),
        title: t(deskOsMsgs.actAutoAssignQueue, { n: queuedCount }),
        run: () => {
          setBulkAutoPlanSeed(true);
          setBulkLauncherOpen(true);
        },
      },
      {
        id: "act-workload",
        group: t(deskOsMsgs.actGroupOps),
        title: t(deskOsMsgs.actWorkload),
        run: () => setWorkloadOpen(true),
      },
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
        run: () => {
          setBulkAutoPlanSeed(false);
          setBulkLauncherOpen((v) => !v);
        },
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
      ...(onOpenQuickMrReview
        ? [
            {
              id: "act-quick-mr",
              group: t(deskOsMsgs.actGroupOps),
              title: t(deskOsMsgs.actQuickMr),
              run: () => onOpenQuickMrReview(),
            },
          ]
        : []),
      {
        id: "act-selfheal",
        group: t(deskOsMsgs.actGroupSys),
        title: t(deskOsMsgs.actSelfHeal),
        run: onOpenSelfHeal,
      },
      ...(onNavigateView
        ? [
            {
              id: "nav-tickets",
              group: t(deskOsMsgs.actGroupNav),
              title: t(deskOsMsgs.actNavTickets),
              run: () => onNavigateView("tickets"),
            },
            {
              id: "nav-map",
              group: t(deskOsMsgs.actGroupNav),
              title: t(deskOsMsgs.actNavMap),
              run: () => onNavigateView("map"),
            },
            {
              id: "nav-office",
              group: t(deskOsMsgs.actGroupNav),
              title: t(deskOsMsgs.actNavOffice),
              run: () => onNavigateView("office"),
            },
            {
              id: "nav-analytics",
              group: t(deskOsMsgs.actGroupNav),
              title: t(deskOsMsgs.actNavAnalytics),
              run: () => onNavigateView("analytics"),
            },
            {
              id: "nav-settings",
              group: t(deskOsMsgs.actGroupNav),
              title: t(deskOsMsgs.actNavSettings),
              run: () => onNavigateView("settings"),
            },
          ]
        : []),
    ],
    [bulkLauncherOpen, onNavigateView, onOpenQuickMrReview, onOpenSelfHeal, openUnifiedWidgetPicker, queuedCount, showToast],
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
        onTaskAction={onTaskAction}
        onOpenTicket={onOpenTicket}
        todos={todos}
        onAddTodo={handleAddTodo}
        onToggleTodo={handleToggleTodo}
        onDeleteTodo={handleDeleteTodo}
        onClearDoneTodos={handleClearDoneTodos}
        notes={notes}
        onChangeNotes={handleChangeNotes}
        commandSnippets={commandSnippets}
        onChangeCommandSnippets={handleChangeCommandSnippets}
        standupNotes={standupNotes}
        onChangeStandupNotes={handleChangeStandupNotes}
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
        cloudSyncStatus={cloudSyncStatus}
        cloudSyncError={cloudSyncError}
        lastCloudSyncAt={lastCloudSyncAt}
        onTriggerCloudSync={handleManualCloudSync}
        onRestorePresetsFromCloud={handleRestorePresetsFromCloud}
      />

      {/* Floating Spotlight Command Palette (Ctrl+K / /) */}
      <VRCommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        userKey={me.email}
        bots={bots}
        tasks={companyTasks}
        gates={gates}
        tickets={tickets}
        presets={taskChatPresets}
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
        onSelectPreset={(preset) => {
          const now = Date.now();
          handleChangePanels(() =>
            preset.panels.map((p, idx) => ({
              ...p,
              minimized: false,
              lastActiveAt: now + idx,
            })),
          );
          showToast(t(deskOsMsgs.presetsAppliedToast, { name: preset.name }));
        }}
      />

      {/* Bot Workload & Manual Domain Specialization Modal */}
      <BotWorkloadPanel
        open={workloadOpen}
        onClose={() => setWorkloadOpen(false)}
        bots={bots}
        companyTasks={companyTasks}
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
          onClose={() => {
            setBulkLauncherOpen(false);
            setBulkAutoPlanSeed(false);
          }}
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
          initialAutoPlanOpen={bulkAutoPlanSeed}
          onOpenWorkload={() => setWorkloadOpen(true)}
          onSpawnActiveBotGrid={(botIds) => {
            const firstBot = bots.find((b) => botIds.includes(b.id));
            if (firstBot) requestOpenAiPanel(firstBot);
          }}
          onStartQuickFocus={() => {
            setTimerDurationMin(25);
            setTimerSeconds(25 * 60);
            setTimerRunning(true);
            setBulkLauncherOpen(false);
            setBulkAutoPlanSeed(false);
            showToast(t(deskOsMsgs.toastPomoStarted));
          }}
          onAfterBulkAction={(msg) => showToast(msg)}
        />
      )}
    </div>
  );
}
