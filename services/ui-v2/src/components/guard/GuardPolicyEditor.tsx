/**
 * "An toàn nội dung" — trình sửa chính sách guard (spec llm-guardrails R-2).
 *
 * Mỗi nhóm: chọn hành động (chặn/cho phép/chuyển hỗ trợ) + mô tả (sinh prompt
 * policy). Lưu bằng khóa lạc quan `base_version` (0 khi còn ở mặc định nền tảng,
 * = version override khi đã có) — backend trả 409 nếu người khác vừa sửa. Lỗi
 * validate hiện theo TỪNG trường. Backend là CỔNG DUY NHẤT validate.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ACTION_LABELS, categoryLabel, guardApi, guardErrorMessage, parseGuardFieldErrors,
} from "@/lib/guardApi";
import type { GuardAction, GuardCategoryRule, GuardPolicy } from "@/lib/guardTypes";
import type { GuardFieldErrors } from "@/lib/guardApi";
import { Badge, Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";

const ACTIONS: GuardAction[] = ["block", "allow", "escalate"];
const SURFACE = "*";

type Draft = Record<string, GuardCategoryRule>;

function draftFromPolicy(policy: GuardPolicy): Draft {
  const draft: Draft = {};
  for (const name of policy.known_categories) {
    const rule = policy.categories[name];
    draft[name] = { action: rule?.action ?? "block", describe: rule?.describe ?? "" };
  }
  return draft;
}

export function GuardPolicyEditor() {
  const qc = useQueryClient();
  const policyQ = useQuery({ queryKey: ["guard", "policy", SURFACE], queryFn: () => guardApi.getPolicy(SURFACE) });

  const [draft, setDraft] = useState<Draft>({});
  const [examples, setExamples] = useState("");
  const [failClosed, setFailClosed] = useState(true);
  const [contact, setContact] = useState("AIX");
  const [fieldErrors, setFieldErrors] = useState<GuardFieldErrors>({});
  const [actionError, setActionError] = useState("");
  const [saved, setSaved] = useState("");

  const policy = policyQ.data;
  // Re-seed the draft when the SERVER policy identity changes (initial load + after a
  // save bumps version/source). A background refetch with the same version/source
  // won't clobber in-progress edits.
  const syncKey = policy ? `${policy.source}:${policy.version}` : "";
  useEffect(() => {
    if (!policy) return;
    setDraft(draftFromPolicy(policy));
    setExamples((policy.allow_examples ?? []).join("\n"));
    setFailClosed(policy.fail_closed);
    setContact(policy.support_contact || "AIX");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [syncKey]);

  const save = useMutation({
    mutationFn: () => {
      const baseVersion = policy && policy.source === "tenant" ? policy.version : 0;
      return guardApi.patchPolicy({
        surface: SURFACE,
        base_version: baseVersion,
        categories: draft,
        allow_examples: examples.split("\n").map((s) => s.trim()).filter(Boolean),
        fail_closed: failClosed,
        support_contact: contact.trim() || "AIX",
      });
    },
    onMutate: () => { setFieldErrors({}); setActionError(""); setSaved(""); },
    onSuccess: (updated) => {
      setSaved(`Đã lưu — phiên bản ${updated.version} (áp dụng cho tenant này).`);
      qc.setQueryData(["guard", "policy", SURFACE], updated);
    },
    onError: (error) => {
      const fields = parseGuardFieldErrors(error);
      if (fields) setFieldErrors(fields);
      else setActionError(guardErrorMessage(error));
    },
  });

  if (policyQ.isLoading) return <Spinner label="Đang tải chính sách…" />;
  if (policyQ.isError || !policy) {
    return <ErrorNote message="Không tải được chính sách — có thể bạn thiếu quyền guard.admin." />;
  }

  const setAction = (cat: string, action: GuardAction) =>
    setDraft((d) => ({ ...d, [cat]: { ...d[cat], action } }));
  const setDescribe = (cat: string, describe: string) =>
    setDraft((d) => ({ ...d, [cat]: { ...d[cat], describe } }));
  const catError = (cat: string): string | undefined => {
    const key = Object.keys(fieldErrors).find((k) => k.startsWith(`categories.${cat}`));
    return key ? fieldErrors[key] : undefined;
  };

  return (
    <section className="flex flex-col gap-4" aria-labelledby="guard-policy-heading">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="guard-policy-heading" className="text-base font-semibold text-ink">Chính sách nội dung</h2>
        <Badge className={policy.source === "tenant" ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
          {policy.source === "tenant" ? `Riêng tenant · phiên bản ${policy.version}` : "Mặc định nền tảng"}
        </Badge>
      </div>
      <p className="text-sm text-muted">
        Mỗi nhóm chọn hành động và mô tả. Lưu sẽ tạo bản riêng cho tenant này, áp dụng ngay trên mọi
        máy chủ (không cần triển khai lại). Nhóm <strong>Tự hại</strong> nên để “Chuyển hỗ trợ”.
      </p>

      {saved && <div className="rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">{saved}</div>}
      {actionError && <ErrorNote message={actionError} />}
      {fieldErrors.categories && <ErrorNote message={fieldErrors.categories} />}

      <div className="flex flex-col gap-3">
        {policy.known_categories.map((cat) => {
          const rule = draft[cat] ?? { action: "block" as GuardAction, describe: "" };
          const err = catError(cat);
          const selId = `guard-action-${cat}`;
          const descId = `guard-describe-${cat}`;
          return (
            <Card key={cat} className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="font-medium text-ink">{categoryLabel(cat)}</span>
                <div className="flex items-center gap-2">
                  <label htmlFor={selId} className="text-sm text-muted">Hành động</label>
                  <select
                    id={selId}
                    aria-label={`Hành động cho ${categoryLabel(cat)}`}
                    value={rule.action}
                    onChange={(e) => setAction(cat, e.target.value as GuardAction)}
                    className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    {ACTIONS.map((a) => <option key={a} value={a}>{ACTION_LABELS[a]}</option>)}
                  </select>
                </div>
              </div>
              <Field label="Mô tả (dùng để nhận diện nhóm)" id={descId}>
                <textarea
                  id={descId}
                  aria-label={`Mô tả cho ${categoryLabel(cat)}`}
                  value={rule.describe}
                  onChange={(e) => setDescribe(cat, e.target.value)}
                  rows={2}
                  className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
                />
              </Field>
              {err && <p className="text-sm text-status-err" role="alert">{err}</p>}
            </Card>
          );
        })}
      </div>

      <Card className="flex flex-col gap-3">
        <Field label="Câu hỏi hợp lệ chạm chủ đề (mỗi dòng một ví dụ)" id="guard-allow-examples"
               hint="Ví dụ giúp model không chặn nhầm câu HR hợp lệ, ví dụ “chế độ thai sản”.">
          <textarea
            id="guard-allow-examples"
            value={examples}
            onChange={(e) => setExamples(e.target.value)}
            rows={3}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
        </Field>
        {fieldErrors.allow_examples && <p className="text-sm text-status-err" role="alert">{fieldErrors.allow_examples}</p>}
        <Field label="Đầu mối hỗ trợ (nhóm Tự hại)" id="guard-contact">
          <TextInput id="guard-contact" value={contact} onChange={(e) => setContact(e.target.value)} />
        </Field>
        <label className="flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            checked={failClosed}
            onChange={(e) => setFailClosed(e.target.checked)}
            className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
          />
          Chặn an toàn khi guard lỗi (fail-closed)
        </label>
      </Card>

      <div className="flex items-center gap-3">
        <Button type="button" onClick={() => save.mutate()} disabled={save.isPending}>
          {save.isPending ? "Đang lưu…" : "Lưu chính sách"}
        </Button>
        <button
          type="button"
          onClick={() => { setDraft(draftFromPolicy(policy)); setExamples((policy.allow_examples ?? []).join("\n")); setFailClosed(policy.fail_closed); setContact(policy.support_contact || "AIX"); setFieldErrors({}); setActionError(""); setSaved(""); }}
          className="text-sm font-semibold text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          Hoàn tác thay đổi
        </button>
      </div>
    </section>
  );
}
