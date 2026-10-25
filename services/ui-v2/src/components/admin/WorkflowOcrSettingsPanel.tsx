/**
 * Khối "Ảnh OCR chứng từ" trên `/admin/settings` (factory S2b).
 *
 * Khi một quy trình đọc chứng từ dạng ảnh/PDF scan, hệ thống lưu tạm ảnh từng trang (trong vùng
 * dữ liệu của chuỗi) để mô hình đọc chữ. Cấu hình `workflow.ocr.retention_days` = số ngày giữ
 * các ảnh đó; việc dọn hằng ngày xoá ảnh quá hạn. Lưu trong DB, có hiệu lực ngay, mọi thay đổi
 * ghi kiểm toán. Chưa đặt thì dùng mặc định 30 ngày.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import type { KbSetting, KbSettingValue } from "@/lib/adminKbSettingsApi";
import { workflowOcrSettingsApi } from "@/lib/adminWorkflowOcrSettingsApi";
import { ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { KbSettingRow, type KbSettingCopy } from "@/components/admin/KbSettingRow";

const COPY: Record<string, KbSettingCopy> = {
  "workflow.ocr.retention_days": {
    label: "Số ngày giữ ảnh trang chứng từ đã OCR",
    hint: "Ảnh từng trang mà hệ thống tạo ra để đọc chữ chứng từ trong quy trình. Quá số ngày này, việc dọn hằng ngày sẽ xoá ảnh (1–365 ngày).",
  },
};

function copyOf(s: KbSetting): KbSettingCopy {
  return COPY[s.key] ?? { label: s.key, hint: "" };
}

function wireValue(value: KbSettingValue): number | null {
  return typeof value === "number" ? value : null;
}

export function WorkflowOcrSettingsPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const settingsQ = useQuery({
    queryKey: ["admin", "workflow-ocr-settings", tenantId] as const,
    queryFn: () => workflowOcrSettingsApi.get(tenantId),
    enabled: Boolean(tenantId),
  });

  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);

  const save = useMutation({
    mutationFn: ({ key, value }: { key: string; value: KbSettingValue }) =>
      workflowOcrSettingsApi.set(tenantId, key, wireValue(value)),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (_view, { key }) => {
      setSaved(`Đã lưu “${COPY[key]?.label ?? key}” cho chuỗi ${tenantId}.`);
      qc.invalidateQueries({ queryKey: ["admin", "workflow-ocr-settings", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được cấu hình ảnh OCR chứng từ.")),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-workflow-ocr-heading">
      <h2 id="admin-workflow-ocr-heading" className="text-base font-semibold text-ink">Ảnh OCR chứng từ</h2>
      <p className="text-sm text-muted">
        Thời gian giữ ảnh trang mà quy trình tạo ra khi đọc chứng từ dạng ảnh/PDF scan. Áp dụng theo từng chuỗi,
        có hiệu lực ngay và được ghi kiểm toán. Chưa đặt thì giữ 30 ngày.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="admin-workflow-ocr-tenant">
          <SelectInput
            id="admin-workflow-ocr-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); }}
          >
            {(tenantRows ?? []).map((t) => (
              <option key={t.slug} value={t.slug}>{t.sub_label || t.display_name || t.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {settingsQ.isLoading && <Spinner label="Đang tải cấu hình ảnh OCR chứng từ…" />}
      {settingsQ.isError && (
        <ErrorNote message={adminErrorMessage(settingsQ.error, "Không tải được cấu hình ảnh OCR chứng từ.")} />
      )}
      {rows.length > 0 && (
        <AdminTable caption="Ảnh OCR chứng từ" columns={["Tham số", "Giá trị", "Nguồn", ""]} minWidth="48rem">
          {rows.map((s) => (
            <KbSettingRow
              key={s.key} setting={s} copy={copyOf(s)} busy={save.isPending}
              onSave={(value) => save.mutate({ key: s.key, value })}
            />
          ))}
        </AdminTable>
      )}
    </section>
  );
}
