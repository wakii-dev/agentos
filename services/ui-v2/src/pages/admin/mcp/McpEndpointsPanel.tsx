/**
 * Bảng **Địa chỉ hệ thống theo môi trường** (quyết định B 2026-10-25), dưới "Kết nối hệ thống".
 *
 * Mỗi hệ thống một dòng × 3 môi trường (CI / UAT / Production): URL hoặc "dùng chung URL của
 * …", trạng thái (chưa đủ / đã khai / đã xác minh), sửa và xác minh có lý do (ghi kiểm toán).
 * Cột cuối nói hệ thống đang gọi URL nào ở môi trường của CHÍNH bản triển khai này — thiếu
 * cấu hình môi trường thì báo lỗi, không đoán (không bao giờ mặc định production).
 */
import { defineMessages, t, tNode } from "@/lib/i18n";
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

const MSG = defineMessages({
  notDeclared: { id: "admin.mcp.endpoints.not-declared", defaultMessage: "Chưa khai", description: "Ô môi trường chưa khai địa chỉ" },
  sharedUrl: { id: "admin.mcp.endpoints.shared-url", defaultMessage: "Dùng chung URL của {env}", description: "Ô môi trường mượn URL; {env} = môi trường được mượn" },
  editAria: { id: "admin.mcp.endpoints.edit-aria", defaultMessage: "Sửa {label}", description: "aria-label nút sửa; {label} = hệ thống ở môi trường" },
  edit: { id: "admin.mcp.endpoints.edit", defaultMessage: "Sửa", description: "Nút sửa địa chỉ" },
  verifyAria: { id: "admin.mcp.endpoints.verify-aria", defaultMessage: "Xác minh {label}", description: "aria-label nút xác minh; {label} = hệ thống ở môi trường" },
  verify: { id: "admin.mcp.endpoints.verify", defaultMessage: "Xác minh", description: "Nút xác minh địa chỉ" },
  verified: { id: "admin.mcp.endpoints.verified", defaultMessage: "Đã xác minh {server} ở {env}.", description: "Thông báo sau khi xác minh; {server} = mã hệ thống, {env} = môi trường" },
  verifyNote: { id: "admin.mcp.endpoints.verify-note", defaultMessage: "Chỉ xác minh khi checklist chuyển sang hệ thống thật đã đạt ở môi trường này (kiểm tra hợp đồng, golden, độ trễ, chủ hệ thống xác nhận).", description: "Hướng dẫn khi nào được xác minh địa chỉ (giữ nguyên xuống dòng)" },
  verifyError: { id: "admin.mcp.endpoints.verify-error", defaultMessage: "Không xác minh được.", description: "Lỗi chung khi xác minh thất bại" },
  confirmVerify: { id: "admin.mcp.endpoints.confirm-verify", defaultMessage: "Xác nhận xác minh", description: "Nút xác nhận xác minh" },
  cancel: { id: "admin.mcp.endpoints.cancel", defaultMessage: "Huỷ", description: "Nút huỷ xác minh" },
  noEnv: { id: "admin.mcp.endpoints.no-env", defaultMessage: "Chưa cấu hình môi trường", description: "Cột Đang gọi: bản triển khai chưa cấu hình môi trường" },
  noneYet: { id: "admin.mcp.endpoints.none-yet", defaultMessage: "Chưa có — {reason}", description: "Cột Đang gọi: chưa có địa chỉ; {reason} = lý do (chữ thường)" },
  crossCall: { id: "admin.mcp.endpoints.cross-call", defaultMessage: "Gọi chéo sang {env}", description: "Nhãn: đang gọi URL của môi trường khác; {env} = môi trường nguồn" },
  heading: { id: "admin.mcp.endpoints.heading", defaultMessage: "Địa chỉ hệ thống theo môi trường", description: "Tiêu đề khối địa chỉ theo môi trường" },
  intro: { id: "admin.mcp.endpoints.intro", defaultMessage: "Mỗi hệ thống công ty có địa chỉ riêng ở CI, UAT và Production. Bản triển khai này đang ở môi trường <b>{env}</b> nên gọi địa chỉ của môi trường đó; hệ thống thiếu môi trường thì khai \"dùng chung URL\" của môi trường khác.", description: "Giới thiệu khối địa chỉ; {env} = môi trường hiện tại (in đậm qua <b>)" },
  missingEnv: { id: "admin.mcp.endpoints.missing-env", defaultMessage: "Thiếu cấu hình môi trường: {error}", description: "Lỗi thiếu cấu hình môi trường; {error} = chi tiết từ máy chủ" },
  loading: { id: "admin.mcp.endpoints.loading", defaultMessage: "Đang tải địa chỉ…", description: "Spinner khi tải địa chỉ" },
  loadError: { id: "admin.mcp.endpoints.load-error", defaultMessage: "Không tải được địa chỉ theo môi trường.", description: "Lỗi tải địa chỉ" },
  empty: { id: "admin.mcp.endpoints.empty", defaultMessage: "Chưa có hệ thống nào được đăng ký", description: "Trạng thái rỗng: chưa có hệ thống" },
  colSystem: { id: "admin.mcp.endpoints.col-system", defaultMessage: "Hệ thống", description: "Cột bảng: hệ thống" },
  colActive: { id: "admin.mcp.endpoints.col-active", defaultMessage: "Đang gọi", description: "Cột bảng: địa chỉ đang gọi" },
  cellLabel: { id: "admin.mcp.endpoints.cell-label", defaultMessage: "{server} ở {env}", description: "Tên ô cho aria; {server} = mã hệ thống, {env} = môi trường" },
});

type Editing = { serverKey: string; env: McpEnvironment; mode: "edit" | "verify" } | null;

function EnvCell({ row, onEdit, onVerify, label }: {
  row: McpEndpointRow | null; onEdit: () => void; onVerify: () => void; label: string;
}) {
  const status = row ? ENDPOINT_STATUS_LABEL[row.status] : null;
  return (
    <div className="flex flex-col gap-1">
      {status ? <Badge className={status.cls}>{t(status.text)}</Badge> : <span className="text-xs text-muted">{t(MSG.notDeclared)}</span>}
      {row?.cross_env_of && (
        <span className="text-xs text-muted">{t(MSG.sharedUrl, { env: ENV_LABEL[row.cross_env_of] })}</span>
      )}
      {row?.base_url && <span className="break-all text-xs text-ink">{row.base_url}</span>}
      <div className="flex gap-2">
        <Button variant="ghost" onClick={onEdit} aria-label={t(MSG.editAria, { label })}>{t(MSG.edit)}</Button>
        {row?.status === "ready" && (
          <Button variant="ghost" onClick={onVerify} aria-label={t(MSG.verifyAria, { label })}>{t(MSG.verify)}</Button>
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
      onDone(t(MSG.verified, { server: serverKey, env: ENV_LABEL[env] }));
    },
  });
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted">
        {t(MSG.verifyNote)}
      </p>
      <ReasonField id={`mcp-ep-verify-${serverKey}-${env}`} value={reason} onChange={setReason} />
      {verify.isError && <ErrorNote message={adminErrorMessage(verify.error, t(MSG.verifyError))} />}
      <div className="flex gap-2">
        <Button disabled={!reasonOk(reason) || verify.isPending} onClick={() => verify.mutate()}>{t(MSG.confirmVerify)}</Button>
        <Button variant="ghost" onClick={onCancel}>{t(MSG.cancel)}</Button>
      </div>
    </div>
  );
}

function ActiveCell({ srv, data }: { srv: McpEndpointServer; data: McpEndpointList }) {
  if (!data.active_environment) return <span className="text-xs text-status-err">{t(MSG.noEnv)}</span>;
  if (!srv.active) {
    return <span className="text-xs text-muted">{t(MSG.noneYet, { reason: t(UNRESOLVED_LABEL[srv.unresolved] ?? UNRESOLVED_LABEL.no_row) })}</span>;
  }
  return (
    <div className="flex flex-col gap-1 text-xs">
      <span className="break-all text-ink">{srv.active.base_url}</span>
      {srv.active.cross_env && (
        <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.crossCall, { env: ENV_LABEL[srv.active.source_environment] })}</Badge>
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
      <h2 id="mcp-endpoints-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
      <p className="text-sm text-muted">
        {tNode(MSG.intro, {
          env: data?.active_environment ? ENV_LABEL[data.active_environment] : "—",
          b: (chunks) => <strong className="text-ink">{chunks}</strong>,
        })}
      </p>
      {data?.active_environment_error && <ErrorNote message={t(MSG.missingEnv, { error: data.active_environment_error })} />}
      <SavedNote message={saved} />
      {listQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, t(MSG.loadError))} />}
      {data && data.servers.length === 0 && <EmptyState title={t(MSG.empty)} />}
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
        <AdminTable caption={t(MSG.heading)} minWidth="64rem"
          columns={[t(MSG.colSystem), ...envs.map((e) => ENV_LABEL[e]), t(MSG.colActive)]}>
          {data.servers.map((srv) => (
            <tr key={srv.server_key} className="border-t border-line-soft align-top">
              <td className="px-4 py-3 font-medium text-ink">{srv.server_key}</td>
              {envs.map((e) => (
                <td key={e} className="px-4 py-3">
                  <EnvCell row={srv.environments[e]} label={t(MSG.cellLabel, { server: srv.server_key, env: ENV_LABEL[e] })}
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
