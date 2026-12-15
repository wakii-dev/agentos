/**
 * Bản đồ file theo bước (spec work-intake T-17; prototype `fileMap`, P:388-389) trong thẻ câu `bank.files`.
 * Mỗi bước có nội dung: số bước (xanh khi có file), tên + nơi làm, file mẫu → kết quả (chip theo đuôi; ảnh/PDF
 * nền accent); bước chưa đính kèm kết quả mà có "có gì trong tay" ⇒ "<đó> · chưa đính kèm".
 */
import { fileNames, shownSteps, WHERE_OTHER, type IntakeFile } from "@/components/workIntake/workIntakeModel";
import { whereLabel, whereLabelForMode } from "@/components/workIntake/workIntakeCopy";
import { defineMessages, t } from "@/lib/i18n";
import type { WorkIntakeStoryBody, WorkIntakeStoryStep, WorkIntakeWorkplaceMode } from "@/lib/workIntakeTypes";

export const MAP_MSG = defineMessages({
  stepsWithFiles: { id: "work.intake.filemap.count", defaultMessage: "{n}/{total} bước có file", description: "Đếm bước có file (P:389)" },
  stepTitle: { id: "work.intake.filemap.step", defaultMessage: "Bước {n} · {name}", description: "Tiêu đề bước trong bản đồ file (P:389)" },
  noPlace: { id: "work.intake.filemap.no-place", defaultMessage: "Chưa chọn nơi làm", description: "Bước chưa chọn nơi làm (P:389)" },
  samples: { id: "work.intake.filemap.samples", defaultMessage: "File mẫu", description: "Cột file mẫu (P:389)" },
  results: { id: "work.intake.filemap.results", defaultMessage: "Kết quả", description: "Cột kết quả (P:389)" },
  none: { id: "work.intake.filemap.none", defaultMessage: "Chưa có file", description: "Ô chưa có file (P:389)" },
  notAttached: { id: "work.intake.filemap.not-attached", defaultMessage: "{after} · chưa đính kèm", description: "Bước ghi kết quả nhưng chưa đính kèm; {after} = 'có gì trong tay' (P:389)" },
  note: { id: "work.intake.filemap.note", defaultMessage: "Bước nào ghi \"Chưa có file\" mà thật ra có dùng file, chọn \"{missing}\" rồi chọn đúng bước để đính kèm ngay bên dưới.", description: "Ghi chú dưới bản đồ file (P:389); {missing} = nhãn lựa chọn mở của câu bank.files do server trả (D19), vd Còn thiếu file" },
});

/** Ảnh / PDF ⇒ chip nền accent (`EXT_IMG`, P:386). */
const IMAGE_EXT = new Set(["png", "jpg", "jpeg", "gif", "webp", "heic", "pdf"]);

/** Tên bước trong bản đồ / bộ chọn (P:389): tên hệ thống, không có thì nơi làm (nhãn gốc). */
export function stepName(step: WorkIntakeStoryStep): string {
  return step.system_name.trim() || (step.where ? whereLabel(step.where) : t(MAP_MSG.noPlace));
}

export function FileChip({ name }: { name: string }) {
  const ext = (name.split(".").pop() ?? "").toLowerCase();
  return <span className="wi-fc"><b className={`wi-ft${IMAGE_EXT.has(ext) ? " wi-img" : ""}`}>{ext}</b>{name}</span>;
}

export function FileMap({ story, files, mode, missingLabel }: { story: WorkIntakeStoryBody; files: readonly IntakeFile[]; mode: WorkIntakeWorkplaceMode; missingLabel: string }) {
  const steps = shownSteps(story, files);
  if (!steps.length) return null;
  const has = (s: WorkIntakeStoryStep) => fileNames(files, "input", s.key).length + fileNames(files, "result", s.key).length > 0;
  return (
    <div className="wi-fmap">
      <div className="wi-fm-top">
        <span className="wi-dots" aria-hidden="true">{steps.map((s) => <i key={s.key} className={has(s) ? "wi-y" : ""} />)}</span>
        <span>{t(MAP_MSG.stepsWithFiles, { n: steps.filter(has).length, total: steps.length })}</span>
      </div>
      <ol className="wi-fm">
        {steps.map((s, i) => {
          const inputs = fileNames(files, "input", s.key);
          const results = fileNames(files, "result", s.key);
          const after = s.have_after.trim();
          return (
            <li key={s.key} className={has(s) ? "wi-y" : ""}>
              <span className="wi-fm-n" aria-hidden="true">{i + 1}</span>
              <div>
                <div className="wi-fm-h">
                  {t(MAP_MSG.stepTitle, { n: i + 1, name: stepName(s) })}
                  {s.system_name.trim() && s.where && s.where !== WHERE_OTHER ? <small>{whereLabelForMode(s.where, mode)}</small> : null}
                </div>
                <div className="wi-fm-io">
                  <div className="wi-fm-c">
                    <span className="wi-fm-k">{t(MAP_MSG.samples)}</span>
                    {inputs.length ? inputs.map((f) => <FileChip key={f} name={f} />) : <span className="wi-fc wi-none">{t(MAP_MSG.none)}</span>}
                  </div>
                  <span className="wi-ar" aria-hidden="true">→</span>
                  <div className="wi-fm-c">
                    <span className="wi-fm-k">{t(MAP_MSG.results)}</span>
                    {results.length ? results.map((f) => <FileChip key={f} name={f} />)
                      : <span className="wi-fc wi-none">{after ? t(MAP_MSG.notAttached, { after }) : t(MAP_MSG.none)}</span>}
                  </div>
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      <p className="wi-note" style={{ margin: "6px 0 0" }}>{t(MAP_MSG.note, { missing: missingLabel })}</p>
    </div>
  );
}
