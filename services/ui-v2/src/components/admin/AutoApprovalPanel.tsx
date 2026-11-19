/**
 * Thẻ "Tự duyệt" của khu Quản trị hệ thống (`/admin/auto-approval`, spec approval-policy-admin R-9):
 * cây nhân viên số → quy trình → bước duyệt, sinh tự động từ các quy trình đã phát hành (server:
 * `approval_step_catalog`). Bấm một bước ⇒ editor bên dưới (`AutoApprovalStepEditor`). Bước khoá
 * vẫn hiện (có nhãn "Khoá"); luật "cần xem lại" / "cần chú ý" có cảnh báo ngay trên cây.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { Disclosure } from "@/components/admin/adminUi";
import { AutoApprovalStepEditor } from "@/components/admin/AutoApprovalStepEditor";
import { AUTO_APPROVAL_MSG as M } from "@/components/admin/autoApproval.messages";
import { adminApi } from "@/lib/adminApi";
import {
  AUTO_APPROVAL_STEPS_KEY, adminAutoApprovalApi, type AutoApprovalPolicy, type AutoApprovalStep,
} from "@/lib/adminAutoApprovalApi";
import { t } from "@/lib/i18n";

function needsLook(step: AutoApprovalStep): "review" | "attention" | null {
  const policies = step.tenants.map((tn) => tn.policy)
    .filter((p): p is AutoApprovalPolicy => p !== null);
  if (policies.some((p) => p.stale || p.status === "needs_review")) return "review";
  if (policies.some((p) => p.status === "needs_attention")) return "attention";
  return null;
}

export function AutoApprovalPanel() {
  const [open, setOpen] = useState<string[]>([]);
  const [picked, setPicked] = useState<{ flowKey: string; stepId: string } | null>(null);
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

  const flow = picked && workers.flatMap((w) => w.flows).find((f) => f.flow_key === picked.flowKey);
  const step = flow ? flow.steps.find((s) => s.step_id === picked?.stepId) : undefined;
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-auto-approval-heading">
      <h2 id="admin-auto-approval-heading" className="text-base font-semibold text-ink">{t(M.title)}</h2>
      <ul className="flex flex-col gap-3">
        {workers.map((w) => {
          const id = `aa-worker-${w.worker_key || "none"}`.replace(/[^A-Za-z0-9_-]/g, "-");
          const args = { name: w.name, count: w.flows.length };
          return (
            <li key={w.worker_key} className="rounded-2xl border border-line bg-card p-4">
              <Disclosure id={id} open={open.includes(w.worker_key)} onToggle={() => toggle(w.worker_key)}
                openLabel={t(M.workerOpen, args)} closeLabel={t(M.workerClose, args)}>
                <ul className="flex flex-col gap-3">
                  {w.flows.map((f) => (
                    <li key={f.flow_key}>
                      <p className="text-sm font-semibold text-ink">{t(M.flowHeading, { name: f.name })}</p>
                      <ul className="mt-1 flex flex-col gap-1">
                        {f.steps.map((s) => {
                          const look = needsLook(s);
                          return (
                            <li key={s.step_id} className="flex flex-wrap items-center gap-2">
                              <button type="button"
                                aria-label={t(M.stepOpenAria, { title: s.title })}
                                aria-pressed={picked?.flowKey === f.flow_key && picked.stepId === s.step_id}
                                onClick={() => setPicked({ flowKey: f.flow_key, stepId: s.step_id })}
                                className="rounded-lg px-2 py-1 text-left text-sm text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
                                {s.title}
                              </button>
                              {!s.eligible && <Badge className="bg-card-2 text-muted">{t(M.stepLocked)}</Badge>}
                              {look === "review" && (
                                <Badge className="bg-status-warn-bg text-status-warn">{t(M.badgeReview)}</Badge>
                              )}
                              {look === "attention" && (
                                <Badge className="bg-status-warn-bg text-status-warn">{t(M.badgeAttention)}</Badge>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    </li>
                  ))}
                </ul>
              </Disclosure>
            </li>
          );
        })}
      </ul>
      {flow && step && (
        <AutoApprovalStepEditor key={`${flow.flow_key}/${step.step_id}`} flowKey={flow.flow_key}
          step={step} tenantLabel={tenantLabel} />
      )}
    </section>
  );
}
