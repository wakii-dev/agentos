/**
 * Bảng **Hồ sơ hãng ngoài** dưới "Kết nối hệ thống" (spec mcp-external-gateway T-8 · R-13,
 * quyền `mcp.admin`).
 *
 * Cắm một hãng = một hồ sơ dữ liệu (không sửa code): xem, thêm / sửa (JSON Schema + luật ở
 * backend), ngưng / khôi phục, xem lịch sử phiên bản. Mọi thao tác ghi có lý do và được ghi
 * kiểm toán (`admin.vendor_profile_*` + bảng phiên bản chỉ-ghi-thêm). Hồ sơ đang bật mới
 * hiện ở nút "Kết nối" của chủ sở hữu (sau khi danh mục cổng ngoài được làm mới).
 */
import { defineMessages, t } from "@/lib/i18n";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, Disclosure, SavedNote } from "@/components/admin/adminUi";
import { adminErrorMessage } from "@/lib/adminApi";
import { fmtDateTime, fmtVersion } from "@/lib/format";
import { vendorKeys, vendorOAuthApi, type VendorProfileRow } from "@/lib/vendorOAuthApi";
import { ReasonField, reasonOk } from "./mcpShared";
import { VendorProfileForm } from "./VendorProfileForm";

const MSG = defineMessages({
  active: { id: "admin.mcp.vendors.status.active", defaultMessage: "Đang bật", description: "Trạng thái hồ sơ hãng: đang bật" },
  retired: { id: "admin.mcp.vendors.status.retired", defaultMessage: "Đã ngưng", description: "Trạng thái hồ sơ hãng: đã ngưng" },
  retiredDone: { id: "admin.mcp.vendors.retired-done", defaultMessage: "Đã ngưng hồ sơ {server}.", description: "Thông báo sau khi ngưng hồ sơ; {server} = mã hãng" },
  restoredDone: { id: "admin.mcp.vendors.restored-done", defaultMessage: "Đã bật lại hồ sơ {server}.", description: "Thông báo sau khi bật lại hồ sơ; {server} = mã hãng" },
  retireNote: { id: "admin.mcp.vendors.retire-note", defaultMessage: "Ngưng hồ sơ: hãng không còn hiện ở nút \"Kết nối\"; kết nối đã có vẫn giữ tới khi chủ sở hữu ngắt.", description: "Giải thích tác động khi ngưng hồ sơ hãng" },
  restoreNote: { id: "admin.mcp.vendors.restore-note", defaultMessage: "Bật lại hồ sơ (kiểm lại toàn bộ luật trước khi bật).", description: "Giải thích khi bật lại hồ sơ hãng" },
  statusError: { id: "admin.mcp.vendors.status-error", defaultMessage: "Không đổi được trạng thái.", description: "Lỗi chung khi đổi trạng thái hồ sơ" },
  confirmRetire: { id: "admin.mcp.vendors.confirm-retire", defaultMessage: "Xác nhận ngưng", description: "Nút xác nhận ngưng hồ sơ" },
  confirmRestore: { id: "admin.mcp.vendors.confirm-restore", defaultMessage: "Xác nhận bật lại", description: "Nút xác nhận bật lại hồ sơ" },
  cancel: { id: "admin.mcp.vendors.cancel", defaultMessage: "Huỷ", description: "Nút huỷ đổi trạng thái" },
  historyLoading: { id: "admin.mcp.vendors.history-loading", defaultMessage: "Đang tải lịch sử…", description: "Spinner khi tải lịch sử phiên bản" },
  historyError: { id: "admin.mcp.vendors.history-error", defaultMessage: "Không tải được lịch sử.", description: "Lỗi tải lịch sử phiên bản" },
  historyAria: { id: "admin.mcp.vendors.history-aria", defaultMessage: "Lịch sử hồ sơ {server}", description: "aria-label danh sách / nút lịch sử; {server} = mã hãng" },
  heading: { id: "admin.mcp.vendors.heading", defaultMessage: "Hồ sơ hãng ngoài", description: "Tiêu đề khối hồ sơ hãng ngoài" },
  intro: { id: "admin.mcp.vendors.intro", defaultMessage: "Mỗi hãng (Meta, TikTok, Zalo …) là một hồ sơ dữ liệu: host theo môi trường, cách cấp quyền (OAuth), giới hạn gọi và các công cụ. Thêm hãng mới không cần sửa code; host của hãng khai ở bảng địa chỉ theo môi trường (vùng \"Hãng ngoài\").", description: "Giới thiệu khối hồ sơ hãng ngoài" },
  addOpen: { id: "admin.mcp.vendors.add-open", defaultMessage: "+ Thêm hồ sơ hãng", description: "Nút mở form thêm hồ sơ hãng" },
  addClose: { id: "admin.mcp.vendors.add-close", defaultMessage: "Đóng", description: "Nút đóng form thêm hồ sơ hãng" },
  loading: { id: "admin.mcp.vendors.loading", defaultMessage: "Đang tải hồ sơ hãng…", description: "Spinner khi tải hồ sơ hãng" },
  loadError: { id: "admin.mcp.vendors.load-error", defaultMessage: "Không tải được hồ sơ hãng.", description: "Lỗi tải hồ sơ hãng" },
  empty: { id: "admin.mcp.vendors.empty", defaultMessage: "Chưa có hồ sơ hãng nào", description: "Trạng thái rỗng: chưa có hồ sơ hãng" },
  colVendor: { id: "admin.mcp.vendors.col-vendor", defaultMessage: "Hãng", description: "Cột bảng: hãng" },
  colKind: { id: "admin.mcp.vendors.col-kind", defaultMessage: "Kiểu", description: "Cột bảng: kiểu hồ sơ" },
  colStatus: { id: "admin.mcp.vendors.col-status", defaultMessage: "Trạng thái", description: "Cột bảng: trạng thái" },
  colVersion: { id: "admin.mcp.vendors.col-version", defaultMessage: "Phiên bản", description: "Cột bảng: phiên bản" },
  colActions: { id: "admin.mcp.vendors.col-actions", defaultMessage: "Thao tác", description: "Cột bảng: thao tác" },
  editAria: { id: "admin.mcp.vendors.edit-aria", defaultMessage: "Sửa hồ sơ {server}", description: "aria-label nút sửa hồ sơ; {server} = mã hãng" },
  edit: { id: "admin.mcp.vendors.edit", defaultMessage: "Sửa", description: "Nút sửa hồ sơ" },
  retireAria: { id: "admin.mcp.vendors.retire-aria", defaultMessage: "Ngưng hồ sơ {server}", description: "aria-label nút ngưng hồ sơ; {server} = mã hãng" },
  restoreAria: { id: "admin.mcp.vendors.restore-aria", defaultMessage: "Bật lại hồ sơ {server}", description: "aria-label nút bật lại hồ sơ; {server} = mã hãng" },
  retire: { id: "admin.mcp.vendors.retire", defaultMessage: "Ngưng", description: "Nút ngưng hồ sơ" },
  restore: { id: "admin.mcp.vendors.restore", defaultMessage: "Bật lại", description: "Nút bật lại hồ sơ" },
  history: { id: "admin.mcp.vendors.history", defaultMessage: "Lịch sử", description: "Nút xem lịch sử phiên bản" },
});

const STATUS = {
  active: { text: MSG.active, cls: "bg-status-ok-bg text-status-ok" },
  retired: { text: MSG.retired, cls: "bg-line-soft text-muted" },
} as const;

function StatusForm({ row, onDone, onCancel }: { row: VendorProfileRow; onDone: (m: string) => void; onCancel: () => void }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const retiring = row.status === "active";
  const change = useMutation({
    mutationFn: () => (retiring ? vendorOAuthApi.retire : vendorOAuthApi.restore)(row.server_key, reason.trim()),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: vendorKeys.profiles });
      onDone(t(retiring ? MSG.retiredDone : MSG.restoredDone, { server: row.server_key }));
    },
  });
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm text-muted">
        {retiring ? t(MSG.retireNote) : t(MSG.restoreNote)}
      </p>
      <ReasonField id={`vendor-status-${row.server_key}`} value={reason} onChange={setReason} />
      {change.isError && <ErrorNote message={adminErrorMessage(change.error, t(MSG.statusError))} />}
      <div className="flex gap-2">
        <Button variant={retiring ? "danger" : "primary"} disabled={!reasonOk(reason) || change.isPending} onClick={() => change.mutate()}>
          {retiring ? t(MSG.confirmRetire) : t(MSG.confirmRestore)}
        </Button>
        <Button variant="ghost" onClick={onCancel}>{t(MSG.cancel)}</Button>
      </div>
    </div>
  );
}

function Versions({ serverKey }: { serverKey: string }) {
  const q = useQuery({ queryKey: vendorKeys.versions(serverKey), queryFn: () => vendorOAuthApi.versions(serverKey) });
  if (q.isLoading) return <Spinner label={t(MSG.historyLoading)} />;
  if (q.isError) return <ErrorNote message={adminErrorMessage(q.error, t(MSG.historyError))} />;
  return (
    <ol className="flex flex-col gap-1 text-xs text-muted" aria-label={t(MSG.historyAria, { server: serverKey })}>
      {q.data?.versions.map((v) => (
        <li key={v.version} data-i18n="user-content"><span className="font-semibold text-ink">{fmtVersion(v.version)}</span> · {v.action} · {v.actor} · {fmtDateTime(v.created_at)}{v.reason ? ` — ${v.reason}` : ""}</li>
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
      <h2 id="vendor-profiles-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
      <p className="text-sm text-muted">
        {t(MSG.intro)}
      </p>
      <SavedNote message={saved} />
      <Disclosure id="vendor-profile-new" open={adding} onToggle={() => { setSaved(""); setAdding((v) => !v); }}
        openLabel={t(MSG.addOpen)} closeLabel={t(MSG.addClose)}>
        <VendorProfileForm row={null} onDone={done} onCancel={() => setAdding(false)} />
      </Disclosure>
      {q.isLoading && <Spinner label={t(MSG.loading)} />}
      {q.isError && <ErrorNote message={adminErrorMessage(q.error, t(MSG.loadError))} />}
      {q.data && q.data.items.length === 0 && <EmptyState title={t(MSG.empty)} />}
      {current && mode && (
        <div className="rounded-2xl border border-line p-4">
          <h3 className="mb-3 text-sm font-semibold text-ink">{current.server_key}</h3>
          {mode.mode === "edit" && <VendorProfileForm key={current.version} row={current} onDone={done} onCancel={() => setMode(null)} />}
          {mode.mode === "status" && <StatusForm row={current} onDone={done} onCancel={() => setMode(null)} />}
          {mode.mode === "history" && <Versions serverKey={current.server_key} />}
        </div>
      )}
      {q.data && q.data.items.length > 0 && (
        <AdminTable caption={t(MSG.heading)} columns={[t(MSG.colVendor), t(MSG.colKind), t(MSG.colStatus), t(MSG.colVersion), t(MSG.colActions)]} minWidth="48rem">
          {q.data.items.map((r) => {
            const name = String((r.profile as { display_name?: string }).display_name ?? r.server_key);
            return (
              <tr key={r.server_key} className="border-t border-line-soft align-top">
                <td className="px-4 py-3 text-ink" data-i18n="user-content"><p className="font-semibold">{name}</p><p className="text-xs text-muted">{r.server_key}</p></td>
                <td className="px-4 py-3 text-muted">{r.kind}</td>
                <td className="px-4 py-3"><Badge className={STATUS[r.status].cls}>{t(STATUS[r.status].text)}</Badge></td>
                <td className="px-4 py-3 text-muted">{fmtVersion(r.version)} · {r.source} · {fmtDateTime(r.updated_at)}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap gap-2">
                    <Button variant="ghost" aria-label={t(MSG.editAria, { server: r.server_key })} onClick={() => open(r.server_key, "edit")}>{t(MSG.edit)}</Button>
                    <Button variant="ghost" aria-label={t(r.status === "active" ? MSG.retireAria : MSG.restoreAria, { server: r.server_key })}
                      onClick={() => open(r.server_key, "status")}>{r.status === "active" ? t(MSG.retire) : t(MSG.restore)}</Button>
                    <Button variant="ghost" aria-label={t(MSG.historyAria, { server: r.server_key })} onClick={() => open(r.server_key, "history")}>{t(MSG.history)}</Button>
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
