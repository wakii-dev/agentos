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
import { useCallback, useEffect, useRef, type Dispatch } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deviceStepApi, type RecordingEffect } from "@/lib/deviceStepApi";
import { deviceTestReplayApi, testReplayCreateErrorMessage } from "@/lib/deviceTestReplayApi";
import type { ParamScalar } from "@/lib/teachParamSetApi";
import type { TeachParamSetDraft } from "@/components/teach/teachParamSetModel";
import { teachApi, teachErrorMessage } from "@/lib/teachApi";
import type { TeachAction, TeachState } from "@/components/teach/teachReducer";
import { foldBusyKey, type DeviceStepView } from "@/components/teach/teachDeviceModel";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  attachFailed: { id: "teach.use-teach-device-steps.attach-failed", defaultMessage: "Không gắn được bản ghi vào bước này.", description: "Lỗi gắn bản ghi thao tác vào bước" },
  foldFailed: { id: "teach.use-teach-device-steps.fold-failed", defaultMessage: "Không gộp được các bước thành một bước lặp.", description: "Lỗi gộp các bước thành bước lặp" },
  paramsFailed: { id: "teach.use-teach-device-steps.params-failed", defaultMessage: "Không lưu được tham số của bước.", description: "Lỗi lưu tham số cố định của bước" },
  testFailed: { id: "teach.use-teach-device-steps.test-failed", defaultMessage: "Không gửi được lần chạy thử — kiểm tra máy đã mở Cowork.", description: "Lỗi gửi lần chạy thử bước trên máy (Cowork là tên ứng dụng)" },
  effectFailed: { id: "teach.use-teach-device-steps.effect-failed", defaultMessage: "Không đổi được loại thao tác.", description: "Lỗi đổi loại thao tác đọc/ghi của bản ghi" },
});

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
  /** "Chạy thử bước này" (R-6): một job thử trên máy, KHÔNG tạo lượt chạy. */
  runTest: (step: DeviceStepView, sample: Record<string, ParamScalar>) => void;
  /** Sửa danh sách tham số của bước lặp — ghi vào `state.form.paramSets` (writer duy nhất). */
  editParamSet: (mapStepId: string, next: TeachParamSetDraft) => void;
  /** Danh sách bước vừa lưu thành phiên bản bản ghi mới ⇒ nạp lại (bản nháp đã đổi). */
  recordingChanged: (stepKey: string) => void;
  /** Nhận đề xuất "Gộp thành một bước lặp" (`fold_proposals`) ⇒ server dựng lại đội. */
  acceptMapFold: (recordingId: string) => void;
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

  // Lần chạy thử mới nhất của mỗi bước — đọc từ server khi mở phiên (R-6), thay vì phát lại
  // luồng sự kiện từ seq 0. Ghi lại seq sự kiện đã áp LÚC HỎI để con trỏ do một sự kiện mới
  // hơn đặt không bị danh sách cũ đè (luật ở `teachDeviceReducer`, DEVICE_TESTS_LOADED).
  const lastSeq = useRef(state.sync.lastSeq);
  useEffect(() => { lastSeq.current = state.sync.lastSeq; }, [state.sync.lastSeq]);
  const testsQuery = useQuery({
    queryKey: ["teach", "device-test-replays", sessionId],
    queryFn: async () => {
      const seq = lastSeq.current;
      const items = await deviceTestReplayApi.listForSession(sessionId as string);
      return { seq, items };
    },
    enabled: sessionId !== null,
  });
  useEffect(() => {
    if (!testsQuery.data) return;
    dispatch({
      type: "DEVICE_TESTS_LOADED",
      seq: testsQuery.data.seq,
      items: testsQuery.data.items.map((row) => ({
        stepKey: row.step_key, testReplayId: row.test_replay_id, verdict: row.verdict,
      })),
    });
  }, [testsQuery.data, dispatch]);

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
    }), t(MSG.attachFailed));
  }, [sessionId, run]);

  // Bận/lỗi/xong đi qua reducer như mọi hành động bước máy (INV-1); đội dựng lại về
  // bằng `reload()` ⇒ HYDRATE — không giữ bản sao đội nào ở đây.
  const acceptMapFold = useCallback((recordingId: string) => {
    if (!sessionId || !recordingId) return;
    run(foldBusyKey(recordingId), () => teachApi.acceptMapFolds(sessionId, [recordingId]),
      t(MSG.foldFailed));
  }, [sessionId, run]);

  const saveParams = useCallback((step: DeviceStepView, params: Record<string, string>) => {
    if (!sessionId) return;
    run(step.stepKey, () => deviceStepApi.setFixedParams(sessionId, step.skillId, step.opId, params),
      t(MSG.paramsFailed));
  }, [sessionId, run]);

  // Loại thao tác là thuộc tính của BẢN GHI (dữ liệu server), không phải bản nháp: đổi
  // xong chỉ nạp lại danh sách bản ghi — không đụng tham số đang sửa dở trong reducer.
  const effectMutation = useMutation({
    mutationFn: (vars: { recordingId: string; effect: RecordingEffect }) =>
      deviceStepApi.setRecordingEffect(vars.recordingId, vars.effect),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["teach", "device-recordings", sessionId] }),
  });
  const effectTarget = effectMutation.variables?.recordingId ?? null;

  const runTest = useCallback((step: DeviceStepView, sample: Record<string, ParamScalar>) => {
    const recordingId = step.recording?.recording_id;
    if (!sessionId || !recordingId) return;
    dispatch({ type: "DEVICE_TEST_STARTED", stepKey: step.stepKey });
    void (async () => {
      try {
        const view = await deviceTestReplayApi.create({
          teach_session_id: sessionId, step_key: step.stepKey, recording_id: recordingId,
          ...(Object.keys(sample).length > 0 ? { sample } : {}),
        });
        dispatch({
          type: "DEVICE_TEST_SEEN", stepKey: step.stepKey, testReplayId: view.test_replay_id,
          verdict: view.verdict, seq: state.sync.lastSeq, live: true,
        });
      } catch (error) {
        dispatch({
          type: "DEVICE_TEST_FAILED", stepKey: step.stepKey,
          message: testReplayCreateErrorMessage(error, t(MSG.testFailed)),
        });
      }
    })();
  }, [sessionId, dispatch, state.sync.lastSeq]);

  const paramSets = state.form.paramSets;
  const editParamSet = useCallback((mapStepId: string, next: TeachParamSetDraft) => {
    dispatch({ type: "FORM_CHANGED", patch: { paramSets: { ...paramSets, [mapStepId]: next } } });
  }, [dispatch, paramSets]);

  const recordingChanged = useCallback((stepKey: string) => {
    dispatch({ type: "DEVICE_ACTION_DONE", stepKey });
    reload();
  }, [dispatch, reload]);

  return {
    acceptMapFold,
    runTest,
    editParamSet,
    recordingChanged,
    openRecord: (stepKey) => dispatch({ type: "DEVICE_RECORD_OPENED", stepKey }),
    closeRecord: () => dispatch({ type: "DEVICE_RECORD_CLOSED" }),
    attach,
    editParam: (stepKey, name, value) => dispatch({ type: "DEVICE_PARAM_EDITED", stepKey, name, value }),
    discardParams: (stepKey) => dispatch({ type: "DEVICE_PARAMS_DISCARDED", stepKey }),
    saveParams,
    setEffect: (recordingId, effect) => effectMutation.mutate({ recordingId, effect }),
    effectSaving: effectMutation.isPending ? effectTarget : null,
    effectError: effectMutation.isError && effectTarget
      ? { recordingId: effectTarget, message: teachErrorMessage(effectMutation.error, t(MSG.effectFailed)) }
      : null,
  };
}
