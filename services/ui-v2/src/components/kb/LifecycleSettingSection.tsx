/**
 * Thiết lập vòng đời (D-7, D-8): SLA duyệt OCR, số ngày nhắc trước khi hết hiệu lực, giờ
 * và múi giờ job ngày, người nhận cảnh báo chất lượng AI (TD-2160 — danh sách tên đăng nhập). Giá trị dùng chung là mặc định; lưu ở đây tạo giá trị riêng của
 * đơn vị (hoặc của một phòng ban — trừ khoá chỉ cấu hình cho cả đơn vị).
 *
 * v2 sub-tab "SLA & lịch job" (R-32): thêm SLA duyệt FAQ (`faq_review_sla_business_days`, theo
 * phòng ban). Đổi giờ / múi giờ job đặt lại lịch Temporal trong CÙNG thao tác; lịch lỗi ⇒ 503
 * `SCHEDULE_UPDATE_FAILED`, giá trị cũ giữ nguyên — màn hiện câu lỗi của server, không báo
 * "đã lưu". Nhãn vai (`role_label_*`, R-27) KHÔNG sửa ở đây mà ở sub-tab Chuỗi duyệt.
 *
 * R-48: không có `kb.config` ⇒ ghi chú "chỉ đọc" + biểu mẫu vẫn hiện, mọi ô bị khoá, không gửi.
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbLifecycleSetting, KbLifecycleSettingKey } from "@/lib/kbLifecycleTypes";
import { isRoleLabelKey, SETTING_INFO, settingLabel } from "@/lib/kbQualityLabels";
import { Button, Field, Spinner, TextInput } from "@/components/ui";
import {
  ConfigLock, ConfigReadOnlyNote, ConfigSection, configErrorMessage, DEPT_RE, RefusedNote, SavedNote, SelectInput,
  useCanConfigure, useDepartmentOptions, useSavedNote,
} from "@/components/kb/LifecycleConfigShared";
import { LifecycleRecipientsField, recipientsError } from "@/components/kb/LifecycleRecipientsField";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  empty: { id: "kb.lifecycle-setting-section.empty", defaultMessage: "(trống)", description: "Giá trị rỗng" },
  unitOnly: { id: "kb.lifecycle-setting-section.unit-only", defaultMessage: "Khoá này chỉ cấu hình cho cả pháp nhân — để trống phòng ban.", description: "Lỗi" },
  needValue: { id: "kb.lifecycle-setting-section.need-value", defaultMessage: "Nhập giá trị.", description: "Lỗi" },
  cron: { id: "kb.lifecycle-setting-section.cron", defaultMessage: "Cron phải có đúng 5 trường, ví dụ: 5 0 * * *.", description: "Lỗi" },
  deptFormat: { id: "kb.lifecycle-setting-section.dept-format", defaultMessage: "Mã phòng ban là chữ thường không dấu, nối bằng “-”.", description: "Lỗi" },
  saved: { id: "kb.lifecycle-setting-section.saved", defaultMessage: "Đã lưu “{label}” = {value}.", description: "Thông báo" },
  savedDept: { id: "kb.lifecycle-setting-section.saved-dept", defaultMessage: "Đã lưu “{label}” = {value} (phòng ban {dept}).", description: "Thông báo kèm phòng ban" },
  saveError: { id: "kb.lifecycle-setting-section.save-error", defaultMessage: "Không lưu được thiết lập.", description: "Lỗi" },
  title: { id: "kb.lifecycle-setting-section.title", defaultMessage: "SLA & lịch job", description: "Tiêu đề" },
  desc: { id: "kb.lifecycle-setting-section.desc", defaultMessage: "Giá trị dùng chung là mặc định của nền tảng. Lưu ở đây tạo giá trị riêng cho pháp nhân của bạn hoặc một phòng ban; giờ chạy và múi giờ job ngày áp cho cả hệ thống (múi giờ Asia/Ho_Chi_Minh) và đổi lịch chạy ngay.", description: "Mô tả" },
  what: { id: "kb.lifecycle-setting-section.what", defaultMessage: "thiết lập vòng đời", description: "Tên dữ liệu trong câu từ chối" },
  form: { id: "kb.lifecycle-setting-section.form", defaultMessage: "Lưu thiết lập", description: "aria-label" },
  key: { id: "kb.lifecycle-setting-section.key", defaultMessage: "Thiết lập", description: "Nhãn" },
  recipients: { id: "kb.lifecycle-setting-section.recipients", defaultMessage: "Người nhận (tên đăng nhập)", description: "Nhãn" },
  value: { id: "kb.lifecycle-setting-section.value", defaultMessage: "Giá trị", description: "Nhãn" },
  dept: { id: "kb.lifecycle-setting-section.dept", defaultMessage: "Phòng ban (trống = cả pháp nhân)", description: "Nhãn" },
  save: { id: "kb.lifecycle-setting-section.save", defaultMessage: "Lưu thiết lập", description: "Nút" },
  caption: { id: "kb.lifecycle-setting-section.caption", defaultMessage: "Thiết lập vòng đời hiện có", description: "Caption" },
  colSetting: { id: "kb.lifecycle-setting-section.col-setting", defaultMessage: "Thiết lập", description: "Tiêu đề cột" },
  colValue: { id: "kb.lifecycle-setting-section.col-value", defaultMessage: "Giá trị", description: "Tiêu đề cột" },
  colScope: { id: "kb.lifecycle-setting-section.col-scope", defaultMessage: "Phạm vi", description: "Tiêu đề cột" },
  colUpdated: { id: "kb.lifecycle-setting-section.col-updated", defaultMessage: "Cập nhật", description: "Tiêu đề cột" },
  sharedDefault: { id: "kb.lifecycle-setting-section.shared-default", defaultMessage: "Mặc định dùng chung", description: "Phạm vi" },
  deptScope: { id: "kb.lifecycle-setting-section.dept-scope", defaultMessage: "Phòng ban {d}", description: "Phạm vi" },
  unit: { id: "kb.lifecycle-setting-section.unit", defaultMessage: "Cả pháp nhân", description: "Phạm vi" },
});

const QK = ["kb", "lifecycle-config", "settings"] as const;
const CRON_FIELD = /^[\d*,/-]+$/;

/** Giá trị hiển thị của một dòng (danh sách ⇒ nối bằng dấu phẩy). */
export function settingText(value: KbLifecycleSetting["value"]): string {
  if (Array.isArray(value)) return value.length ? value.join(", ") : t(MSG.empty);
  return String(value);
}

/** Kiểm sớm theo khoá (server kiểm lại — sai ⇒ 422). */
export function settingError(key: KbLifecycleSettingKey, raw: string, dept: string, tenantWide: boolean): string {
  const info = SETTING_INFO[key];
  const v = raw.trim();
  if (info.kind === "recipients") return dept.trim() ? t(MSG.unitOnly) : "";
  if (!v) return t(MSG.needValue);
  if (info.kind === "int") {
    const n = Number(v);
    if (!/^\d+$/.test(v) || n < (info.min ?? 0) || n > (info.max ?? Infinity)) return `${info.label}: ${info.hint}`;
  }
  if (info.kind === "cron") {
    const parts = v.split(/\s+/);
    if (parts.length !== 5 || !parts.every((p) => CRON_FIELD.test(p))) return t(MSG.cron);
  }
  if (info.kind === "timezone" && !/^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)*$/.test(v)) return info.hint;
  if (dept.trim()) {
    if (tenantWide) return t(MSG.unitOnly);
    if (!DEPT_RE.test(dept.trim())) return t(MSG.deptFormat);
  }
  return "";
}

export function LifecycleSettingSection() {
  const ids = useId();
  const qc = useQueryClient();
  const departments = useDepartmentOptions();
  const [key, setKey] = useState<KbLifecycleSettingKey>("ocr_sla_business_days");
  const [value, setValue] = useState("");
  const [dept, setDept] = useState("");
  const [error, setError] = useState("");
  const [recipients, setRecipients] = useState<string[] | null>(null);
  const [saved, setSaved, clearSaved] = useSavedNote();
  const canConfigure = useCanConfigure();

  const list = useQuery({ queryKey: QK, queryFn: () => kbLifecycleApi.listLifecycleSettings(), retry: false });
  const tenantWide = (list.data?.tenant_wide_keys ?? []).includes(key);
  const keys = (list.data?.keys?.length ? list.data.keys : (Object.keys(SETTING_INFO) as KbLifecycleSettingKey[]))
    .filter((k) => !isRoleLabelKey(k));
  const shown = (list.data?.settings ?? []).filter((s) => !isRoleLabelKey(s.key));
  const isList = SETTING_INFO[key]?.kind === "recipients";
  // Danh sách đang áp (giá trị riêng của đơn vị trước, rồi mặc định dùng chung) là điểm bắt đầu để thêm/bỏ.
  const current = (list.data?.settings ?? [])
    .filter((s) => s.key === key && !s.department_slug && Array.isArray(s.value))
    .sort((a, b) => Number(a.shared) - Number(b.shared))[0]?.value as string[] | undefined;
  const listValue = recipients ?? current ?? [];

  const save = useMutation({
    mutationFn: () => {
      const info = SETTING_INFO[key];
      const v = info.kind === "recipients" ? listValue : info.kind === "int" ? Number(value.trim()) : value.trim();
      return kbLifecycleApi.putLifecycleSetting(key, { value: v, department_slug: dept.trim() || null });
    },
    onMutate: () => setError(""),
    onSuccess: (row) => {
      setSaved(row.department_slug
        ? t(MSG.savedDept, { label: settingLabel(row.key), value: settingText(row.value), dept: row.department_slug })
        : t(MSG.saved, { label: settingLabel(row.key), value: settingText(row.value) }));
      setValue("");
      setRecipients(null);
    },
    onError: (err) => setError(configErrorMessage(err, t(MSG.saveError))),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const submit = () => {
    if (!canConfigure) return;
    const msg = settingError(key, value, dept, tenantWide) || (isList ? recipientsError(listValue) : "");
    if (msg) { setError(msg); return; }
    save.mutate();
  };

  return (
    <ConfigSection
      id={`${ids}-title`} title={t(MSG.title)}
      desc={t(MSG.desc)}
    >
      {list.isError ? <RefusedNote err={list.error} what={t(MSG.what)} /> : (
        <form onSubmit={(e) => { e.preventDefault(); submit(); }} aria-label={t(MSG.form)}>
          {!canConfigure && <ConfigReadOnlyNote />}
          <ConfigLock locked={!canConfigure} className="mt-3 grid gap-3 sm:grid-cols-4 first:mt-0">
            <Field label={t(MSG.key)} id={`${ids}-key`}>
              <SelectInput
                id={`${ids}-key`} value={key}
                onChange={(e) => { setKey(e.target.value as KbLifecycleSettingKey); setError(""); setRecipients(null); }}
              >
                {keys.map((k) => <option key={k} value={k}>{settingLabel(k)}</option>)}
              </SelectInput>
            </Field>
            <Field label={isList ? t(MSG.recipients) : t(MSG.value)} id={`${ids}-value`} hint={SETTING_INFO[key]?.hint}>
              {isList ? (
                <LifecycleRecipientsField id={`${ids}-value`} value={listValue} onChange={setRecipients} />
              ) : (
                <TextInput id={`${ids}-value`} value={value} onChange={(e) => setValue(e.target.value)} />
              )}
            </Field>
            <Field label={t(MSG.dept)} id={`${ids}-dept`}>
              <TextInput
                id={`${ids}-dept`} list={`${ids}-dept-list`} value={dept} disabled={tenantWide}
                onChange={(e) => setDept(e.target.value)}
              />
              <datalist id={`${ids}-dept-list`}>{departments.map((d) => <option key={d} value={d} />)}</datalist>
            </Field>
            <div className="flex items-end"><Button type="submit" disabled={save.isPending}>{t(MSG.save)}</Button></div>
            {error && <p className="text-sm text-status-err sm:col-span-4" role="alert">{error}</p>}
          </ConfigLock>
        </form>
      )}
      <SavedNote message={saved} onDone={clearSaved} />
      {list.isLoading && <Spinner />}
      {shown.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto">
          <table className="w-full min-w-[36rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {[MSG.colSetting, MSG.colValue, MSG.colScope, MSG.colUpdated].map((h) => <th key={h.id} scope="col" className="px-3 py-2">{t(h)}</th>)}
              </tr>
            </thead>
            <tbody>
              {shown.map((s) => (
                <tr key={s.id} className="border-t border-line">
                  <td className="px-3 py-2 text-ink">{settingLabel(s.key)}</td>
                  <td className="px-3 py-2 font-medium text-ink">{settingText(s.value)}</td>
                  <td className="px-3 py-2 text-muted">
                    {s.shared ? t(MSG.sharedDefault) : s.department_slug ? t(MSG.deptScope, { d: s.department_slug }) : t(MSG.unit)}
                  </td>
                  <td className="px-3 py-2 text-xs text-muted">{s.updated_by ?? "—"}{s.updated_at ? ` · ${s.updated_at.slice(0, 16).replace("T", " ")}` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ConfigSection>
  );
}
