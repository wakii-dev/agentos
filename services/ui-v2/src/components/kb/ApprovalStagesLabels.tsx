/**
 * Nhãn hiển thị của hai cấp duyệt cố định, theo phòng ban (spec kb-doc-faq-lifecycle v2
 * **R-27**). Chuỗi duyệt luôn 2 cấp (`kb.author` = Cấp 1, `kb.lead` = Cấp 2) — màn này KHÔNG
 * thêm / bớt bước, không đổi vai; chỉ sửa nhãn (khoá `role_label_author` / `role_label_lead`
 * của thiết lập vòng đời, `PUT /kb/admin/lifecycle-settings/{key}` — chỉ `kb.config`, server
 * ghi audit giá trị cũ / mới). Nhãn phòng HR đổi thì phòng khác giữ nguyên.
 *
 * Nhãn đang áp cho một phòng = giá trị riêng của phòng đó, rồi của cả đơn vị, rồi mặc định
 * dùng chung, rồi chữ mặc định ("Nhân viên soạn" / "Trưởng bộ phận").
 *
 * R-48: không có `kb.config` ⇒ ô nhãn và nút "Lưu nhãn" vẫn hiện nhưng bị khoá (không có đường
 * gửi). Ô "Phòng ban" vẫn chọn được — nó chỉ đổi phòng ban đang XEM, không ghi gì.
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbLifecycleSetting } from "@/lib/kbLifecycleTypes";
import { FIXED_CHAIN, ROLE_LABEL_MAX, type RoleLabelKey } from "@/lib/kbQualityLabels";
import { Badge, Button, Field, TextInput } from "@/components/ui";
import {
  configErrorMessage, RefusedNote, SavedNote, SelectInput, useCanConfigure, useDepartmentOptions, useSavedNote,
} from "@/components/kb/LifecycleConfigShared";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  deptWhere: { id: "kb.approval-stages-labels.dept-where", defaultMessage: "phòng ban {dept}", description: "Phạm vi lưu: một phòng ban" },
  unitWhere: { id: "kb.approval-stages-labels.unit-where", defaultMessage: "cả pháp nhân", description: "Phạm vi lưu: cả pháp nhân (tenant)" },
  savedMsg: { id: "kb.approval-stages-labels.saved-msg", defaultMessage: "Đã lưu nhãn cho {where}: {changes}.", description: "Thông báo đã lưu; {where} = phạm vi, {changes} = danh sách thay đổi" },
  change: { id: "kb.approval-stages-labels.change", defaultMessage: "“{from}” → “{to}”", description: "Một thay đổi nhãn" },
  default: { id: "kb.approval-stages-labels.default", defaultMessage: "mặc định", description: "Nhãn trước đó là mặc định" },
  saveError: { id: "kb.approval-stages-labels.save-error", defaultMessage: "Không lưu được nhãn.", description: "Lỗi lưu nhãn" },
  bad: { id: "kb.approval-stages-labels.bad", defaultMessage: "Nhãn {level} không được để trống, tối đa {max} ký tự.", description: "Lỗi nhãn rỗng/quá dài" },
  noChange: { id: "kb.approval-stages-labels.no-change", defaultMessage: "Chưa có nhãn nào thay đổi.", description: "Lỗi chưa đổi gì" },
  title: { id: "kb.approval-stages-labels.title", defaultMessage: "Nhãn hiển thị theo phòng ban", description: "Tiêu đề mục" },
  dept: { id: "kb.approval-stages-labels.dept", defaultMessage: "Phòng ban", description: "Nhãn ô phòng ban" },
  unitDefault: { id: "kb.approval-stages-labels.unit-default", defaultMessage: "Cả pháp nhân (mặc định)", description: "Lựa chọn cả pháp nhân (tenant)" },
  what: { id: "kb.approval-stages-labels.what", defaultMessage: "nhãn chuỗi duyệt", description: "Tên dữ liệu trong câu từ chối" },
  caption: { id: "kb.approval-stages-labels.caption", defaultMessage: "Hai cấp duyệt cố định và nhãn hiển thị", description: "Caption bảng" },
  colStep: { id: "kb.approval-stages-labels.col-step", defaultMessage: "Bước", description: "Tiêu đề cột" },
  colLabel: { id: "kb.approval-stages-labels.col-label", defaultMessage: "Nhãn hiển thị (theo phòng ban)", description: "Tiêu đề cột" },
  colRole: { id: "kb.approval-stages-labels.col-role", defaultMessage: "Vai quyết (SSO)", description: "Tiêu đề cột" },
  colMode: { id: "kb.approval-stages-labels.col-mode", defaultMessage: "Mức duyệt", description: "Tiêu đề cột" },
  colStatus: { id: "kb.approval-stages-labels.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  labelAria: { id: "kb.approval-stages-labels.label-aria", defaultMessage: "Nhãn {level}", description: "aria-label ô nhãn" },
  perQuestion: { id: "kb.approval-stages-labels.per-question", defaultMessage: "Duyệt từng câu", description: "Mức duyệt" },
  inUse: { id: "kb.approval-stages-labels.in-use", defaultMessage: "Đang dùng", description: "Badge" },
  saving: { id: "kb.approval-stages-labels.saving", defaultMessage: "Đang lưu…", description: "Nút đang lưu" },
  saveBtn: { id: "kb.approval-stages-labels.save-btn", defaultMessage: "Lưu nhãn", description: "Nút lưu" },
});

const QK = ["kb", "lifecycle-config", "settings"] as const;

/** Nhãn đang áp cho `key` ở phòng `dept` (`""` = cả đơn vị). */
export function resolveRoleLabel(
  settings: KbLifecycleSetting[], key: RoleLabelKey, dept: string, fallback: string,
): string {
  const rows = settings.filter((s) => s.key === key && typeof s.value === "string");
  const pick = (d: string | null, shared: boolean) =>
    rows.find((s) => (s.department_slug ?? null) === d && s.shared === shared)?.value as string | undefined;
  return (dept ? pick(dept, false) ?? pick(dept, true) : undefined)
    ?? pick(null, false) ?? pick(null, true) ?? fallback;
}

export function ApprovalStagesLabels() {
  const ids = useId();
  const qc = useQueryClient();
  const canConfigure = useCanConfigure();
  const departments = useDepartmentOptions();
  const [dept, setDept] = useState("");
  const [draft, setDraft] = useState<Partial<Record<RoleLabelKey, string>>>({});
  const [error, setError] = useState("");
  const [saved, setSaved, clearSaved] = useSavedNote();

  const list = useQuery({ queryKey: QK, queryFn: () => kbLifecycleApi.listLifecycleSettings(), retry: false });
  const settings = list.data?.settings ?? [];
  const current = (key: RoleLabelKey, fallback: string) => resolveRoleLabel(settings, key, dept, fallback);
  const valueOf = (key: RoleLabelKey, fallback: string) => draft[key] ?? current(key, fallback);

  const save = useMutation({
    mutationFn: async (changes: { key: RoleLabelKey; value: string }[]) => {
      const out = [];
      for (const c of changes) {
        out.push(await kbLifecycleApi.putLifecycleSetting(c.key, { value: c.value, department_slug: dept || null }));
      }
      return out;
    },
    onMutate: () => setError(""),
    onSuccess: (rows) => {
      const where = dept ? t(MSG.deptWhere, { dept }) : t(MSG.unitWhere);
      const changes = rows.map((r) => t(MSG.change, { from: String(r.previous_value ?? t(MSG.default)), to: String(r.value) })).join("; ");
      setSaved(t(MSG.savedMsg, { where, changes }));
      setDraft({});
    },
    onError: (err) => setError(configErrorMessage(err, t(MSG.saveError))),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const submit = () => {
    if (!canConfigure) return;
    const changes = FIXED_CHAIN
      .map((s) => ({ key: s.key, value: (draft[s.key] ?? "").trim(), fallback: s.fallback, level: s.level }))
      .filter((c) => draft[c.key] !== undefined && c.value !== current(c.key, c.fallback));
    const bad = changes.find((c) => !c.value || c.value.length > ROLE_LABEL_MAX);
    if (bad) { setError(t(MSG.bad, { level: bad.level, max: ROLE_LABEL_MAX })); return; }
    if (!changes.length) { setError(t(MSG.noChange)); return; }
    save.mutate(changes.map(({ key, value }) => ({ key, value })));
  };

  return (
    <section aria-labelledby={`${ids}-title`} className="flex flex-col gap-3">
      <h3 id={`${ids}-title`} className="text-base font-semibold text-ink">{t(MSG.title)}</h3>
      <Field label={t(MSG.dept)} id={`${ids}-dept`}>
        <SelectInput id={`${ids}-dept`} value={dept} className="self-start"
          onChange={(e) => { setDept(e.target.value); setDraft({}); setError(""); }}>
          <option value="">{t(MSG.unitDefault)}</option>
          {departments.map((d) => <option key={d} value={d}>{d}</option>)}
        </SelectInput>
      </Field>
      {list.isError && <RefusedNote err={list.error} what={t(MSG.what)} />}
      <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
        <table className="w-full min-w-[48rem] text-left text-sm">
          <caption className="sr-only">{t(MSG.caption)}</caption>
          <thead className="bg-card-2 text-xs uppercase text-muted">
            <tr>
              {[MSG.colStep, MSG.colLabel, MSG.colRole, MSG.colMode, MSG.colStatus].map((h) => (
                <th key={h.id} scope="col" className="px-4 py-3">{t(h)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {FIXED_CHAIN.map((s) => (
              <tr key={s.key} className="border-t border-line-soft align-top">
                <td className="px-4 py-3">
                  <p className="font-medium text-ink">{s.level}</p>
                  <p className="text-xs text-muted">{s.stageKey}</p>
                </td>
                <td className="px-4 py-3">
                  <TextInput aria-label={t(MSG.labelAria, { level: s.level })} value={valueOf(s.key, s.fallback)} maxLength={ROLE_LABEL_MAX}
                    disabled={!canConfigure} onChange={(e) => setDraft((d) => ({ ...d, [s.key]: e.target.value }))} />
                </td>
                <td className="px-4 py-3 text-xs"><code className="text-muted">{s.role}</code></td>
                <td className="px-4 py-3 text-xs text-muted">{t(MSG.perQuestion)}</td>
                <td className="px-4 py-3"><Badge className="bg-status-ok-bg text-status-ok">{t(MSG.inUse)}</Badge></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {error && <p className="text-sm text-status-err" role="alert">{error}</p>}
      <SavedNote message={saved} onDone={clearSaved} />
      <Button className="self-start" disabled={!canConfigure || save.isPending} onClick={submit}>
        {save.isPending ? t(MSG.saving) : t(MSG.saveBtn)}
      </Button>
    </section>
  );
}
