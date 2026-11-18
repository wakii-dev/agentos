/**
 * Editor một bước duyệt của thẻ "Tự duyệt" (spec approval-policy-admin R-5, R-7, R-8, R-9):
 * thông tin bước (ý nghĩa, các lệnh ghi được mở + mức L), bảng chế độ theo chuỗi có ô tick, chọn
 * chế độ (radio), chọn dự phòng chỉ khi "Theo người đã duyệt quy trình cha", ô "Ghi bằng PAT của
 * bạn" hiện và bắt buộc khi một chuỗi đã tick dùng PAT của bạn ở chế độ đó. Lỗi server hiện
 * nguyên văn (+ lý do theo từng chuỗi). Bước không đặt được: vẫn hiện, khoá, nêu lý do.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field } from "@/components/ui";
import { AdminTable, CheckboxField, SavedNote, SelectInput } from "@/components/admin/adminUi";
import { AutoApprovalTenantRow } from "@/components/admin/AutoApprovalTenantRow";
import { AUTO_APPROVAL_MSG as M, refusalLabel } from "@/components/admin/autoApproval.messages";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  AUTO_APPROVAL_STEPS_KEY, adminAutoApprovalApi,
  type AutoApprovalFallback, type AutoApprovalMode, type AutoApprovalStep,
} from "@/lib/adminAutoApprovalApi";
import { ApiError } from "@/lib/http";
import { t } from "@/lib/i18n";

const MODES: AutoApprovalMode[] = ["require", "auto", "inherit_parent"];
const MODE_MSG = { require: M.modeRequire, auto: M.modeAuto, inherit_parent: M.modeInherit } as const;

/** Lý do theo chuỗi trong thân lỗi 422 (`tenants`: {chuỗi: mã}), nếu có. */
function tenantReasons(error: unknown): [string, string][] {
  if (!(error instanceof ApiError)) return [];
  try {
    const body = JSON.parse(error.body) as { tenants?: Record<string, string> };
    return Object.entries(body.tenants ?? {});
  } catch {
    return [];
  }
}

export function AutoApprovalStepEditor({
  flowKey, step, tenantLabel,
}: {
  flowKey: string;
  step: AutoApprovalStep;
  tenantLabel: (tenantId: string) => string;
}) {
  const qc = useQueryClient();
  const stepKey = `aa-${flowKey}-${step.step_id}`.replace(/[^A-Za-z0-9_-]/g, "-");
  const [picked, setPicked] = useState<string[]>([]);
  const [mode, setMode] = useState<AutoApprovalMode>("require");
  const [fallback, setFallback] = useState<AutoApprovalFallback>("require");
  const [confirmPat, setConfirmPat] = useState(false);
  const [saved, setSaved] = useState("");

  const usesAdmin = mode === "auto" || (mode === "inherit_parent" && fallback === "auto");
  const needsPat = usesAdmin && step.tenants.some((tn) => picked.includes(tn.tenant_id) && tn.uses_admin_pat);
  const save = useMutation({
    mutationFn: () => adminAutoApprovalApi.setStep(flowKey, step.step_id, {
      tenants: picked, mode, fallback: mode === "inherit_parent" ? fallback : null,
      confirm_own_pat: needsPat && confirmPat,
    }),
    onMutate: () => setSaved(""),
    onSuccess: () => {
      setSaved(t(M.saved, { entities: picked.map(tenantLabel).join(", ") }));
      setPicked([]);
      setConfirmPat(false);
      qc.invalidateQueries({ queryKey: AUTO_APPROVAL_STEPS_KEY });
    },
  });
  const toggle = (id: string) =>
    setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  const locked = !step.eligible;
  const canSave = picked.length > 0 && (!needsPat || confirmPat) && !save.isPending;
  const reasons = tenantReasons(save.error);

  return (
    <section aria-label={t(M.editorAria, { title: step.title })}
      className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5">
      <h3 className="text-base font-semibold text-ink">{step.title}</h3>
      {step.meaning && <p className="text-sm text-muted">{t(M.meaning, { text: step.meaning })}</p>}
      <div>
        <p className="text-sm font-medium text-ink">{t(M.writesTitle)}</p>
        {step.writes.length === 0 ? (
          <p className="text-sm text-muted">{t(M.noWrites)}</p>
        ) : (
          <ul className="mt-1 flex flex-col gap-1 text-sm text-ink">
            {step.writes.map((w) => (
              <li key={`${w.step_id}-${w.server_key}`}>
                {t(M.writeRow, { title: w.title, server: w.server_name, skill: w.skill_id ?? "—", level: w.level ?? "—" })}
              </li>
            ))}
          </ul>
        )}
      </div>
      {locked && <ErrorNote message={t(M.locked, { reason: refusalLabel(step.refusal) })} />}
      <AdminTable caption={t(M.tenantsCaption)} minWidth="40rem"
        columns={[t(M.colTenant), t(M.colMode), t(M.colWritesAs)]}>
        {step.tenants.map((tn) => (
          <AutoApprovalTenantRow key={tn.tenant_id} stepKey={stepKey} tenant={tn}
            label={tenantLabel(tn.tenant_id)} checked={picked.includes(tn.tenant_id)}
            disabled={false} onToggle={toggle} />
        ))}
      </AdminTable>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-medium text-ink">{t(M.modeLegend)}</legend>
        {MODES.map((m) => (
          <div key={m} className="flex items-center gap-2">
            <input type="radio" id={`${stepKey}-mode-${m}`} name={`${stepKey}-mode`} value={m}
              checked={mode === m} disabled={locked && m !== "require"}
              onChange={() => setMode(m)} className="h-4 w-4 text-accent focus:ring-accent" />
            <label htmlFor={`${stepKey}-mode-${m}`} className="text-sm text-ink">{t(MODE_MSG[m])}</label>
          </div>
        ))}
      </fieldset>
      {mode === "inherit_parent" && (
        <Field label={t(M.fallbackLabel)} id={`${stepKey}-fallback`}>
          <SelectInput id={`${stepKey}-fallback`} value={fallback}
            onChange={(e) => setFallback(e.target.value as AutoApprovalFallback)}>
            <option value="require">{t(M.fallbackRequire)}</option>
            <option value="auto">{t(M.fallbackAuto)}</option>
          </SelectInput>
        </Field>
      )}
      {needsPat && (
        <CheckboxField id={`${stepKey}-confirm-pat`} label={t(M.confirmPat)} hint={t(M.confirmPatHint)}
          checked={confirmPat} required onChange={(e) => setConfirmPat(e.target.checked)} />
      )}
      {save.isError && <ErrorNote message={adminErrorMessage(save.error, t(M.saveError))} />}
      {reasons.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm text-status-err">
          {reasons.map(([tenant, reason]) => (
            <li key={tenant}>{t(M.tenantReason, { entity: tenantLabel(tenant), reason })}</li>
          ))}
        </ul>
      )}
      <SavedNote message={saved} />
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => save.mutate()} disabled={!canSave}>{t(M.save)}</Button>
        {picked.length === 0 && <span className="text-sm text-muted">{t(M.pickOne)}</span>}
      </div>
    </section>
  );
}
