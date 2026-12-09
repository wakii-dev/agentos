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
import type { KbSettingValue } from "@/lib/adminKbSettingsApi";
import { intentSettingsApi } from "@/lib/adminIntentSettingsApi";
import { ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { KbSettingRow, type KbSettingCopy } from "@/components/admin/KbSettingRow";
import { SETTINGS_SHARED_MSG, SETTING_COLUMNS } from "@/components/admin/KbSettingsPanel.messages";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  cardLangLabel: { id: "admin.intent.card-language-label", defaultMessage: "Ngôn ngữ thẻ năng lực cho mô hình quyết định", description: "Nhãn intent.card_language_mode" },
  cardLangHint: { id: "admin.intent.card-language-hint", defaultMessage: "vi: chỉ tiếng Việt · en: chỉ tiếng Anh (thẻ chưa duyệt bản EN dùng tên mặc định) · bilingual: cả hai.", description: "Gợi ý intent.card_language_mode (giữ nguyên giá trị vi/en/bilingual)" },
  marginLabel: { id: "admin.intent.margin-label", defaultMessage: "Khoảng cách tối thiểu để tự chạy quy trình thay vì hỏi lại", description: "Nhãn intent.effectful_margin" },
  marginHint: { id: "admin.intent.margin-hint", defaultMessage: "Một quy trình phải hơn lựa chọn an toàn (hỏi đáp, xem trạng thái) ít nhất bấy nhiêu điểm thì hệ thống mới tự chạy; sát hơn thì hệ thống hỏi lại người dùng. Số càng lớn càng thận trọng.", description: "Gợi ý intent.effectful_margin" },
  decisionLabel: { id: "admin.intent.decision-label", defaultMessage: "Dùng mô hình quyết định để chọn việc", description: "Nhãn intent.decision_enabled" },
  decisionHint: { id: "admin.intent.decision-hint", defaultMessage: "Tắt: hệ thống chọn bằng so khớp ví dụ và hỏi lại khi chưa chắc. Chỉ bật khi báo cáo so sánh mô hình (bake-off) đã có mô hình đạt cổng chọn.", description: "Gợi ý intent.decision_enabled" },
  slotLabel: { id: "admin.intent.slot-label", defaultMessage: "Cho mô hình đề xuất thông tin còn thiếu từ câu chat", description: "Nhãn intent.slot_model_fill" },
  slotHint: { id: "admin.intent.slot-hint", defaultMessage: "Máy luôn tự đọc ngày, kỳ, mã trước. Bật thì mô hình nhỏ đề xuất thêm các trường chữ/số còn thiếu; giá trị phải có trong câu và đúng định dạng, nếu không hệ thống hỏi lại.", description: "Gợi ý intent.slot_model_fill" },
  deriveHostsLabel: { id: "admin.intent.derive-hosts-label", defaultMessage: "Tên miền được phép cho liên kết {name}", description: "Nhãn danh sách tên miền theo loại liên kết; {name} = tên cấu hình" },
  deriveHostsHint: { id: "admin.intent.derive-hosts-hint", defaultMessage: "Nhập tên miền, cách nhau bằng dấu phẩy.", description: "Cách nhập danh sách tên miền" },
  invalidStored: { id: "admin.intent.invalid-stored", defaultMessage: "Giá trị đã lưu “{raw}” không hợp lệ ({error}). Hệ thống chỉ áp dụng giá trị hợp lệ. Sửa rồi lưu lại.", description: "Cảnh báo cấu hình định tuyến không hợp lệ; {raw} = giá trị đã lưu; {error} = lý do" },
  saved: { id: "admin.intent.saved", defaultMessage: "Đã lưu “{label}” cho chuỗi {entity}.", description: "Thông báo lưu xong; {label} = tên tham số, {entity} = mã chuỗi" },
  saveError: { id: "admin.intent.save-error", defaultMessage: "Không lưu được cấu hình định tuyến ý định.", description: "Lỗi lưu" },
  title: { id: "admin.intent.title", defaultMessage: "Định tuyến ý định", description: "Tiêu đề khối + caption bảng" },
  intro: { id: "admin.intent.intro", defaultMessage: "Cách hệ thống hiểu một câu chat và quyết định chạy quy trình, trả lời hay hỏi lại. Áp dụng theo từng chuỗi, có hiệu lực ngay và được ghi kiểm toán. Chưa đặt thì dùng giá trị mặc định.", description: "Mô tả khối định tuyến ý định" },
  loading: { id: "admin.intent.loading", defaultMessage: "Đang tải cấu hình định tuyến ý định…", description: "Spinner tải" },
  loadError: { id: "admin.intent.load-error", defaultMessage: "Không tải được cấu hình định tuyến ý định.", description: "Lỗi tải" },
});

const COPY: Record<string, { label: MessageDescriptor; hint: MessageDescriptor }> = {
  "intent.card_language_mode": { label: MSG.cardLangLabel, hint: MSG.cardLangHint },
  "intent.effectful_margin": { label: MSG.marginLabel, hint: MSG.marginHint },
  "intent.decision_enabled": { label: MSG.decisionLabel, hint: MSG.decisionHint },
  "intent.slot_model_fill": { label: MSG.slotLabel, hint: MSG.slotHint },
};

const DERIVE_HOSTS_PREFIX = "intent.derive_hosts.";

/** Dịch lúc gọi (không lúc nạp module) để đổi ngôn ngữ có hiệu lực ngay. */
function copyOf(key: string): KbSettingCopy {
  const copy = COPY[key];
  if (copy) return { label: t(copy.label), hint: t(copy.hint) };
  if (key.startsWith(DERIVE_HOSTS_PREFIX)) {
    return {
      label: t(MSG.deriveHostsLabel, { name: key.slice(DERIVE_HOSTS_PREFIX.length) }),
      hint: t(MSG.deriveHostsHint),
    };
  }
  return { label: key, hint: "" };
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
      setSaved(t(MSG.saved, { label: copyOf(key).label, entity: tenantId }));
      qc.invalidateQueries({ queryKey: ["admin", "intent-settings", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-intent-heading">
      <h2 id="admin-intent-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      <p className="text-sm text-muted">
        {t(MSG.intro)}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(SETTINGS_SHARED_MSG.tenantField)} id="admin-intent-tenant">
          <SelectInput
            id="admin-intent-tenant"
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
              key={s.key} setting={s} copy={copyOf(s.key)} busy={save.isPending}
              invalidStoredMessage={MSG.invalidStored}
              onSave={(value) => save.mutate({ key: s.key, value })}
            />
          ))}
        </AdminTable>
      )}
    </section>
  );
}
