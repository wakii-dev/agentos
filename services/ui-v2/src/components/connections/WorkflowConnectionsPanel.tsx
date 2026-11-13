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
import { api } from "@/lib/api";
import { stepNameIndex, usageDisplayName } from "@/lib/mcpUsageLabels";
import { useShowRoleCodes } from "@/lib/roleLabels";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  systemMeta: { id: "work.connections.workflow.system-meta", defaultMessage: "· {system}", description: "Dòng phụ của một lượt dùng: tên hệ thống mà bước gọi" },
  codeMeta: { id: "work.connections.workflow.code-meta", defaultMessage: "bước <code>{step}</code> · công cụ <code>{tool}</code>", description: "Mã bước và mã công cụ (font mono qua <code>), chỉ hiện khi bật công tắc Hiện mã" },
  close: { id: "work.connections.workflow.close", defaultMessage: "Đóng", description: "Nút đóng khối gắn kết nối" },
  connect: { id: "work.connections.workflow.connect", defaultMessage: "Kết nối", description: "Nút mở khối gắn kết nối của một bước" },
  change: { id: "work.connections.workflow.change", defaultMessage: "Đổi kết nối", description: "Nút mở khối gắn kết nối của một bước ĐÃ có kết nối" },
  noActive: { id: "work.connections.workflow.no-active", defaultMessage: "Chủ sở hữu chưa có kết nối {system} còn hiệu lực — <link>đăng ký ở Kết nối của tôi</link>.", description: "Khi chủ sở hữu chưa có kết nối hiệu lực; {system} tên hệ thống; <link> tới trang Kết nối của tôi" },
  stepLabel: { id: "work.connections.workflow.step-label", defaultMessage: "Kết nối cho bước {step}", description: "Nhãn ô chọn kết nối cho một bước; {step} mã bước" },
  binding: { id: "work.connections.workflow.binding", defaultMessage: "Đang gắn…", description: "Nút gắn khi đang chạy" },
  bind: { id: "work.connections.workflow.bind", defaultMessage: "Gắn kết nối", description: "Nút gắn kết nối cho bước" },
  unbind: { id: "work.connections.workflow.unbind", defaultMessage: "Gỡ kết nối", description: "Nút gỡ kết nối khỏi bước" },
  error: { id: "work.connections.workflow.error", defaultMessage: "Không cập nhật được kết nối.", description: "Lỗi khi gắn/gỡ kết nối" },
  title: { id: "work.connections.workflow.title", defaultMessage: "Kết nối hệ thống của từng bước", description: "Tiêu đề khối kết nối từng bước của quy trình" },
  ready: { id: "work.connections.workflow.ready", defaultMessage: "Sẵn sàng", description: "Badge: mọi bước đã có kết nối" },
  notReady: { id: "work.connections.workflow.not-ready", defaultMessage: "Chưa sẵn sàng", description: "Badge: còn bước thiếu kết nối" },
  intro: { id: "work.connections.workflow.intro", defaultMessage: "Các bước dưới đây gọi hệ thống bằng kết nối cá nhân của chủ sở hữu. Thiếu kết nối thì quy trình không phát hành và không chạy.", description: "Giải thích khối kết nối từng bước" },
});

function UsageRow({ workflowId, usage, candidates, tenant, stepNames }: {
  workflowId: string; usage: SkillUsage; candidates: McpCredential[]; tenant?: string;
  stepNames?: ReadonlyMap<string, string>;
}) {
  const [showCodes] = useShowRoleCodes();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const options = candidates.filter((c) => servesServer(c, usage));
  const [choice, setChoice] = useState(usage.credential_id ?? options[0]?.id ?? "");
  const chip = usageStatusChip(usage.status);
  const label = usageDisplayName(usage, stepNames);
  const codes = [usage.usage_id, usage.skill_id].filter(Boolean).join(" · ");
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
        <span className="font-semibold text-ink" title={codes} data-i18n="user-content">{label}</span>
        <span className="text-xs text-muted">{t(MSG.systemMeta, { system: usage.server_name })}</span>
        {showCodes && (
          <span className="text-xs text-muted">
            {tNode(MSG.codeMeta, { step: usage.usage_id, tool: usage.skill_id ?? "—", code: (chunks) => <span className="font-mono">{chunks}</span> })}
          </span>
        )}
        <Badge className={chip.cls}>{chip.text}</Badge>
        <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={panelId}
          className="rounded-xl px-3 py-1.5 text-sm font-semibold text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
          {t(open ? MSG.close : usage.credential_id ? MSG.change : MSG.connect)}
        </button>
      </div>
      {usage.message && <p className="mt-1 text-sm text-status-err" data-i18n="user-content">{usage.message}</p>}
      {open && (
        <div id={panelId} className="mt-3 flex flex-wrap items-end gap-3">
          {options.length === 0 ? (
            <p className="text-sm text-muted">
              {tNode(MSG.noActive, {
                system: usage.server_name,
                link: (chunks) => <Link to="/my-connections" className="text-accent hover:underline">{chunks}</Link>,
              })}
            </p>
          ) : (
            <>
              <Field label={t(MSG.stepLabel, { step: usage.usage_id })} id={`${panelId}-select`}>
                <SelectInput id={`${panelId}-select`} value={choice} onChange={(e) => setChoice(e.target.value)}>
                  {options.map((c) => <option key={c.id} value={c.id}>{c.label || c.server_key}</option>)}
                </SelectInput>
              </Field>
              <Button onClick={() => bind.mutate()} disabled={!choice || bind.isPending}>
                {bind.isPending ? t(MSG.binding) : t(MSG.bind)}
              </Button>
            </>
          )}
          {usage.credential_id && (
            <Button variant="ghost" onClick={() => unbind.mutate()} disabled={unbind.isPending}>{t(MSG.unbind)}</Button>
          )}
          {error && <div className="w-full"><ErrorNote message={connectionErrorMessage(error, t(MSG.error))} /></div>}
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
  // Tên bước từ định nghĩa quy trình (cùng cache `["workflow", id]` với trang chi tiết). Bản ở đơn vị
  // khác (`tenant`) không đọc được bằng id này ⇒ không tải, dòng lùi về mã công cụ đã làm đẹp.
  const wf = useQuery({
    queryKey: ["workflow", workflowId],
    queryFn: () => api.getWorkflow(workflowId),
    enabled: workflowId !== "" && !tenant && !!q.data && q.data.usages.length > 0,
    retry: false,
  });
  if (!q.data || q.data.usages.length === 0) return null;
  const data = q.data;
  const stepNames = stepNameIndex(wf.data?.steps);
  return (
    <Card className="mb-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 className="font-semibold text-ink">{t(MSG.title)}</h2>
        <Badge className={data.ready ? "bg-status-ok-bg text-status-ok" : "bg-status-err-bg text-status-err"}>
          {t(data.ready ? MSG.ready : MSG.notReady)}
        </Badge>
      </div>
      <p className="mb-2 text-sm text-muted">
        {t(MSG.intro)}
      </p>
      <ul>
        {data.usages.map((u) => (
          <UsageRow key={`${u.usage_id}-${u.server_key}-${u.credential_id ?? ""}`} workflowId={workflowId}
            usage={u} candidates={data.candidates ?? []} tenant={tenant} stepNames={stepNames} />
        ))}
      </ul>
    </Card>
  );
}
