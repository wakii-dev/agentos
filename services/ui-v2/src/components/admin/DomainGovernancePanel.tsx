/**
 * "Lĩnh vực & tuân thủ" — hồ sơ NIST + policy che dữ liệu của MỘT lĩnh vực.
 *
 * Hai thứ ở đây là nhạy cảm tuân thủ/PII: backend **ghi kiểm toán và đánh phiên
 * bản** từng lần sửa (bản cũ vào lịch sử), nên UI hiện rõ phiên bản + người sửa
 * cuối thay vì để người dùng tưởng là một ô cấu hình bình thường.
 *
 * Hồ sơ NIST resolve theo `vertical` của lĩnh vực — nhiều lĩnh vực cùng vertical
 * dùng CHUNG một hồ sơ. Nói rõ điều đó: sửa ở đây ảnh hưởng mọi lĩnh vực cùng
 * nhóm nghiệp vụ.
 *
 * `mandatory_controls` nhập mỗi dòng một mã control (giống ô ví dụ của màn an
 * toàn nội dung) — gửi lên dưới dạng mảng.
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  adminApi, adminErrorMessage, REDACTION_FIELD_LABELS, type RedactionPolicy, type UpdateNistBody,
} from "@/lib/adminApi";
import { Badge, Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { AdminTable, CheckboxField, SavedNote, SelectInput } from "@/components/admin/adminUi";

const DELEGATION_LEVELS = ["L1", "L2", "L3", "L4", "L5"] as const;
const REDACTION_COLUMNS = ["Tính năng", "Che danh tính", "Che giá trị mẫu", "Giữ số tiền ẩn danh", "Phiên bản", ""];

interface NistDraft {
  mandatory_controls: string;
  delegation_max: string;
  confidence_threshold: string;
  amount_threshold_vnd: string;
}

export function DomainGovernancePanel({ slug }: { slug: string }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<NistDraft>({
    mandatory_controls: "", delegation_max: "L3", confidence_threshold: "", amount_threshold_vnd: "",
  });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  const nistQ = useQuery({ queryKey: ["admin", "nist", slug], queryFn: () => adminApi.getNist(slug) });
  const redactionQ = useQuery({
    queryKey: ["admin", "redaction", slug],
    queryFn: () => adminApi.listRedaction(slug),
  });

  const profile = nistQ.data?.profile;
  // Nạp lại nháp khi SERVER trả bản mới (phiên bản đổi) — không đè khi người
  // dùng đang sửa giữa hai lần refetch cùng phiên bản.
  const syncKey = profile ? `${profile.vertical}:${profile.version}` : "";
  useEffect(() => {
    if (!profile) return;
    setDraft({
      mandatory_controls: (profile.mandatory_controls ?? []).join("\n"),
      delegation_max: profile.delegation_max || "L3",
      confidence_threshold: profile.confidence_threshold == null ? "" : String(profile.confidence_threshold),
      amount_threshold_vnd: profile.amount_threshold_vnd == null ? "" : String(profile.amount_threshold_vnd),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [syncKey]);

  const saveNist = useMutation({
    mutationFn: () => {
      const body: UpdateNistBody = {
        mandatory_controls: draft.mandatory_controls.split("\n").map((s) => s.trim()).filter(Boolean),
        delegation_max: draft.delegation_max,
      };
      if (draft.confidence_threshold !== "") body.confidence_threshold = Number(draft.confidence_threshold);
      if (draft.amount_threshold_vnd !== "") body.amount_threshold_vnd = Number(draft.amount_threshold_vnd);
      return adminApi.updateNist(slug, body);
    },
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (updated) => {
      setSaved(`Đã lưu hồ sơ NIST — phiên bản ${updated.version}.`);
      qc.invalidateQueries({ queryKey: ["admin", "nist", slug] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được hồ sơ NIST.")),
  });

  const saveRedaction = useMutation({
    mutationFn: (p: RedactionPolicy) =>
      adminApi.updateRedaction(slug, {
        feature: p.feature,
        mask_identity: p.mask_identity,
        mask_sample_values: p.mask_sample_values,
        preserve_deidentified_amounts: p.preserve_deidentified_amounts,
      }),
    onMutate: () => { setError(""); setSaved(""); },
    onSuccess: (updated) => {
      setSaved(`Đã lưu policy che dữ liệu “${updated.feature}” — phiên bản ${updated.version}.`);
      qc.invalidateQueries({ queryKey: ["admin", "redaction", slug] });
    },
    onError: (e) => setError(adminErrorMessage(e, "Không lưu được policy che dữ liệu.")),
  });

  // Nháp theo từng dòng policy: sửa tại chỗ rồi Lưu (mỗi dòng một phiên bản).
  const [policyDraft, setPolicyDraft] = useState<Record<string, RedactionPolicy>>({});
  const policies = redactionQ.data ?? [];
  const rowOf = (p: RedactionPolicy): RedactionPolicy => policyDraft[p.feature] ?? p;
  const patchRow = (p: RedactionPolicy, patch: Partial<RedactionPolicy>) =>
    setPolicyDraft((d) => ({ ...d, [p.feature]: { ...rowOf(p), ...patch } }));

  return (
    <section className="flex flex-col gap-4" aria-labelledby="admin-governance-heading">
      <h2 id="admin-governance-heading" className="text-base font-semibold text-ink">
        Tuân thủ của lĩnh vực <span className="font-mono text-sm">{slug}</span>
      </h2>
      <div className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info">
        Mỗi lần sửa ở đây được ghi kiểm toán và lưu phiên bản cũ vào lịch sử. Hồ sơ NIST áp theo
        <strong> nhóm nghiệp vụ</strong>, nên mọi lĩnh vực cùng nhóm sẽ dùng chung bản vừa sửa.
      </div>

      <SavedNote message={saved} />
      {error && <ErrorNote message={error} />}

      {nistQ.isLoading && <Spinner label="Đang tải hồ sơ NIST…" />}
      {nistQ.isError && <ErrorNote message={adminErrorMessage(nistQ.error, "Không tải được hồ sơ NIST.")} />}
      {profile && (
        <Card>
          <form
            className="flex flex-col gap-4"
            aria-label={`Hồ sơ NIST của nhóm ${profile.vertical}`}
            onSubmit={(e) => { e.preventDefault(); saveNist.mutate(); }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium text-ink">{profile.name || profile.vertical}</span>
              <Badge className="bg-card-2 text-muted">
                Nhóm {profile.vertical} · phiên bản {profile.version}
                {profile.updated_by ? ` · sửa bởi ${profile.updated_by}` : ""}
              </Badge>
            </div>

            <Field
              label="Control bắt buộc (mỗi dòng một mã)"
              id="nist-controls"
              hint="Ví dụ: AC-2, AU-6. Để trống nghĩa là không có control bắt buộc."
            >
              <textarea
                id="nist-controls"
                rows={4}
                value={draft.mandatory_controls}
                onChange={(e) => setDraft((f) => ({ ...f, mandatory_controls: e.target.value }))}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              />
            </Field>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Mức uỷ quyền tối đa" id="nist-delegation" hint="L1 thấp nhất → L5 cao nhất.">
                <SelectInput
                  id="nist-delegation"
                  value={draft.delegation_max}
                  onChange={(e) => setDraft((f) => ({ ...f, delegation_max: e.target.value }))}
                >
                  {DELEGATION_LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}
                </SelectInput>
              </Field>
              <Field label="Ngưỡng tin cậy" id="nist-confidence" hint="0–1. Để trống = không đặt.">
                <TextInput
                  id="nist-confidence"
                  type="number"
                  min={0}
                  max={1}
                  step="0.01"
                  value={draft.confidence_threshold}
                  onChange={(e) => setDraft((f) => ({ ...f, confidence_threshold: e.target.value }))}
                />
              </Field>
              <Field label="Ngưỡng số tiền (VND)" id="nist-amount" hint="Số nguyên. Để trống = không đặt.">
                <TextInput
                  id="nist-amount"
                  type="number"
                  min={0}
                  step={1}
                  value={draft.amount_threshold_vnd}
                  onChange={(e) => setDraft((f) => ({ ...f, amount_threshold_vnd: e.target.value }))}
                />
              </Field>
            </div>
            <div>
              <Button type="submit" disabled={saveNist.isPending}>
                {saveNist.isPending ? "Đang lưu…" : "Lưu hồ sơ NIST"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <h3 className="text-base font-semibold text-ink">Policy che dữ liệu (PII)</h3>
      {redactionQ.isLoading && <Spinner label="Đang tải policy che dữ liệu…" />}
      {redactionQ.isError && (
        <ErrorNote message={adminErrorMessage(redactionQ.error, "Không tải được policy che dữ liệu.")} />
      )}
      {!redactionQ.isLoading && !redactionQ.isError && policies.length === 0 && (
        <p className="text-sm text-muted">Lĩnh vực này chưa có policy che dữ liệu riêng.</p>
      )}
      {policies.length > 0 && (
        <AdminTable
          caption="Policy che dữ liệu theo tính năng của lĩnh vực"
          columns={REDACTION_COLUMNS}
          minWidth="56rem"
        >
          {policies.map((p) => {
            const row = rowOf(p);
            return (
              <tr key={p.feature} className="border-t border-line-soft align-top">
                <td className="px-4 py-2.5 font-mono text-xs text-ink">{p.feature}</td>
                <td className="px-4 py-2.5">
                  <CheckboxField
                    id={`redaction-${p.feature}-identity`}
                    label={REDACTION_FIELD_LABELS.mask_identity}
                    checked={row.mask_identity}
                    onChange={(e) => patchRow(p, { mask_identity: e.target.checked })}
                  />
                </td>
                <td className="px-4 py-2.5">
                  <CheckboxField
                    id={`redaction-${p.feature}-sample`}
                    label={REDACTION_FIELD_LABELS.mask_sample_values}
                    checked={row.mask_sample_values}
                    onChange={(e) => patchRow(p, { mask_sample_values: e.target.checked })}
                  />
                </td>
                <td className="px-4 py-2.5">
                  <CheckboxField
                    id={`redaction-${p.feature}-amounts`}
                    label={REDACTION_FIELD_LABELS.preserve_deidentified_amounts}
                    checked={row.preserve_deidentified_amounts}
                    onChange={(e) => patchRow(p, { preserve_deidentified_amounts: e.target.checked })}
                  />
                </td>
                <td className="px-4 py-2.5 text-xs text-muted">v{p.version}</td>
                <td className="px-4 py-2.5">
                  <Button type="button" disabled={saveRedaction.isPending} onClick={() => saveRedaction.mutate(row)}>
                    {saveRedaction.isPending ? "Đang lưu…" : "Lưu"}
                  </Button>
                </td>
              </tr>
            );
          })}
        </AdminTable>
      )}
    </section>
  );
}
