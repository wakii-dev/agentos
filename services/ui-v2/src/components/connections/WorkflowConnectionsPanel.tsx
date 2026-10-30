/**
 * Tab "Kết nối" của từng lượt dùng kỹ năng trong một quy trình (spec mcp-enabler R-7 · T-7).
 *
 * Mỗi bước gọi hệ thống bằng kết nối của chủ sở hữu hiện một dòng: trạng thái (✓ / thiếu /
 * hết hạn, câu báo đúng kỹ năng + hệ thống do server viết) và một khối "Kết nối" mở/đóng để
 * gắn một kết nối của chủ sở hữu (cùng hệ thống) hoặc gỡ. Mỗi bước một bản ghi gắn riêng —
 * hai bước dùng chung một kỹ năng vẫn gắn riêng.
 *
 * Chỉ chủ sở hữu / quản trị thấy (server trả 404 cho người khác ⇒ không hiện gì). Quy trình
 * không có bước nào cần kết nối cá nhân ⇒ không hiện gì.
 *
 * `tenant` (X1): bản ở đơn vị khác của một nhân viên số dùng chung HO — mở từ khối kết nối
 * của nhân viên số; mọi lệnh gửi kèm đơn vị đó.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Card, ErrorNote, Field } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import {
  connectionErrorMessage, credentialKeys, mcpCredentialsApi, servesServer, usageStatusChip,
  type McpCredential, type SkillUsage,
} from "@/lib/mcpCredentialsApi";

function UsageRow({ workflowId, usage, candidates, tenant }: {
  workflowId: string; usage: SkillUsage; candidates: McpCredential[]; tenant?: string;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const options = candidates.filter((c) => servesServer(c, usage));
  const [choice, setChoice] = useState(usage.credential_id ?? options[0]?.id ?? "");
  const chip = usageStatusChip(usage.status);
  const label = usage.skill_id ?? usage.usage_id;
  const panelId = `conn-${workflowId}-${usage.usage_id}-${usage.server_key}`;
  const done = () => qc.invalidateQueries({ queryKey: credentialKeys.all });
  const bind = useMutation({
    mutationFn: () => mcpCredentialsApi.bind(workflowId, usage.usage_id, usage.server_key, choice, tenant),
    onSuccess: done,
  });
  const unbind = useMutation({
    mutationFn: () => mcpCredentialsApi.unbind(workflowId, usage.usage_id, usage.server_key, tenant),
    onSuccess: done,
  });
  const error = bind.error ?? unbind.error;
  return (
    <li className="border-t border-line-soft py-3 first:border-t-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-ink">{label}</span>
        <span className="text-xs text-muted">· bước <span className="font-mono">{usage.usage_id}</span> · {usage.server_name}</span>
        <Badge className={chip.cls}>{chip.text}</Badge>
        <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={panelId}
          className="ml-auto rounded-xl px-3 py-1.5 text-sm font-semibold text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {open ? "Đóng" : "Kết nối"}
        </button>
      </div>
      {usage.message && <p className="mt-1 text-sm text-status-err">{usage.message}</p>}
      {open && (
        <div id={panelId} className="mt-3 flex flex-wrap items-end gap-3">
          {options.length === 0 ? (
            <p className="text-sm text-muted">
              Chủ sở hữu chưa có kết nối {usage.server_name} còn hiệu lực — <Link to="/my-connections" className="text-accent hover:underline">đăng ký ở Kết nối của tôi</Link>.
            </p>
          ) : (
            <>
              <Field label={`Kết nối cho bước ${usage.usage_id}`} id={`${panelId}-select`}>
                <SelectInput id={`${panelId}-select`} value={choice} onChange={(e) => setChoice(e.target.value)}>
                  {options.map((c) => <option key={c.id} value={c.id}>{c.label || c.server_key}</option>)}
                </SelectInput>
              </Field>
              <Button onClick={() => bind.mutate()} disabled={!choice || bind.isPending}>
                {bind.isPending ? "Đang gắn…" : "Gắn kết nối"}
              </Button>
            </>
          )}
          {usage.credential_id && (
            <Button variant="ghost" onClick={() => unbind.mutate()} disabled={unbind.isPending}>Gỡ kết nối</Button>
          )}
          {error && <div className="w-full"><ErrorNote message={connectionErrorMessage(error, "Không cập nhật được kết nối.")} /></div>}
        </div>
      )}
    </li>
  );
}

export function WorkflowConnectionsPanel({ workflowId, tenant }: { workflowId: string; tenant?: string }) {
  const q = useQuery({
    queryKey: credentialKeys.workflow(workflowId, tenant),
    queryFn: () => mcpCredentialsApi.workflow(workflowId, tenant),
    enabled: workflowId !== "",
    retry: false,
  });
  if (!q.data || q.data.usages.length === 0) return null;
  const data = q.data;
  return (
    <Card className="mb-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 className="font-semibold text-ink">Kết nối hệ thống của từng bước</h2>
        <Badge className={data.ready ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
          {data.ready ? "Sẵn sàng" : "Chưa sẵn sàng"}
        </Badge>
      </div>
      <p className="mb-2 text-sm text-muted">
        Các bước dưới đây gọi hệ thống bằng kết nối cá nhân của chủ sở hữu. Thiếu kết nối thì quy trình không phát hành và không chạy.
      </p>
      <ul>
        {data.usages.map((u) => (
          <UsageRow key={`${u.usage_id}-${u.server_key}-${u.credential_id ?? ""}`} workflowId={workflowId}
            usage={u} candidates={data.candidates ?? []} tenant={tenant} />
        ))}
      </ul>
    </Card>
  );
}
