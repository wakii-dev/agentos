/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  buildJiraDispatchPrompt,
  fetchJiraSyncState,
  saveJiraSyncConfig,
  triggerJiraSync,
  type JiraSyncedIssue,
  type JiraSyncState,
  type JiraSyncStatus,
} from "./vrJiraSync";

interface VRJiraSyncWidgetBodyProps {
  onSendIssueToCenter: (prompt: string, issue: JiraSyncedIssue) => void;
  onSyncComplete?: (state: JiraSyncState) => void;
}

const STATUS_BADGE: Record<JiraSyncStatus, { label: string; cls: string }> = {
  ok: { label: "Đã kết nối", cls: "bg-emerald-500/20 text-emerald-200 border-emerald-400/35" },
  idle: { label: "Sẵn sàng", cls: "bg-sky-500/20 text-sky-200 border-sky-400/35" },
  not_configured: { label: "Chưa JWT", cls: "bg-amber-500/20 text-amber-200 border-amber-400/35" },
  disabled: { label: "Đang tắt", cls: "bg-slate-500/25 text-slate-300 border-white/15" },
  auth_expired: { label: "Hết hạn JWT", cls: "bg-rose-500/20 text-rose-200 border-rose-400/35" },
  timeout: { label: "Timeout", cls: "bg-amber-500/20 text-amber-200 border-amber-400/35" },
  unreachable: { label: "Mất kết nối", cls: "bg-rose-500/20 text-rose-200 border-rose-400/35" },
  upstream_error: { label: "Lỗi RAI MCP", cls: "bg-rose-500/20 text-rose-200 border-rose-400/35" },
};

function priorityClass(priority: string): string {
  const p = priority.toLowerCase();
  if (p.includes("highest") || p.includes("critical") || p.includes("blocker")) return "text-rose-300";
  if (p.includes("high")) return "text-amber-300";
  if (p.includes("low")) return "text-slate-400";
  return "text-sky-200";
}

export function VRJiraSyncWidgetBody({ onSendIssueToCenter, onSyncComplete }: VRJiraSyncWidgetBodyProps) {
  const [state, setState] = useState<JiraSyncState | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [configOpen, setConfigOpen] = useState(false);

  const [jqlDraft, setJqlDraft] = useState("");
  const [toolDraft, setToolDraft] = useState("jira_search_issues");
  const [intervalDraft, setIntervalDraft] = useState(5);
  const [autoUpsertDraft, setAutoUpsertDraft] = useState(true);

  const hydrate = useCallback((next: JiraSyncState) => {
    setState(next);
    setJqlDraft(next.jql);
    setToolDraft(next.toolName);
    setIntervalDraft(next.autoSyncMin);
    setAutoUpsertDraft(next.autoUpsertTickets);
    setError(null);
  }, []);

  useEffect(() => {
    let active = true;
    fetchJiraSyncState()
      .then((res) => {
        if (active) hydrate(res);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Không tải được trạng thái đồng bộ.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [hydrate]);

  const handleSyncNow = async () => {
    if (syncing) return;
    setSyncing(true);
    setError(null);
    try {
      const next = await triggerJiraSync();
      hydrate(next);
      onSyncComplete?.(next);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Đồng bộ thất bại.");
    } finally {
      setSyncing(false);
    }
  };

  const handleSaveConfig = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const next = await saveJiraSyncConfig({
        jql: jqlDraft.trim(),
        toolName: toolDraft.trim(),
        autoSyncMin: intervalDraft,
        autoUpsertTickets: autoUpsertDraft,
      });
      hydrate(next);
      setConfigOpen(false);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Không lưu được cấu hình.");
    }
  };

  if (loading && !state) {
    return (
      <div className="flex h-full items-center justify-center text-[11px] text-slate-400">
        Đang kiểm tra RAI MCP…
      </div>
    );
  }

  const badge = STATUS_BADGE[state?.lastStatus ?? "not_configured"];
  const issues = state?.issues ?? [];

  return (
    <div className="flex h-full min-h-0 flex-col gap-2" data-testid="jira-sync-widget-body">
      {/* Status & Actions */}
      <div className="flex shrink-0 items-center justify-between gap-1.5 border-b border-white/10 pb-1.5">
        <span
          className={`rounded border px-1.5 py-0.5 text-[9.5px] font-semibold ${badge.cls}`}
          data-testid="jira-sync-status-badge"
        >
          {badge.label}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={syncing}
            onClick={() => void handleSyncNow()}
            data-testid="jira-sync-now-btn"
            className="rounded-lg border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 text-[10px] font-semibold text-white hover:bg-sky-500/30 disabled:opacity-45"
          >
            {syncing ? "Đang sync…" : "Sync ngay"}
          </button>
          <button
            type="button"
            aria-label="Cấu hình đồng bộ Jira"
            onClick={() => setConfigOpen((v) => !v)}
            data-testid="jira-sync-config-btn"
            className={`rounded px-1.5 py-0.5 text-[10.5px] ${
              configOpen ? "bg-white/18 text-white" : "text-slate-300 hover:bg-white/10 hover:text-white"
            }`}
          >
            ⚙
          </button>
        </div>
      </div>

      {/* Config Drawer (Zero secret/token inputs — JWT lives strictly in server env) */}
      {configOpen && (
        <form
          onSubmit={(e) => void handleSaveConfig(e)}
          className="flex shrink-0 flex-col gap-1.5 rounded-xl border border-white/12 bg-black/30 p-2 text-[10px]"
          data-testid="jira-sync-config-form"
        >
          <label className="flex flex-col gap-0.5 text-slate-300">
            <span>JQL lọc task</span>
            <input
              type="text"
              value={jqlDraft}
              onChange={(e) => setJqlDraft(e.target.value)}
              data-testid="jira-sync-jql-input"
              className="rounded border border-white/12 bg-white/[0.06] px-1.5 py-1 font-mono text-[10px] text-slate-100 outline-none focus:border-sky-400/50"
            />
          </label>
          <div className="grid grid-cols-2 gap-1.5">
            <label className="flex flex-col gap-0.5 text-slate-300">
              <span>MCP tool</span>
              <input
                type="text"
                value={toolDraft}
                onChange={(e) => setToolDraft(e.target.value)}
                className="rounded border border-white/12 bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-slate-100 outline-none"
              />
            </label>
            <label className="flex flex-col gap-0.5 text-slate-300">
              <span>Tự động sync</span>
              <select
                value={intervalDraft}
                onChange={(e) => setIntervalDraft(Number(e.target.value))}
                className="rounded border border-white/12 bg-[#0d1628] px-1.5 py-0.5 text-[10px] text-slate-100 outline-none"
              >
                <option value={0}>Tắt</option>
                <option value={2}>2 phút</option>
                <option value={5}>5 phút</option>
                <option value={15}>15 phút</option>
                <option value={30}>30 phút</option>
              </select>
            </label>
          </div>
          <label className="flex items-center gap-1.5 text-slate-300">
            <input
              type="checkbox"
              checked={autoUpsertDraft}
              onChange={(e) => setAutoUpsertDraft(e.target.checked)}
              className="accent-sky-400"
            />
            <span>Tự đẩy task mới vào bảng Ticket</span>
          </label>
          <div className="flex justify-end gap-1 pt-0.5">
            <button
              type="button"
              onClick={() => setConfigOpen(false)}
              className="rounded px-2 py-0.5 text-slate-400 hover:text-white"
            >
              Đóng
            </button>
            <button
              type="submit"
              data-testid="jira-sync-save-config"
              className="rounded border border-sky-400/45 bg-sky-500/20 px-2 py-0.5 font-semibold text-white hover:bg-sky-500/32"
            >
              Lưu
            </button>
          </div>
        </form>
      )}

      {error && (
        <div className="shrink-0 rounded-lg border border-rose-400/30 bg-rose-500/12 px-2 py-1 text-[10px] text-rose-200">
          {error}
        </div>
      )}

      {/* Synced Issue List or Honest Unconfigured Notice */}
      <div className="min-h-0 flex-1 overflow-y-auto pr-0.5">
        {issues.length === 0 ? (
          <div className="flex flex-col gap-1.5 rounded-xl border border-white/10 bg-white/[0.03] p-2.5 text-[10.5px] leading-relaxed text-slate-300">
            <div className="font-semibold text-slate-100">
              {state?.tokenConfigured ? "Chưa có task Jira nào được kéo về" : "Chưa kết nối JWT trên máy chủ"}
            </div>
            <p className="text-slate-400">
              {state?.tokenConfigured
                ? state.lastDetail || "Bấm Sync ngay để tải task khớp JQL từ RAI MCP."
                : "Đặt biến môi trường AGENTOS_RAI_MCP_JWT trên máy chủ (tùy chọn AGENTOS_RAI_MCP_URL & AGENTOS_RAI_JIRA_TOOL), sau đó bấm Sync ngay."}
            </p>
            {state?.mcpUrl && (
              <div className="truncate font-mono text-[9.5px] text-slate-500">{state.mcpUrl}</div>
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-1.5">
            {issues.map((issue) => (
              <div
                key={issue.key}
                className="flex flex-col gap-1 rounded-xl border border-white/10 bg-white/[0.035] p-2 text-[10.5px]"
                data-testid={`jira-issue-${issue.key}`}
              >
                <div className="flex items-center justify-between gap-1.5">
                  <span className="font-mono text-[10px] font-semibold text-sky-300">{issue.key}</span>
                  <span className={`text-[9.5px] font-medium ${priorityClass(issue.priority)}`}>{issue.priority}</span>
                </div>
                <div className="line-clamp-2 font-medium text-slate-100">{issue.summary}</div>
                <div className="flex items-center justify-between gap-1 pt-0.5">
                  <span className="truncate rounded bg-white/10 px-1.5 py-px text-[9px] text-slate-300">
                    {issue.status}
                  </span>
                  <div className="flex shrink-0 items-center gap-1">
                    {issue.url && (
                      <a
                        href={issue.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="rounded border border-white/12 px-1.5 py-0.5 text-[9.5px] text-slate-300 hover:bg-white/10 hover:text-white"
                      >
                        Mở
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={() => onSendIssueToCenter(buildJiraDispatchPrompt(issue), issue)}
                      data-testid={`jira-dispatch-${issue.key}`}
                      className="rounded border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 text-[9.5px] font-semibold text-sky-100 hover:bg-sky-500/30"
                    >
                      Giao AI
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Footer */}
      <div className="flex shrink-0 items-center justify-between border-t border-white/10 pt-1 font-mono text-[9.5px] tabular-nums text-slate-400">
        <span>{`${issues.length} task · ${state?.autoSyncMin ? `mỗi ${state.autoSyncMin}p` : "thủ công"}`}</span>
        {state?.lastSyncAt && (
          <span>
            {new Date(state.lastSyncAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </span>
        )}
      </div>
    </div>
  );
}
