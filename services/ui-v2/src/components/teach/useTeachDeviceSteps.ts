/**
 * Điều phối "bước làm trên máy" của một phiên dạy (spec `tax-reconciliation-onboarding`
 * R-3 · R-4): ghi trên Cowork, "Đã ghi: N bước", dùng lại bản ghi, sửa tham số cố định.
 *
 * Không giữ state riêng: mọi thứ đi qua `dispatch` của `useTeachSession` (writer DUY
 * NHẤT — `teachReducer`, rules §3.4). Danh sách bản ghi là dữ liệu server, đọc bằng
 * TanStack Query (rules §3.7) rồi nạp vào reducer — cùng mẫu với bản nháp (`HYDRATE`).
 * Trong lúc một bước đang chờ ghi, danh sách được hỏi lại định kỳ: người dùng bấm
 * Dừng ở Cowork thì bước tự hiện "Đã ghi".
 */
import { useCallback, useEffect, type Dispatch } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deviceStepApi, type RecordingEffect } from "@/lib/deviceStepApi";
import { teachErrorMessage } from "@/lib/teachApi";
import type { TeachAction, TeachState } from "@/components/teach/teachReducer";
import type { DeviceStepView } from "@/components/teach/teachDeviceModel";

/** Nhịp hỏi lại khi đang chờ bản ghi từ Cowork. */
export const RECORDING_POLL_MS = 4000;

export interface UseTeachDeviceSteps {
  openRecord: (stepKey: string) => void;
  closeRecord: () => void;
  attach: (stepKey: string, recordingId: string) => void;
  editParam: (stepKey: string, name: string, value: string) => void;
  discardParams: (stepKey: string) => void;
  saveParams: (step: DeviceStepView, params: Record<string, string>) => void;
  /** Đổi loại thao tác (đọc / ghi) của một bản ghi — TD-0674. */
  setEffect: (recordingId: string, effect: RecordingEffect) => void;
  /** Bản ghi đang chờ server đổi loại thao tác (null = không có). */
  effectSaving: string | null;
  /** Lỗi lần đổi loại thao tác gần nhất, gắn với bản ghi (chữ server, vd 409). */
  effectError: { recordingId: string; message: string } | null;
}

export function useTeachDeviceSteps(input: {
  sessionId: string | null;
  state: TeachState;
  dispatch: Dispatch<TeachAction>;
  refreshDraft: () => void;
}): UseTeachDeviceSteps {
  const { sessionId, state, dispatch, refreshDraft } = input;
  const queryClient = useQueryClient();
  const queryKey = ["teach", "device-recordings", sessionId];
  const waiting = state.device.recordingStep !== null;

  const recordingsQuery = useQuery({
    queryKey,
    queryFn: () => deviceStepApi.listSessionRecordings(sessionId as string),
    enabled: sessionId !== null,
    refetchInterval: waiting ? RECORDING_POLL_MS : false,
  });

  useEffect(() => {
    if (recordingsQuery.data) {
      dispatch({ type: "DEVICE_RECORDINGS_LOADED", recordings: recordingsQuery.data });
    }
  }, [recordingsQuery.data, dispatch]);

  const reload = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["teach", "device-recordings", sessionId] });
    refreshDraft();
  }, [queryClient, sessionId, refreshDraft]);

  const run = useCallback((stepKey: string, work: () => Promise<unknown>, fallback: string) => {
    dispatch({ type: "DEVICE_ACTION_STARTED", stepKey });
    void (async () => {
      try {
        await work();
        dispatch({ type: "DEVICE_ACTION_DONE", stepKey });
        reload();
      } catch (error) {
        dispatch({ type: "DEVICE_ACTION_FAILED", message: teachErrorMessage(error, fallback) });
      }
    })();
  }, [dispatch, reload]);

  const attach = useCallback((stepKey: string, recordingId: string) => {
    if (!sessionId || !recordingId) return;
    run(stepKey, () => deviceStepApi.attachRecording(recordingId, {
      teach_session_id: sessionId, step_key: stepKey,
    }), "Không gắn được bản ghi vào bước này.");
  }, [sessionId, run]);

  const saveParams = useCallback((step: DeviceStepView, params: Record<string, string>) => {
    if (!sessionId) return;
    run(step.stepKey, () => deviceStepApi.setFixedParams(sessionId, step.skillId, step.opId, params),
      "Không lưu được tham số của bước.");
  }, [sessionId, run]);

  // Loại thao tác là thuộc tính của BẢN GHI (dữ liệu server), không phải bản nháp: đổi
  // xong chỉ nạp lại danh sách bản ghi — không đụng tham số đang sửa dở trong reducer.
  const effectMutation = useMutation({
    mutationFn: (vars: { recordingId: string; effect: RecordingEffect }) =>
      deviceStepApi.setRecordingEffect(vars.recordingId, vars.effect),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["teach", "device-recordings", sessionId] }),
  });
  const effectTarget = effectMutation.variables?.recordingId ?? null;

  return {
    openRecord: (stepKey) => dispatch({ type: "DEVICE_RECORD_OPENED", stepKey }),
    closeRecord: () => dispatch({ type: "DEVICE_RECORD_CLOSED" }),
    attach,
    editParam: (stepKey, name, value) => dispatch({ type: "DEVICE_PARAM_EDITED", stepKey, name, value }),
    discardParams: (stepKey) => dispatch({ type: "DEVICE_PARAMS_DISCARDED", stepKey }),
    saveParams,
    setEffect: (recordingId, effect) => effectMutation.mutate({ recordingId, effect }),
    effectSaving: effectMutation.isPending ? effectTarget : null,
    effectError: effectMutation.isError && effectTarget
      ? { recordingId: effectTarget, message: teachErrorMessage(effectMutation.error, "Không đổi được loại thao tác.") }
      : null,
  };
}
