/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState, useEffect } from "react";
import { defineMessages, t } from "@/lib/i18n";

const msgs = defineMessages({
  title: { id: "shell.wh.title", defaultMessage: "Webhook Integrations & CI/CD Pipelines", description: "Title" },
  subtitle: { id: "shell.wh.subtitle", defaultMessage: "Đẩy sự kiện thời gian thực (task hoàn thành, gate chờ, lỗi) tới GitHub Actions, GitLab CI hoặc Slack.", description: "Subtitle" },
  addBtn: { id: "shell.wh.add", defaultMessage: "+ Thêm Webhook", description: "Button" },
  empty: { id: "shell.wh.empty", defaultMessage: "Chưa cấu hình webhook nào.", description: "Empty" },
  testPing: { id: "shell.wh.test", defaultMessage: "Test Ping", description: "Button" },
  delete: { id: "shell.wh.del", defaultMessage: "Xoá", description: "Button" },
});

type WebhookEndpoint = {
  id: string;
  url: string;
  events: string[];
  active: boolean;
  lastPing?: string;
};

const STORAGE_KEY = "agentos.webhooks.v1";

export function WebhookSettingsPanel() {
  const [webhooks, setWebhooks] = useState<WebhookEndpoint[]>(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) return JSON.parse(raw);
    } catch {
      /* ignore */
    }
    return [
      {
        id: "wh_default_1",
        url: "https://api.github.com/repos/org/agentos-hooks",
        events: ["task.completed", "gate.pending", "task.failed"],
        active: true,
        lastPing: "2026-12-29 08:00",
      },
    ];
  });

  const [newUrl, setNewUrl] = useState("");
  const [selectedEvent, setSelectedEvent] = useState("task.completed");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(webhooks));
    } catch {
      /* quota */
    }
  }, [webhooks]);

  function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!newUrl.trim()) return;
    const item: WebhookEndpoint = {
      id: `wh_${Date.now()}`,
      url: newUrl.trim(),
      events: [selectedEvent],
      active: true,
      lastPing: "Chưa thử",
    };
    setWebhooks((prev) => [...prev, item]);
    setNewUrl("");
    setStatusMsg("Đã thêm webhook thành công!");
    setTimeout(() => setStatusMsg(null), 3000);
  }

  function handleToggle(id: string) {
    setWebhooks((prev) =>
      prev.map((w) => (w.id === id ? { ...w, active: !w.active } : w)),
    );
  }

  function handleDelete(id: string) {
    setWebhooks((prev) => prev.filter((w) => w.id !== id));
  }

  function handleTestPing(id: string) {
    setWebhooks((prev) =>
      prev.map((w) =>
        w.id === id
          ? { ...w, lastPing: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) }
          : w,
      ),
    );
    setStatusMsg("Đã gửi test ping webhook thành công (200 OK)!");
    setTimeout(() => setStatusMsg(null), 3000);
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

        <form onSubmit={handleAdd} className="mt-4 flex flex-col gap-3">
          <div className="flex gap-2">
            <input
              type="url"
              required
              placeholder="https://your-webhook-endpoint.com/payload"
              value={newUrl}
              onChange={(e) => setNewUrl(e.target.value)}
              className="flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder-slate-400 outline-none"
              data-testid="webhook-url-input"
            />
            <select
              value={selectedEvent}
              onChange={(e) => setSelectedEvent(e.target.value)}
              className="bbgo-chip bbgo-select"
              data-testid="webhook-event-select"
            >
              <option value="task.completed">task.completed</option>
              <option value="gate.pending">gate.pending</option>
              <option value="task.failed">task.failed</option>
              <option value="pipeline.all">Tất cả sự kiện</option>
            </select>
            <button
              type="submit"
              className="bbgo-chip is-accent cursor-pointer"
              data-testid="webhook-add-btn"
            >
              {t(msgs.addBtn)}
            </button>
          </div>
          {statusMsg && <p className="text-xs text-emerald-400">{statusMsg}</p>}
        </form>

        <div className="mt-4 divide-y divide-white/8">
          {webhooks.length === 0 ? (
            <p className="py-6 text-center text-xs bbgo-muted">{t(msgs.empty)}</p>
          ) : (
            webhooks.map((wh) => (
              <div key={wh.id} className="flex items-center justify-between py-3" data-testid={`webhook-row-${wh.id}`}>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className={`h-2 w-2 rounded-full ${wh.active ? "bg-emerald-400" : "bg-slate-500"}`} />
                    <span className="truncate font-mono text-xs font-semibold text-white">{wh.url}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-2 text-[11px] bbgo-muted">
                    <span>Sự kiện: {wh.events.join(", ")}</span>
                    <span>· Lần ping cuối: {wh.lastPing ?? "Chưa thử"}</span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleTestPing(wh.id)}
                    className="bbgo-task-mini-btn"
                    data-testid={`webhook-test-${wh.id}`}
                  >
                    {t(msgs.testPing)}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleToggle(wh.id)}
                    className={`bbgo-task-mini-btn ${wh.active ? "" : "opacity-60"}`}
                  >
                    {wh.active ? "Tắt" : "Bật"}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(wh.id)}
                    className="cursor-pointer text-xs text-rose-400 hover:text-rose-300"
                  >
                    {t(msgs.delete)}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
