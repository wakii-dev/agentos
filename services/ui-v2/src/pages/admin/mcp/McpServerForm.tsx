/**
 * Form thêm / sửa một máy chủ MCP của một chuỗi (R-12).
 *
 * Thêm: mã máy chủ là khoá ổn định mà bước quy trình tham chiếu (không bao giờ là URL),
 * nên chỉ nhập lúc tạo và không sửa được về sau. Sửa: chỉ gửi các trường đã đổi —
 * backend giữ nguyên phần còn lại. Backend là cổng kiểm duy nhất (URL http(s) đầy đủ,
 * không kèm tài khoản; 1–300 giây; lý do ≥5 ký tự) — form chỉ chặn nút khi thiếu.
 * Máy chủ `transport="aegis"`: địa chỉ do aegis cấp, backend từ chối đổi (`base_url_locked`)
 * ⇒ ô địa chỉ chỉ đọc và không bao giờ gửi `base_url` (spec mcp-aegis-inside R-8).
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  mcpAdminApi, TOKEN_STRATEGY_LABEL, type McpServer, type McpServerUpdate, type McpTokenStrategy,
} from "@/lib/mcpAdminApi";
import { mcpServersKey, ReasonField, reasonOk } from "./mcpShared";
import { headerNamesProblem, parseHeaderNames } from "./credentialHeaders";

export function McpServerForm({
  tenantId, server, onDone, onCancel,
}: {
  tenantId: string;
  /** Có ⇒ sửa máy chủ này; không ⇒ thêm mới. */
  server?: McpServer;
  onDone: (message: string) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const idp = server ? `mcp-edit-${server.server_key}` : "mcp-new";
  const urlLocked = server?.transport === "aegis";
  const [key, setKey] = useState(server?.server_key ?? "");
  const [name, setName] = useState(server?.display_name ?? "");
  const [url, setUrl] = useState(server?.base_url ?? "");
  const [strategy, setStrategy] = useState<McpTokenStrategy>(server?.token_strategy ?? "user");
  const [timeout, setTimeoutS] = useState(String(server?.timeout_s ?? 30));
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [headersRaw, setHeadersRaw] = useState((server?.credential_headers ?? []).join(", "));
  // Cùng khoá với danh sách của panel ⇒ dùng lại dữ liệu đã tải (luật header do server công bố).
  const rules = useQuery({ queryKey: mcpServersKey(tenantId), queryFn: () => mcpAdminApi.listServers(tenantId) })
    .data?.credential_header_rules;
  const ownerSecret = strategy === "skill_owner_secret";
  const headers = ownerSecret ? parseHeaderNames(headersRaw) : [];
  const headersProblem = ownerSecret ? headerNamesProblem(headers, rules) : null;

  const save = useMutation({
    mutationFn: async () => {
      const timeout_s = Number(timeout);
      if (!server) {
        return mcpAdminApi.createServer({
          tenant_id: tenantId, server_key: key.trim(), display_name: name.trim(),
          base_url: url.trim(), token_strategy: strategy, timeout_s, credential_headers: headers,
          reason: reason.trim(),
        });
      }
      const body: McpServerUpdate = { tenant_id: tenantId, reason: reason.trim() };
      if (name.trim() !== server.display_name) body.display_name = name.trim();
      if (!urlLocked && url.trim() !== server.base_url) body.base_url = url.trim();
      if (strategy !== server.token_strategy) body.token_strategy = strategy;
      if (timeout_s !== server.timeout_s) body.timeout_s = timeout_s;
      if (headers.join(",") !== (server.credential_headers ?? []).join(",")) body.credential_headers = headers;
      return mcpAdminApi.updateServer(server.server_key, body);
    },
    onMutate: () => setError(""),
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: mcpServersKey(tenantId) });
      onDone(server ? `Đã lưu máy chủ “${s.display_name}”.` : `Đã thêm máy chủ “${s.display_name}”.`);
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được máy chủ.")),
  });

  const ready = (server || key.trim()) && name.trim() && url.trim() && reasonOk(reason) && !headersProblem;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) save.mutate();
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-3" aria-label={server ? "Sửa máy chủ" : "Thêm máy chủ"}>
      <div className="grid gap-3 sm:grid-cols-2">
        {!server && (
          <Field label="Mã máy chủ" id={`${idp}-key`} hint="Chữ thường, số, gạch ngang — vd inside, ssc. Không đổi được sau khi tạo.">
            <TextInput id={`${idp}-key`} value={key} onChange={(e) => setKey(e.target.value)} maxLength={63} />
          </Field>
        )}
        <Field label="Tên hiển thị" id={`${idp}-name`}>
          <TextInput id={`${idp}-name`} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
        </Field>
        <Field label="Địa chỉ máy chủ" id={`${idp}-url`}>
          <TextInput id={`${idp}-url`} type="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500}
            readOnly={urlLocked} disabled={urlLocked} aria-describedby={`${idp}-url-hint`} />
          <p id={`${idp}-url-hint`} className="text-xs text-muted">
            {urlLocked
              ? "Địa chỉ do aegis cấp, chỉ người vận hành đổi được."
              : "URL http(s) đầy đủ, không kèm tài khoản/mật khẩu."}
          </p>
        </Field>
        <Field label="Cách xác thực" id={`${idp}-strategy`}>
          <SelectInput id={`${idp}-strategy`} value={strategy} onChange={(e) => setStrategy(e.target.value as McpTokenStrategy)}>
            {(Object.keys(TOKEN_STRATEGY_LABEL) as McpTokenStrategy[]).map((k) => (
              <option key={k} value={k}>{TOKEN_STRATEGY_LABEL[k]}</option>
            ))}
          </SelectInput>
        </Field>
        <Field label="Thời gian chờ (giây)" id={`${idp}-timeout`}>
          <TextInput id={`${idp}-timeout`} type="number" min={1} max={300} value={timeout} onChange={(e) => setTimeoutS(e.target.value)} />
        </Field>
        {ownerSecret && (
          <Field label="Header nhận mã truy cập" id={`${idp}-headers`}
            hint="Tên header máy chủ đọc mã của chủ sở hữu (vd X-Jira-Token), cách nhau bằng dấu phẩy.">
            <TextInput id={`${idp}-headers`} value={headersRaw} onChange={(e) => setHeadersRaw(e.target.value)}
              maxLength={300} aria-invalid={headersProblem ? true : undefined}
              aria-describedby={headersProblem ? `${idp}-headers-err` : undefined} />
            {headersProblem && <p id={`${idp}-headers-err`} className="text-xs text-status-err" role="alert">{headersProblem}</p>}
          </Field>
        )}
      </div>
      <ReasonField id={`${idp}-reason`} value={reason} onChange={setReason} />
      {error && <ErrorNote message={error} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!ready || save.isPending}>
          {save.isPending ? "Đang lưu…" : server ? "Lưu máy chủ" : "Thêm máy chủ"}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Huỷ</Button>
      </div>
    </form>
  );
}
