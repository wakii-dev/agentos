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
import { VendorConnectForm } from "./VendorConnectForm";
import { VendorConnectionTable } from "./VendorConnectionTable";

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
    onSuccess: (r) => onDone(`Đã kết nối ${r.connected.length} tài khoản của ${r.server_key}.`),
    onSettled: () => qc.invalidateQueries({ queryKey: vendorKeys.all }),
  });
  useEffect(() => {
    if (!server || handled.current) return;
    handled.current = true;
    if (outcome === "pending" && state) complete.mutate({ server, state });
    else setRefusal(CALLBACK_OUTCOME_LABEL[outcome ?? ""] ?? CALLBACK_OUTCOME_LABEL.invalid_state);
    setParams({}, { replace: true });
  }, [server, outcome, state, complete, setParams]);
  return { complete, refusal };
}

export function VendorConnectionsSection({ tenant, onDone }: { tenant: string; onDone: (m: string) => void }) {
  const q = useQuery({ queryKey: vendorKeys.mine(tenant), queryFn: () => vendorOAuthApi.list(tenant || undefined) });
  const { complete, refusal } = useVendorCallback(onDone);
  return (
    <section className="flex flex-col gap-4" aria-labelledby="vendor-connections-heading">
      <h2 id="vendor-connections-heading" className="text-base font-semibold text-ink">Hãng ngoài (Facebook, TikTok, Zalo …)</h2>
      <p className="text-sm text-muted">
        Kết nối tài khoản của hãng (trang, OA, shop, tài khoản quảng cáo) để nhân viên số đọc và — sau khi người duyệt đồng ý — đăng/nhắn thay bạn.
        Token của hãng nằm trong kho bảo mật, không bao giờ hiển thị và không bao giờ đi vào mô hình AI.
      </p>
      {complete.isPending && <Spinner label="Đang hoàn tất kết nối với hãng…" />}
      {complete.isError && <ErrorNote message={connectionErrorMessage(complete.error, "Không hoàn tất được kết nối.")} />}
      {refusal && <ErrorNote message={refusal} />}
      {q.isLoading && <Spinner label="Đang tải kết nối hãng…" />}
      {q.isError && <ErrorNote message={connectionErrorMessage(q.error, "Không tải được kết nối hãng ngoài.")} />}
      {q.data && (
        <>
          <Card>
            <h3 className="mb-3 font-semibold text-ink">Kết nối hãng mới</h3>
            <VendorConnectForm key={q.data.tenant_id} data={q.data} onDone={onDone} />
          </Card>
          {q.data.items.length === 0
            ? <EmptyState title="Chưa có kết nối hãng ngoài" hint="Bấm “Kết nối”, chọn tài khoản ở trang của hãng, rồi gắn vào các bước của quy trình." />
            : <VendorConnectionTable data={q.data} onDone={onDone} />}
        </>
      )}
    </section>
  );
}
