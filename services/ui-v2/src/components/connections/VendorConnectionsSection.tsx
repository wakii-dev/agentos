/**
 * Khối **Hãng ngoài** của trang "Kết nối của tôi" (spec mcp-external-gateway T-8).
 *
 * Khi hãng đưa trình duyệt về (`?vendor_connect=<hãng>&outcome=pending&state=…`), khối này
 * hoàn tất kết nối MỘT lần bằng yêu cầu đã đăng nhập của chính bạn (state chỉ dùng được
 * một lần, gắn với người bấm "Kết nối"), rồi xoá tham số khỏi địa chỉ qua router.
 */
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Card, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { connectionErrorMessage } from "@/lib/mcpCredentialsApi";
import { CALLBACK_OUTCOME_LABEL, vendorKeys, vendorOAuthApi } from "@/lib/vendorOAuthApi";
import { defineMessages, t } from "@/lib/i18n";
import { VendorConnectForm } from "./VendorConnectForm";
import { VendorConnectionTable } from "./VendorConnectionTable";

const MSG = defineMessages({
  completed: { id: "work.connections.vendor.completed", defaultMessage: "Đã kết nối {count} tài khoản của {vendor}.", description: "Sau khi hoàn tất OAuth; {count} số tài khoản, {vendor} mã hãng" },
  heading: { id: "work.connections.vendor.heading", defaultMessage: "Hãng ngoài (Facebook, TikTok, Zalo …)", description: "Tiêu đề khối kết nối hãng ngoài" },
  intro: { id: "work.connections.vendor.intro", defaultMessage: "Kết nối tài khoản của hãng (trang, OA, shop, tài khoản quảng cáo) để nhân viên số đọc và — sau khi người duyệt đồng ý — đăng/nhắn thay bạn.", description: "Giới thiệu khối hãng ngoài (câu 1)" },
  vault: { id: "work.connections.vendor.vault", defaultMessage: "Token của hãng nằm trong kho bảo mật, không bao giờ hiển thị và không bao giờ đi vào mô hình AI.", description: "Giới thiệu khối hãng ngoài (câu 2: token ở kho bảo mật)" },
  completing: { id: "work.connections.vendor.completing", defaultMessage: "Đang hoàn tất kết nối với hãng…", description: "Spinner khi hoàn tất OAuth" },
  completeError: { id: "work.connections.vendor.complete-error", defaultMessage: "Không hoàn tất được kết nối.", description: "Lỗi khi hoàn tất OAuth" },
  loading: { id: "work.connections.vendor.loading", defaultMessage: "Đang tải kết nối hãng…", description: "Spinner khi tải kết nối hãng" },
  loadError: { id: "work.connections.vendor.load-error", defaultMessage: "Không tải được kết nối hãng ngoài.", description: "Lỗi tải kết nối hãng ngoài" },
  newTitle: { id: "work.connections.vendor.new-title", defaultMessage: "Kết nối hãng mới", description: "Tiêu đề thẻ kết nối hãng mới" },
  emptyTitle: { id: "work.connections.vendor.empty-title", defaultMessage: "Chưa có kết nối hãng ngoài", description: "Trạng thái rỗng: chưa có kết nối hãng" },
  emptyHint: { id: "work.connections.vendor.empty-hint", defaultMessage: "Bấm “Kết nối”, chọn tài khoản ở trang của hãng, rồi gắn vào các bước của quy trình.", description: "Gợi ý trạng thái rỗng (nhắc nút Kết nối)" },
});

function useVendorCallback(onDone: (m: string) => void) {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const handled = useRef(false);
  const [refusal, setRefusal] = useState("");
  const server = params.get("vendor_connect");
  const outcome = params.get("outcome");
  const state = params.get("state");
  const complete = useMutation({
    mutationFn: (v: { server: string; state: string }) => vendorOAuthApi.complete(v.server, v.state),
    onSuccess: (r) => onDone(t(MSG.completed, { count: r.connected.length, vendor: r.server_key })),
    onSettled: () => qc.invalidateQueries({ queryKey: vendorKeys.all }),
  });
  useEffect(() => {
    if (!server || handled.current) return;
    handled.current = true;
    if (outcome === "pending" && state) complete.mutate({ server, state });
    else setRefusal(t(CALLBACK_OUTCOME_LABEL[outcome ?? ""] ?? CALLBACK_OUTCOME_LABEL.invalid_state));
    setParams({}, { replace: true });
  }, [server, outcome, state, complete, setParams]);
  return { complete, refusal };
}

export function VendorConnectionsSection({ tenant, onDone }: { tenant: string; onDone: (m: string) => void }) {
  const q = useQuery({ queryKey: vendorKeys.mine(tenant), queryFn: () => vendorOAuthApi.list(tenant || undefined) });
  const { complete, refusal } = useVendorCallback(onDone);
  return (
    <section className="flex flex-col gap-4" aria-labelledby="vendor-connections-heading">
      <h2 id="vendor-connections-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
      <p className="text-sm text-muted">
        {t(MSG.intro)}
        {" "}{t(MSG.vault)}
      </p>
      {complete.isPending && <Spinner label={t(MSG.completing)} />}
      {complete.isError && <ErrorNote message={connectionErrorMessage(complete.error, t(MSG.completeError))} />}
      {refusal && <ErrorNote message={refusal} />}
      {q.isLoading && <Spinner label={t(MSG.loading)} />}
      {q.isError && <ErrorNote message={connectionErrorMessage(q.error, t(MSG.loadError))} />}
      {q.data && (
        <>
          <Card>
            <h3 className="mb-3 font-semibold text-ink">{t(MSG.newTitle)}</h3>
            <VendorConnectForm key={q.data.tenant_id} data={q.data} onDone={onDone} />
          </Card>
          {q.data.items.length === 0
            ? <EmptyState title={t(MSG.emptyTitle)} hint={t(MSG.emptyHint)} />
            : <VendorConnectionTable data={q.data} onDone={onDone} />}
        </>
      )}
    </section>
  );
}
