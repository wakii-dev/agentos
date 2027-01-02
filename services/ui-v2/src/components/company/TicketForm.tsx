import { useMemo, useState } from "react";
import type { BotBubble, BotTask } from "@/lib/companyTypes";
import { defineMessages, t } from "@/lib/i18n";
import {
  createTicket,
  type HarnessRoute,
  type OrgRow,
  type TicketCreated,
} from "@/lib/session";
import { rankBotsForTask } from "@/lib/taskAutoAssign";

const msgs = defineMessages({
  title: { id: "shell.ticket.title", defaultMessage: "Tạo ticket", description: "Tiêu đề modal tạo ticket harness" },
  route: { id: "shell.ticket.route", defaultMessage: "Route", description: "Nhãn chọn route harness" },
  routeFullflow: { id: "shell.ticket.route.fullflow", defaultMessage: "Fullflow — epic, worktree riêng", description: "Route fullflow" },
  routeQuickfix: { id: "shell.ticket.route.quickfix", defaultMessage: "Quickfix — sửa nhanh, tuần tự", description: "Route quickfix" },
  routeDiscovery: { id: "shell.ticket.route.discovery", defaultMessage: "Discovery — tìm hiểu trước", description: "Route discovery" },
  routeHint: { id: "shell.ticket.route.hint", defaultMessage: "Fullflow: epic có worktree riêng · Quickfix: sửa nhanh, chạy tuần tự · Discovery: tìm hiểu trước khi làm", description: "Mô tả ngắn route đang chọn" },
  repo: { id: "shell.ticket.repo", defaultMessage: "Repo", description: "Nhãn chọn repo" },
  name: { id: "shell.ticket.name", defaultMessage: "Tên việc", description: "Nhãn input tên ticket" },
  spec: { id: "shell.ticket.spec", defaultMessage: "Đặc tả", description: "Nhãn textarea spec ticket" },
  submit: { id: "shell.ticket.submit", defaultMessage: "Giao harness", description: "Nút submit ticket" },
  submitting: { id: "shell.ticket.submitting", defaultMessage: "Đang tạo…", description: "Nút submit khi đang gửi" },
  cancel: { id: "shell.ticket.cancel", defaultMessage: "Bỏ", description: "Nút đóng modal" },
  done: { id: "shell.ticket.done", defaultMessage: "Đã tạo ticket {id} — {n} phase", description: "Thông báo tạo ticket thành công" },
  namePh: { id: "shell.ticket.name-ph", defaultMessage: "Ví dụ: sửa label nút Giao task", description: "Placeholder tên ticket" },
  specPh: { id: "shell.ticket.spec-ph", defaultMessage: "Cụ thể việc phải làm, đụng file nào, xong khi nào (DoD)…", description: "Placeholder đặc tả ticket" },
  recHeading: { id: "shell.ticket.rec-heading", defaultMessage: "Gợi ý bot tối ưu cho ticket này", description: "Tiêu đề gợi ý phân công bot trong modal tạo ticket" },
  recScore: { id: "shell.ticket.rec-score", defaultMessage: "Khớp {score}%", description: "Điểm phù hợp của bot được gợi ý" },
});

const ROUTES: { key: HarnessRoute; labelKey: keyof typeof msgs }[] = [
  { key: "fullflow", labelKey: "routeFullflow" },
  { key: "quickfix", labelKey: "routeQuickfix" },
  { key: "discovery", labelKey: "routeDiscovery" },
];

export function TicketForm({
  org,
  onClose,
  bots = [],
  companyTasks = [],
}: {
  org: OrgRow;
  onClose: () => void;
  bots?: BotBubble[];
  companyTasks?: BotTask[];
}) {
  const [route, setRoute] = useState<HarnessRoute>("quickfix");
  const [repo, setRepo] = useState(org.repos[0]?.name ?? "");
  const [title, setTitle] = useState("");
  const [spec, setSpec] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<TicketCreated | null>(null);

  const recommended = useMemo(() => {
    if (bots.length === 0) return null;
    if (!title.trim() && !spec.trim()) return null;
    return rankBotsForTask(
      { title: title.trim() || spec.trim().slice(0, 80), spec: spec.trim() },
      bots,
      companyTasks,
    )[0] ?? null;
  }, [bots, companyTasks, spec, title]);

  const submit = async () => {
    if (!org.run_id) {
      setError("no run");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const res = await createTicket({
        orgId: org.id,
        route,
        title,
        spec,
        repos: repo ? [repo] : [],
      });
      setCreated(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="bbgo-modal-backdrop" onClick={onClose} data-testid="ticket-form">
      <div className="bbgo-modal bbgo-modal-wide" onClick={(e) => e.stopPropagation()}
           onPointerDown={(e) => e.stopPropagation()}
           onMouseDown={(e) => e.stopPropagation()}>
        <h3>{t(msgs.title)}</h3>
        {created ? (
          <div>
            <p data-testid="ticket-created">
              {t(msgs.done, { id: created.ticketId, n: created.phases.length })}
            </p>
            <button className="bbgo-chip" onClick={onClose}>{t(msgs.cancel)}</button>
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            <label>
              {t(msgs.route)}
              <select value={route} onChange={(e) => setRoute(e.target.value as HarnessRoute)}
                      data-testid="ticket-route">
                {ROUTES.map((r) => (
                  <option key={r.key} value={r.key}>{t(msgs[r.labelKey])}</option>
                ))}
              </select>
            </label>
            <p className="bbgo-muted -mt-1" data-testid="ticket-route-hint">{t(msgs.routeHint)}</p>
            <label>
              {t(msgs.repo)}
              <select value={repo} onChange={(e) => setRepo(e.target.value)} data-testid="ticket-repo">
                {org.repos.map((r) => {
                  const isRemote = r.name.includes(" · ");
                  const hostLabel = isRemote ? r.name.split(" · ")[0] : "Local";
                  return (
                    <option key={r.id} value={r.name}>
                      {r.name} [{hostLabel}]
                    </option>
                  );
                })}
              </select>
            </label>
            <label>
              {t(msgs.name)}
              <input value={title} onChange={(e) => setTitle(e.target.value)}
                       placeholder={t(msgs.namePh)} data-testid="ticket-name" />
            </label>
            <label>
              {t(msgs.spec)}
              <textarea value={spec} onChange={(e) => setSpec(e.target.value)}
                        placeholder={t(msgs.specPh)}
                        data-testid="ticket-spec" rows={6} />
            </label>
            {recommended && (
              <div
                className="rounded-lg border border-emerald-400/30 bg-emerald-500/10 px-3 py-2 text-xs"
                data-testid="ticket-smart-recommend"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-emerald-200">{t(msgs.recHeading)}</span>
                  <span className="font-mono text-[11px] font-semibold tabular-nums text-emerald-300">
                    {t(msgs.recScore, { score: recommended.compositeScore })}
                  </span>
                </div>
                <div className="mt-0.5 text-slate-100">{recommended.bot.name}</div>
                <div className="mt-0.5 text-[11px] text-slate-300">{recommended.reason}</div>
              </div>
            )}
            {error && <p className="bbgo-gates-error" data-testid="ticket-error">{error}</p>}
            <div className="flex gap-2 justify-end">
              <button className="bbgo-chip" disabled={busy || !title || !spec} onClick={submit}
                      data-testid="ticket-submit">
                {busy ? t(msgs.submitting) : t(msgs.submit)}
              </button>
              <button className="bbgo-chip" onClick={onClose}>{t(msgs.cancel)}</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
