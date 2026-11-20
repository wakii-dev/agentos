/**
 * Thẻ "Tự duyệt" của khu Quản trị hệ thống (`/admin/auto-approval`, spec approval-policy-admin R-9,
 * #2290): cây nhân viên số → quy trình, sinh tự động từ các quy trình đã phát hành (server:
 * `approval_step_catalog`). Bấm tên một quy trình ⇒ ngay dưới nó mở bảng các bước duyệt
 * (`AutoApprovalFlowTable`), sửa chế độ theo chuỗi ngay trong bảng; một quy trình mở một lúc.
 * Luật "cần xem lại" / "cần chú ý" có cảnh báo ngay trên cây.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { AutoApprovalFlowTable } from "@/components/admin/AutoApprovalFlowTable";
import { IdText, policyLook } from "@/components/admin/AutoApprovalFlowRow";
import { AUTO_APPROVAL_MSG as M } from "@/components/admin/autoApproval.messages";
import { adminApi } from "@/lib/adminApi";
import {
  AUTO_APPROVAL_STEPS_KEY, adminAutoApprovalApi, type AutoApprovalFlow,
} from "@/lib/adminAutoApprovalApi";
import { t } from "@/lib/i18n";

function flowLook(flow: AutoApprovalFlow): "review" | "attention" | null {
  const looks = flow.steps.flatMap((s) => s.tenants.map((tn) => policyLook(tn.policy)));
  if (looks.includes("review")) return "review";
  if (looks.includes("attention")) return "attention";
  return null;
}

const domId = (raw: string) => raw.replace(/[^A-Za-z0-9_-]/g, "-");

export function AutoApprovalPanel() {
  const [open, setOpen] = useState<string[]>([]);
  const [openFlow, setOpenFlow] = useState<string | null>(null);
  const catalogQ = useQuery({ queryKey: AUTO_APPROVAL_STEPS_KEY, queryFn: () => adminAutoApprovalApi.steps() });
  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });

  const tenantLabel = (id: string) => {
    const tn = (tenantsQ.data ?? []).find((x) => x.slug === id);
    return tn ? tn.sub_label || tn.display_name || id : id;
  };
  const toggle = (key: string) =>
    setOpen((cur) => (cur.includes(key) ? cur.filter((x) => x !== key) : [...cur, key]));

  if (catalogQ.isLoading) return <Spinner label={t(M.loading)} />;
  if (catalogQ.error || !catalogQ.data) return <ErrorNote message={t(M.loadError)} />;
  const workers = catalogQ.data.workers;
  if (workers.length === 0) return <EmptyState title={t(M.emptyTitle)} hint={t(M.emptyHint)} />;

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-auto-approval-heading">
      <h2 id="admin-auto-approval-heading" className="text-base font-semibold text-ink">{t(M.title)}</h2>
      <ul className="flex flex-col gap-3">
        {workers.map((w) => {
          const args = { name: w.name, count: w.flows.length };
          const workerOpen = open.includes(w.worker_key);
          const workerId = domId(`aa-worker-${w.worker_key || "none"}`);
          return (
            <li key={w.worker_key} className="flex min-w-0 flex-col gap-3 rounded-2xl border border-line bg-card p-4">
              <div className="flex flex-wrap items-center gap-2">
                <button type="button" onClick={() => toggle(w.worker_key)} aria-expanded={workerOpen}
                  aria-controls={workerId}
                  className="rounded-xl px-3 py-1.5 text-left text-sm font-semibold text-accent transition hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                  {t(workerOpen ? M.workerClose : M.workerOpen, args)}
                </button>
                {w.worker_key && <IdText id={w.worker_key} />}
              </div>
              {workerOpen && (
                <ul id={workerId} className="flex flex-col gap-3">
                  {w.flows.map((f) => {
                    const key = `${w.worker_key}/${f.flow_key}`;
                    const isOpen = openFlow === key;
                    const tableId = domId(`aa-flow-${key}`);
                    const look = flowLook(f);
                    return (
                      <li key={f.flow_key} className="flex min-w-0 flex-col gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <button type="button" aria-expanded={isOpen} aria-controls={tableId}
                            onClick={() => setOpenFlow(isOpen ? null : key)}
                            className="rounded-lg px-2 py-1 text-left text-sm font-semibold text-ink hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                            <span aria-hidden="true" className="mr-1 text-accent">{isOpen ? "▾" : "▸"}</span>
                            {t(M.flowHeading, { name: f.name })}
                          </button>
                          <IdText id={f.flow_key} />
                          <span className="text-xs text-muted">{t(M.flowStepCount, { count: f.steps.length })}</span>
                          {look === "review" && (
                            <Badge className="bg-status-warn-bg text-status-warn">{t(M.badgeReview)}</Badge>
                          )}
                          {look === "attention" && (
                            <Badge className="bg-status-warn-bg text-status-warn">{t(M.badgeAttention)}</Badge>
                          )}
                        </div>
                        {isOpen && (
                          <div id={tableId} className="min-w-0">
                            <AutoApprovalFlowTable flow={f} tenantLabel={tenantLabel} />
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
