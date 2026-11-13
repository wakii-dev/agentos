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
import { SETTINGS_SHARED_MSG, SETTING_COLUMNS } from "@/components/admin/KbSettingsPanel.messages";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  ocrLabel: { id: "admin.ocr.ocr-retention-label", defaultMessage: "Số ngày giữ ảnh trang chứng từ đã OCR", description: "Nhãn workflow.ocr.retention_days" },
  ocrHint: { id: "admin.ocr.ocr-retention-hint", defaultMessage: "Ảnh từng trang mà hệ thống tạo ra để đọc chữ chứng từ trong quy trình. Quá số ngày này, việc dọn hằng ngày sẽ xoá ảnh (1–365 ngày).", description: "Gợi ý workflow.ocr.retention_days" },
  sensitiveLabel: { id: "admin.ocr.sensitive-label", defaultMessage: "Số ngày giữ tệp — dữ liệu nhạy cảm", description: "Nhãn thời hạn giữ tệp nhóm dữ liệu nhạy cảm" },
  sensitiveHint: { id: "admin.ocr.sensitive-hint", defaultMessage: "Tệp tải lên và kết quả chạy của quy trình có dữ liệu sức khoẻ, lương, bảo hiểm xã hội, trẻ em, CV… (1–3650 ngày).", description: "Gợi ý nhóm dữ liệu nhạy cảm" },
  personalLabel: { id: "admin.ocr.personal-label", defaultMessage: "Số ngày giữ tệp — dữ liệu cá nhân", description: "Nhãn thời hạn giữ tệp nhóm dữ liệu cá nhân" },
  personalHint: { id: "admin.ocr.personal-hint", defaultMessage: "Quy trình có dữ liệu về một người cụ thể (khách hàng, nhân viên, tài khoản, nội dung ticket…) (1–3650 ngày).", description: "Gợi ý nhóm dữ liệu cá nhân" },
  businessLabel: { id: "admin.ocr.business-label", defaultMessage: "Số ngày giữ tệp — dữ liệu không cá nhân", description: "Nhãn thời hạn giữ tệp nhóm dữ liệu nghiệp vụ" },
  businessHint: { id: "admin.ocr.business-hint", defaultMessage: "Quy trình chỉ khai báo dữ liệu nghiệp vụ không gắn với người (báo cáo quỹ, doanh số tổng hợp…) (1–3650 ngày).", description: "Gợi ý nhóm dữ liệu nghiệp vụ" },
  unclassifiedLabel: { id: "admin.ocr.unclassified-label", defaultMessage: "Số ngày giữ tệp — quy trình chưa khai báo dữ liệu", description: "Nhãn thời hạn giữ tệp khi quy trình chưa khai báo nhóm dữ liệu" },
  unclassifiedHint: { id: "admin.ocr.unclassified-hint", defaultMessage: "Quy trình không khai báo nhóm dữ liệu, và tệp tải lên chưa được lượt chạy nào dùng (1–3650 ngày).", description: "Gợi ý nhóm chưa khai báo (lượt chạy = ca làm)" },
  saved: { id: "admin.ocr.saved", defaultMessage: "Đã lưu “{label}” cho chuỗi {entity}.", description: "Thông báo lưu xong; {label} = tên tham số, {entity} = mã chuỗi" },
  saveError: { id: "admin.ocr.save-error", defaultMessage: "Không lưu được cấu hình lưu giữ tệp.", description: "Lỗi lưu" },
  title: { id: "admin.ocr.title", defaultMessage: "Lưu giữ tệp của quy trình", description: "Tiêu đề khối + caption bảng" },
  intro: { id: "admin.ocr.intro", defaultMessage: "Thời gian giữ ảnh OCR chứng từ, tệp tải lên và kết quả chạy, theo nhóm dữ liệu mà quy trình khai báo. Việc dọn hằng ngày xoá tệp quá hạn, trừ tệp của lượt chạy còn chờ duyệt. Áp dụng theo từng chuỗi, có hiệu lực ngay và được ghi kiểm toán.", description: "Mô tả khối lưu giữ tệp" },
  loading: { id: "admin.ocr.loading", defaultMessage: "Đang tải cấu hình lưu giữ tệp…", description: "Spinner tải" },
  loadError: { id: "admin.ocr.load-error", defaultMessage: "Không tải được cấu hình lưu giữ tệp.", description: "Lỗi tải" },
});

const COPY: Record<string, { label: MessageDescriptor; hint: MessageDescriptor }> = {
  "workflow.ocr.retention_days": { label: MSG.ocrLabel, hint: MSG.ocrHint },
  "workflow.artifacts.retention_days.sensitive": { label: MSG.sensitiveLabel, hint: MSG.sensitiveHint },
  "workflow.artifacts.retention_days.personal": { label: MSG.personalLabel, hint: MSG.personalHint },
  "workflow.artifacts.retention_days.business": { label: MSG.businessLabel, hint: MSG.businessHint },
  "workflow.artifacts.retention_days.unclassified": { label: MSG.unclassifiedLabel, hint: MSG.unclassifiedHint },
};

/** Dịch lúc gọi (không lúc nạp module) để đổi ngôn ngữ có hiệu lực ngay. */
function copyOf(s: KbSetting): KbSettingCopy {
  const c = COPY[s.key];
  return c ? { label: t(c.label), hint: t(c.hint) } : { label: s.key, hint: "" };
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
      setSaved(t(MSG.saved, { label: COPY[key] ? t(COPY[key].label) : key, entity: tenantId }));
      qc.invalidateQueries({ queryKey: ["admin", "workflow-ocr-settings", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-workflow-ocr-heading">
      <h2 id="admin-workflow-ocr-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      <p className="text-sm text-muted">
        {t(MSG.intro)}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(SETTINGS_SHARED_MSG.tenantField)} id="admin-workflow-ocr-tenant">
          <SelectInput
            id="admin-workflow-ocr-tenant"
            value={tenantId}
            onChange={(e) => { setTenantId(e.target.value); setSaved(""); setError(""); }}
          >
            {(tenantRows ?? []).map((tn) => (
              <option key={tn.slug} value={tn.slug}>{tn.sub_label || tn.display_name || tn.slug}</option>
            ))}
          </SelectInput>
        </Field>
      </div>
      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {settingsQ.isLoading && <Spinner label={t(MSG.loading)} />}
      {settingsQ.isError && (
        <ErrorNote message={adminErrorMessage(settingsQ.error, t(MSG.loadError))} />
      )}
      {rows.length > 0 && (
        <AdminTable caption={t(MSG.title)} columns={[...SETTING_COLUMNS.map((m) => t(m)), ""]} minWidth="48rem">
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
