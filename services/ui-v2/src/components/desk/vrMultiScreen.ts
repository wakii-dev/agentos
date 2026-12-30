import { GRID_SNAP_PX, snapToGrid } from "./vrDeskTools";

export type VirtualWorkspaceId = "ws1" | "ws2" | "ws3";

export type ExtraScreenKind = "bot" | "inbox" | "tasks" | "tickets" | "dispatch" | "notes" | "tools";

export interface ExtraScreenItem {
  id: string;
  workspaceId: VirtualWorkspaceId;
  kind: ExtraScreenKind;
  title: string;
  botId?: string;
  x: number;
  y: number;
  width: number;
  height: number;
  z: number;
  minimized?: boolean;
  maximized?: boolean;
  pinnedAcrossWorkspaces?: boolean;
}

export interface MultiScreenState {
  activeWorkspace: VirtualWorkspaceId;
  workspaceNames: Record<VirtualWorkspaceId, string>;
  screens: ExtraScreenItem[];
}

export const WORKSPACE_IDS: VirtualWorkspaceId[] = ["ws1", "ws2", "ws3"];

export const DEFAULT_WORKSPACE_NAMES: Record<VirtualWorkspaceId, string> = {
  ws1: "Làm việc",
  ws2: "Giám sát",
  ws3: "Tập trung",
};

export function createDefaultMultiScreenState(): MultiScreenState {
  return {
    activeWorkspace: "ws1",
    workspaceNames: { ...DEFAULT_WORKSPACE_NAMES },
    screens: [],
  };
}

function multiScreenKey(userKey?: string | null): string {
  return `agentos.vr_desk.multiscreen.v1.${(userKey || "anon").trim().toLowerCase()}`;
}

export function loadMultiScreenState(userKey?: string | null): MultiScreenState {
  try {
    const raw = window.localStorage.getItem(multiScreenKey(userKey));
    if (!raw) return createDefaultMultiScreenState();
    const parsed = JSON.parse(raw) as Partial<MultiScreenState>;
    const activeWorkspace: VirtualWorkspaceId =
      parsed.activeWorkspace === "ws2" || parsed.activeWorkspace === "ws3" ? parsed.activeWorkspace : "ws1";
    const names = parsed.workspaceNames;
    const workspaceNames: Record<VirtualWorkspaceId, string> = {
      ws1: typeof names?.ws1 === "string" && names.ws1.trim() ? names.ws1.trim().slice(0, 24) : DEFAULT_WORKSPACE_NAMES.ws1,
      ws2: typeof names?.ws2 === "string" && names.ws2.trim() ? names.ws2.trim().slice(0, 24) : DEFAULT_WORKSPACE_NAMES.ws2,
      ws3: typeof names?.ws3 === "string" && names.ws3.trim() ? names.ws3.trim().slice(0, 24) : DEFAULT_WORKSPACE_NAMES.ws3,
    };
    const screens = Array.isArray(parsed.screens)
      ? parsed.screens.filter(
          (s): s is ExtraScreenItem =>
            Boolean(
              s &&
                typeof s.id === "string" &&
                typeof s.title === "string" &&
                typeof s.x === "number" &&
                typeof s.y === "number" &&
                typeof s.width === "number" &&
                typeof s.height === "number" &&
                typeof s.z === "number",
            ),
        )
      : [];
    return { activeWorkspace, workspaceNames, screens };
  } catch {
    return createDefaultMultiScreenState();
  }
}

export function saveMultiScreenState(userKey: string | null | undefined, state: MultiScreenState) {
  try {
    window.localStorage.setItem(multiScreenKey(userKey), JSON.stringify(state));
  } catch {
    /* ignore storage quota */
  }
}

export function clampExtraScreen(screen: ExtraScreenItem, stageWidth: number, stageHeight: number): ExtraScreenItem {
  const safeW = Math.max(320, stageWidth);
  const safeH = Math.max(320, stageHeight - 68);
  const minW = Math.min(280, safeW - 16);
  const minH = Math.min(220, safeH - 16);
  const width = Math.max(minW, Math.min(safeW - 8, screen.width));
  const height = Math.max(minH, Math.min(safeH - 8, screen.height));
  const x = Math.max(0, Math.min(Math.max(0, safeW - width), screen.x));
  const y = Math.max(0, Math.min(Math.max(0, safeH - 64), screen.y));
  return {
    ...screen,
    x: Math.round(x),
    y: Math.round(y),
    width: Math.round(width),
    height: Math.round(height),
  };
}

export function getDefaultSizeForKind(kind: ExtraScreenKind): { width: number; height: number } {
  switch (kind) {
    case "bot":
      return { width: 528, height: 480 };
    case "notes":
      return { width: 352, height: 320 };
    case "tools":
      return { width: 368, height: 416 };
    case "dispatch":
      return { width: 400, height: 384 };
    default:
      return { width: 416, height: 432 };
  }
}

export function spawnExtraScreen(
  state: MultiScreenState,
  opts: { kind: ExtraScreenKind; title: string; botId?: string; workspaceId?: VirtualWorkspaceId },
  stageWidth = 1360,
  stageHeight = 700,
  snapEnabled = true,
): { state: MultiScreenState; created: ExtraScreenItem } {
  const ws = opts.workspaceId ?? state.activeWorkspace;
  const maxZ = state.screens.reduce((acc, s) => Math.max(acc, s.z), 20);
  const wsCount = state.screens.filter((s) => s.workspaceId === ws).length;
  const size = getDefaultSizeForKind(opts.kind);
  const cascade = (wsCount % 6) * 32;
  const rawX = 48 + cascade;
  const rawY = 32 + cascade;

  const created = clampExtraScreen(
    {
      id: `scr_${Date.now()}_${Math.floor(Math.random() * 999)}`,
      workspaceId: ws,
      kind: opts.kind,
      title: opts.title,
      botId: opts.botId,
      x: snapToGrid(rawX, snapEnabled, GRID_SNAP_PX),
      y: snapToGrid(rawY, snapEnabled, GRID_SNAP_PX),
      width: snapToGrid(size.width, snapEnabled, GRID_SNAP_PX),
      height: snapToGrid(size.height, snapEnabled, GRID_SNAP_PX),
      z: maxZ + 1,
      minimized: false,
      maximized: false,
      pinnedAcrossWorkspaces: false,
    },
    stageWidth,
    stageHeight,
  );

  return {
    state: {
      ...state,
      screens: [...state.screens, created],
    },
    created,
  };
}

export function getVisibleScreensForWorkspace(state: MultiScreenState, workspaceId: VirtualWorkspaceId): ExtraScreenItem[] {
  return state.screens.filter((s) => s.workspaceId === workspaceId || s.pinnedAcrossWorkspaces);
}

export function tileScreensOnWorkspace(
  state: MultiScreenState,
  stageWidth: number,
  stageHeight: number,
): MultiScreenState {
  const targets = getVisibleScreensForWorkspace(state, state.activeWorkspace).filter((s) => !s.minimized);
  if (targets.length === 0) return state;

  const pad = 16;
  const gap = 16;
  const usableW = Math.max(400, stageWidth - pad * 2);
  const usableH = Math.max(300, stageHeight - 88);
  const cols = targets.length === 1 ? 1 : targets.length <= 4 ? 2 : 3;
  const rows = Math.ceil(targets.length / cols);
  const cellW = Math.max(280, Math.floor((usableW - gap * (cols - 1)) / cols));
  const cellH = Math.max(220, Math.floor((usableH - gap * (rows - 1)) / rows));

  const nextById = new Map<string, ExtraScreenItem>();
  targets.forEach((scr, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    nextById.set(
      scr.id,
      clampExtraScreen(
        {
          ...scr,
          maximized: false,
          x: pad + col * (cellW + gap),
          y: pad + row * (cellH + gap),
          width: cellW,
          height: cellH,
          z: 21 + idx,
        },
        stageWidth,
        stageHeight,
      ),
    );
  });

  return {
    ...state,
    screens: state.screens.map((s) => nextById.get(s.id) ?? s),
  };
}
