/**
 * "Tham số cố định của bước" + "Dùng lại bản ghi có sẵn" — tách khỏi `TeachDeviceStepCard`
 * (ngân sách 300 LOC, §6.2). Trình bày thuần: giá trị và hành động qua props; hai ô nhập
 * "tạm" (tên tham số mới, bản ghi chọn lại) là form không điều khiển, chỉ đọc lúc bấm nút.
 */
import { type FormEvent } from "react";
import { Link2 } from "lucide-react";
import { Button, Field, TextInput } from "@/components/ui";
import type { ReusableRecording } from "@/components/teach/teachDeviceModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.device-fixed-params.title", defaultMessage: "Tham số cố định của bước", description: "Tiêu đề mục tham số cố định của bước máy" },
  empty: { id: "teach.device-fixed-params.empty", defaultMessage: "Chưa có — thêm nếu bước này khác các bước khác ở một giá trị (vd một mã).", description: "Gợi ý khi chưa có tham số cố định" },
  addLabel: { id: "teach.device-fixed-params.add-label", defaultMessage: "Thêm tham số", description: "Nhãn ô thêm tham số" },
  addPlaceholder: { id: "teach.device-fixed-params.add-placeholder", defaultMessage: "tên tham số", description: "Gợi ý ô tên tham số" },
  add: { id: "teach.device-fixed-params.add", defaultMessage: "Thêm", description: "Nút thêm tham số" },
  save: { id: "teach.device-fixed-params.save", defaultMessage: "Lưu tham số", description: "Nút lưu tham số" },
  discard: { id: "teach.device-fixed-params.discard", defaultMessage: "Bỏ thay đổi", description: "Nút bỏ thay đổi tham số" },
  reuseLabel: { id: "teach.device-fixed-params.reuse-label", defaultMessage: "Dùng lại bản ghi có sẵn", description: "Nhãn ô chọn bản ghi có sẵn để dùng lại" },
  reuse: { id: "teach.device-fixed-params.reuse", defaultMessage: "Dùng cho bước này", description: "Nút gắn bản ghi đã chọn vào bước" },
});

export function TeachDeviceFixedParams({
  idBase, params, dirty, busy, onEditParam, onSaveParams, onDiscardParams,
}: {
  idBase: string;
  params: Record<string, string>;
  dirty: boolean;
  busy: boolean;
  onEditParam: (name: string, value: string) => void;
  onSaveParams: (params: Record<string, string>) => void;
  onDiscardParams: () => void;
}) {
  const submitNewParam = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const name = String(new FormData(event.currentTarget).get("param") ?? "").trim();
    if (name && !(name in params)) onEditParam(name, "");
    event.currentTarget.reset();
  };

  return (
    <div className="mt-3 flex flex-col gap-2">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.title)}</p>
      {Object.keys(params).length === 0 && (
        <p className="text-xs text-muted">{t(MSG.empty)}</p>
      )}
      {Object.entries(params).map(([name, value]) => (
        <Field key={name} label={name} id={`${idBase}-param-${name}`}>
          <TextInput id={`${idBase}-param-${name}`} value={value} onChange={(e) => onEditParam(name, e.target.value)} />
        </Field>
      ))}
      <form className="flex items-end gap-2" onSubmit={submitNewParam}>
        <Field label={t(MSG.addLabel)} id={`${idBase}-new-param`}>
          <TextInput id={`${idBase}-new-param`} name="param" maxLength={64} placeholder={t(MSG.addPlaceholder)} />
        </Field>
        <Button type="submit" variant="ghost">{t(MSG.add)}</Button>
      </form>
      {dirty && (
        <div className="flex items-center gap-2">
          <Button onClick={() => onSaveParams(params)} disabled={busy}>{t(MSG.save)}</Button>
          <Button variant="ghost" onClick={onDiscardParams} disabled={busy}>{t(MSG.discard)}</Button>
        </div>
      )}
    </div>
  );
}

export function TeachDeviceReuse({
  idBase, reusable, busy, onAttach,
}: { idBase: string; reusable: ReusableRecording[]; busy: boolean; onAttach: (recordingId: string) => void }) {
  if (reusable.length === 0) return null;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get("recording") ?? "");
    if (value) onAttach(value);
  };
  return (
    <form className="mt-3 flex items-end gap-2" onSubmit={submit}>
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <label htmlFor={`${idBase}-reuse`} className="text-sm font-medium text-ink">{t(MSG.reuseLabel)}</label>
        <select
          id={`${idBase}-reuse`}
          name="recording"
          className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {reusable.map((rec) => <option key={rec.recordingId} value={rec.recordingId}>{rec.label}</option>)}
        </select>
      </div>
      <Button type="submit" variant="ghost" disabled={busy}>
        <Link2 className="h-4 w-4" aria-hidden="true" /> {t(MSG.reuse)}
      </Button>
    </form>
  );
}
