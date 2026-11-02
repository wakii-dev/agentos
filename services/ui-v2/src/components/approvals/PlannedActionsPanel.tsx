/**
 * Khối "Nếu duyệt, hệ thống sẽ" trong hộp quyết định (`payload.planned_actions`).
 *
 * Thuần trình bày: mọi giá trị render dưới dạng chữ, link đi qua `Linkify` (chỉ http/https).
 */
import { Linkify } from "@/components/kb/Linkify";
import { defineMessages, t } from "@/lib/i18n";
import { plannedActionsOf } from "@/lib/approvalPlannedActions";
import type { Approval } from "@/lib/approvalsApi";

const MSG = defineMessages({
  heading: { id: "work.approvals.planned.heading", defaultMessage: "Nếu duyệt, hệ thống sẽ", description: "Tiêu đề khối hành động sau khi duyệt" },
  rejected: { id: "work.approvals.planned.rejected", defaultMessage: "Nếu từ chối: không thực hiện các việc này.", description: "Hệ quả khi từ chối phiếu" },
  conditional: { id: "work.approvals.planned.conditional", defaultMessage: "Chỉ chạy khi thoả điều kiện của bước", description: "Hành động có điều kiện" },
  owner: { id: "work.approvals.planned.owner", defaultMessage: "Thực hiện bằng PAT của chủ nhân viên số: {name}", description: "Quyền dùng để ghi" },
  approver: { id: "work.approvals.planned.approver", defaultMessage: "Thực hiện bằng PAT của người bấm duyệt", description: "Quyền dùng để ghi" },
  runner: { id: "work.approvals.planned.runner", defaultMessage: "Thực hiện bằng PAT của người chạy: {name}", description: "Quyền dùng để ghi" },
  service: { id: "work.approvals.planned.service", defaultMessage: "Thực hiện bằng tài khoản dịch vụ", description: "Quyền dùng để ghi" },
  unknown: { id: "work.approvals.planned.unknown", defaultMessage: "Chưa xác định được tài khoản thực hiện", description: "Quyền dùng để ghi" },
});

const ACTOR = { owner: MSG.owner, approver: MSG.approver, runner: MSG.runner, service: MSG.service, unknown: MSG.unknown };

export function PlannedActionsPanel({ approval }: { approval: Approval }) {
  const actions = plannedActionsOf(approval);
  if (actions.length === 0) return null;
  return (
    <section className="rounded-xl border border-line bg-card-2 px-4 py-3">
      <h3 className="mb-2 text-sm font-semibold text-ink">{t(MSG.heading)}</h3>
      <ul className="flex flex-col gap-3">
        {actions.map((a) => (
          <li key={a.step_id} className="text-sm leading-6 text-ink">
            <code className="text-xs">{a.server}.{a.tool}</code>
            {a.ticket && <p data-i18n="user-content">{a.ticket_url ? <Linkify text={a.ticket_url} /> : a.ticket}</p>}
            {a.conditional && <p className="text-muted">{t(MSG.conditional)}</p>}
            <dl className="text-muted">
              {Object.entries(a.arguments).map(([k, v]) => (
                <div key={k} className="break-words"><dt className="inline font-medium">{k}: </dt><dd className="inline" data-i18n="user-content">{v}</dd></div>
              ))}
            </dl>
            <p className="text-muted">{t(ACTOR[a.actor] ?? MSG.unknown, { name: a.actor_name })}</p>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-sm text-muted">{t(MSG.rejected)}</p>
    </section>
  );
}
