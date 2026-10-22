/**
 * Thêm một mục từ điển (spec kb-feedback-wave **R-8**) — tách khỏi `DictionaryTab`
 * để mỗi file trong ngân sách 300 LOC của `.tsx` (rules.md §6.2).
 *
 * Upsert theo `(tenant, term)`: nhập lại đúng `term` của một hàng **dùng chung** sẽ
 * tạo bản riêng của đơn vị — đó là cách duy nhất đổi cách hiểu một từ cho riêng
 * chuỗi mình (PATCH hàng dùng chung trả 409).
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { faqErrorMessage } from "@/lib/kbFaqApi";
import { SHORTHAND_KINDS, kbShorthandApi } from "@/lib/kbShorthandApi";
import type { KbShorthandKind } from "@/lib/kbShorthandTypes";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";

export const SHORTHAND_SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function ShorthandForm({ onDone }: { onDone: () => void }) {
  const [term, setTerm] = useState("");
  const [expansion, setExpansion] = useState("");
  const [kind, setKind] = useState<KbShorthandKind>("abbreviation");
  const [error, setError] = useState("");

  const create = useMutation({
    mutationFn: () =>
      kbShorthandApi.createShorthand({
        term: term.trim(), expansion: expansion.trim(), kind, status: "active",
      }),
    onMutate: () => setError(""),
    onSuccess: () => {
      setTerm("");
      setExpansion("");
      onDone();
    },
    onError: (err) => setError(faqErrorMessage(err, "Không lưu được mục từ điển.")),
  });

  /** Mô tả hành vi của `kind` đang chọn — đứng cạnh ô chọn, không ở trang trợ giúp. */
  const hint = SHORTHAND_KINDS.find((k) => k.id === kind)?.hint ?? "";

  return (
    <Card>
      <h3 className="text-base font-semibold text-ink">Thêm mục từ điển</h3>
      <form
        className="mt-4 grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!term.trim()) {
            setError("Nhập từ/cụm từ nhân viên hay dùng.");
            return;
          }
          // Backend có CHECK "đang dùng thì phải có nghĩa"; chặn sớm cho đỡ một vòng 422.
          if (!expansion.trim()) {
            setError("Nhập nghĩa đầy đủ — mục đang dùng mà không có nghĩa thì không áp được.");
            return;
          }
          create.mutate();
        }}
      >
        <Field id="kb-sh-term" label="Từ nhân viên gõ" hint="Ví dụ: ksk, bhxh, phép năm.">
          <TextInput id="kb-sh-term" value={term} maxLength={64} onChange={(e) => setTerm(e.target.value)} />
        </Field>
        <Field id="kb-sh-expansion" label="Nghĩa đầy đủ" hint="Ví dụ: khám sức khoẻ.">
          <TextInput
            id="kb-sh-expansion"
            value={expansion}
            maxLength={200}
            onChange={(e) => setExpansion(e.target.value)}
          />
        </Field>
        <Field id="kb-sh-kind" label="Loại" hint={hint}>
          <select
            id="kb-sh-kind"
            className={SHORTHAND_SELECT_CLS}
            value={kind}
            onChange={(e) => setKind(e.target.value as KbShorthandKind)}
          >
            {SHORTHAND_KINDS.map((k) => (
              <option key={k.id} value={k.id}>{k.label}</option>
            ))}
          </select>
        </Field>
        <div className="flex flex-col gap-3 sm:col-span-2">
          {error && <ErrorNote message={error} />}
          <Button type="submit" className="self-start" disabled={create.isPending}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {create.isPending ? "Đang lưu…" : "Thêm vào từ điển"}
          </Button>
        </div>
      </form>
    </Card>
  );
}
