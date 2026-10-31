/**
 * Khối "Ngân sách bài dạy" trên `/admin/settings` (spec teach-compose-v2 OQ-RF1-1).
 *
 * Một bài dạy việc (Dạy việc v3) KHÔNG bị giới hạn số lượt chat mỗi giờ; thay vào đó mỗi
 * lượt dạy (từ lúc bắt đầu tới khi nghỉ quá "thời gian nghỉ") có một hạn mức token model.
 * Hết hạn mức ⇒ lượt chat kế tiếp bị từ chối kèm câu giải thích; nghỉ đủ lâu thì dạy tiếp
 * với hạn mức mới. Giá trị theo từng chuỗi, lưu trong DB, mọi thay đổi ghi kiểm toán;
 * biến môi trường chỉ là giá trị khởi tạo.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import type { KbSetting, KbSettingValue } from "@/lib/adminKbSettingsApi";
import { teachLessonSettingsApi } from "@/lib/adminTeachLessonSettingsApi";
import { ErrorNote, Field, Spinner } from "@/components/ui";
import { AdminTable, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { KbSettingRow, type KbSettingCopy } from "@/components/admin/KbSettingRow";
import { SETTINGS_SHARED_MSG, SETTING_COLUMNS } from "@/components/admin/KbSettingsPanel.messages";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  budgetLabel: { id: "admin.teach-lesson.token-budget-label", defaultMessage: "Hạn mức token mỗi lượt dạy", description: "Nhãn teach.lesson.token_budget" },
  budgetHint: { id: "admin.teach-lesson.token-budget-hint", defaultMessage: "Tổng token model một bài dạy được dùng trong một lượt dạy. Hết hạn mức thì lượt chat kế tiếp bị từ chối, có giải thích.", description: "Gợi ý teach.lesson.token_budget" },
  idleLabel: { id: "admin.teach-lesson.idle-timeout-label", defaultMessage: "Thời gian nghỉ kết thúc lượt dạy", description: "Nhãn teach.lesson.idle_timeout_min" },
  idleHint: { id: "admin.teach-lesson.idle-timeout-hint", defaultMessage: "Không chat trong bài dạy quá số phút này thì lượt dạy kết thúc; lần dạy tiếp theo có lại đủ hạn mức.", description: "Gợi ý teach.lesson.idle_timeout_min" },
  saved: { id: "admin.teach-lesson.saved", defaultMessage: "Đã lưu “{label}” cho chuỗi {entity}.", description: "Thông báo lưu xong; {label} = tên tham số, {entity} = mã chuỗi" },
  saveError: { id: "admin.teach-lesson.save-error", defaultMessage: "Không lưu được ngân sách bài dạy.", description: "Lỗi lưu" },
  title: { id: "admin.teach-lesson.title", defaultMessage: "Ngân sách bài dạy", description: "Tiêu đề khối + caption bảng" },
  intro: { id: "admin.teach-lesson.intro", defaultMessage: "Bài dạy việc không giới hạn số lượt chat. Mỗi lượt dạy có một hạn mức token model; nghỉ quá thời gian dưới đây thì lượt dạy mới bắt đầu với hạn mức đầy đủ. Thay đổi có hiệu lực ngay và được ghi kiểm toán.", description: "Mô tả khối ngân sách bài dạy" },
  loading: { id: "admin.teach-lesson.loading", defaultMessage: "Đang tải ngân sách bài dạy…", description: "Spinner tải" },
  loadError: { id: "admin.teach-lesson.load-error", defaultMessage: "Không tải được ngân sách bài dạy.", description: "Lỗi tải" },
});

const COPY: Record<string, { label: MessageDescriptor; hint: MessageDescriptor }> = {
  "teach.lesson.token_budget": { label: MSG.budgetLabel, hint: MSG.budgetHint },
  "teach.lesson.idle_timeout_min": { label: MSG.idleLabel, hint: MSG.idleHint },
};

/** Dịch lúc gọi (không lúc nạp module) để đổi ngôn ngữ có hiệu lực ngay. */
function copyOf(s: KbSetting): KbSettingCopy {
  const c = COPY[s.key];
  return c ? { label: t(c.label), hint: t(c.hint) } : { label: s.key, hint: "" };
}

export function TeachLessonSettingsPanel() {
  const qc = useQueryClient();
  const [tenantId, setTenantId] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const tenantsQ = useQuery({ queryKey: ["admin", "tenants"], queryFn: () => adminApi.adminListTenants() });
  const qk = ["admin", "teach-lesson-settings", tenantId] as const;
  const settingsQ = useQuery({
    queryKey: qk,
    queryFn: () => teachLessonSettingsApi.get(tenantId),
    enabled: Boolean(tenantId),
  });

  const tenantRows = tenantsQ.data;
  useEffect(() => {
    if (!tenantId && tenantRows && tenantRows.length > 0) setTenantId(tenantRows[0].slug);
  }, [tenantRows, tenantId]);

  const save = useMutation({
    mutationFn: ({ key, value }: { key: string; value: KbSettingValue }) =>
      teachLessonSettingsApi.set(tenantId, key, typeof value === "number" ? value : null),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (_view, { key }) => {
      setSaved(t(MSG.saved, { label: COPY[key] ? t(COPY[key].label) : key, entity: tenantId }));
      qc.invalidateQueries({ queryKey: ["admin", "teach-lesson-settings", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-teach-lesson-heading">
      <h2 id="admin-teach-lesson-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      <p className="text-sm text-muted">
        {t(MSG.intro)}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label={t(SETTINGS_SHARED_MSG.tenantField)} id="admin-teach-lesson-tenant">
          <SelectInput
            id="admin-teach-lesson-tenant"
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
