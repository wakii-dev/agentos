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
      setSaved("Đã lưu ngưỡng duyệt.");
      qc.invalidateQueries({ queryKey: ["admin", "policies"] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được ngưỡng duyệt.")),
  });

  if (policyQ.isLoading) return <Spinner label="Đang tải ngưỡng duyệt…" />;
  if (policyQ.isError) {
    return <ErrorNote message={adminErrorMessage(policyQ.error, "Không tải được ngưỡng duyệt.")} />;
  }

  return (
    <section className="flex max-w-xl flex-col gap-4" aria-labelledby="admin-policies-heading">
      <h2 id="admin-policies-heading" className="text-base font-semibold text-ink">Ngưỡng phê duyệt</h2>
      <div className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn">
        Ba ngưỡng này được lưu bền và dùng chung cho cả nền tảng, nhưng bộ chạy quy trình hiện
        <strong> chưa áp dụng tự động</strong> — nó vẫn chặn theo cấu hình duyệt của từng bước. Đây là cấu hình
        khai báo, không phải công tắc đang có hiệu lực.
      </div>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      <Card>
        <form
          className="flex flex-col gap-4"
          aria-label="Ngưỡng phê duyệt"
          onSubmit={(e) => { e.preventDefault(); save.mutate(); }}
        >
          <Field
            label="Tự động duyệt khi giá trị dưới"
            id="policy-auto-approve"
            hint="Số tiền (VND). 0 nghĩa là không tự động duyệt."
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
            label="Chuyển cấp trên khi giá trị vượt"
            id="policy-escalation"
            hint="Số tiền (VND) khiến yêu cầu phải chuyển lên cấp duyệt cao hơn."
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
          <Field label="Số người duyệt tối đa" id="policy-max-approvers" hint="Phải từ 1 trở lên.">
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
              {save.isPending ? "Đang lưu…" : "Lưu ngưỡng"}
            </Button>
          </div>
        </form>
      </Card>
    </section>
  );
}
