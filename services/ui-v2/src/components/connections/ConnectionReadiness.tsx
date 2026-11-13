/**
 * Trạng thái kết nối (spec mcp-enabler R-7): tóm tắt trên trang chạy quy trình
 * (`WorkflowReadinessNote`) và khối trên trang nhân viên số (`WorkerConnectionsPanel`,
 * gồm thao tác "gắn kết nối này cho mọi bước gọi hệ thống X" — server vẫn ghi từng bước).
 *
 * Server trả 404 cho người không phải chủ / quản trị ⇒ không hiện gì; không có bước
 * nào cần kết nối cá nhân ⇒ không hiện gì.
 *
 * Nhân viên số dùng chung HO (X1): server trả `instances` (mỗi đơn vị một bản). Khi có hơn
 * một bản, khối hiện từng đơn vị riêng — kết nối, gắn cho mọi bước, và gắn từng bước của bản
 * ở đơn vị khác — vì kết nối và bản ghi gắn luôn thuộc đúng một đơn vị.
 */
import { useState, type ReactNode } from "react";
import { WorkflowConnectionsPanel } from "./WorkflowConnectionsPanel";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote, Field } from "@/components/ui";
import { SavedNote, SelectInput } from "@/components/admin/adminUi";
import {
  connectionErrorMessage, credentialKeys, mcpCredentialsApi, servesServer, type OwnerSecretServer,
  type WorkerReadiness, type WorkflowReadiness,
} from "@/lib/mcpCredentialsApi";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { workflowDisplayName } from "@/lib/workflowName";

const MSG = defineMessages({
  ready: { id: "work.connections.readiness.ready", defaultMessage: "✓ Đủ kết nối", description: "Badge: mọi bước đã có kết nối" },
  missing: { id: "work.connections.readiness.missing", defaultMessage: "Thiếu kết nối", description: "Badge: còn bước thiếu kết nối" },
  systemConnections: { id: "work.connections.readiness.system-connections", defaultMessage: "Kết nối hệ thống:", description: "Nhãn trước badge trạng thái kết nối trên trang chạy quy trình" },
  bindLink: { id: "work.connections.readiness.bind-link", defaultMessage: "Gắn kết nối", description: "Liên kết tới trang chi tiết quy trình để gắn kết nối" },
  bulkSaved: { id: "work.connections.readiness.bulk-saved", defaultMessage: "Đã gắn cho {count} bước gọi {system}.", description: "Sau khi gắn kết nối cho mọi bước; {count} số bước, {system} tên hệ thống" },
  noActive: { id: "work.connections.readiness.no-active", defaultMessage: "Bạn chưa có kết nối {system} còn hiệu lực — <link>đăng ký ở Kết nối của tôi</link>.", description: "Khi chưa có kết nối hiệu lực; {system} tên hệ thống; <link> trỏ tới trang Kết nối của tôi" },
  bulkLabel: { id: "work.connections.readiness.bulk-label", defaultMessage: "Kết nối {system} cho mọi bước", description: "Nhãn ô chọn kết nối áp cho mọi bước; {system} tên hệ thống" },
  binding: { id: "work.connections.readiness.binding", defaultMessage: "Đang gắn…", description: "Nút gắn khi đang chạy" },
  bindAll: { id: "work.connections.readiness.bind-all", defaultMessage: "Gắn cho mọi bước", description: "Nút gắn kết nối cho mọi bước gọi hệ thống" },
  bindError: { id: "work.connections.readiness.bind-error", defaultMessage: "Không gắn được kết nối.", description: "Lỗi khi gắn kết nối" },
  close: { id: "work.connections.readiness.close", defaultMessage: "Đóng", description: "Nút đóng phần gắn từng bước" },
  perStep: { id: "work.connections.readiness.per-step", defaultMessage: "Gắn từng bước", description: "Nút mở phần gắn kết nối từng bước" },
  instanceError: { id: "work.connections.readiness.instance-error", defaultMessage: "Không tải được kết nối của pháp nhân {unit}.", description: "Lỗi tải kết nối của một pháp nhân; {unit} mã pháp nhân" },
  instanceEmpty: { id: "work.connections.readiness.instance-empty", defaultMessage: "Bản này không có bước nào cần kết nối cá nhân.", description: "Bản nhân viên số ở đơn vị khác không có bước cần kết nối" },
  unitAria: { id: "work.connections.readiness.unit-aria", defaultMessage: "Pháp nhân {unit}", description: "aria-label khối của một pháp nhân; {unit} mã pháp nhân" },
  unitHeading: { id: "work.connections.readiness.unit-heading", defaultMessage: "Pháp nhân <code>{unit}</code>", description: "Tiêu đề khối một pháp nhân; <code> bọc mã pháp nhân (font mono)" },
  title: { id: "work.connections.readiness.title", defaultMessage: "Kết nối hệ thống", description: "Tiêu đề khối kết nối trên trang nhân viên số" },
  sharedNote: { id: "work.connections.readiness.shared-note", defaultMessage: "Nhân viên số dùng chung cho nhiều pháp nhân: mỗi pháp nhân có kết nối và bản ghi gắn riêng. Dùng mã riêng nếu hệ thống của các pháp nhân khác nhau, hoặc đăng ký cùng mã ở Kết nối của tôi nếu dùng chung một hệ thống.", description: "Giải thích nhân viên số dùng chung nhiều pháp nhân" },
});

function readyBadge(ready: boolean) {
  return (
    <Badge className={ready ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
      {t(ready ? MSG.ready : MSG.missing)}
    </Badge>
  );
}

function missingMessages(flow: WorkflowReadiness): string[] {
  return flow.usages.filter((u) => u.status !== "ready" && u.message).map((u) => u.message as string);
}

export function WorkflowReadinessNote({ workflowId }: { workflowId: string }) {
  const q = useQuery({
    queryKey: credentialKeys.workflow(workflowId),
    queryFn: () => mcpCredentialsApi.workflow(workflowId),
    enabled: workflowId !== "",
    retry: false,
  });
  if (!q.data || q.data.usages.length === 0) return null;
  const messages = missingMessages(q.data);
  return (
    <div className="mb-3 flex flex-col gap-1" role="status">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted">{t(MSG.systemConnections)}</span>{readyBadge(q.data.ready)}
        {!q.data.ready && (
          <Link to={`/workflows/${encodeURIComponent(workflowId)}/detail`} className="text-accent hover:underline">{t(MSG.bindLink)}</Link>
        )}
      </div>
      {messages.map((m) => <p key={m} className="text-sm text-status-err" data-i18n="user-content">{m}</p>)}
    </div>
  );
}

function ServerBulkBind({ workerId, server, tenant }: {
  workerId: string; server: OwnerSecretServer; tenant?: string;
}) {
  const qc = useQueryClient();
  const mine = useQuery({ queryKey: credentialKeys.mine(tenant), queryFn: () => mcpCredentialsApi.listMine(tenant) });
  const options = (mine.data?.items ?? []).filter((c) => c.status === "active" && servesServer(c, server));
  const [choice, setChoice] = useState("");
  const selected = choice || options[0]?.id || "";
  const [saved, setSaved] = useState("");
  const bind = useMutation({
    mutationFn: () => mcpCredentialsApi.bindWorkerServer(workerId, server.server_key, selected, tenant),
    onSuccess: (r) => {
      setSaved(t(MSG.bulkSaved, { count: r.bound ?? 0, system: server.display_name }));
      qc.invalidateQueries({ queryKey: credentialKeys.all });
    },
  });
  const id = `bulk-${workerId}-${server.server_key}`;
  if (mine.isSuccess && options.length === 0) {
    return (
      <p className="text-sm text-muted">
        {tNode(MSG.noActive, {
          system: server.display_name,
          link: (chunks) => <Link to="/my-connections" className="text-accent hover:underline">{chunks}</Link>,
        })}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(MSG.bulkLabel, { system: server.display_name })} id={id}>
          <SelectInput id={id} value={selected} onChange={(e) => setChoice(e.target.value)}>
            {options.map((c) => <option key={c.id} value={c.id}>{c.label || c.server_key}</option>)}
          </SelectInput>
        </Field>
        <Button onClick={() => bind.mutate()} disabled={!selected || bind.isPending}>
          {bind.isPending ? t(MSG.binding) : t(MSG.bindAll)}
        </Button>
      </div>
      <SavedNote message={saved} />
      {bind.isError && <ErrorNote message={connectionErrorMessage(bind.error, t(MSG.bindError))} />}
    </div>
  );
}

function FlowRow({ flow, tenant }: { flow: WorkflowReadiness; tenant?: string }) {
  const [open, setOpen] = useState(false);
  const panelId = `flow-${flow.workflow_id}`;
  return (
    <li className="text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {tenant ? <span className="font-semibold text-ink" data-i18n="user-content">{workflowDisplayName(flow.workflow_name, flow.workflow_id).text}</span> : (
          <Link to={`/workflows/${encodeURIComponent(flow.workflow_id)}/detail`} className="font-semibold text-accent hover:underline" data-i18n="user-content">
            {workflowDisplayName(flow.workflow_name, flow.workflow_id).text}
          </Link>
        )}
        {readyBadge(flow.ready)}
        {tenant && (
          <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={panelId}
            className="rounded-xl px-3 py-1 text-sm font-semibold text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            {t(open ? MSG.close : MSG.perStep)}
          </button>
        )}
      </div>
      {missingMessages(flow).map((m) => <p key={m} className="text-status-err" data-i18n="user-content">{m}</p>)}
      {tenant && open && <div id={panelId} className="mt-2"><WorkflowConnectionsPanel workflowId={flow.workflow_id} tenant={tenant} /></div>}
    </li>
  );
}

/** Nội dung kết nối của MỘT bản nhân viên số. `tenant` chỉ có với bản ở đơn vị khác. */
function InstanceBody({ data, tenant }: { data: WorkerReadiness; tenant?: string }) {
  return (
    <div className="flex flex-col gap-4">
      {data.servers.map((s) => <ServerBulkBind key={s.server_key} workerId={data.worker_id} server={s} tenant={tenant} />)}
      <ul className="flex flex-col gap-2">
        {data.workflows.map((flow) => <FlowRow key={flow.workflow_id} flow={flow} tenant={tenant} />)}
      </ul>
    </div>
  );
}

function OtherInstance({ workerId, tenant }: { workerId: string; tenant: string }) {
  const q = useQuery({
    queryKey: credentialKeys.worker(workerId, tenant),
    queryFn: () => mcpCredentialsApi.worker(workerId, tenant),
    retry: false,
  });
  if (q.isError) return <ErrorNote message={connectionErrorMessage(q.error, t(MSG.instanceError, { unit: tenant }))} />;
  if (!q.data) return null;
  if (q.data.workflows.length === 0) return <p className="text-sm text-muted">{t(MSG.instanceEmpty)}</p>;
  return <InstanceBody data={q.data} tenant={tenant} />;
}

function TenantSection({ tenant, ready, children }: { tenant: string; ready?: boolean; children: ReactNode }) {
  return (
    <section aria-label={t(MSG.unitAria, { unit: tenant })} className="rounded-2xl border border-line-soft p-4">
      <h3 className="mb-3 flex flex-wrap items-center gap-2 font-semibold text-ink">
        {tNode(MSG.unitHeading, { unit: tenant, code: (chunks) => <span className="font-mono">{chunks}</span> })}{ready !== undefined && readyBadge(ready)}
      </h3>
      {children}
    </section>
  );
}

export function WorkerConnectionsPanel({ workerId }: { workerId: string }) {
  const q = useQuery({
    queryKey: credentialKeys.worker(workerId),
    queryFn: () => mcpCredentialsApi.worker(workerId),
    enabled: workerId !== "",
    retry: false,
  });
  if (!q.data) return null;
  const data = q.data;
  const others = (data.instances ?? []).filter((i) => i.tenant_id !== data.tenant_id);
  if (data.workflows.length === 0 && others.length === 0) return null;
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="font-semibold text-ink">{t(MSG.title)}</h2>{readyBadge(data.ready)}
      </div>
      {others.length === 0 ? <InstanceBody data={data} /> : (
        <div className="flex flex-col gap-4">
          <p className="text-sm text-muted">
            {t(MSG.sharedNote)}
          </p>
          <TenantSection tenant={data.tenant_id} ready={data.ready}><InstanceBody data={data} /></TenantSection>
          {others.map((i) => (
            <TenantSection key={i.tenant_id} tenant={i.tenant_id}>
              <OtherInstance workerId={i.worker_id} tenant={i.tenant_id} />
            </TenantSection>
          ))}
        </div>
      )}
    </Card>
  );
}
