/**
 * Màn "Cấu hình nền tảng" — cờ tính năng theo từng chuỗi (tenant).
 *
 * Khác màn `/settings` (tuỳ chọn của một người): đây là cấu hình cấp nền tảng,
 * chỉ `admin_flags.manage`. Chọn chuỗi đích rồi bật/tắt từng cờ; một override
 * theo chuỗi THẮNG giá trị env/mặc định và có hiệu lực ngay (không cần triển
 * khai lại).
 *
 * Hai loại cờ cần cẩn trọng — đây là lý do màn này không chỉ là một dãy công tắc:
 *   • `risk="live_action"` — bật là cho phép **tác động thật ra ngoài** (nộp
 *     cổng thuế, đăng mạng xã hội, crawl trang đối thủ). Phải xác nhận thêm
 *     một bước.
 *   • `security_sensitive` — override có thể **nới một biện pháp bảo vệ PII**
 *     (tắt che dữ liệu, cho chạm dữ liệu thật). Hiện cảnh báo tại dòng.
 * Mọi lần bật/tắt đều được backend ghi kiểm toán kèm người thực hiện.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  adminApi, adminErrorMessage, flagDescription, flagLabel, sourceLabel, type TenantFlag,
} from "@/lib/adminApi";
import { Badge, Button, Card, ErrorNote, Field, Spinner } from "@/components/ui";
import { CheckboxField, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { SETTINGS_SHARED_MSG } from "@/components/admin/KbSettingsPanel.messages";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  saved: { id: "admin.flags.saved", defaultMessage: "Đã {state, select, on {bật} other {tắt}} “{label}” cho chuỗi {entity}.", description: "Thông báo đổi cờ; {state} = on|off, {label} = tên cờ, {entity} = mã chuỗi" },
  saveError: { id: "admin.flags.save-error", defaultMessage: "Không đổi được cờ tính năng.", description: "Lỗi đổi cờ" },
  title: { id: "admin.flags.title", defaultMessage: "Cờ tính năng theo chuỗi", description: "Tiêu đề màn cờ tính năng" },
  intro: { id: "admin.flags.intro", defaultMessage: "Giá trị đặt ở đây là override <strong>riêng cho chuỗi đã chọn</strong> và thắng cấu hình môi trường. Mọi lần bật/tắt được ghi kiểm toán.", description: "Mô tả màn cờ; thẻ <strong> in đậm" },
  confirmTitle: { id: "admin.flags.confirm-title", defaultMessage: "Xác nhận bật “{label}”", description: "Tiêu đề hộp xác nhận bật cờ hành động thật" },
  confirmBody: { id: "admin.flags.confirm-body", defaultMessage: "Đây là cờ <strong>hành động thật</strong>: bật lên là hệ thống sẽ thực hiện tác động ra bên ngoài (không đảo ngược được) cho chuỗi <strong>{entity}</strong>.", description: "Nội dung xác nhận; {entity} = mã chuỗi; thẻ <strong> in đậm" },
  enabling: { id: "admin.flags.enabling", defaultMessage: "Đang bật…", description: "Nút xác nhận khi đang gửi" },
  confirm: { id: "admin.flags.confirm", defaultMessage: "Tôi hiểu, bật cờ", description: "Nút xác nhận bật cờ" },
  cancel: { id: "admin.flags.cancel", defaultMessage: "Huỷ", description: "Nút huỷ xác nhận" },
  loading: { id: "admin.flags.loading", defaultMessage: "Đang tải cờ tính năng…", description: "Spinner tải cờ" },
  loadError: { id: "admin.flags.load-error", defaultMessage: "Không tải được cờ tính năng.", description: "Lỗi tải cờ" },
  liveAction: { id: "admin.flags.live-action", defaultMessage: "Hành động thật", description: "Badge cờ tác động thật ra ngoài" },
  sensitive: { id: "admin.flags.security-sensitive", defaultMessage: "Nhạy cảm bảo mật", description: "Badge cờ nhạy cảm bảo mật" },
  sensitiveNote: { id: "admin.flags.security-sensitive-note", defaultMessage: "Override cờ này có thể nới một biện pháp bảo vệ dữ liệu cá nhân — thay đổi được ghi kiểm toán.", description: "Cảnh báo cờ nhạy cảm" },
});

interface Pending {
  flag: TenantFlag;
  enabled: boolean;
}

export function TenantFlagsPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const flagsQ = useQuery({
    queryKey: ["admin", "tenant-flags", tenantId],
    queryFn: () => adminApi.listTenantFlags(tenantId),
    enabled: Boolean(tenantId),
  });

  // Dep là `tenantsQ.data` (định danh ổn định), không phải biểu thức `?? []`.
  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);
  const tenants = tenantRows ?? [];

  const setFlag = useMutation({
    mutationFn: ({ flagKey, enabled }: { flagKey: string; enabled: boolean }) =>
      adminApi.setTenantFlag(tenantId, flagKey, enabled),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (flag) => {
      setPending(null);
      setSaved(t(MSG.saved, { state: flag.enabled ? "on" : "off", label: flagLabel(flag), entity: tenantId }));
      qc.invalidateQueries({ queryKey: ["admin", "tenant-flags", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  /** Bật một cờ hành-động-thật phải xác nhận thêm; còn lại áp ngay. */
  const request = (flag: TenantFlag, enabled: boolean) => {
    if (enabled && flag.risk === "live_action") {
      setPending({ flag, enabled });
      return;
    }
    setFlag.mutate({ flagKey: flag.key, enabled });
  };

  const flags = flagsQ.data ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-flags-heading">
      <h2 id="admin-flags-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      <p className="text-sm text-muted">
        {tNode(MSG.intro, { strong: (chunks) => <strong>{chunks}</strong> })}
      </p>

      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(SETTINGS_SHARED_MSG.tenantField)} id="admin-flags-tenant">
          <SelectInput
            id="admin-flags-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setPending(null); setSaved(""); setError(""); }}
          >
            {tenants.map((tn) => (
              <option key={tn.slug} value={tn.slug}>{tn.sub_label || tn.display_name || tn.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {pending && (
        <Card className="border-status-warn">
          <div className="flex flex-col gap-3" role="alertdialog" aria-labelledby="flag-confirm-title">
            <h3 id="flag-confirm-title" className="text-base font-semibold text-status-warn">
              {t(MSG.confirmTitle, { label: flagLabel(pending.flag) })}
            </h3>
            <p className="text-sm text-ink">
              {tNode(MSG.confirmBody, { entity: tenantId, strong: (chunks) => <strong>{chunks}</strong> })}
            </p>
            <p className="text-xs text-muted">{flagDescription(pending.flag) ?? pending.flag.description}</p>
            <div className="flex flex-wrap gap-3">
              <Button
                type="button"
                disabled={setFlag.isPending}
                onClick={() => setFlag.mutate({ flagKey: pending.flag.key, enabled: true })}
              >
                {setFlag.isPending ? t(MSG.enabling) : t(MSG.confirm)}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setPending(null)}>{t(MSG.cancel)}</Button>
            </div>
          </div>
        </Card>
      )}

      {flagsQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {flagsQ.isError && <ErrorNote message={adminErrorMessage(flagsQ.error, t(MSG.loadError))} />}

      <div className="flex flex-col gap-3">
        {flags.map((f) => (
          <Card key={f.key} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <CheckboxField
                id={`flag-${f.key}`}
                label={flagLabel(f)}
                checked={f.enabled}
                disabled={setFlag.isPending}
                onChange={(e) => request(f, e.target.checked)}
              />
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {f.risk === "live_action" && (
                  <Badge className="bg-status-err-bg text-status-err">{t(MSG.liveAction)}</Badge>
                )}
                {f.security_sensitive && (
                  <Badge className="bg-status-warn-bg text-status-warn">{t(MSG.sensitive)}</Badge>
                )}
                <Badge className={f.source === "tenant" ? "bg-status-info-bg text-status-info" : "bg-card-2 text-muted"}>
                  {sourceLabel(f.source)}
                </Badge>
              </div>
            </div>
            {flagDescription(f) && <p className="text-sm text-muted">{flagDescription(f)}</p>}
            <p className="font-mono text-xs text-muted">{f.key}</p>
            {f.security_sensitive && (
              <p className="text-xs text-status-warn">
                {t(MSG.sensitiveNote)}
              </p>
            )}
          </Card>
        ))}
      </div>
    </section>
  );
}
