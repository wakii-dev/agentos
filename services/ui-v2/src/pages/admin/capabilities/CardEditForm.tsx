/**
 * Sửa chữ của một thẻ năng lực (T-4b, T-19b): tên, mục đích, từ khoá, câu ví dụ, "không phải
 * việc này" — cho CẢ hai ngôn ngữ, đặt cạnh nhau. Lưu = một bản nháp MỚI (backend
 * `PUT /capabilities/cards/{id}` → `cards.upsert_draft`); duyệt vẫn là bước riêng.
 * Slot và nguồn không sửa ở đây: chúng do phiên bản đang chạy quyết định.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import {
  MAX_EXAMPLES, MAX_NOT_THIS, capabilitiesApi, capabilityErrorMessage, capabilityKeys,
  type CapabilityCard, type CardLang, type CardLangEdit,
} from "@/lib/capabilitiesApi";

const TEXTAREA_CLS =
  "w-full rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

interface Draft { name: string; purpose: string; keys: string; examples: string; notThis: string }

function toDraft(p: CardLang): Draft {
  return {
    name: p.name, purpose: p.purpose, keys: p.keys.join(", "),
    examples: p.examples.join("\n"), notThis: p.not_this.map((n) => n.hint).join("\n"),
  };
}

function lines(text: string): string[] {
  return text.split("\n").map((t) => t.trim()).filter(Boolean);
}

/** Nháp → phần sửa gửi backend; giữ `see` của câu "không phải" có sẵn khi chữ không đổi. */
export function toEdit(d: Draft, old: CardLang): CardLangEdit {
  const see = new Map(old.not_this.map((n) => [n.hint, n.see]));
  return {
    name: d.name.trim(), purpose: d.purpose.trim(),
    keys: d.keys.split(",").map((k) => k.trim()).filter(Boolean),
    examples: lines(d.examples),
    not_this: lines(d.notThis).map((hint) => ({ hint, see: see.get(hint) ?? null })),
  };
}

/** Lỗi nhập trước khi gửi (khớp giới hạn của backend) — `null` = hợp lệ. */
export function draftProblem(vi: Draft, en: Draft): string | null {
  if (!vi.name.trim()) return "Tên tiếng Việt là bắt buộc.";
  if (lines(vi.examples).length > MAX_EXAMPLES || lines(en.examples).length > MAX_EXAMPLES) {
    return `Mỗi ngôn ngữ tối đa ${MAX_EXAMPLES} câu ví dụ.`;
  }
  if (lines(vi.notThis).length > MAX_NOT_THIS || lines(en.notThis).length > MAX_NOT_THIS) {
    return `Mỗi ngôn ngữ tối đa ${MAX_NOT_THIS} câu "không phải việc này".`;
  }
  return null;
}

function LangFields({ id, title, value, onChange }: {
  id: string; title: string; value: Draft; onChange: (d: Draft) => void;
}) {
  const set = (k: keyof Draft) => (v: string) => onChange({ ...value, [k]: v });
  return (
    <fieldset className="flex min-w-0 flex-col gap-3 rounded-xl bg-card-2 p-4">
      <legend className="px-1 text-xs font-semibold uppercase text-muted">{title}</legend>
      <Field label="Tên" id={`${id}-name`}>
        <TextInput id={`${id}-name`} value={value.name} maxLength={500} onChange={(e) => set("name")(e.target.value)} />
      </Field>
      <Field label="Mục đích (một câu)" id={`${id}-purpose`}>
        <textarea id={`${id}-purpose`} className={TEXTAREA_CLS} rows={2} maxLength={500}
          value={value.purpose} onChange={(e) => set("purpose")(e.target.value)} />
      </Field>
      <Field label="Từ khoá (cách nhau bằng dấu phẩy)" id={`${id}-keys`}>
        <TextInput id={`${id}-keys`} value={value.keys} onChange={(e) => set("keys")(e.target.value)} />
      </Field>
      <Field label={`Câu ví dụ (mỗi dòng một câu, tối đa ${MAX_EXAMPLES})`} id={`${id}-examples`}>
        <textarea id={`${id}-examples`} className={TEXTAREA_CLS} rows={3}
          value={value.examples} onChange={(e) => set("examples")(e.target.value)} />
      </Field>
      <Field label={`Không phải việc này (mỗi dòng một câu, tối đa ${MAX_NOT_THIS})`} id={`${id}-not`}>
        <textarea id={`${id}-not`} className={TEXTAREA_CLS} rows={2}
          value={value.notThis} onChange={(e) => set("notThis")(e.target.value)} />
      </Field>
    </fieldset>
  );
}

export function CardEditForm({ card, onDone, onCancel }: {
  card: CapabilityCard; onDone: (message: string) => void; onCancel: () => void;
}) {
  const qc = useQueryClient();
  const [vi, setVi] = useState(() => toDraft(card.body.vi));
  const [en, setEn] = useState(() => toDraft(card.body.en));
  const problem = draftProblem(vi, en);
  const save = useMutation({
    mutationFn: () => capabilitiesApi.revise(card.id, {
      vi: toEdit(vi, card.body.vi),
      // Bản EN chỉ gửi khi có tên — gửi EN là "người duyệt đã kiểm bản EN" (T-19b).
      ...(en.name.trim() ? { en: toEdit(en, card.body.en) } : {}),
    }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: capabilityKeys.all });
      onDone(r.created ? "Đã lưu thành bản nháp mới — kiểm tra rồi bấm Duyệt." : "Không có thay đổi nào để lưu.");
    },
  });
  return (
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (!problem) save.mutate(); }}>
      <div className="grid gap-3 md:grid-cols-2">
        <LangFields id={`edit-${card.id}-vi`} title="Tiếng Việt" value={vi} onChange={setVi} />
        <LangFields id={`edit-${card.id}-en`} title="English" value={en} onChange={setEn} />
      </div>
      {problem && <p className="text-sm text-status-err" role="alert">{problem}</p>}
      {save.isError && <ErrorNote message={capabilityErrorMessage(save.error, "Không lưu được thẻ.")} />}
      <div className="flex gap-2">
        <Button type="submit" disabled={Boolean(problem) || save.isPending}>Lưu thành bản nháp</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>Huỷ</Button>
      </div>
    </form>
  );
}
