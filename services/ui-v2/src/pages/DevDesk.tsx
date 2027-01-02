import { useCallback, useEffect, useState } from "react";
import {
  cancelTask,
  dispatchTask,
  fetchCompanyTasks,
  fetchTicketBoard,
  forceDispatchTask,
  retryTask,
  type Me,
  type TicketBoardRow,
  type WatchFinding,
} from "@/lib/session";
import type { BotBubble, BotTask, PendingGate } from "@/lib/companyTypes";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import { VRDeskViewport } from "@/components/desk/VRDeskViewport";
import type { DeskUserPreferences } from "@/components/desk/vrDeskTools";
import type { TaskChatPanelItem } from "@/components/desk/vrTaskChatGrid";
import { jumpToDeskPanel, toggleDeskPin, type DeskState } from "@/lib/devDesk";

export function DevDesk({
  me,
  orgId,
  bots,
  gates,
  findings,
  sentGateIds,
  gateDeliveries,
  sessionToBotId,
  deskState,
  onChangeDeskState,
  userPrefs,
  onChangeUserPrefs,
  backupVersion,
  onResolveGate,
  onOpenTicket,
  onJump3D,
  onJumpMap,
  onOpenSelfHeal,
  onOpenDeskSettings,
  onOpenQuickMrReview,
  onNavigateView,
  incomingOpenRequest,
}: {
  me: Me;
  orgId?: string;
  bots: BotBubble[];
  gates: PendingGate[];
  findings: WatchFinding[];
  sentGateIds: Set<string>;
  gateDeliveries: Record<string, GateDeliveryState>;
  sessionToBotId: Map<string, string>;
  deskState: DeskState;
  onChangeDeskState: (updater: (prev: DeskState) => DeskState) => void;
  userPrefs?: DeskUserPreferences;
  onChangeUserPrefs?: (
    updater: (prev: DeskUserPreferences) => DeskUserPreferences,
    options?: { bumpLocalTimestamp?: boolean },
  ) => void;
  backupVersion?: number;
  onResolveGate: (gate: PendingGate, resolution: string, note?: string) => Promise<void>;
  onOpenTicket: (ticketId: string) => void;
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
}) {
  const [companyTasks, setCompanyTasks] = useState<BotTask[]>([]);
  const [tickets, setTickets] = useState<TicketBoardRow[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    const [allT, boardRows] = await Promise.all([
      fetchCompanyTasks(true).catch(() => [] as BotTask[]),
      orgId ? fetchTicketBoard(orgId).catch(() => [] as TicketBoardRow[]) : Promise.resolve([] as TicketBoardRow[]),
    ]);
    setCompanyTasks(allT);
    setTickets(boardRows);
  }, [orgId]);

  useEffect(() => {
    void loadData();
    const iv = window.setInterval(() => {
      void loadData();
    }, 8000);
    return () => window.clearInterval(iv);
  }, [loadData]);

  const handleTaskAction = useCallback(
    async (kind: "retry" | "force" | "cancel", task: BotTask) => {
      setBusyId(task.taskId);
      try {
        if (kind === "retry") await retryTask(task.taskId, task.botId || undefined);
        if (kind === "force") await forceDispatchTask(task.taskId, task.botId || undefined);
        if (kind === "cancel") await cancelTask(task.taskId);
        await loadData();
      } finally {
        setBusyId(null);
      }
    },
    [loadData],
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden" data-testid="dev-desk-view">
      <VRDeskViewport
        me={me}
        orgId={orgId}
        bots={bots}
        gates={gates}
        findings={findings}
        companyTasks={companyTasks}
        tickets={tickets}
        pinnedBotIds={deskState.pinnedBotIds}
        sentGateIds={sentGateIds}
        gateDeliveries={gateDeliveries}
        sessionToBotId={sessionToBotId}
        deskState={deskState}
        userPrefs={userPrefs}
        onChangeUserPrefs={onChangeUserPrefs}
        backupVersion={backupVersion}
        busyTaskId={busyId}
        onChangeDeskState={onChangeDeskState}
        onTogglePinBot={(botId) =>
          onChangeDeskState((prev) => ({
            ...prev,
            pinnedBotIds: toggleDeskPin(prev.pinnedBotIds, botId),
          }))
        }
        onResolveGate={onResolveGate}
        onTaskAction={handleTaskAction}
        onDispatchTask={async ({ title, spec, botId }) => {
          await dispatchTask({ title, spec, botId, orgId });
          await loadData();
        }}
        onOpenTicket={onOpenTicket}
        onJumpBot={(botId, openInNew) => {
          onChangeDeskState((prev) =>
            jumpToDeskPanel(
              prev,
              { botId, sessionId: bots.find((b) => b.id === botId)?.sessions?.[0]?.sessionId ?? null },
              { openInNew },
            ).state,
          );
        }}
        onJump3D={onJump3D}
        onJumpMap={onJumpMap}
        onOpenSelfHeal={onOpenSelfHeal}
        onOpenDeskSettings={onOpenDeskSettings}
        onOpenQuickMrReview={onOpenQuickMrReview}
        onNavigateView={onNavigateView}
        incomingOpenRequest={incomingOpenRequest}
      />
    </div>
  );
}
