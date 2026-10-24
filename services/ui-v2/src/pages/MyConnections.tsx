/**
 * Trang `/my-connections` — "Kết nối của tôi" (spec mcp-enabler T-7 · R-11).
 *
 * Chủ sở hữu nhân viên số đăng ký mã truy cập cá nhân cho từng hệ thống (vd Jira),
 * thay mã, thu hồi. Gắn kết nối vào từng bước làm ở trang cài đặt quy trình (tab
 * "Kết nối") hoặc trang nhân viên số (gắn cho mọi bước gọi một hệ thống).
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Card, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { SavedNote } from "@/components/admin/adminUi";
import { CredentialList } from "@/components/connections/CredentialList";
import { CredentialRegisterForm } from "@/components/connections/CredentialRegisterForm";
import { connectionErrorMessage, credentialKeys, mcpCredentialsApi } from "@/lib/mcpCredentialsApi";

export function MyConnectionsPage() {
  const [saved, setSaved] = useState("");
  const q = useQuery({ queryKey: credentialKeys.mine, queryFn: () => mcpCredentialsApi.listMine() });
  return (
    <div className="ao-rise">
      <PageHeader
        title="Kết nối của tôi"
        desc="Mã truy cập cá nhân để nhân viên số của bạn gọi hệ thống công ty thay bạn. Mã được mã hoá và không bao giờ hiển thị lại; mọi lượt dùng đều ghi nhật ký."
      />
      <div className="flex flex-col gap-5">
        <SavedNote message={saved} />
        {q.isLoading && <Spinner label="Đang tải kết nối…" />}
        {q.isError && <ErrorNote message={connectionErrorMessage(q.error, "Không tải được kết nối của bạn.")} />}
        {q.data && (
          <>
            <Card>
              <h2 className="mb-3 font-semibold text-ink">Đăng ký kết nối mới</h2>
              <CredentialRegisterForm data={q.data} onDone={setSaved} />
            </Card>
            {q.data.items.length === 0
              ? <EmptyState title="Bạn chưa có kết nối nào" hint="Đăng ký mã truy cập ở trên, rồi gắn vào các bước của quy trình." />
              : <CredentialList data={q.data} onDone={setSaved} />}
          </>
        )}
      </div>
    </div>
  );
}
