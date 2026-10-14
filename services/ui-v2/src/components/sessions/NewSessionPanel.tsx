/**
 * Panel tạo phiên mới — chọn cổng từ portalCatalog (dropdown), chọn entity (nếu cổng
 * có), đặt tên tuỳ chọn → startSession. Trả StartSessionResponse (kèm browser_ws_url)
 * lên caller để mở màn chụp. Bám logic v1 (SessionsNewSessionSheet), primitive v2.
 */
import { useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { cn } from "@/lib/format";
import type { PortalCatalogItem, StartSessionResponse } from "@/lib/types";
import { Modal } from "./Modal";

export function NewSessionPanel({
  open,
  onClose,
  catalog,
  catalogLoading,
  onStarted,
}: {
  open: boolean;
  onClose: () => void;
  catalog: PortalCatalogItem[];
  catalogLoading: boolean;
  onStarted: (resp: StartSessionResponse) => void;
}) {
  const [sourceSystem, setSourceSystem] = useState("");
  const [entity, setEntity] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Reset tên + lỗi mỗi lần mở (adjust-state-during-render — pattern React khuyến nghị
  // thay cho setState-trong-effect) để tên phiên trước không rớt sang phiên sau.
  const [prevOpen, setPrevOpen] = useState(open);
  if (open !== prevOpen) {
    setPrevOpen(open);
    if (open) {
      setName("");
      setError(null);
    }
  }

  const selected = useMemo(
    () => catalog.find((c) => c.source_system === sourceSystem) ?? catalog[0],
    [catalog, sourceSystem],
  );
  const entities = selected?.entities ?? [];
  const activeEntity = entities.includes(entity) ? entity : (entities[0] ?? "");
  const targetUrl = selected?.login_url ?? "";

  const start = useMutation({
    mutationFn: () =>
      api.startSession({
        source_system: selected!.source_system,
        target_url: targetUrl || undefined,
        entity: entities.length ? activeEntity : null,
        name: name.trim() || undefined,
      }),
    onSuccess: (r) => onStarted(r),
    onError: () => setError("Không mở được phiên đăng nhập. Thử lại."),
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Tạo phiên mới"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={start.isPending}>
            Hủy
          </Button>
          <Button
            onClick={() => {
              setError(null);
              start.mutate();
            }}
            disabled={!selected || start.isPending}
          >
            {start.isPending ? "Đang mở…" : "Mở đăng nhập"}
          </Button>
        </>
      }
    >
      {catalogLoading && catalog.length === 0 ? (
        <Spinner label="Đang tải danh sách cổng…" />
      ) : catalog.length === 0 ? (
        <ErrorNote message="Chưa có cổng nào trong danh mục portal." />
      ) : (
        <div className="space-y-5">
          <Field label="Cổng cần đăng nhập" id="new-session-portal" hint="Chọn cổng web để lưu phiên đăng nhập.">
            <select
              id="new-session-portal"
              value={selected?.source_system ?? ""}
              onChange={(e) => setSourceSystem(e.target.value)}
              className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {catalog.map((c) => (
                <option key={c.source_system} value={c.source_system}>
                  {c.display_name} — {c.login_url.replace(/^https?:\/\//, "")}
                </option>
              ))}
            </select>
          </Field>

          {entities.length > 0 && (
            <div className="flex flex-col gap-1.5">
              <span id="new-session-entity-label" className="text-sm font-medium text-ink">
                Đơn vị (entity)
              </span>
              <div className="flex flex-wrap gap-2" role="group" aria-labelledby="new-session-entity-label">
                {entities.map((code) => (
                  <button
                    key={code}
                    type="button"
                    onClick={() => setEntity(code)}
                    className={cn(
                      "rounded-xl border px-3 py-1.5 text-sm font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                      activeEntity === code
                        ? "border-accent bg-accent text-accent-ink"
                        : "border-line bg-card-2 text-ink hover:bg-line-soft",
                    )}
                    aria-pressed={activeEntity === code}
                  >
                    {code}
                  </button>
                ))}
              </div>
            </div>
          )}

          <Field label="Tên phiên (tuỳ chọn)" id="new-session-name" hint="Để trống sẽ tự đặt tên theo cổng + thời điểm.">
            <TextInput
              id="new-session-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={selected ? `${selected.display_name}${activeEntity ? ` ${activeEntity}` : ""}` : "Tên phiên"}
            />
          </Field>

          <div className="rounded-xl border border-line bg-card-2 p-4">
            <h3 className="text-sm font-semibold text-ink">Cách hoạt động</h3>
            <ol className="mt-2 list-inside list-decimal space-y-1 text-xs text-muted">
              <li>Mở trình duyệt nhúng tới trang đăng nhập của cổng.</li>
              <li>Bạn đăng nhập như bình thường ngay trong khung.</li>
              <li>Bấm "Lưu phiên" để chụp lại phiên đăng nhập.</li>
              <li>Quy trình dùng phiên này để tự động truy cập cổng.</li>
            </ol>
          </div>

          {error && <ErrorNote message={error} />}
        </div>
      )}
    </Modal>
  );
}
