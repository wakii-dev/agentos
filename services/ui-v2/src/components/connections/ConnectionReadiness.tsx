/**
 * Trạng thái kết nối (spec mcp-enabler R-7): tóm tắt trên trang chạy quy trình
 * (`WorkflowReadinessNote`) và khối trên trang nhân viên số (`WorkerConnectionsPanel`,
 * gồm thao tác "gắn kết nối này cho mọi bước gọi hệ thống X" — server vẫn ghi từng bước).
 *
 * Server trả 404 cho người không phải chủ / quản trị ⇒ không hiện gì; không có bước
 * nào cần kết nối cá nhân ⇒ không hiện gì.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote, Field } from "@/components/ui";
import { SavedNote, SelectInput } from "@/components/admin/adminUi";
import {
  connectionErrorMessage, credentialKeys, mcpCredentialsApi, type OwnerSecretServer,
  type WorkflowReadiness,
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

function ServerBulkBind({ workerId, server }: { workerId: string; server: OwnerSecretServer }) {
  const qc = useQueryClient();
  const mine = useQuery({ queryKey: credentialKeys.mine, queryFn: () => mcpCredentialsApi.listMine() });
  const options = (mine.data?.items ?? []).filter((c) => c.status === "active" && c.server_key === server.server_key);
  const [choice, setChoice] = useState("");
  const selected = choice || options[0]?.id || "";
  const [saved, setSaved] = useState("");
  const bind = useMutation({
    mutationFn: () => mcpCredentialsApi.bindWorkerServer(workerId, server.server_key, selected),
    onSuccess: (r) => {
      setSaved(`Đã gắn cho ${r.bound ?? 0} bước gọi ${server.display_name}.`);
      qc.invalidateQueries({ queryKey: credentialKeys.all });
    },
  });
  const id = `bulk-${server.server_key}`;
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

export function WorkerConnectionsPanel({ workerId }: { workerId: string }) {
  const q = useQuery({
    queryKey: credentialKeys.worker(workerId),
    queryFn: () => mcpCredentialsApi.worker(workerId),
    enabled: workerId !== "",
    retry: false,
  });
  if (!q.data || q.data.workflows.length === 0) return null;
  const data = q.data;
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="font-semibold text-ink">Kết nối hệ thống</h2>{readyBadge(data.ready)}
      </div>
      <div className="flex flex-col gap-4">
        {data.servers.map((s) => <ServerBulkBind key={s.server_key} workerId={workerId} server={s} />)}
        <ul className="flex flex-col gap-2">
          {data.workflows.map((flow) => (
            <li key={flow.workflow_id} className="text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Link to={`/workflows/${encodeURIComponent(flow.workflow_id)}/detail`} className="font-semibold text-accent hover:underline">
                  {flow.workflow_name}
                </Link>
                {readyBadge(flow.ready)}
              </div>
              {missingMessages(flow).map((m) => <p key={m} className="text-status-err">{m}</p>)}
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}
