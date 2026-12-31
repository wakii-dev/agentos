/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import { normalizeDeskTaskBucket } from "@/lib/devDesk";
import { VRJiraSyncWidgetBody } from "./VRJiraSyncWidgetBody";
import type { BaDevThread } from "./vrBaDevSync";
import { formatCountdown, type DeskTodoItem } from "./vrDeskTools";
import type { JiraSyncedIssue } from "./vrJiraSync";
import {
  DEFAULT_HOME_DESKTOP_CONFIG,
  getHomeWidgetSpanClass,
  HOME_WALLPAPERS,
  HOME_WIDGET_CATALOG,
  moveHomeWidget,
  pinHomeBuiltInWidget,
  pinHomeCustomWidget,
  removeHomeWidget,
  resizeHomeWidget,
  setHomeWallpaper,
  type HomeBuiltInWidgetId,
  type HomeDesktopConfig,
  type HomePinnedWidget,
  type HomeWidgetSize,
} from "./vrTaskChatGrid";
import {
  sanitizeSafeHttpUrl,
  type CustomAddonKind,
  type CustomWidgetDefinition,
} from "./vrWidgets";

const TIMER_PRESETS = [25, 50, 15, 5];
const WIDGET_SIZES: HomeWidgetSize[] = ["S", "M", "L"];

export interface VRDeskOSHomeScreenProps {
  displayUserName: string;
  clockText: string;
  bots: BotBubble[];
  gates: PendingGate[];
  companyTasks: BotTask[];
  knownThreads: BaDevThread[];
  visibleChatCount: number;
  totalOpenBlockers: number;
  todos: DeskTodoItem[];
  onAddTodo: (text: string) => void;
  onToggleTodo: (id: string) => void;
  onDeleteTodo: (id: string) => void;
  onClearDoneTodos: () => void;
  notes: string;
  onChangeNotes: (text: string) => void;
  timerSeconds: number;
  timerRunning: boolean;
  timerDurationMin: number;
  onSelectTimerDuration: (min: number) => void;
  onToggleTimer: () => void;
  onResetTimer: () => void;
  customWidgetDefs: CustomWidgetDefinition[];
  onCreateCustomWidgetDef: (def: CustomWidgetDefinition, mountNow: boolean) => void;
  onUpdateCustomWidgetDef: (id: string, updater: (prev: CustomWidgetDefinition) => CustomWidgetDefinition) => void;
  onDeleteCustomWidgetDef: (id: string) => void;
  homeConfig: HomeDesktopConfig;
  onChangeHomeConfig: (updater: (prev: HomeDesktopConfig) => HomeDesktopConfig) => void;
  onOpenJiraIssue: (prompt: string, issue: JiraSyncedIssue) => void;
  onOpenAiChat: (bot: BotBubble) => void;
  onOpenThreadChat: (thread: BaDevThread) => void;
  onOpenWorkScreen: () => void;
  onOpenWidgetGallery: () => void;
  onOpenBulkLauncher: () => void;
  onOpenBriefing: () => void;
  onNotify?: (msg: string) => void;
}

interface DockAppItem {
  id: string;
  label: string;
  badge: number;
  active?: boolean;
  surfaceClass: string;
  icon: ReactNode;
  onClick: () => void;
}

export function VRDeskOSHomeScreen({
  displayUserName,
  clockText,
  bots,
  gates,
  companyTasks,
  knownThreads,
  visibleChatCount,
  totalOpenBlockers,
  todos,
  onAddTodo,
  onToggleTodo,
  onDeleteTodo,
  onClearDoneTodos,
  notes,
  onChangeNotes,
  timerSeconds,
  timerRunning,
  timerDurationMin,
  onSelectTimerDuration,
  onToggleTimer,
  onResetTimer,
  customWidgetDefs,
  onCreateCustomWidgetDef,
  onUpdateCustomWidgetDef,
  onDeleteCustomWidgetDef,
  homeConfig,
  onChangeHomeConfig,
  onOpenJiraIssue,
  onOpenAiChat,
  onOpenThreadChat,
  onOpenWorkScreen,
  onOpenWidgetGallery,
  onOpenBulkLauncher,
  onOpenBriefing,
  onNotify,
}: VRDeskOSHomeScreenProps) {
  const [editMode, setEditMode] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerTab, setPickerTab] = useState<"catalog" | "custom">("catalog");
  const [todoDraft, setTodoDraft] = useState("");

  // Custom widget builder fields
  const [customTitle, setCustomTitle] = useState("");
  const [customKind, setCustomKind] = useState<CustomAddonKind>("metric_card");
  const [customUnit, setCustomUnit] = useState("mục");
  const [customValue, setCustomValue] = useState("0");
  const [customTarget, setCustomTarget] = useState("10");
  const [customLines, setCustomLines] = useState("");
  const [customEmbedUrl, setCustomEmbedUrl] = useState("");

  const workingCount = useMemo(() => bots.filter((b) => b.status === "working").length, [bots]);
  const blockedBotsCount = useMemo(() => bots.filter((b) => b.status === "blocked").length, [bots]);
  const failedTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "failed").length,
    [companyTasks],
  );
  const doneTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "done").length,
    [companyTasks],
  );
  const activeTasksCount = useMemo(
    () => companyTasks.filter((tk) => normalizeDeskTaskBucket(tk.status) === "active").length,
    [companyTasks],
  );
  const openTodosCount = useMemo(() => todos.filter((t) => !t.done).length, [todos]);

  const customDefMap = useMemo(
    () => new Map(customWidgetDefs.map((d) => [d.id, d])),
    [customWidgetDefs],
  );

  const wallpaperMeta = useMemo(
    () => HOME_WALLPAPERS.find((w) => w.id === homeConfig.wallpaper) ?? HOME_WALLPAPERS[0],
    [homeConfig.wallpaper],
  );

  const handleTodoSubmit = (e: FormEvent) => {
    e.preventDefault();
    const clean = todoDraft.trim();
    if (!clean) return;
    onAddTodo(clean);
    setTodoDraft("");
  };

  const handleCreateCustomSubmit = (e: FormEvent) => {
    e.preventDefault();
    const title = customTitle.trim() || "Widget mới";
    const id = `cw_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    let def: CustomWidgetDefinition;

    if (customKind === "metric_card") {
      const val = Number.parseFloat(customValue);
      const tgt = Number.parseFloat(customTarget);
      def = {
        id,
        kind: "metric_card",
        title,
        metricValue: Number.isFinite(val) ? val : 0,
        metricTarget: Number.isFinite(tgt) && tgt > 0 ? tgt : undefined,
        metricUnit: customUnit.trim() || undefined,
      };
    } else if (customKind === "checklist_custom") {
      const items = customLines
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 20)
        .map((text, idx) => ({ id: `${id}_i_${idx}`, text, done: false }));
      def = {
        id,
        kind: "checklist_custom",
        title,
        items: items.length > 0 ? items : [{ id: `${id}_i_0`, text: "Việc đầu tiên", done: false }],
      };
    } else if (customKind === "link_board") {
      const links = customLines
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean)
        .slice(0, 12)
        .map((raw, idx) => {
          const [rawLabel, rawUrl] = raw.split("|").map((s) => s.trim());
          const candidateUrl = rawUrl ?? rawLabel;
          const safe = sanitizeSafeHttpUrl(candidateUrl) ?? "https://example.com";
          return {
            id: `${id}_l_${idx}`,
            label: rawUrl ? rawLabel || safe : safe,
            url: safe,
          };
        });
      def = {
        id,
        kind: "link_board",
        title,
        links,
      };
    } else {
      const safe = sanitizeSafeHttpUrl(customEmbedUrl) ?? "";
      def = {
        id,
        kind: "embed_frame",
        title,
        embedUrl: safe,
      };
    }

    onCreateCustomWidgetDef(def, false);
    onChangeHomeConfig((prev) =>
      pinHomeCustomWidget(prev, def.id, customKind === "embed_frame" ? "L" : "S"),
    );
    setCustomTitle("");
    setCustomLines("");
    setCustomEmbedUrl("");
    setPickerOpen(false);
    onNotify?.(`Đã tạo và gắn widget “${title}” lên Home.`);
  };

  const dockApps: DockAppItem[] = [
    {
      id: "app-chat",
      label: "Task Chat",
      badge: totalOpenBlockers,
      active: visibleChatCount > 0,
      surfaceClass: "from-violet-500/80 to-indigo-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M7 8.5h10M7 12.5h6M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v8a2.5 2.5 0 0 1-2.5 2.5H9l-4.5 3v-3A2.5 2.5 0 0 1 4 14.5v-8Z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
      onClick: onOpenWorkScreen,
    },
    {
      id: "app-ai",
      label: "AI Agents",
      badge: blockedBotsCount,
      active: workingCount > 0,
      surfaceClass: "from-sky-500/80 to-cyan-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect x="4" y="6" width="16" height="12" rx="3" stroke="currentColor" strokeWidth="1.8" />
          <circle cx="9.5" cy="12" r="1.25" fill="currentColor" />
          <circle cx="14.5" cy="12" r="1.25" fill="currentColor" />
          <path d="M12 3v3" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      ),
      onClick: () => {
        if (bots[0]) {
          onOpenAiChat(bots[0]);
        } else {
          onOpenWorkScreen();
        }
      },
    },
    {
      id: "app-gates",
      label: "Gates chờ duyệt",
      badge: gates.length,
      surfaceClass: "from-amber-500/80 to-orange-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M12 3 4.5 6.5v5.5c0 4.6 3.2 8.7 7.5 9.8 4.3-1.1 7.5-5.2 7.5-9.8V6.5L12 3Z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
          <path
            d="m9.5 12.5 1.8 1.8 3.4-3.8"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
      onClick: onOpenBulkLauncher,
    },
    {
      id: "app-widgets",
      label: "Kho Widget",
      badge: customWidgetDefs.length,
      surfaceClass: "from-emerald-500/80 to-teal-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect x="4" y="4" width="7" height="7" rx="1.8" stroke="currentColor" strokeWidth="1.8" />
          <rect x="13" y="4" width="7" height="7" rx="1.8" stroke="currentColor" strokeWidth="1.8" />
          <rect x="4" y="13" width="7" height="7" rx="1.8" stroke="currentColor" strokeWidth="1.8" />
          <path d="M16.5 13.5v6M13.5 16.5h6" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      ),
      onClick: onOpenWidgetGallery,
    },
    {
      id: "app-todo",
      label: "Checklist",
      badge: openTodosCount,
      surfaceClass: "from-blue-500/80 to-indigo-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M9 7h10M9 12h10M9 17h10M4.5 7l1 1 2-2M4.5 12l1 1 2-2M4.5 17l1 1 2-2"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ),
      onClick: () => {
        const pinnedChecklist = homeConfig.widgets.some(
          (w) => w.kind === "builtin" && w.builtInId === "checklist",
        );
        if (!pinnedChecklist) {
          onChangeHomeConfig((prev) => pinHomeBuiltInWidget(prev, "checklist"));
        }
        window.setTimeout(() => {
          document.getElementById("desk-os-todo-input")?.focus();
        }, 20);
      },
    },
    {
      id: "app-briefing",
      label: "Briefing ca",
      badge: failedTasksCount,
      surfaceClass: "from-rose-500/80 to-pink-600/80 text-white",
      icon: (
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M7 4.5h10A2.5 2.5 0 0 1 19.5 7v10a2.5 2.5 0 0 1-2.5 2.5H7A2.5 2.5 0 0 1 4.5 17V7A2.5 2.5 0 0 1 7 4.5Z"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <path d="M8.5 9.5h7M8.5 13h7M8.5 16.5h4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      ),
      onClick: onOpenBriefing,
    },
  ];

  const renderBuiltInBody = (builtInId: HomeBuiltInWidgetId) => {
    switch (builtInId) {
      case "jira":
        return (
          <div className="min-h-0 flex-1 overflow-y-auto">
            <VRJiraSyncWidgetBody onSendIssueToCenter={onOpenJiraIssue} />
          </div>
        );

      case "kpi":
        return (
          <div className="flex flex-1 flex-col justify-between gap-3">
            <div className="grid grid-cols-2 gap-3">
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">Agent chạy</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-emerald-300">
                  {workingCount}
                </div>
              </div>
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">Gate chờ</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-amber-300">
                  {gates.length}
                </div>
              </div>
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">Task active</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-sky-300">
                  {activeTasksCount}
                </div>
              </div>
              <div className="border-t border-white/[0.08] pt-2">
                <div className="text-[11px] text-slate-400">Hoàn thành</div>
                <div className="mt-0.5 font-mono text-2xl font-semibold tabular-nums text-slate-100">
                  {doneTasksCount}
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between border-t border-white/[0.08] pt-2 text-[11px] text-slate-400">
              <span className="tabular-nums">{`Lỗi cần xem: ${failedTasksCount}`}</span>
              <button
                type="button"
                onClick={onOpenWidgetGallery}
                className="whitespace-nowrap text-sky-300 hover:text-sky-200 hover:underline"
              >
                Kho Widget →
              </button>
            </div>
          </div>
        );

      case "checklist":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2.5">
            <form onSubmit={handleTodoSubmit} className="flex items-center gap-1.5">
              <input
                id="desk-os-todo-input"
                value={todoDraft}
                onChange={(e) => setTodoDraft(e.target.value)}
                placeholder="Thêm việc cần làm…"
                className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[0.05] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
              />
              <button
                type="submit"
                disabled={!todoDraft.trim()}
                className="shrink-0 whitespace-nowrap rounded-lg bg-sky-500/25 px-2.5 py-1.5 text-xs font-medium text-sky-100 hover:bg-sky-500/35 disabled:opacity-45"
              >
                Thêm
              </button>
            </form>
            <div className="min-h-0 flex-1 space-y-1 overflow-y-auto">
              {todos.length === 0 ? (
                <p className="py-4 text-center text-[11px] text-slate-500">
                  Chưa có đầu việc cá nhân nào.
                </p>
              ) : (
                todos.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-white/[0.05]"
                  >
                    <input
                      type="checkbox"
                      checked={item.done}
                      onChange={() => onToggleTodo(item.id)}
                      className="h-3.5 w-3.5 accent-sky-400"
                    />
                    <span
                      className={`min-w-0 flex-1 truncate text-xs ${
                        item.done ? "text-slate-500 line-through" : "text-slate-200"
                      }`}
                    >
                      {item.text}
                    </span>
                    <button
                      type="button"
                      onClick={() => onDeleteTodo(item.id)}
                      aria-label="Xoá việc"
                      className="text-xs text-slate-500 hover:text-rose-300"
                    >
                      ×
                    </button>
                  </div>
                ))
              )}
            </div>
            {todos.some((t) => t.done) && (
              <div className="flex justify-end border-t border-white/[0.08] pt-2">
                <button
                  type="button"
                  onClick={onClearDoneTodos}
                  className="text-[11px] text-slate-400 hover:text-slate-100"
                >
                  Dọn mục xong
                </button>
              </div>
            )}
          </div>
        );

      case "pomodoro":
        return (
          <div className="flex flex-1 flex-col justify-between gap-3">
            <div className="py-1 text-center font-mono text-4xl font-semibold tracking-tight tabular-nums text-white">
              {formatCountdown(timerSeconds)}
            </div>
            <div className="flex flex-wrap items-center justify-center gap-1">
              {TIMER_PRESETS.map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => onSelectTimerDuration(m)}
                  className={`rounded-lg px-2.5 py-1 font-mono text-[11px] tabular-nums transition-colors ${
                    timerDurationMin === m
                      ? "bg-white/[0.16] text-white"
                      : "text-slate-400 hover:bg-white/[0.07] hover:text-slate-100"
                  }`}
                >
                  {`${m}p`}
                </button>
              ))}
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onToggleTimer}
                className="flex-1 whitespace-nowrap rounded-lg border border-sky-400/45 bg-sky-500/22 py-1.5 text-xs font-medium text-white hover:bg-sky-500/32"
              >
                {timerRunning ? "Tạm dừng" : "Bắt đầu"}
              </button>
              <button
                type="button"
                onClick={onResetTimer}
                className="whitespace-nowrap rounded-lg border border-white/14 px-3 py-1.5 text-xs text-slate-300 hover:bg-white/[0.08] hover:text-white"
              >
                Đặt lại
              </button>
            </div>
          </div>
        );

      case "notes":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2">
            <textarea
              value={notes}
              onChange={(e) => onChangeNotes(e.target.value)}
              placeholder="Ghi chú nhanh spec, checklist review, hoặc câu hỏi cho BA…"
              className="min-h-[150px] flex-1 resize-none rounded-xl border border-white/10 bg-white/[0.04] p-2.5 text-xs leading-relaxed text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
            />
            <div className="text-right font-mono text-[10px] tabular-nums text-slate-500">
              {`${notes.length} ký tự`}
            </div>
          </div>
        );

      case "sessions":
        return (
          <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto">
            {bots.length === 0 && knownThreads.length === 0 ? (
              <p className="py-6 text-center text-[11px] text-slate-500">
                Chưa có phiên AI hoặc luồng BA ↔ DEV nào.
              </p>
            ) : (
              <>
                {bots.slice(0, 4).map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => onOpenAiChat(b)}
                    className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-2 text-left transition-colors hover:bg-white/[0.08]"
                  >
                    <div className="min-w-0">
                      <div className="truncate text-xs font-medium text-slate-100">{b.name}</div>
                      <div className="truncate text-[10.5px] text-slate-400">
                        {b.activeTask?.title || `${b.kind} · ${b.repo || "workspace"}`}
                      </div>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-sky-300">Mở →</span>
                  </button>
                ))}
                {knownThreads.slice(0, 3).map((th) => (
                  <button
                    key={th.id}
                    type="button"
                    onClick={() => onOpenThreadChat(th)}
                    className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-2 text-left transition-colors hover:bg-white/[0.08]"
                  >
                    <span className="truncate text-xs text-slate-200">
                      {th.jiraKey ? `${th.jiraKey} · ${th.title}` : th.title}
                    </span>
                    {(th.openBlockerCount ?? 0) > 0 && (
                      <span className="shrink-0 font-mono text-[10px] tabular-nums text-amber-300">
                        {`${th.openBlockerCount}!`}
                      </span>
                    )}
                  </button>
                ))}
              </>
            )}
          </div>
        );
    }
  };

  const renderCustomBody = (def: CustomWidgetDefinition) => {
    if (def.kind === "metric_card") {
      const value = def.metricValue ?? 0;
      return (
        <div className="flex flex-1 flex-col justify-between gap-3">
          <div className="flex items-baseline gap-2 pt-2">
            <span className="font-mono text-4xl font-semibold tracking-tight tabular-nums text-white">
              {value}
            </span>
            {def.metricUnit && (
              <span className="text-xs font-medium text-slate-300">{def.metricUnit}</span>
            )}
            {typeof def.metricTarget === "number" && def.metricTarget > 0 && (
              <span className="font-mono text-xs tabular-nums text-slate-500">
                {`/ ${def.metricTarget}`}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 border-t border-white/[0.08] pt-2.5">
            <button
              type="button"
              onClick={() =>
                onUpdateCustomWidgetDef(def.id, (prev) => ({
                  ...prev,
                  metricValue: (prev.metricValue ?? 0) - 1,
                }))
              }
              className="flex-1 rounded-lg border border-white/12 bg-white/[0.04] py-1 text-xs font-medium text-slate-200 hover:bg-white/[0.1]"
            >
              − 1
            </button>
            <button
              type="button"
              onClick={() =>
                onUpdateCustomWidgetDef(def.id, (prev) => ({
                  ...prev,
                  metricValue: (prev.metricValue ?? 0) + 1,
                }))
              }
              className="flex-1 rounded-lg border border-sky-400/40 bg-sky-500/20 py-1 text-xs font-medium text-sky-50 hover:bg-sky-500/30"
            >
              + 1
            </button>
          </div>
        </div>
      );
    }

    if (def.kind === "checklist_custom") {
      const items = def.items ?? [];
      return (
        <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto">
          {items.length === 0 ? (
            <p className="py-4 text-center text-[11px] text-slate-500">Danh sách trống.</p>
          ) : (
            items.map((item) => (
              <label
                key={item.id}
                className="flex cursor-pointer items-center gap-2 rounded-lg px-1.5 py-1 hover:bg-white/[0.05]"
              >
                <input
                  type="checkbox"
                  checked={item.done}
                  onChange={() =>
                    onUpdateCustomWidgetDef(def.id, (prev) => ({
                      ...prev,
                      items: (prev.items ?? []).map((x) =>
                        x.id === item.id ? { ...x, done: !x.done } : x,
                      ),
                    }))
                  }
                  className="h-3.5 w-3.5 accent-sky-400"
                />
                <span
                  className={`min-w-0 flex-1 truncate text-xs ${
                    item.done ? "text-slate-500 line-through" : "text-slate-200"
                  }`}
                >
                  {item.text}
                </span>
              </label>
            ))
          )}
        </div>
      );
    }

    if (def.kind === "link_board") {
      const links = def.links ?? [];
      return (
        <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto">
          {links.length === 0 ? (
            <p className="py-4 text-center text-[11px] text-slate-500">Chưa có liên kết nào.</p>
          ) : (
            links.map((lk) => {
              const safe = sanitizeSafeHttpUrl(lk.url);
              if (!safe) return null;
              return (
                <a
                  key={lk.id}
                  href={safe}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center justify-between gap-2 rounded-xl border border-white/[0.07] bg-white/[0.03] px-2.5 py-1.5 text-xs text-sky-200 hover:bg-white/[0.08]"
                >
                  <span className="truncate">{lk.label}</span>
                  <span className="shrink-0 text-[10px] text-slate-400">↗</span>
                </a>
              );
            })
          )}
        </div>
      );
    }

    const safeEmbed = def.embedUrl ? sanitizeSafeHttpUrl(def.embedUrl) : null;
    return safeEmbed ? (
      <div className="min-h-[180px] flex-1 overflow-hidden rounded-xl border border-white/10 bg-black/40">
        <iframe
          title={def.title}
          src={safeEmbed}
          sandbox="allow-scripts allow-same-origin allow-forms allow-popups"
          className="h-full w-full border-0"
        />
      </div>
    ) : (
      <div className="flex flex-1 items-center justify-center text-xs text-slate-500">
        URL nhúng chưa hợp lệ.
      </div>
    );
  };

  const getWidgetTitle = (widget: HomePinnedWidget): { title: string; subtitle: string } => {
    if (widget.kind === "builtin" && widget.builtInId) {
      const meta = HOME_WIDGET_CATALOG.find((item) => item.builtInId === widget.builtInId);
      if (widget.builtInId === "checklist") {
        return {
          title: meta?.title ?? "Checklist",
          subtitle: `${openTodosCount}/${todos.length} việc còn`,
        };
      }
      return {
        title: meta?.title ?? widget.builtInId,
        subtitle: meta?.subtitle ?? "",
      };
    }
    const def = widget.customDefId ? customDefMap.get(widget.customDefId) : undefined;
    return {
      title: def?.title ?? "Widget tùy chỉnh",
      subtitle: def?.description || "Widget tự tạo",
    };
  };

  return (
    <div
      className={`relative flex min-h-0 flex-1 flex-col overflow-hidden transition-colors duration-300 ${wallpaperMeta.backdropClass}`}
      data-testid="desk-os-home-screen"
    >
      {/* Scrollable macOS Desktop Widget Area */}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-28 pt-5 md:px-7">
        <div className="mx-auto flex max-w-7xl flex-col gap-5">
          {/* Desktop Top Summary & Widget Controls */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold tracking-tight text-white">
                {`Xin chào, ${displayUserName}`}
              </h2>
              <p className="font-mono text-[11px] tabular-nums text-slate-400">
                {`${clockText} · ${homeConfig.widgets.length} widget trên màn hình Home`}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* macOS Wallpaper Swatches */}
              <div
                className="flex items-center gap-1.5 rounded-full border border-white/[0.12] bg-[#0b1324]/65 px-2.5 py-1 backdrop-blur-xl"
                aria-label="Chọn hình nền macOS"
              >
                {HOME_WALLPAPERS.map((wp) => {
                  const selected = homeConfig.wallpaper === wp.id;
                  return (
                    <button
                      key={wp.id}
                      type="button"
                      title={wp.label}
                      aria-label={`Nền ${wp.label}`}
                      onClick={() => onChangeHomeConfig((prev) => setHomeWallpaper(prev, wp.id))}
                      className={`h-4 w-4 rounded-full bg-gradient-to-br transition-transform ${wp.previewClass} ${
                        selected ? "scale-110 ring-2 ring-white/85" : "opacity-65 hover:opacity-100"
                      }`}
                      data-testid={`desk-os-wallpaper-${wp.id}`}
                    />
                  );
                })}
              </div>

              {editMode && (
                <button
                  type="button"
                  onClick={() => onChangeHomeConfig(() => DEFAULT_HOME_DESKTOP_CONFIG)}
                  className="whitespace-nowrap shrink-0 rounded-full border border-white/14 bg-white/[0.06] px-3 py-1.5 text-xs font-medium text-slate-200 backdrop-blur-xl hover:bg-white/[0.12]"
                  data-testid="desk-os-home-reset"
                >
                  Đặt lại mặc định
                </button>
              )}

              <button
                type="button"
                onClick={() => setEditMode((v) => !v)}
                className={`whitespace-nowrap shrink-0 rounded-full border px-3.5 py-1.5 text-xs font-medium backdrop-blur-xl transition-colors ${
                  editMode
                    ? "border-amber-300/60 bg-amber-400/20 text-amber-50"
                    : "border-white/14 bg-[#0b1324]/65 text-slate-100 hover:bg-white/[0.1]"
                }`}
                data-testid="desk-os-home-edit-toggle"
              >
                {editMode ? "Xong" : "Tùy chỉnh"}
              </button>

              <button
                type="button"
                onClick={() => {
                  setPickerTab("catalog");
                  setPickerOpen(true);
                }}
                className="whitespace-nowrap shrink-0 rounded-full border border-sky-400/50 bg-sky-500/25 px-3.5 py-1.5 text-xs font-medium text-white backdrop-blur-xl transition-colors hover:bg-sky-500/35"
                data-testid="desk-os-open-widget-picker"
              >
                + Gắn Widget
              </button>
            </div>
          </div>

          {/* macOS Translucent Widget Grid (12 Columns) */}
          {homeConfig.widgets.length === 0 ? (
            <div className="flex min-h-[260px] flex-col items-center justify-center gap-3 rounded-[24px] border border-dashed border-white/18 bg-[#0b1324]/55 p-8 text-center backdrop-blur-2xl">
              <p className="text-sm font-medium text-slate-200">
                Màn hình Home đang trống để giữ tối giản
              </p>
              <button
                type="button"
                onClick={() => {
                  setPickerTab("catalog");
                  setPickerOpen(true);
                }}
                className="rounded-full border border-sky-400/50 bg-sky-500/25 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-500/35"
              >
                + Gắn hoặc tạo Widget
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-12 gap-4" data-testid="desk-os-home-widget-grid">
              {homeConfig.widgets.map((widget, idx) => {
                const customDef =
                  widget.kind === "custom" && widget.customDefId
                    ? customDefMap.get(widget.customDefId)
                    : undefined;
                if (widget.kind === "custom" && !customDef) return null;

                const headerMeta = getWidgetTitle(widget);
                const spanClass = getHomeWidgetSpanClass(widget.size);

                return (
                  <article
                    key={widget.id}
                    className={`flex min-h-[245px] flex-col rounded-[22px] border border-white/[0.13] bg-[#0b1324]/72 p-4 backdrop-blur-2xl shadow-[0_18px_40px_rgba(2,6,23,0.45)] transition-all ${spanClass}`}
                    data-testid={`desk-os-widget-${widget.id}`}
                    data-widget-size={widget.size}
                  >
                    <div className="mb-3 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="truncate text-[13px] font-semibold tracking-tight text-white">
                          {headerMeta.title}
                        </h3>
                        <p className="truncate text-[11px] text-slate-400">{headerMeta.subtitle}</p>
                      </div>

                      {editMode && (
                        <div className="flex shrink-0 items-center gap-1">
                          <div className="inline-flex rounded-lg bg-white/[0.06] p-0.5">
                            {WIDGET_SIZES.map((s) => (
                              <button
                                key={s}
                                type="button"
                                onClick={() =>
                                  onChangeHomeConfig((prev) => resizeHomeWidget(prev, widget.id, s))
                                }
                                className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                                  widget.size === s
                                    ? "bg-white/[0.2] text-white"
                                    : "text-slate-400 hover:text-white"
                                }`}
                                data-testid={`desk-os-widget-size-${widget.id}-${s}`}
                              >
                                {s}
                              </button>
                            ))}
                          </div>
                          <button
                            type="button"
                            disabled={idx === 0}
                            onClick={() =>
                              onChangeHomeConfig((prev) => moveHomeWidget(prev, widget.id, -1))
                            }
                            aria-label="Di chuyển trái"
                            className="flex h-6 w-6 items-center justify-center rounded-lg bg-white/[0.06] text-xs text-slate-300 hover:bg-white/[0.14] disabled:opacity-35"
                            data-testid={`desk-os-widget-move-left-${widget.id}`}
                          >
                            ←
                          </button>
                          <button
                            type="button"
                            disabled={idx === homeConfig.widgets.length - 1}
                            onClick={() =>
                              onChangeHomeConfig((prev) => moveHomeWidget(prev, widget.id, 1))
                            }
                            aria-label="Di chuyển phải"
                            className="flex h-6 w-6 items-center justify-center rounded-lg bg-white/[0.06] text-xs text-slate-300 hover:bg-white/[0.14] disabled:opacity-35"
                            data-testid={`desk-os-widget-move-right-${widget.id}`}
                          >
                            →
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              onChangeHomeConfig((prev) => removeHomeWidget(prev, widget.id))
                            }
                            aria-label={`Gỡ ${headerMeta.title}`}
                            className="flex h-6 w-6 items-center justify-center rounded-lg bg-rose-500/20 text-xs font-semibold text-rose-200 hover:bg-rose-500/35"
                            data-testid={`desk-os-widget-remove-${widget.id}`}
                          >
                            −
                          </button>
                        </div>
                      )}
                    </div>

                    {widget.kind === "builtin" && widget.builtInId
                      ? renderBuiltInBody(widget.builtInId)
                      : customDef
                        ? renderCustomBody(customDef)
                        : null}
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Centered Floating macOS App Dock */}
      <nav
        aria-label="Thanh Dock ứng dụng macOS"
        className="pointer-events-auto sticky bottom-3 z-30 mx-auto mb-3 flex w-fit max-w-[calc(100%-24px)] items-center gap-2.5 overflow-x-auto rounded-[22px] border border-white/[0.16] bg-[#0b1324]/78 px-3 py-2 backdrop-blur-2xl shadow-[0_22px_50px_rgba(2,6,23,0.72)]"
        data-testid="desk-os-macos-dock"
      >
        {dockApps.map((app) => (
          <button
            key={app.id}
            type="button"
            onClick={app.onClick}
            title={app.label}
            aria-label={app.label}
            className="group relative flex shrink-0 flex-col items-center gap-1 rounded-xl px-1.5 py-0.5 transition-transform duration-150 hover:-translate-y-1"
            data-testid={`desk-os-${app.id}`}
          >
            <div
              className={`relative flex h-11 w-11 items-center justify-center rounded-[14px] bg-gradient-to-br shadow-lg ring-1 ring-white/20 transition-transform group-hover:scale-105 ${app.surfaceClass}`}
            >
              {app.icon}
              {app.badge > 0 && (
                <span
                  className="absolute -right-1.5 -top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 font-mono text-[10px] font-bold tabular-nums text-white shadow ring-2 ring-[#0b1324]"
                  data-testid={`desk-os-badge-${app.id}`}
                >
                  {app.badge}
                </span>
              )}
            </div>
            <span className="max-w-[76px] truncate text-[10px] font-medium text-slate-300 group-hover:text-white">
              {app.label}
            </span>
            <span
              className={`h-1 w-1 rounded-full ${
                app.active ? "bg-white/85" : "bg-transparent"
              }`}
            />
          </button>
        ))}
      </nav>

      {/* macOS Widget Gallery & Custom Widget Builder Sheet */}
      {pickerOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
          onClick={() => setPickerOpen(false)}
          data-testid="desk-os-widget-picker"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[85vh] w-full max-w-2xl flex-col overflow-hidden rounded-[24px] border border-white/[0.15] bg-[#0c1426]/95 shadow-2xl backdrop-blur-2xl"
          >
            <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3.5">
              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-xl bg-white/[0.06] p-0.5">
                  <button
                    type="button"
                    onClick={() => setPickerTab("catalog")}
                    className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                      pickerTab === "catalog" ? "bg-white/[0.16] text-white" : "text-slate-400 hover:text-white"
                    }`}
                  >
                    Widget có sẵn
                  </button>
                  <button
                    type="button"
                    onClick={() => setPickerTab("custom")}
                    className={`rounded-lg px-3 py-1 text-xs font-medium transition-colors ${
                      pickerTab === "custom" ? "bg-white/[0.16] text-white" : "text-slate-400 hover:text-white"
                    }`}
                    data-testid="desk-os-custom-tab"
                  >
                    + Tạo Widget Custom
                  </button>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setPickerOpen(false)}
                aria-label="Đóng chọn widget"
                className="rounded-lg px-2 py-1 text-sm text-slate-400 hover:bg-white/[0.08] hover:text-white"
              >
                ×
              </button>
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto p-5">
              {pickerTab === "catalog" ? (
                <div className="flex flex-col gap-6">
                  <div>
                    <div className="mb-2.5 flex items-center justify-between">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Widget hệ thống
                      </h4>
                      <button
                        type="button"
                        onClick={() => {
                          setPickerOpen(false);
                          onOpenWidgetGallery();
                        }}
                        className="text-xs text-sky-300 hover:underline"
                      >
                        Mở Kho Widget đầy đủ →
                      </button>
                    </div>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {HOME_WIDGET_CATALOG.map((item) => {
                        const pinned = homeConfig.widgets.find(
                          (w) => w.kind === "builtin" && w.builtInId === item.builtInId,
                        );
                        return (
                          <div
                            key={item.builtInId}
                            className="flex items-center justify-between gap-3 rounded-2xl border border-white/[0.1] bg-white/[0.04] p-3"
                          >
                            <div className="min-w-0">
                              <div className="truncate text-xs font-semibold text-white">
                                {item.title}
                              </div>
                              <div className="truncate text-[11px] text-slate-400">
                                {item.subtitle}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={() => {
                                onChangeHomeConfig((prev) =>
                                  pinned
                                    ? removeHomeWidget(prev, pinned.id)
                                    : pinHomeBuiltInWidget(prev, item.builtInId),
                                );
                              }}
                              className={`shrink-0 whitespace-nowrap rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                                pinned
                                  ? "border border-white/14 bg-white/[0.08] text-slate-200 hover:bg-rose-500/20 hover:text-rose-100"
                                  : "border border-sky-400/45 bg-sky-500/25 text-white hover:bg-sky-500/35"
                              }`}
                              data-testid={`desk-os-pin-builtin-${item.builtInId}`}
                            >
                              {pinned ? "Gỡ khỏi Home" : "+ Gắn lên Home"}
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  <div>
                    <div className="mb-2.5 flex items-center justify-between">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        {`Widget Custom của bạn (${customWidgetDefs.length})`}
                      </h4>
                      <button
                        type="button"
                        onClick={() => setPickerTab("custom")}
                        className="text-xs text-sky-300 hover:underline"
                      >
                        + Tạo widget mới
                      </button>
                    </div>
                    {customWidgetDefs.length === 0 ? (
                      <div className="rounded-2xl border border-dashed border-white/14 p-4 text-center text-xs text-slate-400">
                        Bạn chưa có widget custom nào. Bấm sang tab “+ Tạo Widget Custom” để tự tạo widget số liệu, checklist, link hoặc iframe.
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                        {customWidgetDefs.map((def) => {
                          const pinned = homeConfig.widgets.find(
                            (w) => w.kind === "custom" && w.customDefId === def.id,
                          );
                          return (
                            <div
                              key={def.id}
                              className="flex items-center justify-between gap-2 rounded-2xl border border-white/[0.1] bg-white/[0.04] p-3"
                            >
                              <div className="min-w-0">
                                <div className="truncate text-xs font-semibold text-white">
                                  {def.title}
                                </div>
                                <div className="text-[10.5px] text-slate-400">{def.kind}</div>
                              </div>
                              <div className="flex shrink-0 items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() =>
                                    onChangeHomeConfig((prev) =>
                                      pinned
                                        ? removeHomeWidget(prev, pinned.id)
                                        : pinHomeCustomWidget(prev, def.id, "S"),
                                    )
                                  }
                                  className={`whitespace-nowrap rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                                    pinned
                                      ? "border border-white/14 bg-white/[0.08] text-slate-200 hover:bg-rose-500/20"
                                      : "border border-sky-400/45 bg-sky-500/25 text-white hover:bg-sky-500/35"
                                  }`}
                                  data-testid={`desk-os-pin-custom-${def.id}`}
                                >
                                  {pinned ? "Gỡ" : "+ Gắn"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    onChangeHomeConfig((prev) =>
                                      removeHomeWidget(prev, `hw_custom_${def.id}`),
                                    );
                                    onDeleteCustomWidgetDef(def.id);
                                  }}
                                  aria-label={`Xoá hẳn ${def.title}`}
                                  className="rounded-lg px-2 py-1 text-xs text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                                >
                                  ×
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <form onSubmit={handleCreateCustomSubmit} className="flex flex-col gap-3.5">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      Tên Widget
                    </label>
                    <input
                      value={customTitle}
                      onChange={(e) => setCustomTitle(e.target.value)}
                      placeholder="Vd: PR Review, Link môi trường staging, Checklist release…"
                      className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-3 py-2 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      data-testid="desk-os-custom-title"
                    />
                  </div>

                  <div>
                    <label className="mb-1 block text-xs font-medium text-slate-300">
                      Loại Widget
                    </label>
                    <select
                      value={customKind}
                      onChange={(e) => setCustomKind(e.target.value as CustomAddonKind)}
                      className="w-full rounded-xl border border-white/12 bg-[#0a1120] px-3 py-2 text-xs text-white outline-none focus:border-sky-400/60"
                      data-testid="desk-os-custom-kind"
                    >
                      <option value="metric_card">Bộ đếm / Chỉ số (Metric Card)</option>
                      <option value="checklist_custom">Checklist riêng</option>
                      <option value="link_board">Bảng liên kết nhanh (Link Board)</option>
                      <option value="embed_frame">Nhúng trang web (Embed URL)</option>
                    </select>
                  </div>

                  {customKind === "metric_card" && (
                    <div className="grid grid-cols-3 gap-2.5">
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Giá trị đầu</label>
                        <input
                          type="number"
                          value={customValue}
                          onChange={(e) => setCustomValue(e.target.value)}
                          className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-2.5 py-1.5 font-mono text-xs text-white outline-none focus:border-sky-400/60"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Đơn vị</label>
                        <input
                          value={customUnit}
                          onChange={(e) => setCustomUnit(e.target.value)}
                          placeholder="PR / task"
                          className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-2.5 py-1.5 text-xs text-white outline-none focus:border-sky-400/60"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] text-slate-400">Mục tiêu</label>
                        <input
                          type="number"
                          value={customTarget}
                          onChange={(e) => setCustomTarget(e.target.value)}
                          className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-2.5 py-1.5 font-mono text-xs text-white outline-none focus:border-sky-400/60"
                        />
                      </div>
                    </div>
                  )}

                  {customKind === "checklist_custom" && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        Các đầu việc (mỗi dòng 1 mục)
                      </label>
                      <textarea
                        rows={4}
                        value={customLines}
                        onChange={(e) => setCustomLines(e.target.value)}
                        placeholder={"Kiểm tra build staging\nChốt spec với BA\nGắn tag release"}
                        className="w-full rounded-xl border border-white/12 bg-white/[0.05] p-2.5 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      />
                    </div>
                  )}

                  {customKind === "link_board" && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        Danh sách liên kết (mỗi dòng: Tên | https://...)
                      </label>
                      <textarea
                        rows={4}
                        value={customLines}
                        onChange={(e) => setCustomLines(e.target.value)}
                        placeholder={"Staging App | https://staging.example.com\nFigma Spec | https://figma.com"}
                        className="w-full rounded-xl border border-white/12 bg-white/[0.05] p-2.5 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      />
                    </div>
                  )}

                  {customKind === "embed_frame" && (
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">
                        URL trang nhúng (https://...)
                      </label>
                      <input
                        value={customEmbedUrl}
                        onChange={(e) => setCustomEmbedUrl(e.target.value)}
                        placeholder="https://status.example.com"
                        className="w-full rounded-xl border border-white/12 bg-white/[0.05] px-3 py-2 text-xs text-white placeholder:text-slate-500 outline-none focus:border-sky-400/60"
                      />
                    </div>
                  )}

                  <div className="flex justify-end gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setPickerOpen(false)}
                      className="rounded-xl border border-white/12 px-4 py-2 text-xs text-slate-300 hover:bg-white/[0.08]"
                    >
                      Huỷ
                    </button>
                    <button
                      type="submit"
                      className="rounded-xl border border-sky-400/50 bg-sky-500/25 px-4 py-2 text-xs font-medium text-white hover:bg-sky-500/35"
                      data-testid="desk-os-custom-submit"
                    >
                      Tạo & Gắn lên Home
                    </button>
                  </div>
                </form>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
