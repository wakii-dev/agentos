/**
 * Vòng đời một nhân viên số trên hồ sơ `/workforce/:workerId` — chuyển người sở
 * hữu (`POST …/transfer`) và lưu trữ (`POST …/archive`), spec R-3.
 *
 * Dùng lại `components/sessions/Modal` (focus-trap + Esc + `aria-modal`) — không
 * dựng overlay thứ hai (rules.md §3.7 P1).
 *
 * Hai điều nói rõ với người dùng, vì đây là chỗ dễ hiểu sai:
 *   • **Chuyển** là chuyển QUYỀN SỞ HỮU. Nhân viên số ở phạm vi "Riêng tôi" sẽ rời
 *     khỏi danh sách của bạn ngay sau khi chuyển (backend đọc-sau-ghi để vẫn trả
 *     được hồ sơ cho đúng lần gọi đó — `routes_workers._written`).
 *   • **Lưu trữ** là soft-delete (`status='archived'`), KHÔNG xoá dữ liệu: hồ sơ,
 *     quy trình và vết chạy vẫn còn tra được.
 *
 * Quyền do BACKEND quyết định (`_authorize_write`: chủ sở hữu / người quản lý /
 * quản trị, và không ghi chéo chuỗi). Màn này không đoán trước mà hiện nguyên chữ
 * backend trả về khi bị từ chối (403 ⇒ thông điệp riêng của `workforceErrorMessage`).
 */
import { useCallback, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive, UserCog } from "lucide-react";
import { Modal } from "@/components/sessions/Modal";
import { Button, Card, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { t, tNode } from "@/lib/i18n";
import { useCapabilitySet } from "@/lib/useCapability";
import { LIFECYCLE_MSG as MSG } from "@/components/workforce/WorkerLifecycle.messages";
import { type Worker, workforceApi, workforceErrorMessage } from "@/lib/workforceApi";

type Action = "transfer" | "archive" | null;

export function WorkerLifecycle({ worker }: { worker: Worker }) {
  const queryClient = useQueryClient();
  const [action, setAction] = useState<Action>(null);
  const [toSub, setToSub] = useState("");
  const [reason, setReason] = useState("");
  const [done, setDone] = useState<string | null>(null);

  const workerId = worker.worker_id;
  const archived = worker.status === "archived";

  // Lớp HIỂN THỊ của luật `_authorize_write` (TD-0593): cần `workers.write` VÀ là chủ
  // sở hữu / người quản lý / quản trị. Fail-open khi chưa biết `/auth/me` (cùng quy ước
  // `useCapability`); backend vẫn là cổng thật và trả 403 nếu FE đoán sai.
  const caps = useCapabilitySet();
  const isMine = !caps.username || [worker.owner_sub, worker.manager_sub].includes(caps.username);
  const canWrite = !caps.resolved || (caps.can("workers.write") && (caps.can("workers.admin") || isMine));

  /** Sơ đồ tổ chức gom nhân viên số theo bộ phận ⇒ mọi lần ghi đều làm nó cũ (TD-0594). */
  const refreshOrgChart = () => queryClient.invalidateQueries({ queryKey: ["workforce", "org-chart"] });

  /** Hồ sơ này + mọi trang danh sách + sơ đồ tổ chức đều cũ sau khi ghi ⇒ nạp lại. */
  const refresh = () =>
    Promise.all([queryClient.invalidateQueries({ queryKey: ["workers"] }), refreshOrgChart()]);

  /**
   * Sau khi CHUYỂN thì KHÔNG đọc lại hồ sơ: chuyển một nhân viên số "Riêng tôi" làm
   * người chuyển mất quyền xem ngay (`roster_store._scope_sql`), nên `GET` hồ sơ là
   * 404 và màn sẽ biến một lần chuyển thành công thành màn lỗi. Backend trả đúng bản
   * vừa ghi (`routes_workers._written`) ⇒ đặt nó làm hồ sơ, chỉ nạp lại danh sách.
   */
  const applyTransferred = (updated: Worker) => {
    queryClient.setQueryData(["workers", "detail", workerId], updated);
    return Promise.all([
      queryClient.invalidateQueries({
        queryKey: ["workers"],
        predicate: (query) => query.queryKey[1] !== "detail",
      }),
      refreshOrgChart(),
    ]);
  };

  /** Đóng hộp + xoá dữ liệu đang nhập (focus không còn phụ thuộc định danh hàm này: TD-0581 đã sửa ở `Modal`). */
  const close = useCallback(() => {
    setAction(null);
    setToSub("");
    setReason("");
  }, []);

  const transfer = useMutation({
    mutationFn: () => workforceApi.transferWorker(workerId, toSub.trim()),
    onSuccess: async (updated) => {
      await applyTransferred(updated);
      setDone(t(MSG.transferred, { name: worker.display_name, to: updated.owner_sub ?? toSub.trim() }));
      close();
    },
  });

  const archive = useMutation({
    mutationFn: () => workforceApi.archiveWorker(workerId, reason),
    onSuccess: async () => {
      await refresh();
      setDone(t(MSG.archived, { name: worker.display_name }));
      close();
    },
  });

  const canTransfer = toSub.trim() !== "" && !transfer.isPending;

  return (
    <Card>
      <header className="flex items-center gap-2">
        <UserCog className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-base font-semibold text-ink">{t(MSG.title)}</h2>
      </header>
      <p className="mt-1 text-sm leading-6 text-muted">
        {t(MSG.intro)}
      </p>

      {done && (
        <p className="mt-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {done}
        </p>
      )}

      {!canWrite && (
        <p className="mt-4 text-xs leading-5 text-muted">
          {t(MSG.readOnly)}
        </p>
      )}

      {canWrite && (
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button
          variant="ghost"
          onClick={() => { setDone(null); transfer.reset(); setAction("transfer"); }}
        >
          <UserCog className="h-4 w-4" aria-hidden="true" /> {t(MSG.transferBtn)}
        </Button>
        {archived ? (
          <span className="text-sm text-muted">{t(MSG.alreadyArchived)}</span>
        ) : (
          <Button
            variant="danger"
            onClick={() => { setDone(null); archive.reset(); setAction("archive"); }}
          >
            <Archive className="h-4 w-4" aria-hidden="true" /> {t(MSG.archiveBtn)}
          </Button>
        )}
      </div>
      )}

      {action === "transfer" && (
        <Modal open onClose={close} title={t(MSG.transferBtn)}>
          <form
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (canTransfer) transfer.mutate();
            }}
          >
            <p className="text-sm leading-6 text-muted">
              {t(MSG.transferText, { name: worker.display_name })}
            </p>
            <Field
              id="worker-transfer-to"
              label={t(MSG.newOwner)}
              hint={t(MSG.newOwnerHint)}
            >
              <TextInput
                id="worker-transfer-to"
                value={toSub}
                required
                aria-required="true"
                placeholder="finance.lead"
                onChange={(event) => setToSub(event.target.value)}
              />
            </Field>
            {transfer.isError && (
              <ErrorNote message={workforceErrorMessage(transfer.error, t(MSG.transferError))} />
            )}
            <div className="flex items-center justify-end gap-2 border-t border-line pt-4">
              {transfer.isPending && <Spinner label={t(MSG.transferring)} />}
              <Button type="button" variant="ghost" onClick={close} disabled={transfer.isPending}>
                {t(MSG.cancel)}
              </Button>
              <Button type="submit" disabled={!canTransfer}>{t(MSG.transferSubmit)}</Button>
            </div>
          </form>
        </Modal>
      )}

      {action === "archive" && (
        <Modal open onClose={close} title={t(MSG.archiveBtn)}>
          <form
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (!archive.isPending) archive.mutate();
            }}
          >
            <p className="text-sm leading-6 text-muted">
              {tNode(MSG.archiveText, { name: worker.display_name, b: (chunks) => <strong className="font-semibold text-ink">{chunks}</strong> })}
            </p>
            {worker.workflows.length > 0 && (
              <p className="rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="status">
                {t(MSG.busyWorkflows, { n: worker.workflows.length })}
              </p>
            )}
            <Field
              id="worker-archive-reason"
              label={t(MSG.reasonLabel)}
              hint={t(MSG.reasonHint)}
            >
              <textarea
                id="worker-archive-reason"
                value={reason}
                rows={3}
                placeholder={t(MSG.reasonPlaceholder)}
                onChange={(event) => setReason(event.target.value)}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink placeholder:text-muted focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
              />
            </Field>
            {archive.isError && (
              <ErrorNote message={workforceErrorMessage(archive.error, t(MSG.archiveError))} />
            )}
            <div className="flex items-center justify-end gap-2 border-t border-line pt-4">
              {archive.isPending && <Spinner label={t(MSG.archiving)} />}
              <Button type="button" variant="ghost" onClick={close} disabled={archive.isPending}>
                {t(MSG.cancel)}
              </Button>
              <Button type="submit" variant="danger" disabled={archive.isPending}>
                {t(MSG.archiveSubmit)}
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </Card>
  );
}
