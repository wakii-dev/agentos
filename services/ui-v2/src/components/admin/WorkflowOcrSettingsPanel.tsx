/**
 * Khối "Lưu giữ tệp của quy trình" trên `/admin/settings` (factory S2b + GOV2).
 *
 * `workflow.ocr.retention_days` = số ngày giữ ảnh trang chứng từ đã OCR (mặc định 30).
 * `workflow.artifacts.retention_days.<nhóm>` = số ngày giữ tệp tải lên và kết quả chạy theo nhóm
 * dữ liệu mà quy trình khai báo (nhạy cảm / cá nhân / không cá nhân / chưa khai báo). Việc dọn
 * hằng ngày xoá tệp quá hạn, trừ tệp của lượt chạy còn chờ duyệt. Lưu trong DB, có hiệu lực ngay,
 * mọi thay đổi ghi kiểm toán.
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
  "workflow.artifacts.retention_days.sensitive": {
    label: "Số ngày giữ tệp — dữ liệu nhạy cảm",
    hint: "Tệp tải lên và kết quả chạy của quy trình có dữ liệu sức khoẻ, lương, bảo hiểm xã hội, trẻ em, CV… (1–3650 ngày).",
  },
  "workflow.artifacts.retention_days.personal": {
    label: "Số ngày giữ tệp — dữ liệu cá nhân",
    hint: "Quy trình có dữ liệu về một người cụ thể (khách hàng, nhân viên, tài khoản, nội dung ticket…) (1–3650 ngày).",
  },
  "workflow.artifacts.retention_days.business": {
    label: "Số ngày giữ tệp — dữ liệu không cá nhân",
    hint: "Quy trình chỉ khai báo dữ liệu nghiệp vụ không gắn với người (báo cáo quỹ, doanh số tổng hợp…) (1–3650 ngày).",
  },
  "workflow.artifacts.retention_days.unclassified": {
    label: "Số ngày giữ tệp — quy trình chưa khai báo dữ liệu",
    hint: "Quy trình không khai báo nhóm dữ liệu, và tệp tải lên chưa được lượt chạy nào dùng (1–3650 ngày).",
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
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được cấu hình lưu giữ tệp.")),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-workflow-ocr-heading">
      <h2 id="admin-workflow-ocr-heading" className="text-base font-semibold text-ink">Lưu giữ tệp của quy trình</h2>
      <p className="text-sm text-muted">
        Thời gian giữ ảnh OCR chứng từ, tệp tải lên và kết quả chạy, theo nhóm dữ liệu mà quy trình khai báo. Việc dọn
        hằng ngày xoá tệp quá hạn, trừ tệp của lượt chạy còn chờ duyệt. Áp dụng theo từng chuỗi, có hiệu lực ngay và được
        ghi kiểm toán.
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
      {settingsQ.isLoading && <Spinner label="Đang tải cấu hình lưu giữ tệp…" />}
      {settingsQ.isError && (
        <ErrorNote message={adminErrorMessage(settingsQ.error, "Không tải được cấu hình lưu giữ tệp.")} />
      )}
      {rows.length > 0 && (
        <AdminTable caption="Lưu giữ tệp của quy trình" columns={["Tham số", "Giá trị", "Nguồn", ""]} minWidth="48rem">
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
