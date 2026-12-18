/**
 * Bước 1 "Kể việc" (spec work-intake T-16; prototype `#v-form`, P:212-250). Dữ liệu từ `useWorkIntakeDraft`
 * (reducer là writer duy nhất); nút "Gửi cho Oshin số" = lưu → `POST /ask` → sang bước 2 (tắt khi rail còn thiếu,
 * P:396). Lệch: câu P:247 (OQ-16, OQ-30); P:218 bỏ vế minh hoạ "khi chạy thật…" (OQ-16, chờ dòng bảng lệch);
 * người gửi từ `/auth/me` (AD-16, vùng mask khi so hình).
 */
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ExamplesBox } from "@/components/workIntake/ExamplesBox";
import { MarkLegend, RecMark, ReqMark } from "@/components/workIntake/FieldMarks";
import { ModeChips } from "@/components/workIntake/ModeChips";
import { ProgressRail } from "@/components/workIntake/ProgressRail";
import { RunModeChips } from "@/components/workIntake/RunModeChips";
import { StepCard } from "@/components/workIntake/StepCard";
import { VideoTeaser } from "@/components/workIntake/VideoTeaser";
import { VolumeSentence } from "@/components/workIntake/VolumeSentence";
import type { WorkIntakeDraft } from "@/components/workIntake/useWorkIntakeDraft";
import { hasFormData } from "@/components/workIntake/workIntakeReducer";
import { modePicLabel, modeStoryHint } from "@/components/workIntake/workIntakeCopy";
import { isPreSubmit, needItems } from "@/components/workIntake/workIntakeModel";
import { api } from "@/lib/api";
import { defineMessages, t, tNode } from "@/lib/i18n";
import type { WorkIntakeStoryBody } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  h1: { id: "work.intake.story.title", defaultMessage: "Giao một việc lặp lại cho Oshin số", description: "Tiêu đề bước 1 (P:213)" },
  lead: { id: "work.intake.story.lead", defaultMessage: "Kể lại công việc như đang nhắn cho đồng nghiệp và gửi kèm file hoặc ảnh đang dùng. Mất khoảng 5 phút. Những chi tiết khó, Oshin số sẽ tự đọc rồi hỏi lại bằng câu chọn đáp án.", description: "Câu dẫn bước 1 (P:214)" },
  where: { id: "work.intake.story.where", defaultMessage: "Anh/chị làm ở đâu?", description: "Câu hỏi chế độ nơi làm (P:218)" },
  sender: { id: "work.intake.story.sender", defaultMessage: "Người gửi: <b>{name}</b>", description: "Dòng người gửi (P:218; bỏ vế minh hoạ \"khi chạy thật…\" theo OQ-16); {name} = tên người đang đăng nhập" },
  senderError: { id: "work.intake.story.sender-error", defaultMessage: "chưa đọc được tài khoản đăng nhập", description: "Thay tên người gửi khi /auth/me lỗi" },
  title: { id: "work.intake.story.job", defaultMessage: "Việc anh/chị muốn giao là gì?", description: "Nhãn ô tên việc (P:222)" },
  titleHint: { id: "work.intake.story.job.hint", defaultMessage: "Một dòng là đủ", description: "Gợi ý ô tên việc (P:222)" },
  steps: { id: "work.intake.story.steps", defaultMessage: "Hiện giờ anh/chị làm việc này qua những bước nào?", description: "Câu hỏi các bước (P:224)" },
  addStep: { id: "work.intake.story.add-step", defaultMessage: "+ Thêm bước tiếp theo", description: "Nút thêm bước (P:226)" },
  pain: { id: "work.intake.story.pain", defaultMessage: "Bước nào hay sai hoặc mất thời gian nhất?", description: "Nhãn ô bước khó (P:227)" },
  painPh: { id: "work.intake.story.pain.placeholder", defaultMessage: "Ví dụ: bước dò tay vì dữ liệu nhiều", description: "Gợi ý ô bước khó (P:227)" },
  blkA: { id: "work.intake.story.block-volume", defaultMessage: "Khối lượng và thời điểm", description: "Tiêu đề khối khối lượng (P:229)" },
  volume: { id: "work.intake.story.volume", defaultMessage: "Việc này tốn bao nhiêu công?", description: "Câu hỏi khối lượng (P:230)" },
  when: { id: "work.intake.story.when", defaultMessage: "Cần Oshin số chạy được từ khi nào?", description: "Câu hỏi ngày chạy (P:235)" },
  date: { id: "work.intake.story.date", defaultMessage: "Ngày", description: "Nhãn ô ngày (P:236)" },
  why: { id: "work.intake.story.why", defaultMessage: "Vì sao là mốc này", description: "Nhãn ô lý do mốc (P:237)" },
  blkB: { id: "work.intake.story.block-people", defaultMessage: "Người nhận và người phụ trách", description: "Tiêu đề khối người (P:240)" },
  to: { id: "work.intake.story.recipient", defaultMessage: "Kết quả gửi cho ai?", description: "Nhãn ô người nhận (P:241)" },
  toHint: { id: "work.intake.story.recipient.hint", defaultMessage: "Tên người, nhóm hoặc phòng ban", description: "Gợi ý ô người nhận (P:241)" },
  who: { id: "work.intake.story.owner", defaultMessage: "Ai phụ trách?", description: "Câu hỏi người phụ trách (P:242)" },
  teacher: { id: "work.intake.story.teacher", defaultMessage: "Người hiểu việc này nhất", description: "Nhãn ô người dạy (P:244)" },
  teacherPh: { id: "work.intake.story.teacher.placeholder", defaultMessage: "Để trống nếu là anh/chị", description: "Gợi ý ô người dạy (P:244)" },
  go: { id: "work.intake.story.submit", defaultMessage: "Gửi cho Oshin số", description: "Nút gửi bước 1 (P:246)" },
  after: { id: "work.intake.story.after-send", defaultMessage: "Sau khi gửi: thông tin cá nhân được che đi → Oshin số đọc lời kể và file → hỏi lại vài câu chọn đáp án → anh/chị xác nhận phiếu 6 RÕ → team AI xem và duyệt; người phụ trách xem được phiếu.", description: "Ghi chú sau nút gửi (P:247; đuôi đổi theo OQ-16, OQ-30)" },
  disclaimer: { id: "work.intake.story.examples-note", defaultMessage: "Các bước trong ví dụ mẫu lấy theo quy trình thật của FPT Retail; tên người, tên file mẫu, số lần và số phút là giả định.", description: "Ghi chú về ví dụ mẫu (P:248, giữ nguyên)" },
  clear: { id: "work.intake.story.clear", defaultMessage: "Xoá mẫu", description: "Nút xoá form (P:249)" },
});

let stepSeq = 0;
const newStepKey = () => `step-${Date.now().toString(36)}-${(stepSeq++).toString(36)}`;

export function StoryForm({ draft }: { draft: WorkIntakeDraft }) {
  const navigate = useNavigate();
  const { state, dispatch, settings } = draft;
  const { story, mode } = state;
  const me = useQuery({ queryKey: ["auth", "me"], queryFn: () => api.me(), staleTime: 5 * 60 * 1000, retry: false });
  const sender = me.data?.name || me.data?.username || (me.isError ? t(MSG.senderError) : "");
  const items = needItems({ mode, title: state.title, story, files: state.attachments, questions: state.questions, answers: state.answers });
  const ready = items.every((i) => i.done);
  const set = (patch: Partial<Omit<WorkIntakeStoryBody, "steps">>) => dispatch({ type: "PATCH_STORY", patch });
  const accept = (settings?.allowed_types ?? []).join(",");
  const hasData = hasFormData(state);
  // Ô tệp của bước THAY danh sách mỗi lần chọn (prototype P:460) ⇒ chọn lại là sửa được tệp gửi nhầm.
  const onFiles = (stepKey: string, role: "input" | "result" | "other", files: File[]) => { void draft.uploadFiles(stepKey, role, files, true); };
  const submit = async () => {
    if (!ready || draft.busy) return;
    const id = await draft.ask();
    if (id) navigate(`/work-intake/${encodeURIComponent(id)}/questions`);
  };

  return (
    <div className="wi-view" id="wi-v-form">
      <h1>{t(MSG.h1)}</h1>
      <p className="wi-lead">{t(MSG.lead)}</p>
      <MarkLegend />
      <div className="wi-main wi-one">
        <ProgressRail items={items} />
        <form noValidate onSubmit={(e) => { e.preventDefault(); void submit(); }} onKeyDown={(e) => {
          if (e.key === "Enter" && e.target instanceof HTMLInputElement) e.preventDefault();
        }}>
          <div className="wi-q" style={{ marginBottom: 18 }}>
            <span className="wi-lab">{t(MSG.where)} <ReqMark /></span>
            <span className="wi-h" data-wi-mask="sender">{tNode(MSG.sender, { name: sender, b: (c) => <b style={{ fontWeight: 500 }}>{c}</b> })}</span>
            <ModeChips options={settings?.workplace_options ?? []} mode={mode} chain={state.chain} hasData={hasData} locked={!isPreSubmit(state.status)}
              onChange={(o) => dispatch({ type: "SET_MODE", mode: o.mode, chain: o.chain })}
            />
          </div>
          <ExamplesBox
            mode={mode} selected={state.exampleId}
            onPick={(ex) => dispatch({ type: "LOAD_EXAMPLE", exampleId: ex.id, title: ex.title, story: ex.story })}
          />
          <VideoTeaser />

          <div className="wi-q">
            <label htmlFor="wi-title">{t(MSG.title)} <ReqMark /></label>
            <span className="wi-h">{t(MSG.titleHint)}</span>
            <input type="text" id="wi-title" value={state.title} onChange={(e) => dispatch({ type: "SET_TITLE", title: e.target.value })} />
          </div>

          <div className="wi-q">
            <span className="wi-lab">{t(MSG.steps)} <ReqMark /></span>
            <span className="wi-h">{modeStoryHint(mode)}</span>
            <div className="wi-wx" id="wi-steps">
              {story.steps.map((s, j) => (
                <StepCard
                  key={s.key} step={s} index={j} count={story.steps.length} mode={mode} whereVocab={settings?.where_vocab ?? []}
                  attachments={state.attachments} accept={accept} dispatch={dispatch} onFiles={onFiles}
                  onRemove={(key) => { void draft.removeStep(key); }}
                />
              ))}
            </div>
            <button
              type="button" className="wi-btn wi-sm wi-add wi-addstep"
              onClick={() => {
                const key = newStepKey();
                dispatch({ type: "ADD_STEP", key });
                requestAnimationFrame(() => document.getElementById(`wi-st-w-${story.steps.length}`)?.focus());
              }}
            >{t(MSG.addStep)}</button>
            <div style={{ marginTop: 18 }}>
              <label htmlFor="wi-painpt" className="wi-wl">{t(MSG.pain)} <RecMark /></label>
              <input type="text" id="wi-painpt" value={story.pain} placeholder={t(MSG.painPh)} onChange={(e) => set({ pain: e.target.value })} />
            </div>
          </div>

          <section className="wi-blk" aria-labelledby="wi-blk-a">
            <h3 id="wi-blk-a">{t(MSG.blkA)}</h3>
            <div className="wi-q">
              <span className="wi-lab">{t(MSG.volume)} <ReqMark /></span>
              <VolumeSentence volume={story.volume} onChange={(volume) => set({ volume })} />
            </div>
            <div className="wi-q">
              <RunModeChips run={story.run_mode} onChange={(run_mode) => set({ run_mode })} />
            </div>
            <div className="wi-q">
              <span className="wi-lab">{t(MSG.when)}{mode === "office" ? <> <ReqMark /></> : null}</span>
              <div className="wi-two">
                <div>
                  <label htmlFor="wi-golive">{t(MSG.date)}{mode === "office" ? <> <ReqMark /></> : null}</label>
                  <input type="date" id="wi-golive" value={story.go_live.date} onChange={(e) => set({ go_live: { ...story.go_live, date: e.target.value } })} />
                </div>
                <div>
                  <label htmlFor="wi-whydate">{t(MSG.why)}</label>
                  <input type="text" id="wi-whydate" value={story.go_live.why} onChange={(e) => set({ go_live: { ...story.go_live, why: e.target.value } })} />
                </div>
              </div>
            </div>
          </section>

          <section className="wi-blk" aria-labelledby="wi-blk-b">
            <h3 id="wi-blk-b">{t(MSG.blkB)}</h3>
            <div className="wi-q">
              <label htmlFor="wi-to">{t(MSG.to)} <ReqMark /></label>
              <span className="wi-h">{t(MSG.toHint)}</span>
              <input type="text" id="wi-to" value={story.recipient} onChange={(e) => set({ recipient: e.target.value })} />
            </div>
            <div className="wi-q">
              <span className="wi-lab">{t(MSG.who)} <ReqMark /></span>
              <div className="wi-two">
                <div>
                  <label htmlFor="wi-pic">{modePicLabel(mode)} <ReqMark /></label>
                  <input type="text" id="wi-pic" value={story.pic_name} onChange={(e) => set({ pic_name: e.target.value })} />
                </div>
                <div>
                  <label htmlFor="wi-teacher">{t(MSG.teacher)}</label>
                  <input type="text" id="wi-teacher" value={story.teacher_name} placeholder={t(MSG.teacherPh)} onChange={(e) => set({ teacher_name: e.target.value })} />
                </div>
              </div>
            </div>
          </section>

          <button type="submit" className="wi-btn wi-pri" disabled={!ready || draft.busy}>{t(MSG.go)}</button>
          {(draft.actionError || state.saveError) && (
            <p className="wi-note" role="alert" style={{ marginTop: 10 }}>{draft.actionError ?? state.saveError}</p>
          )}
          <p className="wi-note" style={{ marginTop: 10 }}>{t(MSG.after)}</p>
          <p className="wi-note" style={{ marginTop: 22 }}>{t(MSG.disclaimer)}</p>
          <button type="button" className="wi-btn wi-sm" style={{ marginTop: 6 }} onClick={() => dispatch({ type: "CLEAR" })}>{t(MSG.clear)}</button>
        </form>
      </div>
    </div>
  );
}
