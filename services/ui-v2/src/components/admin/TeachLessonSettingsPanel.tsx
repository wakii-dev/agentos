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

const COPY: Record<string, KbSettingCopy> = {
  "teach.lesson.token_budget": {
    label: "Hạn mức token mỗi lượt dạy",
    hint: "Tổng token model một bài dạy được dùng trong một lượt dạy. Hết hạn mức thì lượt chat kế tiếp bị từ chối, có giải thích.",
  },
  "teach.lesson.idle_timeout_min": {
    label: "Thời gian nghỉ kết thúc lượt dạy",
    hint: "Không chat trong bài dạy quá số phút này thì lượt dạy kết thúc; lần dạy tiếp theo có lại đủ hạn mức.",
  },
};

function copyOf(s: KbSetting): KbSettingCopy {
  return COPY[s.key] ?? { label: s.key, hint: "" };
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
      setSaved(`Đã lưu “${COPY[key]?.label ?? key}” cho chuỗi ${tenantId}.`);
      qc.invalidateQueries({ queryKey: ["admin", "teach-lesson-settings", tenantId] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được ngân sách bài dạy.")),
  });

  const rows = settingsQ.data?.settings ?? [];
  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-teach-lesson-heading">
      <h2 id="admin-teach-lesson-heading" className="text-base font-semibold text-ink">Ngân sách bài dạy</h2>
      <p className="text-sm text-muted">
        Bài dạy việc không giới hạn số lượt chat. Mỗi lượt dạy có một hạn mức token model; nghỉ quá thời gian
        dưới đây thì lượt dạy mới bắt đầu với hạn mức đầy đủ. Thay đổi có hiệu lực ngay và được ghi kiểm toán.
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Chuỗi (tenant)" id="admin-teach-lesson-tenant">
          <SelectInput
            id="admin-teach-lesson-tenant"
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
      {settingsQ.isLoading && <Spinner label="Đang tải ngân sách bài dạy…" />}
      {settingsQ.isError && (
        <ErrorNote message={adminErrorMessage(settingsQ.error, "Không tải được ngân sách bài dạy.")} />
      )}
      {rows.length > 0 && (
        <AdminTable caption="Ngân sách bài dạy" columns={["Tham số", "Giá trị", "Nguồn", ""]} minWidth="48rem">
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
