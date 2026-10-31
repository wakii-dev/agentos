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
import { defineMessages, t } from "@/lib/i18n";
import type { PortalCatalogItem, StartSessionResponse } from "@/lib/types";
import { Modal } from "./Modal";

const MSG = defineMessages({
  startError: { id: "work.sessions.new.start-error", defaultMessage: "Không mở được phiên đăng nhập. Thử lại.", description: "Lỗi khi không mở được phiên đăng nhập mới" },
  title: { id: "work.sessions.new.title", defaultMessage: "Tạo phiên mới", description: "Tiêu đề hộp thoại tạo phiên đăng nhập mới" },
  cancel: { id: "work.sessions.new.cancel", defaultMessage: "Hủy", description: "Nút huỷ tạo phiên" },
  opening: { id: "work.sessions.new.opening", defaultMessage: "Đang mở…", description: "Nút mở đăng nhập khi đang mở" },
  open: { id: "work.sessions.new.open", defaultMessage: "Mở đăng nhập", description: "Nút mở trình duyệt tới trang đăng nhập của cổng" },
  loadingPortals: { id: "work.sessions.new.loading-portals", defaultMessage: "Đang tải danh sách cổng…", description: "Spinner khi tải danh mục cổng" },
  noPortals: { id: "work.sessions.new.no-portals", defaultMessage: "Chưa có cổng nào trong danh mục portal.", description: "Khi danh mục cổng rỗng" },
  portalLabel: { id: "work.sessions.new.portal-label", defaultMessage: "Cổng cần đăng nhập", description: "Nhãn ô chọn cổng web" },
  portalHint: { id: "work.sessions.new.portal-hint", defaultMessage: "Chọn cổng web để lưu phiên đăng nhập.", description: "Gợi ý dưới ô chọn cổng" },
  entity: { id: "work.sessions.new.entity", defaultMessage: "Đơn vị (entity)", description: "Nhãn nhóm nút chọn đơn vị (entity) của cổng" },
  nameLabel: { id: "work.sessions.new.name-label", defaultMessage: "Tên phiên (tuỳ chọn)", description: "Nhãn ô tên phiên (không bắt buộc)" },
  nameHint: { id: "work.sessions.new.name-hint", defaultMessage: "Để trống sẽ tự đặt tên theo cổng + thời điểm.", description: "Gợi ý dưới ô tên phiên" },
  namePlaceholder: { id: "work.sessions.new.name-placeholder", defaultMessage: "Tên phiên", description: "Placeholder ô tên phiên khi chưa chọn cổng" },
  howTitle: { id: "work.sessions.new.how-title", defaultMessage: "Cách hoạt động", description: "Tiêu đề khối giải thích các bước tạo phiên" },
  how1: { id: "work.sessions.new.how-1", defaultMessage: "Mở trình duyệt nhúng tới trang đăng nhập của cổng.", description: "Bước 1 cách tạo phiên" },
  how2: { id: "work.sessions.new.how-2", defaultMessage: "Bạn đăng nhập như bình thường ngay trong khung.", description: "Bước 2 cách tạo phiên" },
  how3: { id: "work.sessions.new.how-3", defaultMessage: "Bấm \"Lưu phiên\" để chụp lại phiên đăng nhập.", description: "Bước 3 cách tạo phiên (nhắc nút Lưu phiên)" },
  how4: { id: "work.sessions.new.how-4", defaultMessage: "Quy trình dùng phiên này để tự động truy cập cổng.", description: "Bước 4 cách tạo phiên" },
});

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
    onError: () => setError(t(MSG.startError)),
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t(MSG.title)}
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={start.isPending}>
            {t(MSG.cancel)}
          </Button>
          <Button
            onClick={() => {
              setError(null);
              start.mutate();
            }}
            disabled={!selected || start.isPending}
          >
            {start.isPending ? t(MSG.opening) : t(MSG.open)}
          </Button>
        </>
      }
    >
      {catalogLoading && catalog.length === 0 ? (
        <Spinner label={t(MSG.loadingPortals)} />
      ) : catalog.length === 0 ? (
        <ErrorNote message={t(MSG.noPortals)} />
      ) : (
        <div className="space-y-5">
          <Field label={t(MSG.portalLabel)} id="new-session-portal" hint={t(MSG.portalHint)}>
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
                {t(MSG.entity)}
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

          <Field label={t(MSG.nameLabel)} id="new-session-name" hint={t(MSG.nameHint)}>
            <TextInput
              id="new-session-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder={selected ? `${selected.display_name}${activeEntity ? ` ${activeEntity}` : ""}` : t(MSG.namePlaceholder)}
            />
          </Field>

          <div className="rounded-xl border border-line bg-card-2 p-4">
            <h3 className="text-sm font-semibold text-ink">{t(MSG.howTitle)}</h3>
            <ol className="mt-2 list-inside list-decimal space-y-1 text-xs text-muted">
              <li>{t(MSG.how1)}</li>
              <li>{t(MSG.how2)}</li>
              <li>{t(MSG.how3)}</li>
              <li>{t(MSG.how4)}</li>
            </ol>
          </div>

          {error && <ErrorNote message={error} />}
        </div>
      )}
    </Modal>
  );
}
