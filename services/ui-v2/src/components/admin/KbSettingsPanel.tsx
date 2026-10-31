/**
 * Panel "Kho văn bản" trên `/admin/settings` (spec kb-v2-port T-16 / R-23).
 *
 * Các tham số vận hành của kho văn bản (nạp tài liệu, OCR bản scan, xếp hạng lại,
 * kiểm điều kiện câu trả lời) lưu ở DB cấp nền tảng qua `/admin/kb-settings`
 * (quyền `admin_flags.manage`), có hiệu lực ở lần đọc kế tiếp, không cần deploy, mọi
 * thay đổi đều ghi kiểm toán. Biến môi trường chỉ là giá trị khởi tạo. Khoá bí mật
 * và địa chỉ endpoint KHÔNG sửa ở đây (chỉ hiện, đổi khi triển khai).
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminErrorMessage } from "@/lib/adminApi";
import { kbSettingsApi, type KbSetting, type KbSettingValue } from "@/lib/adminKbSettingsApi";
import { ErrorNote, Spinner } from "@/components/ui";
import { AdminTable, SavedNote } from "@/components/admin/adminUi";
import { KbSettingRow, type KbSettingCopy } from "@/components/admin/KbSettingRow";
import { KB_SETTINGS_MSG, KB_SETTING_COPY, SETTING_COLUMNS } from "@/components/admin/KbSettingsPanel.messages";
import { t, type MessageDescriptor } from "@/lib/i18n";

const QK = ["admin", "kb-settings"] as const;

const GROUPS: { id: string; title: MessageDescriptor }[] = [
  { id: "ingest", title: KB_SETTINGS_MSG.groupIngest },
  { id: "ocr", title: KB_SETTINGS_MSG.groupOcr },
  { id: "rerank", title: KB_SETTINGS_MSG.groupRerank },
  { id: "answer", title: KB_SETTINGS_MSG.groupAnswer },
  { id: "retrieval", title: KB_SETTINGS_MSG.groupRetrieval },
];

/** Dịch lúc gọi (không lúc nạp module) để đổi ngôn ngữ có hiệu lực ngay. */
function copyOf(s: KbSetting): KbSettingCopy {
  const c = KB_SETTING_COPY[s.key];
  return c ? { label: t(c.label), hint: t(c.hint) } : { label: s.key, hint: "" };
}

export function KbSettingsPanel() {
  const qc = useQueryClient();
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const listQ = useQuery({ queryKey: QK, queryFn: () => kbSettingsApi.list() });

  const save = useMutation({
    mutationFn: ({ key, value }: { key: string; value: KbSettingValue }) => kbSettingsApi.set(key, value),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (s) => {
      setSaved(t(KB_SETTINGS_MSG.saved, { label: copyOf(s).label }));
      qc.invalidateQueries({ queryKey: QK });
    },
    onError: (e) => setError(adminErrorMessage(e, t(KB_SETTINGS_MSG.saveError))),
  });

  const rows = listQ.data ?? [];

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-kb-settings-heading">
      <h2 id="admin-kb-settings-heading" className="text-base font-semibold text-ink">{t(KB_SETTINGS_MSG.title)}</h2>
      <p className="text-sm text-muted">
        {t(KB_SETTINGS_MSG.intro)}
      </p>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}
      {listQ.isLoading && <Spinner label={t(KB_SETTINGS_MSG.loading)} />}
      {listQ.isError && <ErrorNote message={adminErrorMessage(listQ.error, t(KB_SETTINGS_MSG.loadError))} />}

      {GROUPS.map((g) => {
        const items = rows.filter((s) => s.group === g.id);
        if (items.length === 0) return null;
        return (
          <div key={g.id} className="flex flex-col gap-2">
            <h3 className="text-sm font-semibold text-ink">{t(g.title)}</h3>
            <AdminTable caption={t(KB_SETTINGS_MSG.tableCaption, { group: t(g.title) })} columns={[...SETTING_COLUMNS.map((m) => t(m)), ""]} minWidth="48rem">
              {items.map((s) => (
                <KbSettingRow
                  key={s.key} setting={s} copy={copyOf(s)} busy={save.isPending}
                  onSave={(value) => save.mutate({ key: s.key, value })}
                />
              ))}
            </AdminTable>
          </div>
        );
      })}
    </section>
  );
}
