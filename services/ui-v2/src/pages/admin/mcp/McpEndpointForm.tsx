/**
 * Sửa địa chỉ MỘT hệ thống ở MỘT môi trường (ci/uat/prod — quyết định B 2026-10-25).
 *
 * Backend là cổng kiểm duy nhất (URL https an toàn R-12, header theo luật hub, ô văn bản
 * không được trông như mật khẩu/mã truy cập); form chỉ chặn nút khi thiếu lý do. Chỉ gửi
 * trường đã đổi. "Dùng chung URL của môi trường khác" xoá URL riêng (một URL — một chỗ).
 */
import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  AUTH_METHOD_LABEL, ENV_LABEL, MCP_ENDPOINTS_KEY, ZONE_LABEL, mcpEndpointsApi, parseHosts,
  type McpEndpointRow, type McpEndpointUpdate, type McpEnvironment, type McpZone,
} from "@/lib/mcpEndpointsApi";
import { ReasonField, reasonOk } from "./mcpShared";
import { parseHeaderNames } from "./credentialHeaders";

export function McpEndpointForm({
  serverKey, env, row, environments, authMethods, onDone, onCancel,
}: {
  serverKey: string;
  env: McpEnvironment;
  row: McpEndpointRow | null;
  environments: McpEnvironment[];
  authMethods: string[];
  onDone: (message: string) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const idp = `mcp-ep-${serverKey}-${env}`;
  const [cross, setCross] = useState(row?.cross_env_of ?? "");
  const [url, setUrl] = useState(row?.base_url ?? "");
  const [auth, setAuth] = useState(row?.auth_method ?? "");
  const [headers, setHeaders] = useState((row?.credential_headers ?? []).join(", "));
  const [target, setTarget] = useState(row?.gateway_target ?? "");
  const [account, setAccount] = useState(row?.test_account ?? "");
  const [rate, setRate] = useState(row?.rate_limit ?? "");
  const [notes, setNotes] = useState(row?.notes ?? "");
  const [zone, setZone] = useState<McpZone>(row?.zone ?? "internal");
  const [hosts, setHosts] = useState((row?.allowed_hosts ?? []).join(", "));
  const [reason, setReason] = useState("");

  const save = useMutation({
    mutationFn: () => {
      const body: McpEndpointUpdate = { reason: reason.trim() };
      const was = row ?? null;
      if (cross !== (was?.cross_env_of ?? "")) body.cross_env_of = cross;
      if (!cross && url.trim() !== (was?.base_url ?? "")) body.base_url = url.trim();
      if (auth !== (was?.auth_method ?? "")) body.auth_method = auth;
      const names = parseHeaderNames(headers);
      if (names.join(",") !== (was?.credential_headers ?? []).join(",")) body.credential_headers = names;
      if (target.trim() !== (was?.gateway_target ?? "")) body.gateway_target = target.trim();
      if (account.trim() !== (was?.test_account ?? "")) body.test_account = account.trim();
      if (rate.trim() !== (was?.rate_limit ?? "")) body.rate_limit = rate.trim();
      if (notes.trim() !== (was?.notes ?? "")) body.notes = notes.trim();
      if (zone !== (was?.zone ?? "internal")) body.zone = zone;
      const hostList = zone === "external" ? parseHosts(hosts) : [];
      if (hostList.join(",") !== (was?.allowed_hosts ?? []).join(",")) body.allowed_hosts = hostList;
      return mcpEndpointsApi.put(serverKey, env, body);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: MCP_ENDPOINTS_KEY });
      onDone(`Đã lưu địa chỉ ${serverKey} ở ${ENV_LABEL[env]}.`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (reasonOk(reason)) save.mutate();
  };
  const others = environments.filter((e) => e !== env);

  return (
    <form onSubmit={submit} className="flex flex-col gap-3" aria-label={`Sửa ${serverKey} ở ${ENV_LABEL[env]}`}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Dùng chung URL của môi trường khác" id={`${idp}-cross`}
          hint="Chọn khi hệ thống không có môi trường này.">
          <SelectInput id={`${idp}-cross`} value={cross} onChange={(e) => setCross(e.target.value)}>
            <option value="">Không — có URL riêng</option>
            {others.map((o) => <option key={o} value={o}>{ENV_LABEL[o]}</option>)}
          </SelectInput>
        </Field>
        {!cross && (
          <Field label="URL hệ thống" id={`${idp}-url`} hint="https đầy đủ, không kèm tài khoản/mật khẩu.">
            <TextInput id={`${idp}-url`} type="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500} />
          </Field>
        )}
        <Field label="Cách xác thực" id={`${idp}-auth`}>
          <SelectInput id={`${idp}-auth`} value={auth} onChange={(e) => setAuth(e.target.value)}>
            {["", ...authMethods].map((m) => <option key={m} value={m}>{AUTH_METHOD_LABEL[m] ?? m}</option>)}
          </SelectInput>
        </Field>
        <Field label="Header nhận mã truy cập" id={`${idp}-headers`} hint="Chỉ TÊN header, cách nhau dấu phẩy.">
          <TextInput id={`${idp}-headers`} value={headers} onChange={(e) => setHeaders(e.target.value)} maxLength={300} />
        </Field>
        <Field label="Tên target trên cổng MCP" id={`${idp}-target`} hint="Để trống = trùng mã hệ thống.">
          <TextInput id={`${idp}-target`} value={target} onChange={(e) => setTarget(e.target.value)} maxLength={63} />
        </Field>
        <Field label="Tài khoản thử (chỉ tên)" id={`${idp}-account`} hint="Không bao giờ nhập mật khẩu.">
          <TextInput id={`${idp}-account`} value={account} onChange={(e) => setAccount(e.target.value)} maxLength={120} autoComplete="off" />
        </Field>
        <Field label="Giới hạn tốc độ" id={`${idp}-rate`}>
          <TextInput id={`${idp}-rate`} value={rate} onChange={(e) => setRate(e.target.value)} maxLength={120} />
        </Field>
        <Field label="Vùng" id={`${idp}-zone`} hint="Hãng ngoài chỉ gọi được qua cổng ngoài, có danh sách host.">
          <SelectInput id={`${idp}-zone`} value={zone} onChange={(e) => setZone(e.target.value as McpZone)}>
            {(Object.keys(ZONE_LABEL) as McpZone[]).map((z) => <option key={z} value={z}>{ZONE_LABEL[z]}</option>)}
          </SelectInput>
        </Field>
        {zone === "external" && (
          <Field label="Host hãng được phép gọi" id={`${idp}-hosts`} hint="Tên miền chính xác, cách nhau dấu phẩy (vd graph.facebook.com).">
            <TextInput id={`${idp}-hosts`} value={hosts} onChange={(e) => setHosts(e.target.value)} maxLength={1000} />
          </Field>
        )}
        <Field label="Ghi chú" id={`${idp}-notes`}>
          <TextInput id={`${idp}-notes`} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} />
        </Field>
      </div>
      <ReasonField id={`${idp}-reason`} value={reason} onChange={setReason} />
      {save.isError && <ErrorNote message={adminErrorMessage(save.error, "Không lưu được địa chỉ.")} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!reasonOk(reason) || save.isPending}>
          {save.isPending ? "Đang lưu…" : "Lưu địa chỉ"}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Huỷ</Button>
      </div>
    </form>
  );
}
