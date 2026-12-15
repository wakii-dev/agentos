/**
 * "Thiếu file ở bước nào?" (spec work-intake T-17; prototype `pickSteps`, P:390-392) — mở khi chọn phương án
 * cuối của câu `bank.files` ("Còn thiếu file", D9). Đánh dấu bước (reducer `TOGGLE_MISSING`), tải file mẫu /
 * kết quả ngay cho bước đó (bỏ trùng theo tên khi hiện), hoặc ghi tên file còn thiếu (`missing_file_notes`, D6).
 * Bước đang mở liệt kê tệp đã gửi của bước, mỗi tệp một nút × gỡ (`DELETE /attachments/{id}`): prototype không
 * có — dùng lại đúng dòng "số · nội dung · ×" của danh sách thao tác (`.wi-acts`) và chip tệp (`.wi-fc`) của bản
 * đồ file, chỉ hiện khi bước được mở (ảnh mặc định không đổi).
 */
import { fileNames, shownSteps } from "@/components/workIntake/workIntakeModel";
import { FileChip, stepName } from "@/components/workIntake/FileMap";
import { optText } from "@/components/workIntake/workIntakeCopy";
import type { WorkIntakeAction } from "@/components/workIntake/workIntakeReducer";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeAttachment, WorkIntakeAttachmentRole, WorkIntakeStoryBody } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  legend: { id: "work.intake.missing.legend", defaultMessage: "Thiếu file ở bước nào?", description: "Câu hỏi chọn bước thiếu file (P:390)" },
  step: { id: "work.intake.missing.step", defaultMessage: "Bước {n} · {name}", description: "Nhãn một bước trong bộ chọn (P:390)" },
  state: { id: "work.intake.missing.state", defaultMessage: "{samples, plural, =0 {} other {# file mẫu}}{both, select, yes {, } other {}}{results, plural, =0 {} other {# kết quả}}", description: "Số file đã có của bước (P:390): {samples} file mẫu, {results} kết quả, {both} = yes khi có cả hai" },
  none: { id: "work.intake.missing.none", defaultMessage: "Chưa có file", description: "Bước chưa có file (P:390)" },
  addSample: { id: "work.intake.missing.add-sample", defaultMessage: "+ Thêm file mẫu", description: "Nút thêm file mẫu cho bước (P:390)" },
  addResult: { id: "work.intake.missing.add-result", defaultMessage: "+ Thêm file kết quả", description: "Nút thêm file kết quả cho bước (P:390)" },
  addSampleAria: { id: "work.intake.missing.add-sample-aria", defaultMessage: "Thêm file mẫu của bước {n}", description: "Nhãn a11y ô thêm file mẫu (P:390)" },
  addResultAria: { id: "work.intake.missing.add-result-aria", defaultMessage: "Thêm file kết quả của bước {n}", description: "Nhãn a11y ô thêm file kết quả (P:390)" },
  notePh: { id: "work.intake.missing.note-placeholder", defaultMessage: "Chưa có sẵn file? Ghi tên file còn thiếu", description: "Gợi ý ô tên file còn thiếu (P:390)" },
  noteAria: { id: "work.intake.missing.note-aria", defaultMessage: "Tên file còn thiếu ở bước {n}", description: "Nhãn a11y ô tên file còn thiếu (P:390)" },
  filesAria: { id: "work.intake.missing.files-aria", defaultMessage: "File đã gửi của bước {n}", description: "Nhãn a11y danh sách tệp đã gửi của một bước trong bộ chọn" },
  removeFile: { id: "work.intake.missing.remove-file", defaultMessage: "Gỡ file {name}", description: "Nhãn a11y nút × gỡ một tệp đã gửi; {name} = tên tệp" },
  done: { id: "work.intake.missing.done", defaultMessage: "Thêm xong hết thì bấm \"{done}\".", description: "Ghi chú cuối bộ chọn (P:391); {done} = nhãn lựa chọn đầu của câu bank.files do server trả (D19), vd Đủ file rồi" },
});

export function MissingFilePicker({ story, files, marked, accept, doneLabel, dispatch, onFiles, onRemoveFile }: {
  story: WorkIntakeStoryBody;
  /** Nhãn lựa chọn "đủ file" của câu bank.files (server, D19) — chép nguyên văn vào ghi chú cuối. */
  doneLabel: string;
  files: readonly WorkIntakeAttachment[];
  /** Bước đang đánh dấu thiếu ⇒ tên file còn thiếu đã ghi. */
  marked: Readonly<Record<string, string>>;
  accept: string;
  dispatch: (action: WorkIntakeAction) => void;
  onFiles: (stepKey: string, role: WorkIntakeAttachmentRole, files: File[]) => void;
  onRemoveFile: (attachmentId: string) => void;
}) {
  const steps = shownSteps(story, files);
  if (!steps.length) return null;
  const upload = (key: string, i: number, role: WorkIntakeAttachmentRole) => (
    <label className="wi-file">
      <input
        type="file" multiple accept={accept}
        aria-label={t(role === "input" ? MSG.addSampleAria : MSG.addResultAria, { n: i + 1 })}
        onChange={(e) => { const picked = [...(e.target.files ?? [])]; e.target.value = ""; onFiles(key, role, picked); }}
      />
      <span>{t(role === "input" ? MSG.addSample : MSG.addResult)}</span>
    </label>
  );
  const sent = (key: string, i: number) => {
    const mine = files.filter((f) => f.step_key === key);
    if (!mine.length) return null;
    return (
      <ol className="wi-acts" style={{ gridColumn: "1 / -1" }} aria-label={t(MSG.filesAria, { n: i + 1 })}>
        {mine.map((f, k) => (
          <li key={f.attachment_id}>
            <span className="wi-bn" aria-hidden="true">{`${i + 1}.${k + 1}`}</span>
            <FileChip name={f.file_name} />
            <button type="button" className="wi-x" aria-label={t(MSG.removeFile, { name: f.file_name })} onClick={() => onRemoveFile(f.attachment_id)}>×</button>
          </li>
        ))}
      </ol>
    );
  };
  return (
    <fieldset className="wi-ms">
      <legend>{t(MSG.legend)} <span className="wi-opt">{optText("multi")}</span></legend>
      {steps.map((s, i) => {
        const on = s.key in marked;
        const a = fileNames(files, "input", s.key).length;
        const b = fileNames(files, "result", s.key).length;
        return (
          <div key={s.key} className={`wi-ms-i${on ? " wi-on" : ""}`}>
            <label className="wi-ms-l">
              <input type="checkbox" checked={on} onChange={() => dispatch({ type: "TOGGLE_MISSING", stepKey: s.key })} />
              <span>{t(MSG.step, { n: i + 1, name: stepName(s) })}</span>
              <small>{a + b ? t(MSG.state, { samples: a, results: b, both: a && b ? "yes" : "no" }) : t(MSG.none)}</small>
            </label>
            {on && (
              <div className="wi-ms-b">
                {upload(s.key, i, "input")}
                {upload(s.key, i, "result")}
                {sent(s.key, i)}
                <input
                  type="text" value={marked[s.key] ?? ""} placeholder={t(MSG.notePh)} aria-label={t(MSG.noteAria, { n: i + 1 })}
                  onChange={(e) => dispatch({ type: "MISSING_NOTE", stepKey: s.key, text: e.target.value })}
                />
              </div>
            )}
          </div>
        );
      })}
      <p className="wi-note" style={{ margin: "8px 0 0" }}>{t(MSG.done, { done: doneLabel })}</p>
    </fieldset>
  );
}
