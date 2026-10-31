/**
 * Màn "Ngưỡng duyệt" — ba ngưỡng quản trị phê duyệt cấp nền tảng
 * (`GET/POST /admin/policies`).
 *
 * THẬT THÀ VỀ PHẠM VI (theo đúng docstring của `routes_admin_policies.py`): ba
 * số này được lưu bền và sửa được, nhưng **executor hiện CHƯA đọc chúng** — nó
 * vẫn gate theo `step.guard`/`approver_role`. UI nói rõ điều đó thay vì để người
 * dùng tin là một công tắc đang có hiệu lực.
 *
 * Backend là cổng validate duy nhất (`auto_approve_below`/`escalation_threshold`
 * ≥ 0, `max_approvers` ≥ 1) — FE chỉ hiện lại lỗi 422.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { adminApi, adminErrorMessage } from "@/lib/adminApi";
import { Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { SavedNote } from "@/components/admin/adminUi";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  saved: { id: "admin.policies.saved", defaultMessage: "Đã lưu ngưỡng duyệt.", description: "Thông báo lưu ngưỡng xong" },
  saveError: { id: "admin.policies.save-error", defaultMessage: "Không lưu được ngưỡng duyệt.", description: "Lỗi lưu ngưỡng" },
  loading: { id: "admin.policies.loading", defaultMessage: "Đang tải ngưỡng duyệt…", description: "Spinner tải ngưỡng" },
  loadError: { id: "admin.policies.load-error", defaultMessage: "Không tải được ngưỡng duyệt.", description: "Lỗi tải ngưỡng" },
  title: { id: "admin.policies.title", defaultMessage: "Ngưỡng phê duyệt", description: "Tiêu đề khối + aria-label form" },
  warn: { id: "admin.policies.not-enforced", defaultMessage: "Ba ngưỡng này được lưu bền và dùng chung cho cả nền tảng, nhưng bộ chạy quy trình hiện<strong> chưa áp dụng tự động</strong> — nó vẫn chặn theo cấu hình duyệt của từng bước. Đây là cấu hình khai báo, không phải công tắc đang có hiệu lực.", description: "Cảnh báo: ngưỡng chưa được bộ chạy áp dụng; thẻ <strong> in đậm, giữ dấu cách đầu bên trong thẻ" },
  autoLabel: { id: "admin.policies.auto-approve-label", defaultMessage: "Tự động duyệt khi giá trị dưới", description: "Nhãn ô auto_approve_below" },
  autoHint: { id: "admin.policies.auto-approve-hint", defaultMessage: "Số tiền (VND). 0 nghĩa là không tự động duyệt.", description: "Gợi ý ô auto_approve_below" },
  escLabel: { id: "admin.policies.escalation-label", defaultMessage: "Chuyển cấp trên khi giá trị vượt", description: "Nhãn ô escalation_threshold" },
  escHint: { id: "admin.policies.escalation-hint", defaultMessage: "Số tiền (VND) khiến yêu cầu phải chuyển lên cấp duyệt cao hơn.", description: "Gợi ý ô escalation_threshold" },
  maxLabel: { id: "admin.policies.max-approvers-label", defaultMessage: "Số người duyệt tối đa", description: "Nhãn ô max_approvers" },
  maxHint: { id: "admin.policies.max-approvers-hint", defaultMessage: "Phải từ 1 trở lên.", description: "Gợi ý ô max_approvers" },
  saving: { id: "admin.policies.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang gửi" },
  save: { id: "admin.policies.save", defaultMessage: "Lưu ngưỡng", description: "Nút lưu ngưỡng" },
});

interface Form {
  auto_approve_below: string;
  escalation_threshold: string;
  max_approvers: string;
}

const EMPTY: Form = { auto_approve_below: "", escalation_threshold: "", max_approvers: "" };

export function PolicyThresholdsPanel() {
  const qc = useQueryClient();
  const [form, setForm] = useState<Form>(EMPTY);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const policyQ = useQuery({ queryKey: ["admin", "policies"], queryFn: () => adminApi.getApprovalPolicy() });

  // Nạp form từ giá trị SERVER mỗi khi server trả về bản mới (kể cả sau khi lưu).
  const policy = policyQ.data;
  useEffect(() => {
    if (!policy) return;
    setForm({
      auto_approve_below: String(policy.auto_approve_below ?? ""),
      escalation_threshold: String(policy.escalation_threshold ?? ""),
      max_approvers: String(policy.max_approvers ?? ""),
    });
  }, [policy]);

  const save = useMutation({
    mutationFn: () =>
      adminApi.setApprovalPolicy({
        auto_approve_below: Number(form.auto_approve_below),
        escalation_threshold: Number(form.escalation_threshold),
        max_approvers: Number(form.max_approvers),
      }),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: () => {
      setSaved(t(MSG.saved));
      qc.invalidateQueries({ queryKey: ["admin", "policies"] });
    },
    onError: (e) => setError(adminErrorMessage(e, t(MSG.saveError))),
  });

  if (policyQ.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (policyQ.isError) {
    return <ErrorNote message={adminErrorMessage(policyQ.error, t(MSG.loadError))} />;
  }

  return (
    <section className="flex max-w-xl flex-col gap-4" aria-labelledby="admin-policies-heading">
      <h2 id="admin-policies-heading" className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      <div className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
        {tNode(MSG.warn, { strong: (chunks) => <strong>{chunks}</strong> })}
      </div>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      <Card>
        <form
          className="flex flex-col gap-4"
          aria-label={t(MSG.title)}
          onSubmit={(e) => { e.preventDefault(); save.mutate(); }}
        >
          <Field
            label={t(MSG.autoLabel)}
            id="policy-auto-approve"
            hint={t(MSG.autoHint)}
          >
            <TextInput
              id="policy-auto-approve"
              type="number"
              min={0}
              step="any"
              value={form.auto_approve_below}
              onChange={(e) => setForm((f) => ({ ...f, auto_approve_below: e.target.value }))}
            />
          </Field>
          <Field
            label={t(MSG.escLabel)}
            id="policy-escalation"
            hint={t(MSG.escHint)}
          >
            <TextInput
              id="policy-escalation"
              type="number"
              min={0}
              step="any"
              value={form.escalation_threshold}
              onChange={(e) => setForm((f) => ({ ...f, escalation_threshold: e.target.value }))}
            />
          </Field>
          <Field label={t(MSG.maxLabel)} id="policy-max-approvers" hint={t(MSG.maxHint)}>
            <TextInput
              id="policy-max-approvers"
              type="number"
              min={1}
              step={1}
              value={form.max_approvers}
              onChange={(e) => setForm((f) => ({ ...f, max_approvers: e.target.value }))}
            />
          </Field>
          <div>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? t(MSG.saving) : t(MSG.save)}
            </Button>
          </div>
        </form>
      </Card>
    </section>
  );
}
