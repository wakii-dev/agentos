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

function readyBadge(ready: boolean) {
  return (
    <Badge className={ready ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
      {ready ? "✓ Đủ kết nối" : "Thiếu kết nối"}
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
        <span className="text-muted">Kết nối hệ thống:</span>{readyBadge(q.data.ready)}
        {!q.data.ready && (
          <Link to={`/workflows/${encodeURIComponent(workflowId)}/detail`} className="text-accent hover:underline">Gắn kết nối</Link>
        )}
      </div>
      {messages.map((m) => <p key={m} className="text-sm text-status-err">{m}</p>)}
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
      setSaved(`Đã gắn cho ${r.bound ?? 0} bước gọi ${server.display_name}.`);
      qc.invalidateQueries({ queryKey: credentialKeys.all });
    },
  });
  const id = `bulk-${workerId}-${server.server_key}`;
  if (mine.isSuccess && options.length === 0) {
    return (
      <p className="text-sm text-muted">
        Bạn chưa có kết nối {server.display_name} còn hiệu lực — <Link to="/my-connections" className="text-accent hover:underline">đăng ký ở Kết nối của tôi</Link>.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <Field label={`Kết nối ${server.display_name} cho mọi bước`} id={id}>
          <SelectInput id={id} value={selected} onChange={(e) => setChoice(e.target.value)}>
            {options.map((c) => <option key={c.id} value={c.id}>{c.label || c.server_key}</option>)}
          </SelectInput>
        </Field>
        <Button onClick={() => bind.mutate()} disabled={!selected || bind.isPending}>
          {bind.isPending ? "Đang gắn…" : "Gắn cho mọi bước"}
        </Button>
      </div>
      <SavedNote message={saved} />
      {bind.isError && <ErrorNote message={connectionErrorMessage(bind.error, "Không gắn được kết nối.")} />}
    </div>
  );
}

function FlowRow({ flow, tenant }: { flow: WorkflowReadiness; tenant?: string }) {
  const [open, setOpen] = useState(false);
  const panelId = `flow-${flow.workflow_id}`;
  return (
    <li className="text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {tenant ? <span className="font-semibold text-ink">{flow.workflow_name}</span> : (
          <Link to={`/workflows/${encodeURIComponent(flow.workflow_id)}/detail`} className="font-semibold text-accent hover:underline">
            {flow.workflow_name}
          </Link>
        )}
        {readyBadge(flow.ready)}
        {tenant && (
          <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={panelId}
            className="rounded-xl px-3 py-1 text-sm font-semibold text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            {open ? "Đóng" : "Gắn từng bước"}
          </button>
        )}
      </div>
      {missingMessages(flow).map((m) => <p key={m} className="text-status-err">{m}</p>)}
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
  if (q.isError) return <ErrorNote message={connectionErrorMessage(q.error, `Không tải được kết nối của đơn vị ${tenant}.`)} />;
  if (!q.data) return null;
  if (q.data.workflows.length === 0) return <p className="text-sm text-muted">Bản này không có bước nào cần kết nối cá nhân.</p>;
  return <InstanceBody data={q.data} tenant={tenant} />;
}

function TenantSection({ tenant, ready, children }: { tenant: string; ready?: boolean; children: ReactNode }) {
  return (
    <section aria-label={`Đơn vị ${tenant}`} className="rounded-2xl border border-line-soft p-4">
      <h3 className="mb-3 flex flex-wrap items-center gap-2 font-semibold text-ink">
        Đơn vị <span className="font-mono">{tenant}</span>{ready !== undefined && readyBadge(ready)}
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
        <h2 className="font-semibold text-ink">Kết nối hệ thống</h2>{readyBadge(data.ready)}
      </div>
      {others.length === 0 ? <InstanceBody data={data} /> : (
        <div className="flex flex-col gap-4">
          <p className="text-sm text-muted">
            Nhân viên số dùng chung cho nhiều đơn vị: mỗi đơn vị có kết nối và bản ghi gắn riêng. Dùng mã riêng nếu hệ thống của các đơn vị khác nhau, hoặc đăng ký cùng mã ở Kết nối của tôi nếu dùng chung một hệ thống.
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
