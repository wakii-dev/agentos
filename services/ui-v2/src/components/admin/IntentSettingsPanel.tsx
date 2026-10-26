/**
 * Khối "Định tuyến ý định" trên `/admin/settings` (TD-1964 / capability registry R2b).
 *
 * Các cấu hình theo từng chuỗi mà bộ định tuyến đọc mỗi lượt chat:
 *  - `intent.card_language_mode` — mô hình quyết định đọc thẻ năng lực bằng tiếng Việt,
 *    tiếng Anh hay cả hai;
 *  - `intent.effectful_margin` — một quy trình (việc có tác động, ví dụ chạy đối soát) phải
 *    vượt lựa chọn an toàn (hỏi đáp, xem trạng thái…) bao nhiêu điểm thì mới tự chạy, gần hơn
 *    thì hệ thống hỏi lại;
 *  - `intent.decision_enabled` — bật mô hình quyết định (Stage B) cho chuỗi; mặc định tắt,
 *    chỉ bật khi bản so sánh mô hình (bake-off) đã chọn được một mô hình đạt cổng;
 *  - `intent.slot_model_fill` — cho mô hình nhỏ đề xuất giá trị trường mà máy chưa đọc được
 *    từ câu chat (giá trị luôn được kiểm và phải có trong câu); mặc định tắt.
 * Giá trị lưu trong DB, có hiệu lực ngay, mọi thay đổi ghi kiểm toán. Không có biến môi
 * trường: chưa đặt thì dùng mặc định của hệ thống.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import type { KbSetting, KbSettingValue } from "@/lib/adminKbSettingsApi";
import { intentSettingsApi } from "@/lib/adminIntentSettingsApi";
import { ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { KbSettingRow, type KbSettingCopy } from "@/components/admin/KbSettingRow";

const COPY: Record<string, KbSettingCopy> = {
  "intent.card_language_mode": {
    label: "Ngôn ngữ thẻ năng lực cho mô hình quyết định",
    hint: "vi: chỉ tiếng Việt · en: chỉ tiếng Anh (thẻ chưa duyệt bản EN dùng tên mặc định) · bilingual: cả hai.",
  },
  "intent.effectful_margin": {
    label: "Khoảng cách tối thiểu để tự chạy quy trình thay vì hỏi lại",
    hint: "Một quy trình phải hơn lựa chọn an toàn (hỏi đáp, xem trạng thái) ít nhất bấy nhiêu điểm thì hệ thống mới tự chạy; sát hơn thì hệ thống hỏi lại người dùng. Số càng lớn càng thận trọng.",
  },
  "intent.decision_enabled": {
    label: "Dùng mô hình quyết định để chọn việc",
    hint: "Tắt: hệ thống chọn bằng so khớp ví dụ và hỏi lại khi chưa chắc. Chỉ bật khi báo cáo so sánh mô hình (bake-off) đã có mô hình đạt cổng chọn.",
  },
  "intent.slot_model_fill": {
    label: "Cho mô hình đề xuất thông tin còn thiếu từ câu chat",
    hint: "Máy luôn tự đọc ngày, kỳ, mã trước. Bật thì mô hình nhỏ đề xuất thêm các trường chữ/số còn thiếu; giá trị phải có trong câu và đúng định dạng, nếu không hệ thống hỏi lại.",
  },
};

function copyOf(s: KbSetting): KbSettingCopy {
  return COPY[s.key] ?? { label: s.key, hint: "" };
}

function wireValue(value: KbSettingValue): string | number | boolean | null {
  return typeof value === "number" || typeof value === "string" || typeof value === "boolean"
    ? value
    : null;
}

export function IntentSettingsPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const settingsQ = useQuery({
    queryKey: ["admin", "intent-settings", tenantId] as const,
    queryFn: () => intentSettingsApi.get(tenantId),
    enabled: Boolean(tenantId),
  });

  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);

  const save = useMutation({
    mutationFn: ({ key, value }: { key: string; value: KbSettingValue }) =>
      intentSettingsApi.set(tenantId, key, wireValue(value)),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (_view, { key }) => {
      setSaved(`Đã lưu “${COPY[key]?.label ?? key}” cho chuỗi ${tenantId}.`);
      qc.invalidateQueries({ queryKey: ["admin", "intent-settings", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được cấu hình định tuyến ý định.")),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-intent-heading">
      <h2 id="admin-intent-heading" className="text-base font-semibold text-ink">Định tuyến ý định</h2>
      <p className="text-sm text-muted">
        Cách hệ thống hiểu một câu chat và quyết định chạy quy trình, trả lời hay hỏi lại. Áp dụng theo từng chuỗi,
        có hiệu lực ngay và được ghi kiểm toán. Chưa đặt thì dùng giá trị mặc định.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="admin-intent-tenant">
          <SelectInput
            id="admin-intent-tenant"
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
      {settingsQ.isLoading && <Spinner label="Đang tải cấu hình định tuyến ý định…" />}
      {settingsQ.isError && (
        <ErrorNote message={adminErrorMessage(settingsQ.error, "Không tải được cấu hình định tuyến ý định.")} />
      )}
      {rows.length > 0 && (
        <AdminTable caption="Định tuyến ý định" columns={["Tham số", "Giá trị", "Nguồn", ""]} minWidth="48rem">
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
