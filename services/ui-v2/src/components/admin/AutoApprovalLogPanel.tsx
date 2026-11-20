/**
 * Thẻ "Nhật ký tự duyệt" (`/admin/auto-approval-log`, spec approval-policy-admin R-10): hai tab
 * "Đổi chế độ" / "Đã tự duyệt", bộ lọc quy trình (từ danh mục bước duyệt), chuỗi, từ ngày / đến
 * ngày; bảng + "Xem thêm" truyền lại `next_cursor` của server (không offset).
 */
import { useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Button, EmptyState, ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SelectInput } from "@/components/admin/adminUi";
import { AUTO_APPROVAL_LOG_MSG as M, eventLabel, sourceLabel } from "@/components/admin/autoApprovalLog.messages";
import { modeLabel } from "@/components/admin/autoApproval.messages";
import { adminApi } from "@/lib/adminApi";
import {
  AUTO_APPROVAL_STEPS_KEY, adminAutoApprovalApi,
  type AutoApprovalChange, type AutoApprovalDecision, type AutoApprovalLogFilters, type AutoApprovalLogKind,
} from "@/lib/adminAutoApprovalApi";
import { cn, fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { TAB_STRIP_CLASS, useTabStrip } from "@/lib/useTabStrip";

const TABS: { id: AutoApprovalLogKind; message: typeof M.tabChanges | typeof M.tabDecisions }[] = [
  { id: "changes", message: M.tabChanges },
  { id: "decisions", message: M.tabDecisions },
];
const CELL = "px-4 py-3 align-top";

function ChangeRow({ row }: { row: AutoApprovalChange }) {
  return (
    <tr className="border-t border-line">
      <td className={CELL}>{fmtDateTime(row.at)}</td>
      <td className={CELL}>{row.tenant_id}</td>
      <td className={cn(CELL, "font-mono text-xs")}>{row.flow_key} · {row.step_id}</td>
      <td className={CELL}>{row.by}</td>
      <td className={CELL}>{eventLabel(row.event)}</td>
      <td className={CELL}>
        {t(M.modeChange, { from: row.previous_mode ? modeLabel(row.previous_mode) : "—",
          to: row.mode ? modeLabel(row.mode) : "—" })}
      </td>
      <td className={CELL}>{row.reason ?? "—"}</td>
    </tr>
  );
}

function DecisionRow({ row }: { row: AutoApprovalDecision }) {
  return (
    <tr className="border-t border-line">
      <td className={CELL}>{fmtDateTime(row.at)}</td>
      <td className={CELL}>{row.tenant_id}</td>
      <td className={cn(CELL, "font-mono text-xs")}>{row.flow_key} · {row.step_id}</td>
      <td className={cn(CELL, "font-mono text-xs")}>{row.run_id}</td>
      <td className={CELL}>{row.on_behalf_of ?? "—"}</td>
      <td className={CELL}>{sourceLabel(row.source)}</td>
    </tr>
  );
}

export function AutoApprovalLogPanel() {
  const tabStripRef = useTabStrip();
  const [kind, setKind] = useState<AutoApprovalLogKind>("changes");
  const [filters, setFilters] = useState<AutoApprovalLogFilters>({});
  const catalogQ = useQuery({ queryKey: AUTO_APPROVAL_STEPS_KEY, queryFn: () => adminAutoApprovalApi.steps() });
  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const logQ = useInfiniteQuery({
    queryKey: ["admin", "auto-approval", "log", kind, filters] as const,
    queryFn: ({ pageParam }) => adminAutoApprovalApi.log(kind, filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor : null),
  });
  const flows = (catalogQ.data?.workers ?? []).flatMap((w) => w.flows);
  const set = (key: keyof AutoApprovalLogFilters, value: string) =>
    setFilters((cur) => ({ ...cur, [key]: value || undefined }));
  const items = (logQ.data?.pages ?? []).flatMap((p) => p.items);

  return (
    <section className="flex flex-col gap-4">
      <div ref={tabStripRef} role="tablist" aria-label={t(M.tabs)} className={`flex gap-1 ${TAB_STRIP_CLASS}`}>
        {TABS.map((tab) => (
          <button key={tab.id} type="button" role="tab" id={`aa-log-tab-${tab.id}`}
            aria-selected={kind === tab.id} aria-controls="aa-log-panel" onClick={() => setKind(tab.id)}
            className={cn(
              "shrink-0 rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              kind === tab.id ? "bg-gradient-ai text-on-ai" : "bg-card-2 text-muted hover:text-ink",
            )}>
            {t(tab.message)}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(M.filterFlow)} id="aa-log-flow">
          <SelectInput id="aa-log-flow" value={filters.flow_key ?? ""} onChange={(e) => set("flow_key", e.target.value)}>
            <option value="">{t(M.all)}</option>
            {flows.map((f) => <option key={f.flow_key} value={f.flow_key}>{f.name}</option>)}
          </SelectInput>
        </Field>
        <Field label={t(M.filterTenant)} id="aa-log-tenant">
          <SelectInput id="aa-log-tenant" value={filters.tenant_id ?? ""} onChange={(e) => set("tenant_id", e.target.value)}>
            <option value="">{t(M.all)}</option>
            {(tenantsQ.data ?? []).map((tn) => (
              <option key={tn.slug} value={tn.slug}>{tn.sub_label || tn.display_name || tn.slug}</option>
            ))}
          </SelectInput>
        </Field>
        <Field label={t(M.filterFrom)} id="aa-log-from">
          <input id="aa-log-from" type="date" value={filters.date_from ?? ""}
            onChange={(e) => set("date_from", e.target.value)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
        </Field>
        <Field label={t(M.filterTo)} id="aa-log-to">
          <input id="aa-log-to" type="date" value={filters.date_to ?? ""}
            onChange={(e) => set("date_to", e.target.value)}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent" />
        </Field>
      </div>
      <div role="tabpanel" id="aa-log-panel" aria-labelledby={`aa-log-tab-${kind}`} className="flex flex-col gap-3">
        {logQ.isLoading ? (
          <Spinner label={t(M.loading)} />
        ) : logQ.error ? (
          <ErrorNote message={t(M.loadError)} />
        ) : items.length === 0 ? (
          <EmptyState title={t(M.emptyTitle)} />
        ) : kind === "changes" ? (
          <AdminTable caption={t(M.changesCaption)} columns={[t(M.colAt), t(M.colTenant), t(M.colStep), t(M.colBy),
            t(M.colEvent), t(M.colMode), t(M.colReason)]}>
            {(items as AutoApprovalChange[]).map((row, i) => <ChangeRow key={`${row.at}-${i}`} row={row} />)}
          </AdminTable>
        ) : (
          <AdminTable caption={t(M.decisionsCaption)} columns={[t(M.colAt), t(M.colTenant), t(M.colStep), t(M.colRun),
            t(M.colOnBehalf), t(M.colSource)]}>
            {(items as AutoApprovalDecision[]).map((row) => <DecisionRow key={row.approval_id} row={row} />)}
          </AdminTable>
        )}
        {logQ.hasNextPage && (
          <Button variant="ghost" className="self-start" disabled={logQ.isFetchingNextPage}
            onClick={() => logQ.fetchNextPage()}>
            {t(M.more)}
          </Button>
        )}
      </div>
    </section>
  );
}
