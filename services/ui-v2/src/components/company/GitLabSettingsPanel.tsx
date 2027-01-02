import { useCallback, useEffect, useState, type FormEvent } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import { classifyMrTriageBucket, sanitizeSafeHttpUrl } from "@/lib/diffReview";
import {
  fetchGitLabStatus,
  syncGitLabProject,
  type GitLabStatus,
  type GitLabSyncResult,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.gitlab.title", defaultMessage: "Tích hợp GitLab (MR & CI/CD)", description: "Tiêu đề màn cấu hình GitLab" },
  subtitle: { id: "shell.gitlab.subtitle", defaultMessage: "Nhận tự động trạng thái Merge Request, Pipeline và Job qua Webhook, hoặc đồng bộ trực tiếp từ GitLab API phía máy chủ.", description: "Mô tả ngắn tích hợp GitLab" },
  loading: { id: "shell.gitlab.loading", defaultMessage: "Đang tải trạng thái GitLab…", description: "Trạng thái đang tải" },
  loadErr: { id: "shell.gitlab.load-err", defaultMessage: "Không tải được trạng thái GitLab", description: "Lỗi tải trạng thái GitLab" },
  retry: { id: "shell.gitlab.retry", defaultMessage: "Thử lại", description: "Nút thử lại" },
  envHeading: { id: "shell.gitlab.env-heading", defaultMessage: "Trạng thái biến môi trường máy chủ", description: "Tiêu đề mục biến môi trường" },
  envNote: { id: "shell.gitlab.env-note", defaultMessage: "Token và webhook secret chỉ lưu ở phía máy chủ (.env), không bao giờ hiển thị hay lưu trên trình duyệt.", description: "Ghi chú bảo mật biến môi trường" },
  envBaseUrl: { id: "shell.gitlab.env-base-url", defaultMessage: "GITLAB_BASE_URL", description: "Nhãn biến URL GitLab" },
  envToken: { id: "shell.gitlab.env-token", defaultMessage: "GITLAB_TOKEN", description: "Nhãn biến token GitLab" },
  envWebhookSecret: { id: "shell.gitlab.env-webhook-secret", defaultMessage: "GITLAB_WEBHOOK_SECRET", description: "Nhãn biến webhook secret" },
  envProject: { id: "shell.gitlab.env-project", defaultMessage: "GITLAB_DEFAULT_PROJECT", description: "Nhãn biến project mặc định" },
  stateSet: { id: "shell.gitlab.state-set", defaultMessage: "Đã cấu hình (ẩn bí mật)", description: "Trạng thái biến đã thiết lập" },
  stateMissing: { id: "shell.gitlab.state-missing", defaultMessage: "Chưa cấu hình", description: "Trạng thái biến chưa thiết lập" },
  webhookHeading: { id: "shell.gitlab.webhook-heading", defaultMessage: "Cấu hình Webhook trên GitLab", description: "Tiêu đề hướng dẫn webhook" },
  webhookHint: { id: "shell.gitlab.webhook-hint", defaultMessage: "Dán URL này vào Settings → Webhooks của project GitLab, nhập cùng Secret Token với GITLAB_WEBHOOK_SECRET, và bật: Merge request events, Pipeline events, Job events.", description: "Hướng dẫn thiết lập webhook" },
  copyUrl: { id: "shell.gitlab.copy-url", defaultMessage: "Sao chép URL", description: "Nút copy webhook URL" },
  copied: { id: "shell.gitlab.copied", defaultMessage: "Đã sao chép", description: "Trạng thái đã copy" },
  syncHeading: { id: "shell.gitlab.sync-heading", defaultMessage: "Đồng bộ MR & Pipeline từ GitLab", description: "Tiêu đề đồng bộ GitLab" },
  projectPh: { id: "shell.gitlab.project-ph", defaultMessage: "group/repo (vd: acme/agentos)", description: "Placeholder đường dẫn project GitLab" },
  syncBtn: { id: "shell.gitlab.sync-btn", defaultMessage: "Đồng bộ ngay", description: "Nút đồng bộ GitLab" },
  syncingBtn: { id: "shell.gitlab.syncing-btn", defaultMessage: "Đang đồng bộ…", description: "Trạng thái đang đồng bộ" },
  syncDone: { id: "shell.gitlab.sync-done", defaultMessage: "Đã đồng bộ {mr} MR và {pipe} pipeline ({updated} ticket được cập nhật).", description: "Thông báo đồng bộ thành công" },
  mrHeading: { id: "shell.gitlab.mr-heading", defaultMessage: "Merge Requests gần đây", description: "Tiêu đề danh sách MR" },
  pipeHeading: { id: "shell.gitlab.pipe-heading", defaultMessage: "Pipelines gần đây", description: "Tiêu đề danh sách Pipeline" },
  noItems: { id: "shell.gitlab.no-items", defaultMessage: "Chưa có dữ liệu.", description: "Trạng thái danh sách rỗng" },
  eventsHeading: { id: "shell.gitlab.events-heading", defaultMessage: "Sự kiện Webhook gần đây", description: "Tiêu đề lịch sử webhook" },
  eventsEmpty: { id: "shell.gitlab.events-empty", defaultMessage: "Chưa nhận được sự kiện webhook nào từ GitLab.", description: "Lịch sử webhook rỗng" },
  matchedTickets: { id: "shell.gitlab.matched-tickets", defaultMessage: "Khớp ticket: {ids}", description: "Danh sách ticket khớp webhook" },
  unmatchedTicket: { id: "shell.gitlab.unmatched-ticket", defaultMessage: "Chưa khớp ticket", description: "Webhook không khớp ticket nào" },
  lastWebhook: { id: "shell.gitlab.last-webhook", defaultMessage: "Webhook gần nhất: {time}", description: "Thời gian nhận webhook cuối" },
  neverReceived: { id: "shell.gitlab.never-received", defaultMessage: "Chưa có", description: "Chưa nhận webhook" },
  tokenHintRequired: { id: "shell.gitlab.token-required", defaultMessage: "Cần đặt GITLAB_TOKEN trên máy chủ để gọi GitLab REST API.", description: "Nhắc thiếu token khi bấm sync" },
  triageFix: { id: "shell.gitlab.triage-fix", defaultMessage: "Cần sửa", description: "Nhóm MR cần sửa (CI lỗi/conflict)" },
  triageReview: { id: "shell.gitlab.triage-review", defaultMessage: "Cần review", description: "Nhóm MR cần review" },
  triageReady: { id: "shell.gitlab.triage-ready", defaultMessage: "Sẵn sàng Merge", description: "Nhóm MR sẵn sàng merge" },
});

function formatTs(tsMs: number | null): string {
  if (!tsMs) return t(msgs.neverReceived);
  try {
    return new Date(tsMs).toLocaleString("vi-VN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "—";
  }
}

function statusToneClass(status: string): string {
  if (status === "passing" || status === "ok" || status === "merged") return "text-[#6ee7b7]";
  if (status === "failing" || status === "err") return "text-hud-red";
  if (status === "pending" || status === "draft" || status === "warn") return "text-hud-amber";
  return "text-hud-cyan";
}

export function GitLabSettingsPanel() {
  useLocale();
  const [status, setStatus] = useState<GitLabStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [projectInput, setProjectInput] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState<GitLabSyncResult | null>(null);
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchGitLabStatus(signal);
      setStatus(data);
      setProjectInput((prev) => prev || data.defaultProject || "");
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") return;
      setError(err instanceof Error ? err.message : t(msgs.loadErr));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    void load(ac.signal);
    return () => ac.abort();
  }, [load]);

  const webhookUrl =
    typeof window !== "undefined" && status
      ? `${window.location.origin}${status.webhookPath}`
      : (status?.webhookPath ?? "/api/integrations/gitlab/webhook");

  const handleCopyWebhook = async () => {
    try {
      await navigator.clipboard.writeText(webhookUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore clipboard refusal */
    }
  };

  const handleSync = async (e: FormEvent) => {
    e.preventDefault();
    setSyncing(true);
    setFeedback(null);
    try {
      const res = await syncGitLabProject(projectInput.trim() || undefined);
      setSyncResult(res);
      setFeedback({
        tone: "ok",
        text: t(msgs.syncDone, {
          mr: res.mergeRequests.length,
          pipe: res.pipelines.length,
          updated: res.updatedTicketIds.length,
        }),
      });
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setSyncing(false);
    }
  };

  if (loading && !status) {
    return (
      <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 text-xs text-white/60">
        {t(msgs.loading)}
      </section>
    );
  }

  if (error && !status) {
    return (
      <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 text-xs">
        <p className="text-hud-red" role="alert">{error}</p>
        <button
          type="button"
          onClick={() => void load()}
          className="mt-3 rounded-lg border border-white/12 bg-white/[0.05] px-3 py-1.5 text-white/80 hover:bg-white/[0.1]"
        >
          {t(msgs.retry)}
        </button>
      </section>
    );
  }

  return (
    <div className="flex flex-col gap-5" data-testid="gitlab-settings-panel">
      {/* Server Environment Status */}
      <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
        <div className="border-b border-white/[0.07] pb-3">
          <h2 className="text-sm font-semibold text-white">{t(msgs.title)}</h2>
          <p className="mt-1 text-xs text-white/60">{t(msgs.subtitle)}</p>
        </div>
        <h3 className="mt-4 text-xs font-semibold text-white/80">{t(msgs.envHeading)}</h3>
        <p className="mt-1 text-[11px] text-white/50">{t(msgs.envNote)}</p>
        <dl className="mt-3 divide-y divide-white/[0.06] text-xs">
          <div className="flex items-center justify-between gap-2 py-2">
            <dt className="font-mono text-white/70">{t(msgs.envBaseUrl)}</dt>
            <dd className="font-mono text-hud-cyan">{status?.baseUrl}</dd>
          </div>
          <div className="flex items-center justify-between gap-2 py-2">
            <dt className="font-mono text-white/70">{t(msgs.envToken)}</dt>
            <dd className={status?.tokenSet ? "text-[#6ee7b7]" : "text-hud-amber"}>
              {t(status?.tokenSet ? msgs.stateSet : msgs.stateMissing)}
            </dd>
          </div>
          <div className="flex items-center justify-between gap-2 py-2">
            <dt className="font-mono text-white/70">{t(msgs.envWebhookSecret)}</dt>
            <dd className={status?.webhookSecretSet ? "text-[#6ee7b7]" : "text-hud-amber"}>
              {t(status?.webhookSecretSet ? msgs.stateSet : msgs.stateMissing)}
            </dd>
          </div>
          <div className="flex items-center justify-between gap-2 py-2">
            <dt className="font-mono text-white/70">{t(msgs.envProject)}</dt>
            <dd className="font-mono text-white/80">
              {status?.defaultProject || t(msgs.stateMissing)}
            </dd>
          </div>
        </dl>
      </section>

      {/* Webhook Receiver URL */}
      <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.07] pb-2.5">
          <h3 className="text-xs font-semibold text-white">{t(msgs.webhookHeading)}</h3>
          <span className="font-mono text-[11px] tabular-nums text-white/55">
            {t(msgs.lastWebhook, { time: formatTs(status?.lastWebhookAtMs ?? null) })}
          </span>
        </div>
        <p className="mt-2.5 text-xs text-white/60">{t(msgs.webhookHint)}</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <code
            className="min-w-0 flex-1 truncate rounded-lg border border-white/10 bg-[#060a14] px-3 py-2 font-mono text-[11.5px] text-hud-cyan"
            data-testid="gitlab-webhook-url"
          >
            {webhookUrl}
          </code>
          <button
            type="button"
            onClick={() => void handleCopyWebhook()}
            className="shrink-0 whitespace-nowrap rounded-lg border border-hud-cyan/40 bg-hud-cyan/15 px-3 py-2 text-xs font-medium text-white hover:bg-hud-cyan/25"
            data-testid="gitlab-copy-webhook-btn"
          >
            {t(copied ? msgs.copied : msgs.copyUrl)}
          </button>
        </div>
      </section>

      {/* Manual Sync via Server Proxy */}
      <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
        <h3 className="border-b border-white/[0.07] pb-2.5 text-xs font-semibold text-white">
          {t(msgs.syncHeading)}
        </h3>
        <form onSubmit={(e) => void handleSync(e)} className="mt-3 flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={projectInput}
            onChange={(e) => setProjectInput(e.target.value)}
            placeholder={t(msgs.projectPh)}
            data-testid="gitlab-project-input"
            className="min-w-[220px] flex-1 rounded-lg border border-white/12 bg-[#060a14] px-3 py-2 font-mono text-xs text-white placeholder:text-white/40 outline-none focus:border-hud-cyan/60"
          />
          <button
            type="submit"
            disabled={syncing || !status?.tokenSet}
            data-testid="gitlab-sync-btn"
            className="shrink-0 whitespace-nowrap rounded-lg bg-hud-cyan px-4 py-2 text-xs font-semibold text-hud-bg hover:opacity-90 disabled:opacity-45"
          >
            {t(syncing ? msgs.syncingBtn : msgs.syncBtn)}
          </button>
        </form>
        {!status?.tokenSet && (
          <p className="mt-2 text-[11px] text-hud-amber">{t(msgs.tokenHintRequired)}</p>
        )}
        {feedback && (
          <p
            role={feedback.tone === "err" ? "alert" : "status"}
            className={`mt-2.5 text-xs ${feedback.tone === "err" ? "text-hud-red" : "text-[#6ee7b7]"}`}
          >
            {feedback.text}
          </p>
        )}

        {syncResult && (
          <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div>
              <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-white/60">
                {t(msgs.mrHeading)}
              </h4>
              {syncResult.mergeRequests.length === 0 ? (
                <p className="text-xs text-white/45">{t(msgs.noItems)}</p>
              ) : (
                <ul className="divide-y divide-white/[0.06] text-xs">
                  {syncResult.mergeRequests.slice(0, 8).map((mr) => {
                    const safeUrl = mr.webUrl ? sanitizeSafeHttpUrl(mr.webUrl) : null;
                    const branchPipe = syncResult.pipelines.find((pl) => pl.ref === mr.sourceBranch);
                    const bucket = classifyMrTriageBucket({
                      prState: mr.state,
                      buildStatus: branchPipe?.status ?? null,
                      testStatus: branchPipe?.status ?? null,
                    });
                    const triageText =
                      bucket === "needs_fix"
                        ? t(msgs.triageFix)
                        : bucket === "ready_merge"
                          ? t(msgs.triageReady)
                          : bucket === "needs_review"
                            ? t(msgs.triageReview)
                            : null;
                    const triageTone =
                      bucket === "needs_fix"
                        ? "text-hud-red"
                        : bucket === "ready_merge"
                          ? "text-[#6ee7b7]"
                          : "text-hud-amber";
                    return (
                      <li key={mr.iid} className="flex items-start justify-between gap-2 py-2">
                        <div className="min-w-0">
                          {safeUrl ? (
                            <a
                              href={safeUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="block truncate font-medium text-white underline decoration-white/20 underline-offset-2 hover:text-hud-cyan"
                            >
                              {`!${mr.iid} · ${mr.title}`}
                            </a>
                          ) : (
                            <span className="block truncate font-medium text-white">{`!${mr.iid} · ${mr.title}`}</span>
                          )}
                          <span className="block truncate font-mono text-[11px] text-white/50">
                            {mr.sourceBranch}
                          </span>
                        </div>
                        <div className="flex shrink-0 flex-col items-end gap-0.5 font-mono text-[10.5px]">
                          <span className={statusToneClass(mr.state)}>{mr.state}</span>
                          {triageText && <span className={triageTone}>{triageText}</span>}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
            <div>
              <h4 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-white/60">
                {t(msgs.pipeHeading)}
              </h4>
              {syncResult.pipelines.length === 0 ? (
                <p className="text-xs text-white/45">{t(msgs.noItems)}</p>
              ) : (
                <ul className="divide-y divide-white/[0.06] text-xs">
                  {syncResult.pipelines.slice(0, 8).map((pl) => {
                    const safeUrl = pl.webUrl ? sanitizeSafeHttpUrl(pl.webUrl) : null;
                    return (
                      <li key={pl.id} className="flex items-center justify-between gap-2 py-2">
                        <div className="min-w-0 font-mono">
                          {safeUrl ? (
                            <a
                              href={safeUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-white underline decoration-white/20 underline-offset-2 hover:text-hud-cyan tabular-nums"
                            >
                              {`#${pl.id}`}
                            </a>
                          ) : (
                            <span className="text-white tabular-nums">{`#${pl.id}`}</span>
                          )}
                          <span className="ml-2 text-[11px] text-white/55">{pl.ref}</span>
                        </div>
                        <span className={`shrink-0 font-mono text-[11px] ${statusToneClass(pl.status)}`}>
                          {pl.rawStatus}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Recent Webhook Events */}
      <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
        <h3 className="border-b border-white/[0.07] pb-2.5 text-xs font-semibold text-white">
          {t(msgs.eventsHeading)}
        </h3>
        {!status || status.recentEvents.length === 0 ? (
          <p className="mt-3 text-xs text-white/50">{t(msgs.eventsEmpty)}</p>
        ) : (
          <ul className="mt-2 divide-y divide-white/[0.06] text-xs">
            {status.recentEvents.map((ev) => (
              <li key={ev.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span className={`font-medium ${statusToneClass(ev.status)}`}>{ev.title}</span>
                    {ev.project && (
                      <>
                        <span className="text-white/30" aria-hidden>·</span>
                        <span className="font-mono text-[11px] text-white/60">{ev.project}</span>
                      </>
                    )}
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-white/50">
                    {ev.matchedTicketIds.length > 0
                      ? t(msgs.matchedTickets, { ids: ev.matchedTicketIds.join(", ") })
                      : t(msgs.unmatchedTicket)}
                  </div>
                </div>
                <span className="shrink-0 font-mono text-[11px] tabular-nums text-white/50">
                  {formatTs(ev.tsMs)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
