/**
 * Thiết lập vòng đời (D-7, D-8): SLA duyệt OCR, số ngày nhắc trước khi hết hiệu lực, giờ
 * và múi giờ job ngày, người nhận cảnh báo chất lượng AI (TD-2160 — danh sách tên đăng nhập). Giá trị dùng chung là mặc định; lưu ở đây tạo giá trị riêng của
 * đơn vị (hoặc của một phòng ban — trừ khoá chỉ cấu hình cho cả đơn vị).
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbLifecycleSetting, KbLifecycleSettingKey } from "@/lib/kbLifecycleTypes";
import { SETTING_INFO, settingLabel } from "@/lib/kbQualityLabels";
import { Button, Field, Spinner, TextInput } from "@/components/ui";
import {
  ConfigReadOnlyNote, ConfigSection, configErrorMessage, DEPT_RE, RefusedNote, SavedNote, SelectInput,
  useCanConfigure, useDepartmentOptions, useSavedNote,
} from "@/components/kb/LifecycleConfigShared";
import { LifecycleRecipientsField, recipientsError } from "@/components/kb/LifecycleRecipientsField";

const QK = ["kb", "lifecycle-config", "settings"] as const;
const CRON_FIELD = /^[\d*,/-]+$/;

/** Giá trị hiển thị của một dòng (danh sách ⇒ nối bằng dấu phẩy). */
export function settingText(value: KbLifecycleSetting["value"]): string {
  if (Array.isArray(value)) return value.length ? value.join(", ") : "(trống)";
  return String(value);
}

/** Kiểm sớm theo khoá (server kiểm lại — sai ⇒ 422). */
export function settingError(key: KbLifecycleSettingKey, raw: string, dept: string, tenantWide: boolean): string {
  const info = SETTING_INFO[key];
  const v = raw.trim();
  if (info.kind === "recipients") return dept.trim() ? "Khoá này chỉ cấu hình cho cả đơn vị — để trống phòng ban." : "";
  if (!v) return "Nhập giá trị.";
  if (info.kind === "int") {
    const n = Number(v);
    if (!/^\d+$/.test(v) || n < (info.min ?? 0) || n > (info.max ?? Infinity)) return `${info.label}: ${info.hint}`;
  }
  if (info.kind === "cron") {
    const parts = v.split(/\s+/);
    if (parts.length !== 5 || !parts.every((p) => CRON_FIELD.test(p))) return "Cron phải có đúng 5 trường, ví dụ: 5 0 * * *.";
  }
  if (info.kind === "timezone" && !/^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)*$/.test(v)) return info.hint;
  if (dept.trim()) {
    if (tenantWide) return "Khoá này chỉ cấu hình cho cả đơn vị — để trống phòng ban.";
    if (!DEPT_RE.test(dept.trim())) return "Mã phòng ban là chữ thường không dấu, nối bằng “-”.";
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
  const keys = list.data?.keys?.length ? list.data.keys : (Object.keys(SETTING_INFO) as KbLifecycleSettingKey[]);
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
      setSaved(`Đã lưu “${settingLabel(row.key)}” = ${settingText(row.value)}${row.department_slug ? ` (phòng ban ${row.department_slug})` : ""}.`);
      setValue("");
      setRecipients(null);
    },
    onError: (err) => setError(configErrorMessage(err, "Không lưu được thiết lập.")),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const submit = () => {
    const msg = settingError(key, value, dept, tenantWide) || (isList ? recipientsError(listValue) : "");
    if (msg) { setError(msg); return; }
    save.mutate();
  };

  return (
    <ConfigSection
      id={`${ids}-title`} title="Thiết lập vòng đời"
      desc="Giá trị dùng chung là mặc định của nền tảng. Lưu ở đây tạo giá trị riêng cho đơn vị hoặc một phòng ban; giờ chạy và múi giờ job ngày áp cho cả đơn vị."
    >
      {list.isError ? <RefusedNote err={list.error} what="thiết lập vòng đời" /> : !canConfigure ? (
        <ConfigReadOnlyNote />
      ) : (
        <form className="grid gap-3 sm:grid-cols-4" onSubmit={(e) => { e.preventDefault(); submit(); }} aria-label="Lưu thiết lập">
          <Field label="Thiết lập" id={`${ids}-key`}>
            <SelectInput
              id={`${ids}-key`} value={key}
              onChange={(e) => { setKey(e.target.value as KbLifecycleSettingKey); setError(""); setRecipients(null); }}
            >
              {keys.map((k) => <option key={k} value={k}>{settingLabel(k)}</option>)}
            </SelectInput>
          </Field>
          <Field label={isList ? "Người nhận (tên đăng nhập)" : "Giá trị"} id={`${ids}-value`} hint={SETTING_INFO[key]?.hint}>
            {isList ? (
              <LifecycleRecipientsField id={`${ids}-value`} value={listValue} onChange={setRecipients} />
            ) : (
              <TextInput id={`${ids}-value`} value={value} onChange={(e) => setValue(e.target.value)} />
            )}
          </Field>
          <Field label="Phòng ban (trống = cả đơn vị)" id={`${ids}-dept`}>
            <TextInput
              id={`${ids}-dept`} list={`${ids}-dept-list`} value={dept} disabled={tenantWide}
              onChange={(e) => setDept(e.target.value)}
            />
            <datalist id={`${ids}-dept-list`}>{departments.map((d) => <option key={d} value={d} />)}</datalist>
          </Field>
          <div className="flex items-end"><Button type="submit" disabled={save.isPending}>Lưu thiết lập</Button></div>
          {error && <p className="text-sm text-status-err sm:col-span-4" role="alert">{error}</p>}
        </form>
      )}
      <SavedNote message={saved} onDone={clearSaved} />
      {list.isLoading && <Spinner />}
      {list.data && list.data.settings.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[36rem] text-left text-sm">
            <caption className="sr-only">Thiết lập vòng đời hiện có</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {["Thiết lập", "Giá trị", "Phạm vi", "Cập nhật"].map((h) => <th key={h} scope="col" className="px-3 py-2">{h}</th>)}
              </tr>
            </thead>
            <tbody>
              {list.data.settings.map((s) => (
                <tr key={s.id} className="border-t border-line">
                  <td className="px-3 py-2 text-ink">{settingLabel(s.key)}</td>
                  <td className="px-3 py-2 font-medium text-ink">{settingText(s.value)}</td>
                  <td className="px-3 py-2 text-muted">
                    {s.shared ? "Mặc định dùng chung" : s.department_slug ? `Phòng ban ${s.department_slug}` : "Cả đơn vị"}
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
