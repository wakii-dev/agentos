/**
 * Cầu nối "Bắt đầu dạy việc" (spec work-intake P4, R-16, T-19) — MỘT hook cho cả `ManageDetail` lẫn `IntakeDetail`
 * (RV3-1). FE điều phối 4 bước dưới danh tính người dùng, qua đúng các client có sẵn (không đường thứ hai):
 *   1. `workIntakeApi.teachBrief` → 2. `teachApi.createSession` (POST /teach/from-requirement) →
 *   3. mỗi tệp mẫu: `workIntakeApi.attachmentFile` rồi `teachApi.uploadSample` (POST /uploads) →
 *   4. `workIntakeApi.teachLink` rồi mở phiên ở Dạy việc (`/workflows/new/:sessionId`, App.tsx).
 * Ai thấy nút: cờ `settings.teach_bridge_enabled` bật (D43, tạm ẩn khi phân tích phiên dạy từ phiếu còn lỗi), phiếu `approved` + làn `teach`, và người xem có `work_intake.manage` hoặc là người dạy / người gửi
 * (so `username` của `/auth/me`; cùng tenant do BE kiểm ⇒ 409 `WORK_INTAKE_TENANT_MISMATCH`, OQ-9).
 * Bước 3 đòi `uploads.create` (OQ-29): ĐÃ BIẾT thiếu ⇒ nút tắt kèm lý do, không gọi bước 2; CHƯA BIẾT quyền
 * (`useCapabilitySet` fail-open) ⇒ nút bật, lỗi ở bước 3 hiện thành câu nhìn thấy + phiên đã tạo vẫn mở được.
 * Bấm lần hai khi đang chạy bị bỏ qua (khoá bằng ref, không phụ thuộc lượt render).
 * Thử lại sau lỗi ở bước 3/4 DÙNG LẠI phiên đã tạo (không gọi bước 2 lần nữa ⇒ không bỏ lại phiên mồ côi) và chỉ
 * tải lại các tệp mẫu chưa tải được.
 */
import { useCallback, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { defineMessages, t } from "@/lib/i18n";
import { teachApi } from "@/lib/teachApi";
import { formatApiError } from "@/lib/teachErrors";
import { useCapabilitySet } from "@/lib/useCapability";
import { useWorkIntakeSettings } from "@/components/workIntake/workIntakePortal";
import { WORK_INTAKE_KEYS, WorkIntakeSampleBytesError, workIntakeApi, workIntakeErrorCode } from "@/lib/workIntakeApi";
import type { WorkIntake } from "@/lib/workIntakeTypes";

const MSG = defineMessages({
  noUpload: { id: "work.intake.bridge.no-upload", defaultMessage: "Tài khoản này chưa có quyền tải tệp mẫu lên Dạy việc (uploads.create). Hãy giao phiếu cho một người dạy có quyền này (ô Người dạy) để họ bắt đầu.", description: "Lý do nút Bắt đầu dạy việc bị tắt khi đã biết người xem thiếu quyền uploads.create (OQ-29)" },
  tenantHint: { id: "work.intake.bridge.tenant-hint", defaultMessage: "Phiên dạy việc được tạo trong đơn vị của người bấm, nên cần người dạy cùng đơn vị với phiếu: giao phiếu cho người dạy đó (ô Người dạy) để họ bắt đầu.", description: "Gợi ý sau lỗi khác tenant khi bắt đầu dạy việc (OQ-9)" },
  sessionLeft: { id: "work.intake.bridge.session-left", defaultMessage: "Phiên dạy việc đã được tạo nhưng chưa hoàn tất: {reason} Phiên vẫn mở được ở Dạy việc.", description: "Lỗi ở bước 3/4 của cầu nối sau khi đã tạo phiên; {reason} = câu lỗi" },
  notBytes: { id: "work.intake.bridge.sample-not-bytes", defaultMessage: "Chưa đọc được nguyên văn file mẫu {name}, nên chưa gắn vào phiên.", description: "Lỗi cầu nối khi tệp mẫu không đọc được nguyên byte; {name} = tên tệp" },
  failed: { id: "work.intake.bridge.failed", defaultMessage: "Không bắt đầu dạy việc được — vui lòng thử lại.", description: "Lỗi chung của cầu nối Dạy việc" },
});

/** Đường mở một phiên Dạy việc (route có sẵn trong App.tsx — cùng đường `TeachWorkflow` dùng). */
export const teachSessionPath = (sessionId: string): string => `/workflows/new/${encodeURIComponent(sessionId)}`;

export interface TeachBridge {
  visible: boolean;
  /** Đã biết người xem thiếu `uploads.create` ⇒ câu lý do; còn lại `null`. */
  disabledReason: string | null;
  running: boolean;
  error: string | null;
  /** Phiên đã tạo trước khi một bước sau lỗi (để mở lại ở Dạy việc). */
  sessionId: string | null;
  sessionPath: (sessionId: string) => string;
  start: () => Promise<void>;
}

/** Luật hiện nút (thuần, test được): cờ cầu nối bật (D43, mặc định tắt) + approved + teach, và manage hoặc người dạy / người gửi. */
export function bridgeVisible(intake: WorkIntake | null | undefined, can: (p: string) => boolean, username: string | null | undefined, teachBridgeEnabled: boolean | undefined): boolean {
  if (teachBridgeEnabled !== true) return false;
  if (!intake || intake.status !== "approved" || intake.lane !== "teach") return false;
  if (can("work_intake.manage")) return true;
  return Boolean(username) && (username === intake.teacher_sub || username === intake.submitter_sub);
}

function bridgeError(err: unknown, sessionId: string | null): string {
  const reason = err instanceof WorkIntakeSampleBytesError ? t(MSG.notBytes, { name: err.fileName }) : formatApiError(err, t(MSG.failed));
  if (workIntakeErrorCode(err) === "WORK_INTAKE_TENANT_MISMATCH") return `${reason} ${t(MSG.tenantHint)}`;
  return sessionId ? t(MSG.sessionLeft, { reason }) : reason;
}

export function useTeachBridge(intake: WorkIntake | null | undefined): TeachBridge {
  const caps = useCapabilitySet();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const busy = useRef(false);
  /** Phiên đã tạo + tệp mẫu đã gắn vào phiên đó (handle I/O cho lần thử lại, không phải dữ liệu hiển thị). */
  const progress = useRef<{ intakeId: string; session: string; uploaded: Set<string> } | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);

  const settings = useWorkIntakeSettings();
  const visible = bridgeVisible(intake, caps.can, caps.username, settings.data?.teach_bridge_enabled);
  const disabledReason = caps.resolved && !caps.can("uploads.create") ? t(MSG.noUpload) : null;
  const intakeId = intake?.intake_id ?? null;

  const start = useCallback(async () => {
    if (busy.current || !intakeId || !visible || disabledReason !== null) return;
    busy.current = true;
    setRunning(true);
    setError(null);
    if (progress.current?.intakeId !== intakeId) progress.current = null;
    let created: string | null = progress.current?.session ?? null;
    try {
      const brief = await workIntakeApi.teachBrief(intakeId);
      if (progress.current === null) {
        created = await teachApi.createSession({ name: brief.name, description: brief.description });
        progress.current = { intakeId, session: created, uploaded: new Set() };
      }
      const { session, uploaded } = progress.current;
      for (const sample of brief.samples) {
        if (uploaded.has(sample.attachment_id)) continue;
        const file = await workIntakeApi.attachmentFile(intakeId, sample.attachment_id, sample.file_name);
        await teachApi.uploadSample(session, file, sample.input_name);
        uploaded.add(sample.attachment_id);
      }
      created = session;
      await workIntakeApi.teachLink(intakeId, created);
      void queryClient.invalidateQueries({ queryKey: WORK_INTAKE_KEYS.all });
      navigate(teachSessionPath(created));
    } catch (err) {
      setSessionId(created);
      setError(bridgeError(err, created));
    } finally {
      busy.current = false;
      setRunning(false);
    }
  }, [intakeId, visible, disabledReason, queryClient, navigate]);

  return { visible, disabledReason, running, error, sessionId, sessionPath: teachSessionPath, start };
}
