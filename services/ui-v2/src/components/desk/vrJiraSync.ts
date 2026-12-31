import { t } from "@/lib/i18n";
import { jiraSyncMsgs } from "./deskWidgetMessages";
import { sanitizeSafeHttpUrl } from "./vrWidgets";

export type JiraSyncStatus =
  | "idle"
  | "ok"
  | "not_configured"
  | "disabled"
  | "auth_expired"
  | "timeout"
  | "unreachable"
  | "upstream_error";

export interface JiraSyncedIssue {
  key: string;
  summary: string;
  status: string;
  priority: string;
  assignee: string;
  updatedAt: string | null;
  url: string | null;
}

export interface JiraSyncState {
  enabled: boolean;
  autoSyncMin: number;
  autoUpsertTickets: boolean;
  jql: string;
  toolName: string;
  maxResults: number;
  mcpUrl: string;
  tokenConfigured: boolean;
  lastSyncAt: string | null;
  lastStatus: JiraSyncStatus;
  lastDetail: string;
  issues: JiraSyncedIssue[];
}

export interface JiraSyncConfigPatch {
  enabled?: boolean;
  autoSyncMin?: number;
  autoUpsertTickets?: boolean;
  jql?: string;
  toolName?: string;
  maxResults?: number;
}

const API_BASE = (import.meta.env.VITE_API_BASE || "/api").replace(/\/+$/, "");

function normalizeState(raw: unknown): JiraSyncState {
  const r = raw && typeof raw === "object" ? (raw as Partial<JiraSyncState>) : {};
  const issues = Array.isArray(r.issues)
    ? r.issues
        .filter((it): it is JiraSyncedIssue => Boolean(it && typeof it.key === "string" && typeof it.summary === "string"))
        .map((it) => ({
          key: it.key,
          summary: it.summary,
          status: typeof it.status === "string" ? it.status : "To Do",
          priority: typeof it.priority === "string" ? it.priority : "Medium",
          assignee: typeof it.assignee === "string" ? it.assignee : "",
          updatedAt: typeof it.updatedAt === "string" ? it.updatedAt : null,
          url: typeof it.url === "string" ? sanitizeSafeHttpUrl(it.url) : null,
        }))
    : [];
  return {
    enabled: r.enabled !== false,
    autoSyncMin: typeof r.autoSyncMin === "number" ? r.autoSyncMin : 5,
    autoUpsertTickets: r.autoUpsertTickets !== false,
    jql: typeof r.jql === "string" ? r.jql : "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC",
    toolName: typeof r.toolName === "string" ? r.toolName : "jira_search_issues",
    maxResults: typeof r.maxResults === "number" ? r.maxResults : 20,
    mcpUrl: typeof r.mcpUrl === "string" ? r.mcpUrl : "https://rai.frt.vn/mcp",
    tokenConfigured: Boolean(r.tokenConfigured),
    lastSyncAt: typeof r.lastSyncAt === "string" ? r.lastSyncAt : null,
    lastStatus: (r.lastStatus as JiraSyncStatus) || "not_configured",
    lastDetail: typeof r.lastDetail === "string" ? r.lastDetail : "",
    issues,
  };
}

export async function fetchJiraSyncState(): Promise<JiraSyncState> {
  const res = await fetch(`${API_BASE}/rai/jira/tasks`, {
    method: "GET",
    credentials: "include",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return normalizeState(await res.json());
}

export async function saveJiraSyncConfig(patch: JiraSyncConfigPatch): Promise<JiraSyncState> {
  const res = await fetch(`${API_BASE}/rai/jira/config`, {
    method: "PATCH",
    credentials: "include",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(patch),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return normalizeState(await res.json());
}

export async function triggerJiraSync(): Promise<JiraSyncState> {
  const res = await fetch(`${API_BASE}/rai/jira/sync`, {
    method: "POST",
    credentials: "include",
    headers: { Accept: "application/json" },
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return normalizeState(await res.json());
}

export function buildJiraDispatchPrompt(issue: JiraSyncedIssue): string {
  const lines = [
    t(jiraSyncMsgs.dispatchLineTitle, { key: issue.key, summary: issue.summary }),
    t(jiraSyncMsgs.dispatchLineStatus, { status: issue.status, priority: issue.priority }),
  ];
  if (issue.assignee) lines.push(t(jiraSyncMsgs.dispatchLineAssignee, { assignee: issue.assignee }));
  if (issue.url) lines.push(`Link: ${issue.url}`);
  return lines.join("\n");
}
