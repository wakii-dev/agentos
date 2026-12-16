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
import { PageFrame } from "@/components/PageFrame";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Card, EmptyState, ErrorNote, Field, PageHeader, Spinner } from "@/components/ui";
import { SavedNote, SelectInput } from "@/components/admin/adminUi";
import { CredentialList } from "@/components/connections/CredentialList";
import { CredentialRegisterForm } from "@/components/connections/CredentialRegisterForm";
import { VendorConnectionsSection } from "@/components/connections/VendorConnectionsSection";
import { connectionErrorMessage, credentialKeys, isPat, mcpCredentialsApi } from "@/lib/mcpCredentialsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "work.connections.page.title", defaultMessage: "Kết nối của tôi", description: "Tiêu đề trang Kết nối của tôi" },
  desc: { id: "work.connections.page.desc", defaultMessage: "Mã truy cập cá nhân để nhân viên số của bạn gọi hệ thống công ty thay bạn. Mã được mã hoá và không bao giờ hiển thị lại; mọi lượt dùng đều ghi nhật ký.", description: "Mô tả trang Kết nối của tôi" },
  unit: { id: "work.connections.page.unit", defaultMessage: "Pháp nhân", description: "Nhãn ô chọn pháp nhân" },
  unitHint: { id: "work.connections.page.unit-hint", defaultMessage: "Nhân viên số dùng chung cho nhiều pháp nhân: mỗi pháp nhân có kết nối riêng.", description: "Gợi ý ô chọn pháp nhân" },
  loading: { id: "work.connections.page.loading", defaultMessage: "Đang tải kết nối…", description: "Spinner khi tải kết nối" },
  loadError: { id: "work.connections.page.load-error", defaultMessage: "Không tải được kết nối của bạn.", description: "Lỗi tải kết nối của tôi" },
  patHeading: { id: "work.connections.page.pat-heading", defaultMessage: "Hệ thống công ty (mã truy cập cá nhân)", description: "Tiêu đề khối mã truy cập cá nhân" },
  registerTitle: { id: "work.connections.page.register-title", defaultMessage: "Đăng ký kết nối mới", description: "Tiêu đề thẻ đăng ký kết nối" },
  emptyTitle: { id: "work.connections.page.empty-title", defaultMessage: "Bạn chưa có kết nối nào", description: "Trạng thái rỗng: chưa có kết nối" },
  emptyHint: { id: "work.connections.page.empty-hint", defaultMessage: "Đăng ký mã truy cập ở trên, rồi gắn vào các bước của quy trình.", description: "Gợi ý trạng thái rỗng" },
});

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
    <PageFrame className="ao-rise" head={(
      <>
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
      />
      </>
    )}>
      <div className="flex flex-col gap-5">
        <SavedNote message={saved} />
        {tenants.length > 1 && (
          <Field label={t(MSG.unit)} id="conn-tenant" hint={t(MSG.unitHint)}>
            <SelectInput id="conn-tenant" value={tenant || tenants[0]}
              onChange={(e) => { setSaved(""); setTenant(e.target.value === tenants[0] ? "" : e.target.value); }}>
              {tenants.map((u) => <option key={u} value={u}>{u}</option>)}
            </SelectInput>
          </Field>
        )}
        {q.isLoading && <Spinner label={t(MSG.loading)} />}
        {q.isError && <ErrorNote message={connectionErrorMessage(q.error, t(MSG.loadError))} />}
        {pats && (
          <>
            <h2 className="text-base font-semibold text-ink">{t(MSG.patHeading)}</h2>
            <Card>
              <h3 className="mb-3 font-semibold text-ink">{t(MSG.registerTitle)}</h3>
              <CredentialRegisterForm key={pats.tenant_id} data={pats} onDone={setSaved} initialSystem={system} />
            </Card>
            {pats.items.length === 0
              ? <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
              : <CredentialList data={pats} onDone={setSaved} />}
          </>
        )}
        {/* spec mcp-external-gateway T-8: tài khoản hãng ngoài (OAuth "Kết nối"). */}
        <VendorConnectionsSection tenant={tenant} onDone={setSaved} />
      </div>
    </PageFrame>
  );
}
