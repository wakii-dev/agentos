/**
 * Một dòng của bảng bước duyệt (thẻ "Tự duyệt", spec approval-policy-admin R-5, R-7, R-8, R-9, #2290):
 * bước (tên + ý nghĩa), tool / tác động (lệnh ghi do bước mở + mức L), ghi bằng tài khoản nào ở
 * từng chuỗi, một ô chế độ cho mỗi chuỗi, và cột thao tác. Đổi chế độ chỉ là bản nháp của dòng;
 * "Lưu" gửi PUT cho các chuỗi đã đổi, mỗi cặp (chế độ, dự phòng) một PUT vì API đặt CÙNG một chế
 * độ cho mọi chuỗi trong một lần gửi. Bước gác lệnh ghi bằng PAT của admin: phải tick "Ghi bằng
 * PAT của bạn" trước khi lưu (R-7). Lý do từ chối theo chuỗi (422 `tenants`) hiện trong ô đó.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { CheckboxField, SelectInput } from "@/components/admin/adminUi";
import {
  AUTO_APPROVAL_MSG as M, actorLabel, modeLabel, refusalLabel,
} from "@/components/admin/autoApproval.messages";
import { adminErrorMessage } from "@/lib/adminApi";
import {
  AUTO_APPROVAL_STEPS_KEY, adminAutoApprovalApi,
  type AutoApprovalFallback, type AutoApprovalMode, type AutoApprovalPolicy, type AutoApprovalStep,
  type AutoApprovalTenant,
} from "@/lib/adminAutoApprovalApi";
import { fmtDate } from "@/lib/format";
import { ApiError } from "@/lib/http";
import { t } from "@/lib/i18n";

const MODES: AutoApprovalMode[] = ["require", "auto", "inherit_parent"];

interface Draft { mode: AutoApprovalMode; fallback: AutoApprovalFallback; self: boolean }
type Drafts = Record<string, Draft>;
interface RowError { summary: string; tenants: Record<string, string> }

/** Chế độ đang lưu của một chuỗi (không có luật ⇒ "Luôn cần người duyệt"). */
function saved(tn: AutoApprovalTenant): Draft {
  return {
    mode: tn.policy?.mode ?? "require", fallback: tn.policy?.fallback ?? "require",
    self: tn.policy?.initiator_may_decide ?? false,
  };
}

function same(a: Draft, b: Draft): boolean {
  return a.mode === b.mode && a.self === b.self
    && (a.mode !== "inherit_parent" || a.fallback === b.fallback);
}

/** Chế độ này có thể tự duyệt thay mặt admin (dùng PAT của admin ở bước `approver_pat`). */
function usesAdmin(d: Draft): boolean {
  return d.mode === "auto" || (d.mode === "inherit_parent" && d.fallback === "auto");
}

/** Luật cần admin lưu lại: bước đã đổi, hoặc không dùng được lúc chạy. */
export function policyLook(p: AutoApprovalPolicy | null): "review" | "attention" | null {
  if (!p) return null;
  if (p.stale || p.status === "needs_review") return "review";
  if (p.status === "needs_attention") return "attention";
  return null;
}

/** Lý do theo chuỗi trong thân lỗi 422 (`tenants`: {chuỗi: mã}), nếu có. */
function tenantReasons(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError)) return {};
  try {
    const body = JSON.parse(error.body) as { tenants?: Record<string, string> };
    return body.tenants ?? {};
  } catch {
    return {};
  }
}

/** Gom các chuỗi đã đổi theo cặp (chế độ, dự phòng): mỗi nhóm một PUT. */
function groups(drafts: Drafts): { draft: Draft; tenants: string[] }[] {
  const out = new Map<string, { draft: Draft; tenants: string[] }>();
  for (const [tenant, d] of Object.entries(drafts)) {
    const key = `${d.mode}|${d.mode === "inherit_parent" ? d.fallback : ""}|${d.self}`;
    const g = out.get(key) ?? { draft: d, tenants: [] };
    g.tenants.push(tenant);
    out.set(key, g);
  }
  return [...out.values()];
}

/** Mã máy (worker_key / flow_key / step_id) cạnh tên để dễ tìm: chữ mono nhỏ, chọn/copy được. */
export function IdText({ id }: { id: string }) {
  return <code className="select-all break-all font-mono text-xs text-muted">{id}</code>;
}

function LookBadges({ policy }: { policy: AutoApprovalPolicy | null }) {
  const look = policyLook(policy);
  if (look === null) return null;
  return (
    <Badge className="self-start bg-status-warn-bg text-status-warn">
      {t(look === "review" ? M.badgeReview : M.badgeAttention)}
    </Badge>
  );
}

function ModeCell({
  id, stepTitle, entity, tenant, step, draft, error, onChange, onReconfirm,
}: {
  id: string;
  stepTitle: string;
  entity: string;
  tenant: AutoApprovalTenant | undefined;
  step: AutoApprovalStep;
  draft: Draft | undefined;
  error: string | undefined;
  onChange: (d: Draft) => void;
  onReconfirm: () => void;
}) {
  if (!tenant) return <td className="px-4 py-3 align-top text-xs text-muted">{t(M.notInstalled)}</td>;
  const policy = tenant.policy;
  const value = draft ?? saved(tenant);
  const args = { step: stepTitle, entity };
  const dirty = draft ? "border-accent" : undefined;
  return (
    <td className="px-4 py-3 align-top">
      <div className="flex min-w-[13rem] flex-col gap-1.5">
        {step.eligible ? (
          <>
            <SelectInput id={`${id}-mode`} aria-label={t(M.cellModeAria, args)} value={value.mode}
              className={dirty} onChange={(e) => onChange({ ...value, mode: e.target.value as AutoApprovalMode })}>
              {MODES.map((m) => <option key={m} value={m}>{modeLabel(m)}</option>)}
            </SelectInput>
            {value.mode === "inherit_parent" && (
              <>
                <span aria-hidden="true" className="text-xs text-muted">{t(M.fallbackLabel)}</span>
                <SelectInput id={`${id}-fallback`} aria-label={t(M.cellFallbackAria, args)} value={value.fallback}
                  className={dirty}
                  onChange={(e) => onChange({ ...value, fallback: e.target.value as AutoApprovalFallback })}>
                  <option value="require">{t(M.fallbackRequire)}</option>
                  <option value="auto">{t(M.fallbackAuto)}</option>
                </SelectInput>
              </>
            )}
          </>
        ) : (
          <>
            <span className="text-sm text-ink">{t(M.modeRequire)}</span>
            <span className="text-xs text-muted">{refusalLabel(step.refusal)}</span>
          </>
        )}
        <CheckboxField id={`${id}-self`} label={t(M.selfDecision)} hint={t(M.selfDecisionHint)}
          aria-label={t(M.cellSelfAria, args)} checked={value.self}
          onChange={(e) => onChange({ ...value, self: e.target.checked })} />
        <LookBadges policy={policy} />
        {policy && (
          <span className="text-xs text-muted">{t(M.setBy, { who: policy.set_by, when: fmtDate(policy.set_at) })}</span>
        )}
        {step.eligible && !draft && policyLook(policy) !== null && (
          <button type="button" onClick={onReconfirm} aria-label={t(M.reconfirmAria, args)}
            className="self-start rounded-lg px-1 text-xs font-semibold text-accent hover:bg-accent/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            {t(M.reconfirm)}
          </button>
        )}
        {error && <span className="text-xs text-status-err">{t(M.cellError, { reason: error })}</span>}
      </div>
    </td>
  );
}

export function AutoApprovalFlowRow({
  flowKey, step, tenantIds, tenantLabel, onSaved,
}: {
  flowKey: string;
  step: AutoApprovalStep;
  /** Thứ tự cột chuỗi của bảng (hợp các chuỗi của mọi bước trong quy trình). */
  tenantIds: string[];
  tenantLabel: (tenantId: string) => string;
  onSaved: (message: string) => void;
}) {
  const qc = useQueryClient();
  const rowKey = `aa-${flowKey}-${step.step_id}`.replace(/[^A-Za-z0-9_-]/g, "-");
  const [drafts, setDrafts] = useState<Drafts>({});
  const [confirmPat, setConfirmPat] = useState(false);
  const [error, setError] = useState<RowError | null>(null);
  const byId = new Map(step.tenants.map((tn) => [tn.tenant_id, tn]));

  const patNeeded = (d: Draft, tenants: string[]) =>
    usesAdmin(d) && tenants.some((id) => byId.get(id)?.uses_admin_pat);
  const needsPat = Object.entries(drafts).some(([id, d]) => patNeeded(d, [id]));
  const dirty = Object.keys(drafts).length > 0;

  const save = useMutation({
    mutationFn: async () => {
      const done: string[] = [];
      for (const g of groups(drafts)) {
        await adminAutoApprovalApi.setStep(flowKey, step.step_id, {
          tenants: g.tenants, mode: g.draft.mode,
          fallback: g.draft.mode === "inherit_parent" ? g.draft.fallback : null,
          confirm_own_pat: patNeeded(g.draft, g.tenants) && confirmPat,
          initiator_may_decide: g.draft.self,
        });
        done.push(...g.tenants);
        // Nhóm đã lưu thì ra khỏi bản nháp, kể cả khi nhóm sau bị từ chối.
        setDrafts((cur) => Object.fromEntries(Object.entries(cur).filter(([id]) => !g.tenants.includes(id))));
      }
      return done;
    },
    onMutate: () => { setError(null); onSaved(""); },
    onSuccess: (done) => {
      setConfirmPat(false);
      onSaved(t(M.saved, { step: step.title, entities: done.map(tenantLabel).join(", ") }));
    },
    onError: (e) => setError({ summary: adminErrorMessage(e, t(M.saveError)), tenants: tenantReasons(e) }),
    onSettled: () => qc.invalidateQueries({ queryKey: AUTO_APPROVAL_STEPS_KEY }),
  });

  const change = (tenantId: string, d: Draft) => {
    const tn = byId.get(tenantId);
    setDrafts((cur) => {
      const next = { ...cur };
      if (tn && same(d, saved(tn)) && policyLook(tn.policy) === null) delete next[tenantId];
      else next[tenantId] = d;
      return next;
    });
  };
  const cancel = () => { setDrafts({}); setConfirmPat(false); setError(null); };
  const canSave = dirty && (!needsPat || confirmPat) && !save.isPending;
  const withTenants = tenantIds.filter((id) => byId.has(id));

  return (
    <tr className="border-t border-line align-top">
      <th scope="row" className="px-4 py-3 text-left align-top font-normal">
        <div className="flex min-w-[12rem] flex-col gap-1">
          <span className="font-medium text-ink" data-i18n="user-content">{step.title}</span>
          <IdText id={step.step_id} />
          {step.meaning && <span className="text-xs text-muted" data-i18n="user-content">{step.meaning}</span>}
          {!step.eligible && <Badge className="self-start bg-card-2 text-muted">{t(M.stepLocked)}</Badge>}
        </div>
      </th>
      <td className="px-4 py-3 align-top">
        {step.writes.length === 0 ? (
          <span className="text-xs text-muted">{t(M.noWrites)}</span>
        ) : (
          <ul className="flex min-w-[14rem] flex-col gap-1 text-sm text-ink">
            {step.writes.map((w) => (
              <li key={`${w.step_id}-${w.server_key}`}>
                {t(M.writeRow, { title: w.title, server: w.server_name, skill: w.skill_id ?? "—", level: w.level ?? "—" })}
              </li>
            ))}
          </ul>
        )}
      </td>
      <td className="px-4 py-3 align-top">
        <ul className="flex min-w-[11rem] flex-col gap-2">
          {withTenants.map((id) => {
            const tn = byId.get(id) as AutoApprovalTenant;
            return (
              <li key={id} className="flex flex-col gap-0.5">
                <span className="text-xs font-medium text-muted">{tenantLabel(id)}</span>
                {tn.writes_as.map((w) => (
                  <span key={w.server_key} className="text-sm text-ink">
                    <span className="font-mono text-xs text-muted">{w.server_key}</span> · {actorLabel(w.actor_kind)}
                  </span>
                ))}
                {tn.uses_admin_pat && (
                  <Badge className="self-start bg-status-info-bg text-status-info">{t(M.badgeAdminPat)}</Badge>
                )}
              </li>
            );
          })}
        </ul>
      </td>
      {tenantIds.map((id) => {
        const tn = byId.get(id);
        return (
          <ModeCell key={id} id={`${rowKey}-${id}`} stepTitle={step.title} entity={tenantLabel(id)}
            tenant={tn} step={step} draft={drafts[id]} error={error?.tenants[id]}
            onChange={(d) => change(id, d)} onReconfirm={() => tn && change(id, saved(tn))} />
        );
      })}
      <td className="px-4 py-3 align-top">
        <div className="flex min-w-[11rem] flex-col gap-2">
          {dirty && needsPat && (
            <CheckboxField id={`${rowKey}-confirm-pat`} label={t(M.confirmPat)} hint={t(M.confirmPatHint)}
              checked={confirmPat} required onChange={(e) => setConfirmPat(e.target.checked)} />
          )}
          {dirty && (
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => save.mutate()} disabled={!canSave} aria-label={t(M.saveAria, { step: step.title })}>
                {t(M.save)}
              </Button>
              <Button variant="ghost" onClick={cancel} disabled={save.isPending}
                aria-label={t(M.cancelAria, { step: step.title })}>
                {t(M.cancel)}
              </Button>
            </div>
          )}
          {error && <ErrorNote message={error.summary} />}
        </div>
      </td>
    </tr>
  );
}
