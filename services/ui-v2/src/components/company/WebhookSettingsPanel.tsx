/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  createWebhook,
  deleteWebhook,
  fetchWebhooks,
  testWebhook,
  updateWebhook,
  type WebhookEndpoint,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.wh.title", defaultMessage: "Webhook Integrations & CI/CD Pipelines", description: "Title" },
  subtitle: { id: "shell.wh.subtitle", defaultMessage: "Đẩy sự kiện thời gian thực (task hoàn thành, gate chờ, tự phục hồi) tới GitHub Actions, GitLab CI hoặc Slack.", description: "Subtitle" },
  addBtn: { id: "shell.wh.add", defaultMessage: "+ Thêm Webhook", description: "Button" },
  empty: { id: "shell.wh.empty", defaultMessage: "Chưa cấu hình webhook nào.", description: "Empty" },
  testPing: { id: "shell.wh.test", defaultMessage: "Test Ping", description: "Button" },
  delete: { id: "shell.wh.del", defaultMessage: "Xoá", description: "Button" },
});

export function WebhookSettingsPanel({ canEdit = true }: { canEdit?: boolean }) {
  const [webhooks, setWebhooks] = useState<WebhookEndpoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [newUrl, setNewUrl] = useState("");
  const [selectedEvent, setSelectedEvent] = useState("task.completed");
  const [feedback, setFeedback] = useState<{ tone: "ok" | "err"; text: string } | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    try {
      const list = await fetchWebhooks(signal);
      setWebhooks(list);
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") return;
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "Không tải được danh sách webhook",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const ac = new AbortController();
    void load(ac.signal);
    return () => ac.abort();
  }, [load]);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!canEdit || !newUrl.trim()) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const created = await createWebhook({ url: newUrl.trim(), events: [selectedEvent] });
      setWebhooks((prev) => [...prev, created]);
      setNewUrl("");
      setFeedback({ tone: "ok", text: "Đã lưu webhook lên máy chủ!" });
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "Không thể thêm webhook",
      });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggle(wh: WebhookEndpoint) {
    if (!canEdit) return;
    setBusyId(wh.id);
    setFeedback(null);
    try {
      const updated = await updateWebhook(wh.id, { active: !wh.active });
      setWebhooks((prev) => prev.map((item) => (item.id === wh.id ? updated : item)));
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "Không thể cập nhật webhook",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(id: string) {
    if (!canEdit) return;
    setBusyId(id);
    setFeedback(null);
    try {
      await deleteWebhook(id);
      setWebhooks((prev) => prev.filter((item) => item.id !== id));
      setFeedback({ tone: "ok", text: "Đã xoá webhook." });
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "Không thể xoá webhook",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleTestPing(id: string) {
    if (!canEdit) return;
    setBusyId(id);
    setFeedback(null);
    try {
      const res = await testWebhook(id);
      setWebhooks((prev) => prev.map((item) => (item.id === id ? res.webhook : item)));
      setFeedback({ tone: "ok", text: `Test ping thành công (HTTP ${res.status})!` });
    } catch (err) {
      setFeedback({
        tone: "err",
        text: err instanceof Error ? err.message : "Test ping thất bại",
      });
      void load();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex flex-col gap-5" data-testid="webhook-settings-panel">
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h2 className="bbgo-text font-semibold">{t(msgs.title)}</h2>
          <span className="bbgo-count-chip">{webhooks.length}</span>
        </div>
        <p className="mt-1 text-xs bbgo-muted">
          {t(msgs.subtitle)}
        </p>

        {!canEdit && (
          <p className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            Chỉ tài khoản quản trị (admin) mới có quyền thêm, sửa hoặc gửi thử webhook.
          </p>
        )}

        <form onSubmit={(e) => void handleAdd(e)} className="mt-4 flex flex-col gap-3">
          <div className="flex flex-wrap gap-2">
            <input
              type="url"
              required
              disabled={!canEdit || submitting}
              placeholder="https://hooks.example.com/agentos"
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              className="min-w-[220px] flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder-slate-400 outline-none disabled:opacity-50"
              data-testid="webhook-url-input"
            />
            <select
              disabled={!canEdit || submitting}
              value={selectedEvent}
              onChange={(e) => setSelectedEvent(e.target.value)}
              className="bbgo-chip bbgo-select disabled:opacity-50"
              data-testid="webhook-event-select"
            >
              <option value="task.completed">task.completed</option>
              <option value="task.failed">task.failed</option>
              <option value="gate.pending">gate.pending</option>
              <option value="gate.resolved">gate.resolved</option>
              <option value="watchdog.healed">watchdog.healed</option>
              <option value="pipeline.all">Tất cả sự kiện</option>
            </select>
            <button
              type="submit"
              disabled={!canEdit || submitting}
              className="bbgo-chip is-accent cursor-pointer disabled:opacity-50"
              data-testid="webhook-add-btn"
            >
              {submitting ? "Đang lưu…" : t(msgs.addBtn)}
            </button>
          </div>
          {feedback && (
            <p className={`text-xs ${feedback.tone === "err" ? "text-rose-400" : "text-emerald-400"}`}>
              {feedback.text}
            </p>
          )}
        </form>

        <div className="mt-4 divide-y divide-white/8">
          {loading ? (
            <p className="py-6 text-center text-xs bbgo-muted">Đang tải cấu hình webhook…</p>
          ) : webhooks.length === 0 ? (
            <p className="py-6 text-center text-xs bbgo-muted">{t(msgs.empty)}</p>
          ) : (
            webhooks.map((wh) => {
              const isBusy = busyId === wh.id;
              return (
                <div key={wh.id} className="flex flex-wrap items-center justify-between gap-3 py-3" data-testid={`webhook-row-${wh.id}`}>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className={`h-2 w-2 shrink-0 rounded-full ${wh.active ? "bg-emerald-400" : "bg-slate-500"}`} />
                      <span className="truncate font-mono text-xs font-semibold text-white">{wh.url}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] bbgo-muted">
                      <span>Sự kiện: {wh.events.join(", ")}</span>
                      <span>
                        · Ping cuối:{" "}
                        {wh.lastPing
                          ? new Date(wh.lastPing).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
                          : "Chưa thử"}
                      </span>
                      {typeof wh.lastStatus === "number" && (
                        <span className={wh.lastStatus >= 200 && wh.lastStatus < 300 ? "text-emerald-400" : "text-rose-400"}>
                          ({wh.lastStatus > 0 ? `HTTP ${wh.lastStatus}` : wh.lastError || "Lỗi kết nối"})
                        </span>
                      )}
                    </div>
                  </div>
                  {canEdit && (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleTestPing(wh.id)}
                        className="bbgo-task-mini-btn disabled:opacity-50"
                        data-testid={`webhook-test-${wh.id}`}
                      >
                        {isBusy ? "Đang gửi…" : t(msgs.testPing)}
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleToggle(wh)}
                        className={`bbgo-task-mini-btn ${wh.active ? "" : "opacity-60"} disabled:opacity-50`}
                      >
                        {wh.active ? "Tắt" : "Bật"}
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleDelete(wh.id)}
                        className="cursor-pointer text-xs text-rose-400 hover:text-rose-300 disabled:opacity-50"
                      >
                        {t(msgs.delete)}
                      </button>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      </section>
    </div>
  );
}
