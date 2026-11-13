/**
 * Sửa địa chỉ MỘT hệ thống ở MỘT môi trường (ci/uat/prod — quyết định B 2026-10-25).
 *
 * Backend là cổng kiểm duy nhất (URL https an toàn R-12, header theo luật hub, ô văn bản
 * không được trông như mật khẩu/mã truy cập); form chỉ chặn nút khi thiếu lý do. Chỉ gửi
 * trường đã đổi. "Dùng chung URL của môi trường khác" xoá URL riêng (một URL — một chỗ).
 */
import { defineMessages, t } from "@/lib/i18n";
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

const MSG = defineMessages({
  saved: { id: "admin.mcp.endpoints.form.saved", defaultMessage: "Đã lưu địa chỉ {server} ở {env}.", description: "Thông báo sau khi lưu địa chỉ; {server} = mã hệ thống, {env} = môi trường" },
  aria: { id: "admin.mcp.endpoints.form.aria", defaultMessage: "Sửa {server} ở {env}", description: "aria-label form sửa địa chỉ; {server} = mã hệ thống, {env} = môi trường" },
  cross: { id: "admin.mcp.endpoints.form.cross", defaultMessage: "Dùng chung URL của môi trường khác", description: "Nhãn ô mượn URL của môi trường khác" },
  crossHint: { id: "admin.mcp.endpoints.form.cross-hint", defaultMessage: "Chọn khi hệ thống không có môi trường này.", description: "Gợi ý ô mượn URL" },
  crossNone: { id: "admin.mcp.endpoints.form.cross-none", defaultMessage: "Không — có URL riêng", description: "Lựa chọn: không mượn, có URL riêng" },
  url: { id: "admin.mcp.endpoints.form.url", defaultMessage: "URL hệ thống", description: "Nhãn ô URL hệ thống" },
  urlHint: { id: "admin.mcp.endpoints.form.url-hint", defaultMessage: "https đầy đủ, không kèm tài khoản/mật khẩu.", description: "Gợi ý ô URL" },
  auth: { id: "admin.mcp.endpoints.form.auth", defaultMessage: "Cách xác thực", description: "Nhãn ô cách xác thực" },
  headers: { id: "admin.mcp.endpoints.form.headers", defaultMessage: "Header nhận mã truy cập", description: "Nhãn ô tên header nhận mã truy cập" },
  headersHint: { id: "admin.mcp.endpoints.form.headers-hint", defaultMessage: "Chỉ TÊN header, cách nhau dấu phẩy.", description: "Gợi ý ô header: chỉ tên, không giá trị" },
  target: { id: "admin.mcp.endpoints.form.target", defaultMessage: "Tên target trên cổng MCP", description: "Nhãn ô tên target trên cổng MCP" },
  targetHint: { id: "admin.mcp.endpoints.form.target-hint", defaultMessage: "Để trống = trùng mã hệ thống.", description: "Gợi ý ô target" },
  account: { id: "admin.mcp.endpoints.form.account", defaultMessage: "Tài khoản thử (chỉ tên)", description: "Nhãn ô tài khoản thử" },
  accountHint: { id: "admin.mcp.endpoints.form.account-hint", defaultMessage: "Không bao giờ nhập mật khẩu.", description: "Gợi ý ô tài khoản thử" },
  rate: { id: "admin.mcp.endpoints.form.rate", defaultMessage: "Giới hạn tốc độ", description: "Nhãn ô giới hạn tốc độ gọi" },
  zone: { id: "admin.mcp.endpoints.form.zone", defaultMessage: "Vùng", description: "Nhãn ô vùng hệ thống (nội bộ/hãng ngoài)" },
  zoneHint: { id: "admin.mcp.endpoints.form.zone-hint", defaultMessage: "Hãng ngoài chỉ gọi được qua cổng ngoài, có danh sách host.", description: "Gợi ý ô vùng" },
  hosts: { id: "admin.mcp.endpoints.form.hosts", defaultMessage: "Host hãng được phép gọi", description: "Nhãn ô danh sách host hãng ngoài" },
  hostsHint: { id: "admin.mcp.endpoints.form.hosts-hint", defaultMessage: "Tên miền chính xác, cách nhau dấu phẩy (vd graph.facebook.com).", description: "Gợi ý ô host" },
  notes: { id: "admin.mcp.endpoints.form.notes", defaultMessage: "Ghi chú", description: "Nhãn ô ghi chú" },
  saveError: { id: "admin.mcp.endpoints.form.save-error", defaultMessage: "Không lưu được địa chỉ.", description: "Lỗi chung khi lưu địa chỉ thất bại" },
  saving: { id: "admin.mcp.endpoints.form.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang gửi" },
  save: { id: "admin.mcp.endpoints.form.save", defaultMessage: "Lưu địa chỉ", description: "Nút lưu địa chỉ" },
  cancel: { id: "admin.mcp.endpoints.form.cancel", defaultMessage: "Huỷ", description: "Nút huỷ sửa địa chỉ" },
});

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
      onDone(t(MSG.saved, { server: serverKey, env: ENV_LABEL[env] }));
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (reasonOk(reason)) save.mutate();
  };
  const others = environments.filter((e) => e !== env);

  return (
    <form onSubmit={submit} className="flex flex-col gap-3" aria-label={t(MSG.aria, { server: serverKey, env: ENV_LABEL[env] })}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t(MSG.cross)} id={`${idp}-cross`}
          hint={t(MSG.crossHint)}>
          <SelectInput id={`${idp}-cross`} value={cross} onChange={(e) => setCross(e.target.value)}>
            <option value="">{t(MSG.crossNone)}</option>
            {others.map((o) => <option key={o} value={o}>{ENV_LABEL[o]}</option>)}
          </SelectInput>
        </Field>
        {!cross && (
          <Field label={t(MSG.url)} id={`${idp}-url`} hint={t(MSG.urlHint)}>
            <TextInput id={`${idp}-url`} type="url" value={url} onChange={(e) => setUrl(e.target.value)} maxLength={500} />
          </Field>
        )}
        <Field label={t(MSG.auth)} id={`${idp}-auth`}>
          <SelectInput id={`${idp}-auth`} value={auth} onChange={(e) => setAuth(e.target.value)}>
            {["", ...authMethods].map((m) => <option key={m} value={m}>{AUTH_METHOD_LABEL[m] ? t(AUTH_METHOD_LABEL[m]) : m}</option>)}
          </SelectInput>
        </Field>
        <Field label={t(MSG.headers)} id={`${idp}-headers`} hint={t(MSG.headersHint)}>
          <TextInput id={`${idp}-headers`} value={headers} onChange={(e) => setHeaders(e.target.value)} maxLength={300} />
        </Field>
        <Field label={t(MSG.target)} id={`${idp}-target`} hint={t(MSG.targetHint)}>
          <TextInput id={`${idp}-target`} value={target} onChange={(e) => setTarget(e.target.value)} maxLength={63} />
        </Field>
        <Field label={t(MSG.account)} id={`${idp}-account`} hint={t(MSG.accountHint)}>
          <TextInput id={`${idp}-account`} value={account} onChange={(e) => setAccount(e.target.value)} maxLength={120} autoComplete="off" />
        </Field>
        <Field label={t(MSG.rate)} id={`${idp}-rate`}>
          <TextInput id={`${idp}-rate`} value={rate} onChange={(e) => setRate(e.target.value)} maxLength={120} />
        </Field>
        <Field label={t(MSG.zone)} id={`${idp}-zone`} hint={t(MSG.zoneHint)}>
          <SelectInput id={`${idp}-zone`} value={zone} onChange={(e) => setZone(e.target.value as McpZone)}>
            {(Object.keys(ZONE_LABEL) as McpZone[]).map((z) => <option key={z} value={z}>{t(ZONE_LABEL[z])}</option>)}
          </SelectInput>
        </Field>
        {zone === "external" && (
          <Field label={t(MSG.hosts)} id={`${idp}-hosts`} hint={t(MSG.hostsHint)}>
            <TextInput id={`${idp}-hosts`} value={hosts} onChange={(e) => setHosts(e.target.value)} maxLength={1000} />
          </Field>
        )}
        <Field label={t(MSG.notes)} id={`${idp}-notes`}>
          <TextInput id={`${idp}-notes`} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000} />
        </Field>
      </div>
      <ReasonField id={`${idp}-reason`} value={reason} onChange={setReason} />
      {save.isError && <ErrorNote message={adminErrorMessage(save.error, t(MSG.saveError))} />}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" disabled={!reasonOk(reason) || save.isPending}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>{t(MSG.cancel)}</Button>
      </div>
    </form>
  );
}
