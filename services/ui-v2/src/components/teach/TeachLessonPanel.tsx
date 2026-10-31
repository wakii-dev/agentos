/**
 * Khung "Dạy từng bước" của phiên dạy theo vòng thầy–trò (spec `teach-compose-v2` R-17…R-23,
 * R-26, R-28, R-33). CONTAINER mỏng: đọc LoopView qua TanStack Query + typed client
 * (`lib/teachLessonApi`), nạp vào `teachReducer` (INV-1) bằng `LESSON_HYDRATE`, và mọi thao tác
 * (chạy kiểm tra, khoá, mở khoá, nối dây, thi) trả LoopView mới về CÙNG đường đó.
 *
 * Dạy tiếp ở phiên/thiết bị khác (R-28): mở trang ⇒ `GET /teach/{id}/lesson` ⇒ đúng con trỏ, câu
 * hỏi treo, kỹ năng đã khoá — không gì nằm trong Web Storage của trình duyệt; hai thiết bị cùng
 * ghi ⇒ bên chậm nhận 409 `DRAFT_VERSION_STALE` ⇒ `LESSON_STALE` ⇒ nạp lại, nói rõ.
 *
 * Phiên không dạy theo vòng (v1/v2) ⇒ server 404 ⇒ khung này không hiện gì.
 * Lời sửa đi qua hội thoại (`onSay` / ô chat) — không có trình sửa thao tác (INV-2).
 */
import { useEffect, useMemo, type Dispatch } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Network } from "lucide-react";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { fmtDateTime } from "@/lib/format";
import { formatApiError } from "@/lib/teachErrors";
import {
  isLessonStale, lessonErrorCode, teachLessonApi, type TeachLoopView,
} from "@/lib/teachLessonApi";
import type { TeachAction } from "@/components/teach/teachReducer";
import type { TeachLessonState } from "@/components/teach/teachLessonReducer";
import {
  allLocked, canAdvance, irEdges, lessonErrorCopy, PHASE_COPY, shownSkill,
} from "@/components/teach/teachLessonModel";
import { TeachExamPanel } from "@/components/teach/TeachExamPanel";
import { TeachProcessGraph } from "@/components/teach/TeachProcessGraph";
import { TeachRouteConfirm } from "@/components/teach/TeachRouteConfirm";
import { TeachSkillCard } from "@/components/teach/TeachSkillCard";
import { TeachWiringPanel } from "@/components/teach/TeachWiringPanel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  actionFailed: { id: "teach.lesson-panel.action-failed", defaultMessage: "Không thực hiện được thao tác này — vui lòng thử lại.", description: "Lỗi chung khi một thao tác bài dạy thất bại" },
  openFailed: { id: "teach.lesson-panel.open-failed", defaultMessage: "Không mở được bài dạy của phiên này.", description: "Lỗi khi không mở được bài dạy" },
  title: { id: "teach.lesson-panel.title", defaultMessage: "Dạy từng bước", description: "Tiêu đề khung dạy từng bước" },
  savedAt: { id: "teach.lesson-panel.saved-at", defaultMessage: "Lưu lúc {time}", description: "Thời điểm lưu bài dạy; {time} đã định dạng" },
  savedAtBy: { id: "teach.lesson-panel.saved-at-by", defaultMessage: "Lưu lúc {time} · {by}", description: "Thời điểm + người lưu bài dạy" },
  planIntro: { id: "teach.lesson-panel.plan-intro", defaultMessage: "Em đã phác các bước bên dưới. Mình đi lần lượt từng bước: em giải thích, chạy thử trên dòng mẫu, anh/chị xác nhận hoặc sửa bằng lời.", description: "Giải thích ở pha lập kế hoạch" },
  start: { id: "teach.lesson-panel.start", defaultMessage: "Bắt đầu dạy từng bước", description: "Nút bắt đầu dạy từng bước" },
  next: { id: "teach.lesson-panel.next", defaultMessage: "Sang bước kế tiếp", description: "Nút sang bước kế tiếp" },
  stepsNav: { id: "teach.lesson-panel.steps-nav", defaultMessage: "Các bước của bài dạy", description: "Nhãn thanh chọn bước của bài dạy" },
  graph: { id: "teach.lesson-panel.graph", defaultMessage: "Đồ thị quy trình hiện tại", description: "Nhãn đồ thị quy trình" },
});

export interface TeachLessonPanelProps {
  sessionId: string | null;
  lesson: TeachLessonState;
  dispatch: Dispatch<TeachAction>;
  /** Gửi một câu vào hội thoại của phiên (cùng đường với ô nhập). */
  onSay: (text: string) => void;
  /** Đang có một lượt hội thoại chạy ⇒ không mời bấm thao tác bài dạy chen vào. */
  chatBusy: boolean;
}


function lessonQueryKey(sessionId: string | null) {
  return ["teach", "lesson", sessionId] as const;
}

export function TeachLessonPanel({ sessionId, lesson, dispatch, onSay, chatBusy }: TeachLessonPanelProps) {
  const queryClient = useQueryClient();
  const queryKey = useMemo(() => lessonQueryKey(sessionId), [sessionId]);
  const lessonQuery = useQuery({
    queryKey,
    queryFn: () => teachLessonApi.get(sessionId as string),
    enabled: sessionId !== null,
    retry: false,
  });

  // LoopView từ server → reducer (writer duy nhất).
  useEffect(() => {
    if (lessonQuery.data !== undefined) dispatch({ type: "LESSON_HYDRATE", view: lessonQuery.data });
  }, [lessonQuery.data, dispatch]);

  // Reducer xin đọc lại (409, bản nháp mới hơn, lượt hội thoại xong) ⇒ đọc lại LoopView.
  const { reloadNonce } = lesson;
  useEffect(() => {
    if (reloadNonce > 0) void queryClient.invalidateQueries({ queryKey });
  }, [reloadNonce, queryClient, queryKey]);

  const action = useMutation({
    mutationFn: (job: () => Promise<TeachLoopView>) => job(),
    // Kết quả của thao tác cũng là LoopView ⇒ đi qua CÙNG đường hydrate (cache → effect → reducer).
    onSuccess: (view) => queryClient.setQueryData(queryKey, view),
    onError: (error) => {
      if (isLessonStale(error)) {
        dispatch({ type: "LESSON_STALE" });
        return;
      }
      const code = lessonErrorCode(error);
      dispatch({ type: "LESSON_FAILED", message: lessonErrorCopy(code) ?? formatApiError(error, t(MSG.actionFailed)) });
      // Digest kiểm tra đã cũ ⇒ bảng đang thấy không còn đúng ⇒ đọc lại.
      if (code === "SKILL_TEST_STALE") void queryClient.invalidateQueries({ queryKey });
    },
  });

  const view = lesson.view;
  if (!sessionId || lesson.available === false) return null;
  if (lessonQuery.isError && !view) {
    return <ErrorNote message={formatApiError(lessonQuery.error, t(MSG.openFailed))} />;
  }
  if (!view) return null;

  const busy = action.isPending || chatBusy;
  const run = (job: () => Promise<TeachLoopView>) => {
    dispatch({ type: "LESSON_ERROR_CLEARED" });
    action.mutate(job);
  };
  const version = view.draft_version;
  const skill = shownSkill(view, lesson.selected);
  const showWiring = view.phase === "wiring" || view.phase === "exam" || view.phase === "ready" || allLocked(view);
  const showExam = view.phase === "exam" || view.phase === "ready" || Boolean(view.wiring?.confirmed);
  const select = (elementId: string | null) => dispatch({ type: "LESSON_SELECT", elementId });

  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]" aria-labelledby="teach-lesson-title" data-testid="lesson-panel" data-phase={view.phase}>
      <header className="flex flex-wrap items-center gap-2">
        <Network className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 id="teach-lesson-title" className="text-sm font-semibold text-ink">{t(MSG.title)}</h2>
        <Badge className={view.phase === "ready" ? "bg-status-ok-bg text-status-ok" : "bg-status-info-bg text-status-info"}>
          {PHASE_COPY[view.phase]}
        </Badge>
        <span className="ml-auto text-xs text-muted" data-testid="lesson-resume">
          {view.resume.updated_by
            ? t(MSG.savedAtBy, { time: fmtDateTime(view.resume.updated_at), by: view.resume.updated_by })
            : t(MSG.savedAt, { time: fmtDateTime(view.resume.updated_at) })}
        </span>
      </header>
      {lesson.error && <ErrorNote message={lesson.error} />}
      <TeachRouteConfirm view={view} busy={busy} onSay={onSay} onUnlock={(id) => run(() => teachLessonApi.unlock(sessionId, id, version))} />

      {view.phase === "plan" && (
        <p className="text-xs leading-5 text-muted">
          {t(MSG.planIntro)}
        </p>
      )}
      {canAdvance(view) && (
        <Button className="self-start px-3 py-1.5 text-xs" disabled={busy} onClick={() => run(() => teachLessonApi.next(sessionId, version))}>
          {t(view.phase === "plan" ? MSG.start : MSG.next)}
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      )}

      {view.skills.length > 0 && (
        <nav aria-label={t(MSG.stepsNav)} className="flex flex-wrap gap-1.5">
          {view.skills.map((item) => (
            <button
              key={item.element_id}
              type="button"
              aria-pressed={skill?.element_id === item.element_id}
              onClick={() => select(item.element_id === view.cursor ? null : item.element_id)}
              className={`rounded-lg border px-2 py-1 text-xs font-semibold focus:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                skill?.element_id === item.element_id ? "border-accent bg-accent/10 text-accent" : "border-line bg-card-2 text-ink"
              }`}
            >
              {item.letter}
            </button>
          ))}
        </nav>
      )}
      {skill && (
        <TeachSkillCard
          skill={skill}
          isCursor={skill.element_id === view.cursor}
          busy={busy}
          onTest={() => run(() => teachLessonApi.test(sessionId, skill.element_id))}
          onLock={(digest) => run(() => teachLessonApi.lock(sessionId, skill.element_id, digest, version))}
          onUnlock={() => run(() => teachLessonApi.unlock(sessionId, skill.element_id, version))}
        />
      )}

      <TeachProcessGraph skills={view.skills} edges={irEdges(view)} label={t(MSG.graph)} cursor={view.cursor} onSelect={select} />
      {showWiring && (
        <TeachWiringPanel
          view={view}
          busy={busy}
          onPropose={(text) => run(() => teachLessonApi.proposeWiring(sessionId, text))}
          onConfirm={(digest) => run(() => teachLessonApi.confirmWiring(sessionId, digest, version))}
        />
      )}
      {showExam && (
        <TeachExamPanel
          view={view}
          busy={busy}
          onRun={(file, keys) => run(() => teachLessonApi.exam(sessionId, file, keys))}
          onReview={select}
        />
      )}
    </section>
  );
}
