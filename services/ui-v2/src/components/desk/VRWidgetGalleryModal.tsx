/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState, type FormEvent } from "react";
import {
  getWidgetMeta,
  MAX_FULL_WIDGET_SLOTS,
  MAX_WIDGET_INSTANCES,
  partitionWorkspaceWidgets,
  WIDGET_REGISTRY,
  type CustomAddonKind,
  type CustomWidgetDefinition,
  type DeskWidgetInstance,
  type DeskWidgetType,
  type VirtualWorkspaceId,
} from "./vrWidgets";

interface VRWidgetGalleryModalProps {
  open: boolean;
  activeWorkspaceName: string;
  activeWorkspaceId: VirtualWorkspaceId;
  widgets: DeskWidgetInstance[];
  customDefs: CustomWidgetDefinition[];
  maxFullSlots?: number;
  onChangeMaxFullSlots?: (limit: number) => void;
  onClose: () => void;
  onAddWidget: (type: DeskWidgetType, customDefId?: string) => void;
  onCreateCustomDef: (def: Omit<CustomWidgetDefinition, "id">, mountNow?: boolean) => void;
  onDeleteCustomDef: (id: string) => void;
  onRemoveWidget: (id: string) => void;
  onPromoteWidget?: (id: string) => void;
  onMinimizeWidget?: (id: string) => void;
  onClearWorkspaceWidgets: () => void;
}

type GalleryTab = "all" | "core" | "addon" | "custom" | "mounted";

const SLOT_LIMITS = [1, 2, 3, 4, 5, 6];

export function VRWidgetGalleryModal({
  open,
  activeWorkspaceName,
  activeWorkspaceId,
  widgets,
  customDefs,
  maxFullSlots = MAX_FULL_WIDGET_SLOTS,
  onChangeMaxFullSlots,
  onClose,
  onAddWidget,
  onCreateCustomDef,
  onDeleteCustomDef,
  onRemoveWidget,
  onPromoteWidget,
  onMinimizeWidget,
  onClearWorkspaceWidgets,
}: VRWidgetGalleryModalProps) {
  const [tab, setTab] = useState<GalleryTab>("all");
  const [customKind, setCustomKind] = useState<CustomAddonKind>("metric_card");
  const [customTitle, setCustomTitle] = useState("");
  const [customDesc, setCustomDesc] = useState("");
  const [customUnit, setCustomUnit] = useState("");
  const [customTarget, setCustomTarget] = useState("10");
  const [customEmbedUrl, setCustomEmbedUrl] = useState("");

  if (!open) return null;

  const atWidgetCap = widgets.length >= MAX_WIDGET_INSTANCES;
  const partitioned = partitionWorkspaceWidgets(widgets, activeWorkspaceId, maxFullSlots);
  const effectiveMaxFull = partitioned.maxFullSlots;
  const workspaceWidgets = [...partitioned.full, ...partitioned.minimal];
  const filteredRegistry = WIDGET_REGISTRY.filter((entry) => {
    if (tab === "core") return entry.group === "core";
    if (tab === "addon") return entry.group === "addon";
    return true;
  });

  const handleCreateCustom = (e: FormEvent) => {
    e.preventDefault();
    const cleanTitle = customTitle.trim();
    if (!cleanTitle) return;
    const parsedTarget = Number(customTarget);
    onCreateCustomDef(
      {
        kind: customKind,
        title: cleanTitle,
        description: customDesc.trim() || undefined,
        metricValue: 0,
        metricTarget: Number.isFinite(parsedTarget) && parsedTarget > 0 ? parsedTarget : undefined,
        metricUnit: customUnit.trim() || undefined,
        embedUrl: customKind === "embed_frame" ? customEmbedUrl.trim() || undefined : undefined,
      },
      true,
    );
    setCustomTitle("");
    setCustomDesc("");
    setCustomUnit("");
    setCustomEmbedUrl("");
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Thư viện Widget"
    >
      <div className="flex max-h-[85vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-200/15 bg-[#0b1220] text-slate-100 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200/10 px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-white">Thư viện Widget · {activeWorkspaceName}</h2>
            <p className="mt-0.5 text-[11px] text-slate-400">
              {`Đầy đủ: ${partitioned.full.length}/${effectiveMaxFull} · Minimal: ${partitioned.minimal.length} · Tổng: ${widgets.length}/${MAX_WIDGET_INSTANCES}`}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-200/15 px-2.5 py-1 text-xs text-slate-300 hover:bg-white/10 hover:text-white"
          >
            Đóng
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/10 px-5 py-2.5 text-xs">
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                { id: "all", label: "Tất cả", testId: "vr-widget-tab-all" },
                { id: "core", label: "Core", testId: "vr-widget-tab-core" },
                { id: "addon", label: "Add-on", testId: "vr-widget-tab-addon" },
                { id: "custom", label: "Tự tạo", testId: "vr-widget-tab-custom" },
                { id: "mounted", label: `Đang gắn (${workspaceWidgets.length})`, testId: "vr-widget-tab-mounted" },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                data-testid={item.testId}
                onClick={() => setTab(item.id)}
                className={`rounded-lg border px-2.5 py-1 font-medium transition ${
                  tab === item.id
                    ? "border-sky-400/55 bg-sky-500/20 text-sky-100"
                    : "border-slate-200/10 bg-white/[0.03] text-slate-300 hover:bg-white/[0.07]"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {onChangeMaxFullSlots && (
            <div className="flex items-center gap-1 text-[11px] text-slate-400">
              <span>Slot đầy đủ:</span>
              {SLOT_LIMITS.map((limit) => (
                <button
                  key={limit}
                  type="button"
                  data-testid={`vr-widget-slot-limit-${limit}`}
                  onClick={() => onChangeMaxFullSlots(limit)}
                  className={`rounded border px-1.5 py-0.5 font-mono ${
                    effectiveMaxFull === limit
                      ? "border-sky-400/60 bg-sky-500/25 text-sky-100"
                      : "border-slate-200/10 bg-white/[0.03] text-slate-300 hover:bg-white/[0.08]"
                  }`}
                >
                  {limit}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {(tab === "all" || tab === "core" || tab === "addon") && (
            <div className="grid gap-3 sm:grid-cols-2">
              {filteredRegistry.map((entry) => (
                <div
                  key={entry.type}
                  className="flex flex-col justify-between gap-2 rounded-xl border border-slate-200/10 bg-white/[0.03] p-3.5"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-white">{entry.title}</span>
                      <span className="rounded border border-slate-200/12 px-1.5 py-0.5 text-[10px] uppercase text-slate-400">
                        {entry.group}
                      </span>
                    </div>
                    <p className="mt-1 text-[11.5px] leading-relaxed text-slate-400">{entry.shortDesc}</p>
                  </div>
                  <button
                    type="button"
                    data-testid={`vr-widget-add-${entry.type}`}
                    disabled={atWidgetCap}
                    onClick={() => onAddWidget(entry.type)}
                    className="rounded-lg border border-sky-400/40 bg-sky-500/18 px-3 py-1.5 text-xs font-medium text-sky-100 hover:bg-sky-500/28 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    + Gắn vào không gian
                  </button>
                </div>
              ))}
            </div>
          )}

          {tab === "custom" && (
            <div className="flex flex-col gap-4">
              <form
                onSubmit={handleCreateCustom}
                className="flex flex-col gap-3 rounded-xl border border-slate-200/12 bg-white/[0.03] p-4 text-xs"
              >
                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="flex flex-col gap-1">
                    <span className="text-[11px] text-slate-300">Loại Add-on</span>
                    <select
                      value={customKind}
                      onChange={(e) => setCustomKind(e.target.value as CustomAddonKind)}
                      className="rounded-lg border border-slate-200/15 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
                    >
                      <option value="metric_card">Thẻ chỉ số (Metric)</option>
                      <option value="link_board">Bảng liên kết (Links)</option>
                      <option value="checklist_custom">Checklist tùy biến</option>
                      <option value="embed_frame">Khung nhúng (Embed)</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-[11px] text-slate-300">Tiêu đề widget</span>
                    <input
                      data-testid="vr-custom-widget-title"
                      value={customTitle}
                      onChange={(e) => setCustomTitle(e.target.value)}
                      placeholder="VD: PR hôm nay"
                      className="rounded-lg border border-slate-200/15 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
                    />
                  </label>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="flex flex-col gap-1">
                    <span className="text-[11px] text-slate-300">Mô tả ngắn</span>
                    <input
                      value={customDesc}
                      onChange={(e) => setCustomDesc(e.target.value)}
                      placeholder="Ghi chú chức năng widget…"
                      className="rounded-lg border border-slate-200/15 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
                    />
                  </label>
                  {customKind === "metric_card" ? (
                    <div className="grid grid-cols-2 gap-2">
                      <label className="flex flex-col gap-1">
                        <span className="text-[11px] text-slate-300">Mục tiêu</span>
                        <input
                          value={customTarget}
                          onChange={(e) => setCustomTarget(e.target.value)}
                          className="rounded-lg border border-slate-200/15 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
                        />
                      </label>
                      <label className="flex flex-col gap-1">
                        <span className="text-[11px] text-slate-300">Đơn vị</span>
                        <input
                          value={customUnit}
                          onChange={(e) => setCustomUnit(e.target.value)}
                          placeholder="PR"
                          className="rounded-lg border border-slate-200/15 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
                        />
                      </label>
                    </div>
                  ) : customKind === "embed_frame" ? (
                    <label className="flex flex-col gap-1">
                      <span className="text-[11px] text-slate-300">URL nhúng (https://)</span>
                      <input
                        value={customEmbedUrl}
                        onChange={(e) => setCustomEmbedUrl(e.target.value)}
                        placeholder="https://..."
                        className="rounded-lg border border-slate-200/15 bg-[#0f172a] px-2.5 py-1.5 text-slate-100 outline-none"
                      />
                    </label>
                  ) : null}
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    data-testid="vr-custom-widget-create"
                    disabled={!customTitle.trim() || atWidgetCap}
                    className="rounded-lg border border-sky-400/50 bg-sky-500/22 px-3.5 py-1.5 font-semibold text-white hover:bg-sky-500/32 disabled:opacity-45"
                  >
                    Tạo &amp; Gắn ngay
                  </button>
                </div>
              </form>

              {customDefs.length > 0 && (
                <div className="flex flex-col gap-2">
                  <h3 className="text-xs font-semibold text-slate-300">Widget tùy biến đã lưu</h3>
                  {customDefs.map((def) => (
                    <div
                      key={def.id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-slate-200/10 bg-white/[0.03] px-3.5 py-2.5 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-medium text-white">{def.title}</div>
                        <div className="text-[11px] text-slate-400">{def.kind}</div>
                      </div>
                      <div className="flex shrink-0 gap-1.5">
                        <button
                          type="button"
                          disabled={atWidgetCap}
                          onClick={() => onAddWidget("custom_addon", def.id)}
                          className="rounded border border-sky-400/40 bg-sky-500/18 px-2.5 py-1 text-[11px] text-sky-100 disabled:opacity-45"
                        >
                          Gắn
                        </button>
                        <button
                          type="button"
                          onClick={() => onDeleteCustomDef(def.id)}
                          className="rounded border border-rose-400/35 bg-rose-500/15 px-2.5 py-1 text-[11px] text-rose-100"
                        >
                          Xóa mẫu
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === "mounted" && (
            <div className="flex flex-col gap-2.5">
              {workspaceWidgets.length === 0 ? (
                <div className="rounded-xl border border-slate-200/10 bg-white/[0.02] p-6 text-center text-xs text-slate-400">
                  Chưa có widget nào trên không gian này.
                </div>
              ) : (
                <>
                  {workspaceWidgets.map((w) => {
                    const customDef = w.customDefId ? customDefs.find((d) => d.id === w.customDefId) : undefined;
                    const meta = getWidgetMeta(w.type, customDef);
                    const isFull = partitioned.fullIds.has(w.id);
                    return (
                      <div
                        key={w.id}
                        className="flex items-center justify-between gap-3 rounded-xl border border-slate-200/10 bg-white/[0.03] px-3.5 py-2.5 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium text-white">{meta.title}</div>
                          <div className="text-[11px] text-slate-400">{isFull ? "Đầy đủ" : "Minimal"}</div>
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {isFull && onMinimizeWidget && (
                            <button
                              type="button"
                              onClick={() => onMinimizeWidget(w.id)}
                              className="rounded border border-slate-200/15 bg-white/[0.04] px-2.5 py-1 text-[11px] text-slate-200 hover:bg-white/10"
                            >
                              Thu gọn
                            </button>
                          )}
                          {!isFull && onPromoteWidget && (
                            <button
                              type="button"
                              onClick={() => onPromoteWidget(w.id)}
                              className="rounded border border-sky-400/40 bg-sky-500/18 px-2.5 py-1 text-[11px] text-sky-100 hover:bg-sky-500/28"
                            >
                              Mở đầy đủ
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => onRemoveWidget(w.id)}
                            className="rounded border border-rose-400/35 bg-rose-500/15 px-2.5 py-1 text-[11px] text-rose-100 hover:bg-rose-500/25"
                          >
                            Gỡ
                          </button>
                        </div>
                      </div>
                    );
                  })}
                  <div className="flex justify-end pt-2">
                    <button
                      type="button"
                      onClick={onClearWorkspaceWidgets}
                      className="rounded-lg border border-rose-400/35 bg-rose-500/12 px-3 py-1.5 text-xs text-rose-100 hover:bg-rose-500/22"
                    >
                      Xóa toàn bộ widget trên không gian này
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
