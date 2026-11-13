/**
 * "Loại thao tác" của bản ghi một bước máy (TD-0674, hợp đồng C-1): Chỉ đọc chạy không
 * hỏi; Ghi dừng hỏi xác nhận trước khi gửi trên máy. Bản ghi chưa phân loại (`null`)
 * hiện là Ghi — an toàn (fail-closed), người dạy đổi sang Chỉ đọc nếu đúng.
 *
 * Bản ghi chưa phân loại mà composer có đề xuất (`proposed_effect`, S2-H) ⇒ hiện gợi ý +
 * nút "Dùng gợi ý": vẫn là cú bấm của người dạy mới lưu (TD-0931) — KHÔNG tự chọn sẵn ô
 * radio (ô đã chọn thì bấm lại không phát `onChange`, tức không bao giờ lưu được).
 * Bản ghi chưa phân loại mà đề xuất không phải Ghi (hoặc không có đề xuất) ⇒ thêm nút
 * "Xác nhận là Ghi" để người dạy lưu tường minh Ghi (TD-0694); đề xuất đã là Ghi thì
 * "Dùng gợi ý" làm đúng việc đó nên không hiện hai nút.
 *
 * Trình bày thuần — giá trị và hành động đến qua props (`useTeachDeviceSteps`).
 */
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { effectiveEffect } from "@/components/teach/teachDeviceModel";
import type { RecordingEffect, TeachStepRecording } from "@/lib/deviceStepApi";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  read: { id: "teach.device-effect-field.read", defaultMessage: "Chỉ đọc (tải về / tra cứu) — chạy không hỏi", description: "Lựa chọn loại thao tác: chỉ đọc" },
  write: { id: "teach.device-effect-field.write", defaultMessage: "Ghi (gửi / nộp dữ liệu) — hỏi xác nhận trước khi gửi", description: "Lựa chọn loại thao tác: ghi" },
  legend: { id: "teach.device-effect-field.legend", defaultMessage: "Loại thao tác", description: "Tiêu đề nhóm loại thao tác của bản ghi" },
  unclassified: { id: "teach.device-effect-field.unclassified", defaultMessage: "Chưa phân loại — coi là Ghi (an toàn).", description: "Ghi chú khi bản ghi chưa phân loại" },
  suggested: { id: "teach.device-effect-field.suggested", defaultMessage: "Hệ thống gợi ý: {effect}.", description: "Gợi ý loại thao tác của hệ thống; {effect} = Chỉ đọc / Ghi" },
  effectRead: { id: "teach.device-effect-field.effect-read", defaultMessage: "Chỉ đọc", description: "Tên ngắn loại thao tác chỉ đọc (trong câu gợi ý)" },
  effectWrite: { id: "teach.device-effect-field.effect-write", defaultMessage: "Ghi", description: "Tên ngắn loại thao tác ghi (trong câu gợi ý)" },
  confirmWrite: { id: "teach.device-effect-field.confirm-write", defaultMessage: "Xác nhận là Ghi", description: "Nút lưu tường minh loại thao tác Ghi cho bản ghi chưa phân loại" },
  useSuggestion: { id: "teach.device-effect-field.use-suggestion", defaultMessage: "Dùng gợi ý", description: "Nút áp dụng gợi ý của hệ thống" },
  saving: { id: "teach.device-effect-field.saving", defaultMessage: "Đang lưu loại thao tác…", description: "Spinner khi lưu loại thao tác" },
});


const OPTIONS: ReadonlyArray<{ value: RecordingEffect; label: MessageDescriptor }> = [
  { value: "read", label: MSG.read },
  { value: "write", label: MSG.write },
];

export function TeachDeviceEffectField({
  idBase, recording, proposed = null, saving, error, onChange,
}: {
  idBase: string;
  recording: TeachStepRecording;
  /** Đề xuất của composer cho bản ghi chưa phân loại (null = không có). */
  proposed?: RecordingEffect | null;
  saving: boolean;
  error: string | null;
  onChange: (effect: RecordingEffect) => void;
}) {
  const current = effectiveEffect(recording);
  const unclassified = recording.effect !== "read" && recording.effect !== "write";

  return (
    <fieldset className="mt-3 flex flex-col gap-1.5" disabled={saving} aria-busy={saving}>
      <legend className="text-xs font-semibold uppercase tracking-wide text-muted">{t(MSG.legend)}</legend>
      {OPTIONS.map((option) => {
        const inputId = `${idBase}-effect-${option.value}`;
        return (
          <label key={option.value} htmlFor={inputId} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
            <input
              id={inputId}
              type="radio"
              name={`${idBase}-effect`}
              value={option.value}
              checked={current === option.value}
              onChange={() => onChange(option.value)}
              className="accent-accent"
            />
            {t(option.label)}
          </label>
        );
      })}
      {unclassified && <p className="text-xs text-muted">{t(MSG.unclassified)}</p>}
      {unclassified && proposed !== "write" && (
        <div>
          <Button variant="ghost" onClick={() => onChange("write")}>{t(MSG.confirmWrite)}</Button>
        </div>
      )}
      {unclassified && proposed && (
        <div className="flex flex-wrap items-center gap-2 text-xs text-ink" data-testid="device-effect-proposal">
          <span>{t(MSG.suggested, { effect: t(proposed === "read" ? MSG.effectRead : MSG.effectWrite) })}</span>
          <Button variant="ghost" onClick={() => onChange(proposed)}>{t(MSG.useSuggestion)}</Button>
        </div>
      )}
      {saving && <Spinner label={t(MSG.saving)} />}
      {error && <ErrorNote message={error} />}
    </fieldset>
  );
}
