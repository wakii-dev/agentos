import type { User } from "firebase/auth";
import {
  doc,
  getDoc,
  onSnapshot,
  serverTimestamp,
  setDoc,
  updateDoc,
  type Unsubscribe,
} from "firebase/firestore";
import { db, handleFirestoreError, OperationType } from "@/lib/firebase";
import {
  DEFAULT_HOME_DESKTOP_CONFIG,
  HOME_WALLPAPERS,
  HOME_WIDGET_CATALOG,
  sanitizePanelSubtasks,
  type HomeBuiltInWidgetId,
  type HomeDesktopConfig,
  type HomePinnedWidget,
  type HomeWallpaperId,
  type HomeWidgetSize,
  type TaskChatPanelItem,
  type TaskChatSource,
  type TaskChatTabId,
} from "./vrTaskChatGrid";
import type { CustomAddonKind, CustomWidgetDefinition } from "./vrWidgets";

const VALID_WALLPAPERS = new Set<HomeWallpaperId>(HOME_WALLPAPERS.map((w) => w.id));
const VALID_BUILTINS = new Set<HomeBuiltInWidgetId>(HOME_WIDGET_CATALOG.map((w) => w.builtInId));
const VALID_SIZES = new Set<HomeWidgetSize>(["S", "M", "L"]);
const VALID_CUSTOM_KINDS = new Set<CustomAddonKind>([
  "metric_card",
  "link_board",
  "embed_frame",
  "checklist_custom",
]);
const VALID_PANEL_SOURCES = new Set<TaskChatSource>(["firebase", "jira", "ai"]);

export interface SyncedDeskWorkspacePayload {
  homeConfig: HomeDesktopConfig;
  customWidgets: CustomWidgetDefinition[];
  panels: TaskChatPanelItem[];
}

function cleanStr(val: unknown, maxLen: number): string {
  return typeof val === "string" ? val.trim().slice(0, maxLen) : "";
}

function cleanHttpsOrEmpty(val: unknown): string {
  const s = cleanStr(val, 500);
  return s.startsWith("https://") ? s : "";
}

export function sanitizeHomeConfigForSync(raw: unknown): HomeDesktopConfig {
  if (!raw || typeof raw !== "object") return DEFAULT_HOME_DESKTOP_CONFIG;
  const parsed = raw as Partial<HomeDesktopConfig>;
  const wallpaper: HomeWallpaperId =
    parsed.wallpaper && VALID_WALLPAPERS.has(parsed.wallpaper) ? parsed.wallpaper : "sonoma";
  if (!Array.isArray(parsed.widgets)) {
    return { wallpaper, widgets: DEFAULT_HOME_DESKTOP_CONFIG.widgets };
  }
  const seen = new Set<string>();
  const widgets: HomePinnedWidget[] = [];
  for (const item of parsed.widgets) {
    if (widgets.length >= 24) break;
    if (!item || typeof item !== "object") continue;
    const id = cleanStr(item.id, 64);
    if (!id || seen.has(id)) continue;
    const size: HomeWidgetSize = item.size && VALID_SIZES.has(item.size) ? item.size : "M";
    if (item.kind === "builtin" && item.builtInId && VALID_BUILTINS.has(item.builtInId)) {
      seen.add(id);
      widgets.push({
        id,
        kind: "builtin",
        builtInId: item.builtInId,
        size,
      });
    } else if (item.kind === "custom") {
      const customDefId = cleanStr(item.customDefId, 64);
      if (!customDefId) continue;
      seen.add(id);
      widgets.push({
        id,
        kind: "custom",
        customDefId,
        size,
      });
    }
  }
  return { wallpaper, widgets };
}

export function sanitizeCustomWidgetsForSync(raw: unknown): CustomWidgetDefinition[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: CustomWidgetDefinition[] = [];
  for (const item of raw) {
    if (out.length >= 24) break;
    if (!item || typeof item !== "object") continue;
    const d = item as Partial<CustomWidgetDefinition>;
    const id = cleanStr(d.id, 64);
    const title = cleanStr(d.title, 80);
    if (!id || !title || seen.has(id)) continue;
    const kind: CustomAddonKind = d.kind && VALID_CUSTOM_KINDS.has(d.kind) ? d.kind : "metric_card";
    seen.add(id);
    const normalized: CustomWidgetDefinition = {
      id,
      kind,
      title,
    };
    const desc = cleanStr(d.description, 200);
    if (desc) normalized.description = desc;
    if (typeof d.metricValue === "number" && Number.isFinite(d.metricValue)) {
      normalized.metricValue = d.metricValue;
    }
    if (typeof d.metricTarget === "number" && Number.isFinite(d.metricTarget)) {
      normalized.metricTarget = d.metricTarget;
    }
    const unit = cleanStr(d.metricUnit, 24);
    if (unit) normalized.metricUnit = unit;
    const embedUrl = cleanHttpsOrEmpty(d.embedUrl);
    if (embedUrl) normalized.embedUrl = embedUrl;
    if (Array.isArray(d.links) && d.links.length > 0) {
      normalized.links = d.links
        .slice(0, 20)
        .filter((l): l is NonNullable<CustomWidgetDefinition["links"]>[number] => Boolean(l && typeof l === "object"))
        .map((l, idx) => ({
          id: cleanStr(l.id, 64) || `lnk_${idx}`,
          label: cleanStr(l.label, 80) || "Link",
          url: cleanHttpsOrEmpty(l.url),
        }))
        .filter((l) => Boolean(l.url));
    }
    if (Array.isArray(d.items) && d.items.length > 0) {
      normalized.items = d.items
        .slice(0, 30)
        .filter((it): it is NonNullable<CustomWidgetDefinition["items"]>[number] => Boolean(it && typeof it === "object"))
        .map((it, idx) => ({
          id: cleanStr(it.id, 64) || `chk_${idx}`,
          text: cleanStr(it.text, 160),
          done: Boolean(it.done),
        }))
        .filter((it) => Boolean(it.text));
    }
    out.push(normalized);
  }
  return out;
}

export function sanitizePanelsForSync(raw: unknown): TaskChatPanelItem[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: TaskChatPanelItem[] = [];
  for (const item of raw) {
    if (out.length >= 18) break;
    if (!item || typeof item !== "object") continue;
    const p = item as Partial<TaskChatPanelItem>;
    const id = cleanStr(p.id, 64);
    const title = cleanStr(p.title, 120);
    if (!id || !title || seen.has(id)) continue;
    seen.add(id);
    const source: TaskChatSource = p.source && VALID_PANEL_SOURCES.has(p.source) ? p.source : "firebase";
    const normalized: TaskChatPanelItem = {
      id,
      source,
      title,
      minimized: Boolean(p.minimized),
      lastActiveAt:
        typeof p.lastActiveAt === "number" && Number.isFinite(p.lastActiveAt) && p.lastActiveAt >= 0
          ? Math.floor(p.lastActiveAt)
          : 0,
    };
    const jiraKey = cleanStr(p.jiraKey, 32);
    if (jiraKey) normalized.jiraKey = jiraKey;
    const threadId = cleanStr(p.threadId, 64);
    if (threadId) normalized.threadId = threadId;
    const botId = cleanStr(p.botId, 64);
    if (botId) normalized.botId = botId;
    const sessionId = cleanStr(p.sessionId, 64);
    if (sessionId) normalized.sessionId = sessionId;
    if (p.activeTab === "team" || p.activeTab === "ai") {
      normalized.activeTab = p.activeTab as TaskChatTabId;
    }
    const linkedGateId = cleanStr(p.linkedGateId, 64);
    if (linkedGateId) normalized.linkedGateId = linkedGateId;
    const linkedGateQuestionId = cleanStr(p.linkedGateQuestionId, 64);
    if (linkedGateQuestionId) normalized.linkedGateQuestionId = linkedGateQuestionId;
    const linkedGateQuestion = cleanStr(p.linkedGateQuestion, 300);
    if (linkedGateQuestion) normalized.linkedGateQuestion = linkedGateQuestion;
    if (typeof p.openBlockers === "number" && Number.isFinite(p.openBlockers)) {
      normalized.openBlockers = Math.max(0, Math.min(500, Math.floor(p.openBlockers)));
    }
    const subtasks = sanitizePanelSubtasks(p.subtasks);
    if (subtasks) {
      normalized.subtasks = subtasks;
    }
    out.push(normalized);
  }
  return out;
}

export function serializeDeskSyncSnapshot(payload: SyncedDeskWorkspacePayload): string {
  return JSON.stringify({
    homeConfig: sanitizeHomeConfigForSync(payload.homeConfig),
    customWidgets: sanitizeCustomWidgetsForSync(payload.customWidgets),
    panels: sanitizePanelsForSync(payload.panels),
  });
}

export function subscribeUserDeskWorkspace(
  uid: string,
  onRemoteState: (payload: SyncedDeskWorkspacePayload, exists: boolean) => void,
  onError?: (err: unknown) => void,
): Unsubscribe {
  const path = `users/${uid}/deskState/workspace`;
  const ref = doc(db, "users", uid, "deskState", "workspace");
  return onSnapshot(
    ref,
    (snap) => {
      if (!snap.exists()) {
        onRemoteState(
          {
            homeConfig: DEFAULT_HOME_DESKTOP_CONFIG,
            customWidgets: [],
            panels: [],
          },
          false,
        );
        return;
      }
      const data = snap.data();
      onRemoteState(
        {
          homeConfig: sanitizeHomeConfigForSync(data.homeConfig),
          customWidgets: sanitizeCustomWidgetsForSync(data.customWidgets),
          panels: sanitizePanelsForSync(data.panels),
        },
        true,
      );
    },
    (error) => {
      if (onError) {
        onError(error);
      } else {
        handleFirestoreError(error, OperationType.GET, path);
      }
    },
  );
}

export async function saveUserDeskWorkspace(
  user: User,
  payload: SyncedDeskWorkspacePayload,
  knownExists?: boolean,
): Promise<boolean> {
  if (!user.uid || !user.emailVerified) return false;
  const path = `users/${user.uid}/deskState/workspace`;
  const ref = doc(db, "users", user.uid, "deskState", "workspace");
  const cleanHome = sanitizeHomeConfigForSync(payload.homeConfig);
  const cleanWidgets = sanitizeCustomWidgetsForSync(payload.customWidgets);
  const cleanPanels = sanitizePanelsForSync(payload.panels);

  try {
    let exists = knownExists;
    if (exists === undefined) {
      const snap = await getDoc(ref);
      exists = snap.exists();
    }
    if (exists) {
      await updateDoc(ref, {
        homeConfig: cleanHome,
        customWidgets: cleanWidgets,
        panels: cleanPanels,
        updatedAt: serverTimestamp(),
      });
    } else {
      await setDoc(ref, {
        uid: user.uid,
        homeConfig: cleanHome,
        customWidgets: cleanWidgets,
        panels: cleanPanels,
        createdAt: serverTimestamp(),
        updatedAt: serverTimestamp(),
      });
    }
    return true;
  } catch (error) {
    handleFirestoreError(error, OperationType.WRITE, path);
  }
}
