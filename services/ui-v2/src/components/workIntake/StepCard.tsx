/**
 * Một bước của lời kể (spec work-intake T-16; prototype `fieldset.wd`, P:406-412 + bảng WD P:300). Ô hiện theo
 * nơi làm: tên (+ gợi ý), link truy cập, cách dùng email, thao tác (`ActionList`), tệp mẫu + kết quả
 * (`StepFiles`), "có gì trong tay", bỏ bước (khi ≥2 bước). Lưới 1fr 1.4fr, 1 cột ≤600px (CSS).
 */
import { ActionList } from "@/components/workIntake/ActionList";
import { RecMark, ReqMark } from "@/components/workIntake/FieldMarks";
import { StepFiles } from "@/components/workIntake/StepFiles";
import {
  EMAIL_MODES, emailHowLabel, emailModeLabel, whereDetail, whereLabelForMode,
} from "@/components/workIntake/workIntakeCopy";
import type { WorkIntakeAction } from "@/components/workIntake/workIntakeReducer";
import { defineMessages, t } from "@/lib/i18n";
import type {
  WorkIntakeAttachment, WorkIntakeAttachmentRole, WorkIntakeStepWhere, WorkIntakeStoryStep, WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  legend: { id: "work.intake.step.legend", defaultMessage: "Bước {n}", description: "Tiêu đề khung một bước (P:406)" },
  coach1: { id: "work.intake.step.coach.first", defaultMessage: "Việc bắt đầu từ đâu? Thường là lấy số liệu hoặc tài liệu.", description: "Gợi ý bước 1 (COACH P:404)" },
  coach2: { id: "work.intake.step.coach.second", defaultMessage: "Có thứ đó rồi, anh/chị làm gì tiếp?", description: "Gợi ý bước 2 (COACH P:404)" },
  coach3: { id: "work.intake.step.coach.next", defaultMessage: "Sau đó làm gì nữa? Bước cuối thường là gửi kết quả cho ai đó.", description: "Gợi ý bước 3 trở đi (COACH P:404)" },
  where: { id: "work.intake.step.where", defaultMessage: "Làm ở đâu?", description: "Nhãn chọn nơi làm (P:406)" },
  wherePick: { id: "work.intake.step.where.pick", defaultMessage: "Chọn nơi làm", description: "Lựa chọn trống của nơi làm (P:406)" },
  link: { id: "work.intake.step.link", defaultMessage: "Link truy cập", description: "Nhãn ô link của bước (P:407)" },
  linkPh: { id: "work.intake.step.link.placeholder", defaultMessage: "Dán đường link vào đây", description: "Gợi ý ô link (P:407)" },
  fileSample: { id: "work.intake.step.file.sample", defaultMessage: "File mẫu đang dùng ở bước này", description: "Nhãn ô tệp mẫu khi nơi làm là file (P:410)" },
  fileScreen: { id: "work.intake.step.file.screen", defaultMessage: "Ảnh chụp màn hình hoặc file ở bước này", description: "Nhãn ô tệp mẫu mặc định (P:410)" },
  fileResult: { id: "work.intake.step.file.result", defaultMessage: "Kết quả đã làm xong của bước này", description: "Nhãn ô tệp kết quả (P:410)" },
  ariaInput: { id: "work.intake.step.file.input-aria", defaultMessage: "File mẫu của bước {n}", description: "Nhãn a11y ô tệp mẫu (P:410)" },
  ariaResult: { id: "work.intake.step.file.result-aria", defaultMessage: "Kết quả mẫu của bước {n}", description: "Nhãn a11y ô tệp kết quả (P:410)" },
  after: { id: "work.intake.step.after", defaultMessage: "Xong bước này anh/chị có gì trong tay?", description: "Nhãn ô kết quả của bước (P:411)" },
  afterPh: { id: "work.intake.step.after.placeholder", defaultMessage: "Ví dụ: file Excel, danh sách, tin nhắn đã gửi", description: "Gợi ý ô kết quả của bước (P:411)" },
  remove: { id: "work.intake.step.remove", defaultMessage: "Bỏ bước này", description: "Nút bỏ bước (P:412)" },
});

export function StepCard({ step, index, count, mode, whereVocab, attachments, accept, dispatch, onFiles, onRemove }: {
  step: WorkIntakeStoryStep;
  index: number;
  /** Tổng số bước (nút bỏ bước chỉ khi ≥2). */
  count: number;
  mode: WorkIntakeWorkplaceMode;
  whereVocab: readonly WorkIntakeStepWhere[];
  attachments: readonly WorkIntakeAttachment[];
  accept: string;
  dispatch: (action: WorkIntakeAction) => void;
  /** Chọn tệp ở ô của bước ⇒ THAY tệp cũ của bước + vai trò đó (prototype P:460). */
  onFiles: (stepKey: string, role: WorkIntakeAttachmentRole, files: File[]) => void;
  /** Bỏ bước (kèm gỡ tệp của bước, hook `removeStep`). */
  onRemove: (stepKey: string) => void;
}) {
  const j = index;
  const d = whereDetail(step.where ?? "");
  const patch = (p: Partial<Omit<WorkIntakeStoryStep, "key" | "actions">>) => dispatch({ type: "PATCH_STEP", key: step.key, patch: p });
  const coach = [MSG.coach1, MSG.coach2, MSG.coach3][Math.min(j, 2)]!;
  const fileLabel = d.fileLabel ?? t(d.sampleFile ? MSG.fileSample : MSG.fileScreen);
  // Bắt buộc = ít nhất một bước có nơi làm + thao tác và cả phiếu có ít nhất một file mẫu (rail `needItems`):
  // dấu * đặt ở bước 1; các bước sau không đánh dấu.
  const req = j === 0 ? <> <ReqMark /></> : null;
  return (
    <fieldset className="wi-wd">
      <legend>{t(MSG.legend, { n: j + 1 })}</legend>
      <p className="wi-coach wi-full">{t(coach)}</p>
      <div className="wi-full">
        <label htmlFor={`wi-st-w-${j}`}>{t(MSG.where)}{req}</label>
        <select
          id={`wi-st-w-${j}`} value={step.where ?? ""}
          onChange={(e) => patch({ where: (e.target.value || null) as WorkIntakeStepWhere | null })}
        >
          <option value="">{t(MSG.wherePick)}</option>
          {whereVocab.map((w) => <option key={w} value={w}>{whereLabelForMode(w, mode)}</option>)}
        </select>
      </div>
      {d.nameLabel !== null && (
        <div className={d.link ? "" : "wi-full"}>
          <label htmlFor={`wi-st-n-${j}`}>{d.nameLabel}</label>
          <input
            type="text" id={`wi-st-n-${j}`} value={step.system_name} placeholder={d.namePlaceholder}
            onChange={(e) => patch({ system_name: e.target.value })}
          />
        </div>
      )}
      {d.link && (
        <div>
          <label htmlFor={`wi-st-u-${j}`}>{t(MSG.link)}</label>
          <input
            type="text" id={`wi-st-u-${j}`} value={step.access_link} placeholder={t(MSG.linkPh)} inputMode="url"
            onChange={(e) => patch({ access_link: e.target.value })}
          />
        </div>
      )}
      {d.email && (
        <div className="wi-full">
          <span className="wi-wl" id={`wi-st-m-${j}`}>{emailHowLabel()}</span>
          <div className="wi-chips" role="group" aria-labelledby={`wi-st-m-${j}`}>
            {EMAIL_MODES.map((m) => (
              <button
                key={m} type="button" className="wi-chip" aria-pressed={step.email_mode === m}
                onClick={() => patch({ email_mode: step.email_mode === m ? null : m })}
              >{emailModeLabel(m)}</button>
            ))}
          </div>
        </div>
      )}
      <ActionList stepKey={step.key} index={j} actions={step.actions} examples={d.actionExamples} dispatch={dispatch} required={j === 0} />
      <StepFiles
        stepKey={step.key} role="input" label={<>{fileLabel}{req}</>} ariaLabel={t(MSG.ariaInput, { n: j + 1 })}
        attachments={attachments} accept={accept} onFiles={onFiles}
      />
      <StepFiles
        stepKey={step.key} role="result" label={t(MSG.fileResult)}
        ariaLabel={t(MSG.ariaResult, { n: j + 1 })} attachments={attachments} accept={accept} onFiles={onFiles}
      />
      <div className="wi-full">
        <label htmlFor={`wi-st-o-${j}`}>{t(MSG.after)} <RecMark /></label>
        <input
          type="text" id={`wi-st-o-${j}`} value={step.have_after} placeholder={t(MSG.afterPh)}
          onChange={(e) => patch({ have_after: e.target.value })}
        />
      </div>
      {count > 1 && (
        <div className="wi-full">
          <button type="button" className="wi-btn wi-sm" onClick={() => onRemove(step.key)}>{t(MSG.remove)}</button>
        </div>
      )}
    </fieldset>
  );
}
