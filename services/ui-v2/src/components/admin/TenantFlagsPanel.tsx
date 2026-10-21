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
      setSaved(`Đã ${flag.enabled ? "bật" : "tắt"} “${flagLabel(flag)}” cho chuỗi ${tenantId}.`);
      qc.invalidateQueries({ queryKey: ["admin", "tenant-flags", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không đổi được cờ tính năng.")),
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
      <h2 id="admin-flags-heading" className="text-base font-semibold text-ink">Cờ tính năng theo chuỗi</h2>
      <p className="text-sm text-muted">
        Giá trị đặt ở đây là override <strong>riêng cho chuỗi đã chọn</strong> và thắng cấu hình môi trường.
        Mọi lần bật/tắt được ghi kiểm toán.
      </p>

      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="admin-flags-tenant">
          <SelectInput
            id="admin-flags-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setPending(null); setSaved(""); setError(""); }}
          >
            {tenants.map((t) => (
              <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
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
              Xác nhận bật “{flagLabel(pending.flag)}”
            </h3>
            <p className="text-sm text-ink">
              Đây là cờ <strong>hành động thật</strong>: bật lên là hệ thống sẽ thực hiện tác động ra bên ngoài
              (không đảo ngược được) cho chuỗi <strong>{tenantId}</strong>.
            </p>
            <p className="text-xs text-muted">{flagDescription(pending.flag) ?? pending.flag.description}</p>
            <div className="flex flex-wrap gap-3">
              <Button
                type="button"
                disabled={setFlag.isPending}
                onClick={() => setFlag.mutate({ flagKey: pending.flag.key, enabled: true })}
              >
                {setFlag.isPending ? "Đang bật…" : "Tôi hiểu, bật cờ"}
              </Button>
              <Button type="button" variant="ghost" onClick={() => setPending(null)}>Huỷ</Button>
            </div>
          </div>
        </Card>
      )}

      {flagsQ.isLoading && <Spinner label="Đang tải cờ tính năng…" />}
      {flagsQ.isError && <ErrorNote message={adminErrorMessage(flagsQ.error, "Không tải được cờ tính năng.")} />}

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
                  <Badge className="bg-status-err-bg text-status-err">Hành động thật</Badge>
                )}
                {f.security_sensitive && (
                  <Badge className="bg-status-warn-bg text-status-warn">Nhạy cảm bảo mật</Badge>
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
                Override cờ này có thể nới một biện pháp bảo vệ dữ liệu cá nhân — thay đổi được ghi kiểm toán.
              </p>
            )}
          </Card>
        ))}
      </div>
    </section>
  );
}
