/**
 * Bảng **Địa chỉ hệ thống theo môi trường** (quyết định B 2026-10-25), dưới "Kết nối hệ thống".
 *
 * Mỗi hệ thống một dòng × 3 môi trường (CI / UAT / Production): URL hoặc "dùng chung URL của
 * …", trạng thái (chưa đủ / đã khai / đã xác minh), sửa và xác minh có lý do (ghi kiểm toán).
 * Cột cuối nói hệ thống đang gọi URL nào ở môi trường của CHÍNH bản triển khai này — thiếu
 * cấu hình môi trường thì báo lỗi, không đoán (không bao giờ mặc định production).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  ENDPOINT_STATUS_LABEL, ENV_LABEL, MCP_ENDPOINTS_KEY, UNRESOLVED_LABEL, mcpEndpointsApi,
  type McpEndpointList, type McpEndpointRow, type McpEndpointServer, type McpEnvironment,
} from "@/lib/mcpEndpointsApi";
import { McpEndpointForm } from "./McpEndpointForm";
import { ReasonField, reasonOk } from "./mcpShared";

type Editing = { serverKey: string; env: McpEnvironment; mode: "edit" | "verify" } | null;

function EnvCell({ row, onEdit, onVerify, label }: {
  row: McpEndpointRow | null; onEdit: () => void; onVerify: () => void; label: string;
}) {
  const status = row ? ENDPOINT_STATUS_LABEL[row.status] : null;
  return (
    <div className="flex flex-col gap-1">
      {status ? <Badge className={status.cls}>{status.text}</Badge> : <span className="text-xs text-muted">Chưa khai</span>}
      {row?.cross_env_of && (
        <span className="text-xs text-muted">Dùng chung URL của {ENV_LABEL[row.cross_env_of]}</span>
      )}
      {row?.base_url && <span className="break-all text-xs text-ink">{row.base_url}</span>}
      <div className="flex gap-2">
        <Button variant="ghost" onClick={onEdit} aria-label={`Sửa ${label}`}>Sửa</Button>
        {row?.status === "ready" && (
          <Button variant="ghost" onClick={onVerify} aria-label={`Xác minh ${label}`}>Xác minh</Button>
        )}
      </div>
    </div>
  );
}

function VerifyForm({ serverKey, env, onDone, onCancel }: {
  serverKey: string; env: McpEnvironment; onDone: (m: string) => void; onCancel: () => void;
}) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const verify = useMutation({
    mutationFn: () => mcpEndpointsApi.verify(serverKey, env, reason.trim()),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: MCP_ENDPOINTS_KEY });
      onDone(`Đã xác minh ${serverKey} ở ${ENV_LABEL[env]}.`);
    },
  });
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted">
        Chỉ xác minh khi checklist chuyển sang hệ thống thật đã đạt ở môi trường này
        (kiểm tra hợp đồng, golden, độ trễ, chủ hệ thống xác nhận).
      </p>
      <ReasonField id={`mcp-ep-verify-${serverKey}-${env}`} value={reason} onChange={setReason} />
      {verify.isError && <ErrorNote message={adminErrorMessage(verify.error, "Không xác minh được.")} />}
      <div className="flex gap-2">
        <Button disabled={!reasonOk(reason) || verify.isPending} onClick={() => verify.mutate()}>Xác nhận xác minh</Button>
        <Button variant="ghost" onClick={onCancel}>Huỷ</Button>
      </div>
    </div>
  );
}

function ActiveCell({ srv, data }: { srv: McpEndpointServer; data: McpEndpointList }) {
  if (!data.active_environment) return <span className="text-xs text-status-err">Chưa cấu hình môi trường</span>;
  if (!srv.active) {
    return <span className="text-xs text-muted">Chưa có — {UNRESOLVED_LABEL[srv.unresolved] ?? "chưa khai môi trường này"}</span>;
  }
  return (
    <div className="flex flex-col gap-1 text-xs">
      <span className="break-all text-ink">{srv.active.base_url}</span>
      {srv.active.cross_env && (
        <Badge className="bg-status-warn-bg text-status-warn">Gọi chéo sang {ENV_LABEL[srv.active.source_environment]}</Badge>
      )}
    </div>
  );
}

export function McpEndpointsPanel() {
  const [editing, setEditing] = useState<Editing>(null);
  const [saved, setSaved] = useState("");
  const listQ = useQuery({ queryKey: MCP_ENDPOINTS_KEY, queryFn: () => mcpEndpointsApi.list() });
  const data = listQ.data;
  const done = (m: string) => { setEditing(null); setSaved(m); };
  const envs = data?.environments ?? [];
  const current = editing && data?.servers.find((s) => s.server_key === editing.serverKey);

  return (
    <section className="flex flex-col gap-4" aria-labelledby="mcp-endpoints-heading">
      <h2 id="mcp-endpoints-heading" className="text-base font-semibold text-ink">Địa chỉ hệ thống theo môi trường</h2>
      <p className="text-sm text-muted">
        Mỗi hệ thống công ty có địa chỉ riêng ở CI, UAT và Production. Bản triển khai này đang ở môi trường{" "}
        <strong className="text-ink">{data?.active_environment ? ENV_LABEL[data.active_environment] : "—"}</strong>{" "}
        nên gọi địa chỉ của môi trường đó; hệ thống thiếu môi trường thì khai "dùng chung URL" của môi trường khác.
      </p>
      {data?.active_environment_error && <ErrorNote message={`Thiếu cấu hình môi trường: ${data.active_environment_error}`} />}
      <SavedNote message={saved} />
      {listQ.isLoading && <Spinner label="Đang tải địa chỉ…" />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, "Không tải được địa chỉ theo môi trường.")} />}
      {data && data.servers.length === 0 && <EmptyState title="Chưa có hệ thống nào được đăng ký" />}
      {editing && current && (
        <div className="rounded-2xl border border-line p-4">
          <h3 className="mb-3 text-sm font-semibold text-ink">{editing.serverKey} · {ENV_LABEL[editing.env]}</h3>
          {editing.mode === "edit" ? (
            <McpEndpointForm key={`${editing.serverKey}-${editing.env}`} serverKey={editing.serverKey} env={editing.env}
              row={current.environments[editing.env]} environments={envs} authMethods={data?.auth_methods ?? []}
              onDone={done} onCancel={() => setEditing(null)} />
          ) : (
            <VerifyForm serverKey={editing.serverKey} env={editing.env} onDone={done} onCancel={() => setEditing(null)} />
          )}
        </div>
      )}
      {data && data.servers.length > 0 && (
        <AdminTable caption="Địa chỉ hệ thống theo môi trường" minWidth="64rem"
          columns={["Hệ thống", ...envs.map((e) => ENV_LABEL[e]), "Đang gọi"]}>
          {data.servers.map((srv) => (
            <tr key={srv.server_key} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 font-medium text-ink">{srv.server_key}</td>
              {envs.map((e) => (
                <td key={e} className="px-4 py-3">
                  <EnvCell row={srv.environments[e]} label={`${srv.server_key} ở ${ENV_LABEL[e]}`}
                    onEdit={() => { setSaved(""); setEditing({ serverKey: srv.server_key, env: e, mode: "edit" }); }}
                    onVerify={() => { setSaved(""); setEditing({ serverKey: srv.server_key, env: e, mode: "verify" }); }} />
                </td>
              ))}
              <td className="px-4 py-3"><ActiveCell srv={srv} data={data} /></td>
            </tr>
          ))}
        </AdminTable>
      )}
    </section>
  );
}
