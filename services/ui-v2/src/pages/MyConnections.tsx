/**
 * Trang `/my-connections` — "Kết nối của tôi" (spec mcp-enabler T-7 · R-11).
 *
 * Chủ sở hữu nhân viên số đăng ký mã truy cập cá nhân cho từng hệ thống (vd Jira),
 * thay mã, thu hồi. Gắn kết nối vào từng bước làm ở trang cài đặt quy trình (tab
 * "Kết nối") hoặc trang nhân viên số (gắn cho mọi bước gọi một hệ thống).
 *
 * Chủ sở hữu nhân viên số dùng chung HO (X1) thấy thêm ô "Đơn vị": kết nối luôn thuộc một
 * đơn vị, nên chọn đơn vị để xem / đăng ký / thay / thu hồi kết nối của bản ở đơn vị đó.
 *
 * Khối "Hãng ngoài" (spec mcp-external-gateway T-8): kết nối tài khoản Facebook / TikTok /
 * Zalo … bằng OAuth của hãng — `VendorConnectionsSection`.
 *
 * `?system=<hệ thống>` (vd `jira` — nút "Đăng ký PAT …" của một việc chờ trong "Việc chờ
 * tôi") chọn sẵn hệ thống đó ở form đăng ký và đưa con trỏ vào ô PAT.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Card, EmptyState, ErrorNote, Field, PageHeader, Spinner } from "@/components/ui";
import { SavedNote, SelectInput } from "@/components/admin/adminUi";
import { CredentialList } from "@/components/connections/CredentialList";
import { CredentialRegisterForm } from "@/components/connections/CredentialRegisterForm";
import { VendorConnectionsSection } from "@/components/connections/VendorConnectionsSection";
import { connectionErrorMessage, credentialKeys, isPat, mcpCredentialsApi } from "@/lib/mcpCredentialsApi";

export function MyConnectionsPage() {
  const [saved, setSaved] = useState("");
  const [tenant, setTenant] = useState("");
  const [params] = useSearchParams();
  const system = params.get("system") ?? "";
  const q = useQuery({
    queryKey: credentialKeys.mine(tenant),
    queryFn: () => mcpCredentialsApi.listMine(tenant || undefined),
  });
  const tenants = q.data?.tenants ?? [];
  const pats = q.data ? { ...q.data, items: q.data.items.filter(isPat) } : undefined;
  return (
    <div className="ao-rise">
      <PageHeader
        title="Kết nối của tôi"
        desc="Mã truy cập cá nhân để nhân viên số của bạn gọi hệ thống công ty thay bạn. Mã được mã hoá và không bao giờ hiển thị lại; mọi lượt dùng đều ghi nhật ký."
      />
      <div className="flex flex-col gap-5">
        <SavedNote message={saved} />
        {tenants.length > 1 && (
          <Field label="Đơn vị" id="conn-tenant" hint="Nhân viên số dùng chung cho nhiều đơn vị: mỗi đơn vị có kết nối riêng.">
            <SelectInput id="conn-tenant" value={tenant || tenants[0]}
              onChange={(e) => { setSaved(""); setTenant(e.target.value === tenants[0] ? "" : e.target.value); }}>
              {tenants.map((t) => <option key={t} value={t}>{t}</option>)}
            </SelectInput>
          </Field>
        )}
        {q.isLoading && <Spinner label="Đang tải kết nối…" />}
        {q.isError && <ErrorNote message={connectionErrorMessage(q.error, "Không tải được kết nối của bạn.")} />}
        {pats && (
          <>
            <h2 className="text-base font-semibold text-ink">Hệ thống công ty (mã truy cập cá nhân)</h2>
            <Card>
              <h3 className="mb-3 font-semibold text-ink">Đăng ký kết nối mới</h3>
              <CredentialRegisterForm key={pats.tenant_id} data={pats} onDone={setSaved} initialSystem={system} />
            </Card>
            {pats.items.length === 0
              ? <EmptyState title="Bạn chưa có kết nối nào" hint="Đăng ký mã truy cập ở trên, rồi gắn vào các bước của quy trình." />
              : <CredentialList data={pats} onDone={setSaved} />}
          </>
        )}
        {/* spec mcp-external-gateway T-8: tài khoản hãng ngoài (OAuth "Kết nối"). */}
        <VendorConnectionsSection tenant={tenant} onDone={setSaved} />
      </div>
    </div>
  );
}
