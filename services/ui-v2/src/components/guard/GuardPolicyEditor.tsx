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
  actionLabel, categoryLabel, guardApi, guardErrorMessage, parseGuardFieldErrors,
} from "@/lib/guardApi";
import { defineMessages, t, tNode } from "@/lib/i18n";
import type { GuardAction, GuardCategoryRule, GuardPolicy } from "@/lib/guardTypes";
import type { GuardFieldErrors } from "@/lib/guardApi";
import { Badge, Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";

const MSG = defineMessages({
  saved: { id: "admin.guard.policy.saved", defaultMessage: "Đã lưu — phiên bản {version} (áp dụng cho tenant này).", description: "Thông báo đã lưu chính sách; {version} = số phiên bản" },
  loading: { id: "admin.guard.policy.loading", defaultMessage: "Đang tải chính sách…", description: "Spinner tải chính sách" },
  loadError: { id: "admin.guard.policy.load-error", defaultMessage: "Không tải được chính sách — có thể bạn thiếu quyền guard.admin.", description: "Lỗi tải chính sách" },
  heading: { id: "admin.guard.policy.heading", defaultMessage: "Chính sách nội dung", description: "Tiêu đề khối chính sách" },
  sourceTenant: { id: "admin.guard.policy.source-tenant", defaultMessage: "Riêng tenant · phiên bản {version}", description: "Huy hiệu: chính sách riêng của pháp nhân; {version} = số phiên bản" },
  sourceDefault: { id: "admin.guard.policy.source-default", defaultMessage: "Mặc định nền tảng", description: "Huy hiệu: chính sách mặc định của nền tảng" },
  intro: { id: "admin.guard.policy.intro", defaultMessage: "Mỗi nhóm chọn hành động và mô tả. Lưu sẽ tạo bản riêng cho tenant này, áp dụng ngay trên mọi máy chủ (không cần triển khai lại). Nhóm <b>Tự hại</b> nên để “Chuyển hỗ trợ”.", description: "Giải thích cách sửa chính sách; <b> = in đậm tên nhóm" },
  action: { id: "admin.guard.policy.action", defaultMessage: "Hành động", description: "Nhãn ô chọn hành động" },
  actionFor: { id: "admin.guard.policy.action-for", defaultMessage: "Hành động cho {category}", description: "aria-label ô chọn hành động; {category} = tên nhóm" },
  describe: { id: "admin.guard.policy.describe", defaultMessage: "Mô tả (dùng để nhận diện nhóm)", description: "Nhãn ô mô tả nhóm" },
  describeFor: { id: "admin.guard.policy.describe-for", defaultMessage: "Mô tả cho {category}", description: "aria-label ô mô tả; {category} = tên nhóm" },
  examples: { id: "admin.guard.policy.examples", defaultMessage: "Câu hỏi hợp lệ chạm chủ đề (mỗi dòng một ví dụ)", description: "Nhãn ô ví dụ câu hợp lệ" },
  examplesHint: { id: "admin.guard.policy.examples-hint", defaultMessage: "Ví dụ giúp model không chặn nhầm câu HR hợp lệ, ví dụ “chế độ thai sản”.", description: "Gợi ý ô ví dụ câu hợp lệ" },
  contact: { id: "admin.guard.policy.contact", defaultMessage: "Đầu mối hỗ trợ (nhóm Tự hại)", description: "Nhãn ô đầu mối hỗ trợ" },
  failClosed: { id: "admin.guard.policy.fail-closed", defaultMessage: "Chặn an toàn khi guard lỗi (fail-closed)", description: "Ô chọn fail-closed" },
  saving: { id: "admin.guard.policy.saving", defaultMessage: "Đang lưu…", description: "Nút lưu đang chạy" },
  save: { id: "admin.guard.policy.save", defaultMessage: "Lưu chính sách", description: "Nút lưu chính sách" },
  reset: { id: "admin.guard.policy.reset", defaultMessage: "Hoàn tác thay đổi", description: "Nút hoàn tác bản nháp" },
});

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
      setSaved(t(MSG.saved, { version: updated.version }));
      qc.setQueryData(["guard", "policy", SURFACE], updated);
    },
    onError: (error) => {
      const fields = parseGuardFieldErrors(error);
      if (fields) setFieldErrors(fields);
      else setActionError(guardErrorMessage(error));
    },
  });

  if (policyQ.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (policyQ.isError || !policy) {
    return <ErrorNote message={t(MSG.loadError)} />;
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
        <h2 id="guard-policy-heading" className="text-base font-semibold text-ink">{t(MSG.heading)}</h2>
        <Badge className={policy.source === "tenant" ? "bg-status-ok-bg text-status-ok" : "bg-card-2 text-muted"}>
          {policy.source === "tenant" ? t(MSG.sourceTenant, { version: policy.version }) : t(MSG.sourceDefault)}
        </Badge>
      </div>
      <p className="text-sm text-muted">
        {tNode(MSG.intro, { b: (chunks) => <strong>{chunks}</strong> })}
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
                  <label htmlFor={selId} className="text-sm text-muted">{t(MSG.action)}</label>
                  <select
                    id={selId}
                    aria-label={t(MSG.actionFor, { category: categoryLabel(cat) })}
                    value={rule.action}
                    onChange={(e) => setAction(cat, e.target.value as GuardAction)}
                    className="rounded-lg border border-line bg-card-2 px-2 py-1 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    {ACTIONS.map((a) => <option key={a} value={a}>{actionLabel(a)}</option>)}
                  </select>
                </div>
              </div>
              <Field label={t(MSG.describe)} id={descId}>
                <textarea
                  id={descId}
                  aria-label={t(MSG.describeFor, { category: categoryLabel(cat) })}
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
        <Field label={t(MSG.examples)} id="guard-allow-examples"
               hint={t(MSG.examplesHint)}>
          <textarea
            id="guard-allow-examples"
            value={examples}
            onChange={(e) => setExamples(e.target.value)}
            rows={3}
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
          />
        </Field>
        {fieldErrors.allow_examples && <p className="text-sm text-status-err" role="alert">{fieldErrors.allow_examples}</p>}
        <Field label={t(MSG.contact)} id="guard-contact">
          <TextInput id="guard-contact" value={contact} onChange={(e) => setContact(e.target.value)} />
        </Field>
        <label className="flex items-center gap-2 text-sm text-ink">
          <input
            type="checkbox"
            checked={failClosed}
            onChange={(e) => setFailClosed(e.target.checked)}
            className="h-4 w-4 rounded border-line text-accent focus:ring-accent"
          />
          {t(MSG.failClosed)}
        </label>
      </Card>

      <div className="flex items-center gap-3">
        <Button type="button" onClick={() => save.mutate()} disabled={save.isPending}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
        <button
          type="button"
          onClick={() => { setDraft(draftFromPolicy(policy)); setExamples((policy.allow_examples ?? []).join("\n")); setFailClosed(policy.fail_closed); setContact(policy.support_contact || "AIX"); setFieldErrors({}); setActionError(""); setSaved(""); }}
          className="text-sm font-semibold text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {t(MSG.reset)}
        </button>
      </div>
    </section>
  );
}
