import { t } from "@/lib/i18n";
import { baDevSyncMsgs, wfLogicMsgs } from "./deskLogicMessages";
import type { BaDevMessage, BaDevThread, TeamRole, ThreadStatus } from "./vrBaDevSync";

export type BaDevWorkflowPhaseId =
  | "intake"
  | "shape"
  | "gate1_qa"
  | "build"
  | "gate2_done";

export interface BaDevWorkflowPhaseDef {
  id: BaDevWorkflowPhaseId;
  step: number;
  shortLabel: string;
  title: string;
  owner: "BA" | "DEV" | "BA + DEV" | "BA + AI";
  sla: string;
  goal: string;
  checklist: string[];
  exitGate: string;
}

export interface BaDevQaTemplate {
  id: string;
  label: string;
  severity: "blocker" | "non_blocker";
  prompt: string;
  optionA: string;
  optionB: string;
}

export const BA_DEV_WORKFLOW_PHASES: BaDevWorkflowPhaseDef[] = [
  {
    id: "intake",
    step: 1,
    shortLabel: "Intake",
    title: t(wfLogicMsgs.p1Title),
    owner: "BA",
    sla: t(wfLogicMsgs.p1Sla),
    goal: t(wfLogicMsgs.p1Goal),
    checklist: [t(wfLogicMsgs.p1C1), t(wfLogicMsgs.p1C2), t(wfLogicMsgs.p1C3)],
    exitGate: t(wfLogicMsgs.p1Exit),
  },
  {
    id: "shape",
    step: 2,
    shortLabel: "Shape",
    title: t(wfLogicMsgs.p2Title),
    owner: "BA + AI",
    sla: t(wfLogicMsgs.p2Sla),
    goal: t(wfLogicMsgs.p2Goal),
    checklist: [t(wfLogicMsgs.p2C1), t(wfLogicMsgs.p2C2), t(wfLogicMsgs.p2C3)],
    exitGate: t(wfLogicMsgs.p2Exit),
  },
  {
    id: "gate1_qa",
    step: 3,
    shortLabel: "Gate 1 · Q&A",
    title: t(wfLogicMsgs.p3Title),
    owner: "BA + DEV",
    sla: "Blocker < 2h · Note < 1d",
    goal: t(wfLogicMsgs.p3Goal),
    checklist: [t(wfLogicMsgs.p3C1), t(wfLogicMsgs.p3C2), t(wfLogicMsgs.p3C3)],
    exitGate: t(wfLogicMsgs.p3Exit),
  },
  {
    id: "build",
    step: 4,
    shortLabel: "Build",
    title: t(wfLogicMsgs.p4Title),
    owner: "DEV",
    sla: t(wfLogicMsgs.p4Sla),
    goal: t(wfLogicMsgs.p4Goal),
    checklist: [t(wfLogicMsgs.p4C1), t(wfLogicMsgs.p4C2), t(wfLogicMsgs.p4C3)],
    exitGate: t(wfLogicMsgs.p4Exit),
  },
  {
    id: "gate2_done",
    step: 5,
    shortLabel: t(wfLogicMsgs.p5Short),
    title: t(wfLogicMsgs.p5Title),
    owner: "BA + DEV",
    sla: t(wfLogicMsgs.p2Sla),
    goal: t(wfLogicMsgs.p5Goal),
    checklist: [t(wfLogicMsgs.p5C1), t(wfLogicMsgs.p5C2), t(wfLogicMsgs.p5C3)],
    exitGate: t(wfLogicMsgs.p5Exit),
  },
];

export const BA_DEV_QA_TEMPLATES: BaDevQaTemplate[] = [
  {
    id: "edge_case",
    label: "Edge case?",
    severity: "blocker",
    prompt: t(wfLogicMsgs.t1Prompt),
    optionA: t(wfLogicMsgs.t1A),
    optionB: t(wfLogicMsgs.t1B),
  },
  {
    id: "api_rule",
    label: "Rule / API?",
    severity: "blocker",
    prompt: t(wfLogicMsgs.t2Prompt),
    optionA: t(wfLogicMsgs.t2A),
    optionB: t(wfLogicMsgs.t2B),
  },
  {
    id: "ui_copy",
    label: "UI / Copy?",
    severity: "non_blocker",
    prompt: t(wfLogicMsgs.t3Prompt),
    optionA: t(wfLogicMsgs.t3A),
    optionB: t(wfLogicMsgs.t3B),
  },
  {
    id: "scope_change",
    label: t(wfLogicMsgs.t4Label),
    severity: "non_blocker",
    prompt: t(wfLogicMsgs.t4Prompt),
    optionA: t(wfLogicMsgs.t4A),
    optionB: t(wfLogicMsgs.t4B),
  },
];

export const BA_DEV_SLA_RULES: Array<{
  type: string;
  target: string;
  action: string;
  tone: "rose" | "amber" | "emerald";
}> = [
  {
    type: "Blocker Q&A",
    target: t(wfLogicMsgs.sla1Target),
    action: t(wfLogicMsgs.sla1Action),
    tone: "rose",
  },
  {
    type: "Non-blocker",
    target: t(wfLogicMsgs.sla2Target),
    action: t(wfLogicMsgs.sla2Action),
    tone: "amber",
  },
  {
    type: "Decision Log",
    target: t(wfLogicMsgs.sla3Target),
    action: t(wfLogicMsgs.sla3Action),
    tone: "emerald",
  },
];

export const BA_DEV_ROLE_MATRIX: Array<{
  role: TeamRole;
  title: string;
  duties: string;
}> = [
  {
    role: "ba",
    title: "Business Analyst",
    duties: t(wfLogicMsgs.roleBaDuty),
  },
  {
    role: "dev",
    title: "Developer",
    duties: t(wfLogicMsgs.roleDevDuty),
  },
  {
    role: "pm",
    title: "Product Manager",
    duties: t(wfLogicMsgs.rolePmDuty),
  },
  {
    role: "qa",
    title: "Quality Assurance",
    duties: t(wfLogicMsgs.roleQaDuty),
  },
];

export function deriveThreadWorkflowPhase(
  thread: BaDevThread,
  messageCount = 0,
): BaDevWorkflowPhaseId {
  if (thread.status === "resolved") return "gate2_done";
  if (thread.openBlockerCount > 0 || thread.status === "waiting_info") return "gate1_qa";
  if (thread.decisionCount > 0) return "build";
  if (messageCount > 0 || thread.memberUids.length >= 2) return "shape";
  return "intake";
}

export function getPhaseIndex(phase: BaDevWorkflowPhaseId): number {
  return BA_DEV_WORKFLOW_PHASES.findIndex((p) => p.id === phase);
}

export function formatThreadStatusLabel(status: ThreadStatus): string {
  switch (status) {
    case "waiting_info":
      return t(wfLogicMsgs.stWaiting);
    case "resolved":
      return t(wfLogicMsgs.stResolved);
    default:
      return t(wfLogicMsgs.stOpen);
  }
}

export function buildJiraDecisionMarkdown(
  thread: BaDevThread,
  messages: BaDevMessage[],
): string {
  const header = thread.jiraKey ? `## [${thread.jiraKey}] ${thread.title}` : `## ${thread.title}`;
  const phase = deriveThreadWorkflowPhase(thread, messages.length);
  const phaseMeta = BA_DEV_WORKFLOW_PHASES.find((p) => p.id === phase);
  const openQuestions = messages.filter((m) => m.kind === "question" && m.resolutionStatus === "open");
  const resolvedDecisions = messages.filter(
    (m) => m.kind === "decision" || (m.kind === "question" && m.resolutionStatus === "resolved"),
  );

  const lines: string[] = [
    header,
    t(wfLogicMsgs.mdStatus, { status: formatThreadStatusLabel(thread.status), phase: phaseMeta?.shortLabel ?? phase }),
    t(wfLogicMsgs.mdCounts, { open: thread.openBlockerCount, dec: resolvedDecisions.length }),
    "",
  ];

  if (resolvedDecisions.length > 0) {
    lines.push(t(wfLogicMsgs.mdDecHead));
    for (const d of resolvedDecisions) {
      if (d.kind === "question") {
        const picked =
          d.selectedOption === "A" && d.optionA
            ? `Option A (${d.optionA})`
            : d.selectedOption === "B" && d.optionB
              ? `Option B (${d.optionB})`
              : t(baDevSyncMsgs.customPick);
        lines.push(`- **Q:** ${d.body}`);
        lines.push(
          t(wfLogicMsgs.mdDecPick, {
            picked,
            note: d.decisionNote,
            by: d.resolvedByName || d.senderName,
          }),
        );
      } else {
        lines.push(
          t(wfLogicMsgs.mdDecPlain, {
            body: d.body,
            by: d.resolvedByName || d.senderName,
          }),
        );
      }
    }
    lines.push("");
  }

  if (openQuestions.length > 0) {
    lines.push(t(wfLogicMsgs.mdOpenHead));
    for (const q of openQuestions) {
      const tag = q.severity === "blocker" ? "BLOCKER" : "Non-blocker";
      lines.push(t(wfLogicMsgs.mdOpenLine, { tag, body: q.body, by: q.senderName }));
    }
    lines.push("");
  }

  if (resolvedDecisions.length === 0 && openQuestions.length === 0) {
    lines.push(t(wfLogicMsgs.mdEmpty));
  }

  return lines.join("\n").trim();
}
