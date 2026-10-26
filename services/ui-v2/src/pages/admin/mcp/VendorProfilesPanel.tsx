/**
 * Bảng **Hồ sơ hãng ngoài** dưới "Kết nối hệ thống" (spec mcp-external-gateway T-8 · R-13,
 * quyền `mcp.admin`).
 *
 * Cắm một hãng = một hồ sơ dữ liệu (không sửa code): xem, thêm / sửa (JSON Schema + luật ở
 * backend), ngưng / khôi phục, xem lịch sử phiên bản. Mọi thao tác ghi có lý do và được ghi
 * kiểm toán (`admin.vendor_profile_*` + bảng phiên bản chỉ-ghi-thêm). Hồ sơ đang bật mới
 * hiện ở nút "Kết nối" của chủ sở hữu (sau khi danh mục cổng ngoài được làm mới).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, Disclosure, SavedNote } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import { fmtDateTime } from "@/lib/format";
import { vendorKeys, vendorOAuthApi, type VendorProfileRow } from "@/lib/vendorOAuthApi";
import { ReasonField, reasonOk } from "./mcpShared";
import { VendorProfileForm } from "./VendorProfileForm";

const STATUS = {
  active: { text: "Đang bật", cls: "bg-status-ok-bg text-status-ok" },
  retired: { text: "Đã ngưng", cls: "bg-line-soft text-muted" },
} as const;

function StatusForm({ row, onDone, onCancel }: { row: VendorProfileRow; onDone: (m: string) => void; onCancel: () => void }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const retiring = row.status === "active";
  const change = useMutation({
    mutationFn: () => (retiring ? vendorOAuthApi.retire : vendorOAuthApi.restore)(row.server_key, reason.trim()),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: vendorKeys.profiles });
      onDone(`${retiring ? "Đã ngưng" : "Đã bật lại"} hồ sơ ${row.server_key}.`);
    },
  });
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted">
        {retiring ? "Ngưng hồ sơ: hãng không còn hiện ở nút \"Kết nối\"; kết nối đã có vẫn giữ tới khi chủ sở hữu ngắt." : "Bật lại hồ sơ (kiểm lại toàn bộ luật trước khi bật)."}
      </p>
      <ReasonField id={`vendor-status-${row.server_key}`} value={reason} onChange={setReason} />
      {change.isError && <ErrorNote message={adminErrorMessage(change.error, "Không đổi được trạng thái.")} />}
      <div className="flex gap-2">
        <Button variant={retiring ? "danger" : "primary"} disabled={!reasonOk(reason) || change.isPending} onClick={() => change.mutate()}>
          {retiring ? "Xác nhận ngưng" : "Xác nhận bật lại"}
        </Button>
        <Button variant="ghost" onClick={onCancel}>Huỷ</Button>
      </div>
    </div>
  );
}

function Versions({ serverKey }: { serverKey: string }) {
  const q = useQuery({ queryKey: vendorKeys.versions(serverKey), queryFn: () => vendorOAuthApi.versions(serverKey) });
  if (q.isLoading) return <Spinner label="Đang tải lịch sử…" />;
  if (q.isError) return <ErrorNote message={adminErrorMessage(q.error, "Không tải được lịch sử.")} />;
  return (
    <ol className="flex flex-col gap-1 text-xs text-muted" aria-label={`Lịch sử hồ sơ ${serverKey}`}>
      {q.data?.versions.map((v) => (
        <li key={v.version}><span className="font-semibold text-ink">v{v.version}</span> · {v.action} · {v.actor} · {fmtDateTime(v.created_at)}{v.reason ? ` — ${v.reason}` : ""}</li>
      ))}
    </ol>
  );
}

type Mode = { key: string; mode: "edit" | "status" | "history" } | null;

export function VendorProfilesPanel() {
  const [mode, setMode] = useState<Mode>(null);
  const [adding, setAdding] = useState(false);
  const [saved, setSaved] = useState("");
  const q = useQuery({ queryKey: vendorKeys.profiles, queryFn: () => vendorOAuthApi.profiles() });
  const done = (m: string) => { setMode(null); setAdding(false); setSaved(m); };
  const current = mode && q.data?.items.find((r) => r.server_key === mode.key);
  const open = (key: string, m: "edit" | "status" | "history") => { setSaved(""); setMode({ key, mode: m }); };
  return (
    <section className="flex flex-col gap-4" aria-labelledby="vendor-profiles-heading">
      <h2 id="vendor-profiles-heading" className="text-base font-semibold text-ink">Hồ sơ hãng ngoài</h2>
      <p className="text-sm text-muted">
        Mỗi hãng (Meta, TikTok, Zalo …) là một hồ sơ dữ liệu: host theo môi trường, cách cấp quyền (OAuth), giới hạn gọi và các công cụ.
        Thêm hãng mới không cần sửa code; host của hãng khai ở bảng địa chỉ theo môi trường (vùng "Hãng ngoài").
      </p>
      <SavedNote message={saved} />
      <Disclosure id="vendor-profile-new" open={adding} onToggle={() => { setSaved(""); setAdding((v) => !v); }}
        openLabel="+ Thêm hồ sơ hãng" closeLabel="Đóng">
        <VendorProfileForm row={null} onDone={done} onCancel={() => setAdding(false)} />
      </Disclosure>
      {q.isLoading && <Spinner label="Đang tải hồ sơ hãng…" />}
      {q.isError && <ErrorNote message={adminErrorMessage(q.error, "Không tải được hồ sơ hãng.")} />}
      {q.data && q.data.items.length === 0 && <EmptyState title="Chưa có hồ sơ hãng nào" />}
      {current && mode && (
        <div className="rounded-2xl border border-line p-4">
          <h3 className="mb-3 text-sm font-semibold text-ink">{current.server_key}</h3>
          {mode.mode === "edit" && <VendorProfileForm key={current.version} row={current} onDone={done} onCancel={() => setMode(null)} />}
          {mode.mode === "status" && <StatusForm row={current} onDone={done} onCancel={() => setMode(null)} />}
          {mode.mode === "history" && <Versions serverKey={current.server_key} />}
        </div>
      )}
      {q.data && q.data.items.length > 0 && (
        <AdminTable caption="Hồ sơ hãng ngoài" columns={["Hãng", "Kiểu", "Trạng thái", "Phiên bản", "Thao tác"]} minWidth="48rem">
          {q.data.items.map((r) => {
            const name = String((r.profile as { display_name?: string }).display_name ?? r.server_key);
            return (
              <tr key={r.server_key} className="border-t border-line-soft align-top">
                <td className="px-4 py-3 text-ink"><p className="font-semibold">{name}</p><p className="text-xs text-muted">{r.server_key}</p></td>
                <td className="px-4 py-3 text-muted">{r.kind}</td>
                <td className="px-4 py-3"><Badge className={STATUS[r.status].cls}>{STATUS[r.status].text}</Badge></td>
                <td className="px-4 py-3 text-muted">v{r.version} · {r.source} · {fmtDateTime(r.updated_at)}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-2">
                    <Button variant="ghost" aria-label={`Sửa hồ sơ ${r.server_key}`} onClick={() => open(r.server_key, "edit")}>Sửa</Button>
                    <Button variant="ghost" aria-label={`${r.status === "active" ? "Ngưng" : "Bật lại"} hồ sơ ${r.server_key}`}
                      onClick={() => open(r.server_key, "status")}>{r.status === "active" ? "Ngưng" : "Bật lại"}</Button>
                    <Button variant="ghost" aria-label={`Lịch sử hồ sơ ${r.server_key}`} onClick={() => open(r.server_key, "history")}>Lịch sử</Button>
                  </div>
                </td>
              </tr>
            );
          })}
        </AdminTable>
      )}
    </section>
  );
}
