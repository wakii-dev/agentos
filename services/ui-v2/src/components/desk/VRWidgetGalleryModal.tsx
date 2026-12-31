/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState, type FormEvent } from "react";
import {
  getWidgetMeta,
  MAX_CUSTOM_WIDGET_DEFS,
  MAX_FULL_WIDGET_SLOTS,
  MAX_WIDGET_INSTANCES,
  partitionWorkspaceWidgets,
  sanitizeSafeHttpUrl,
  WIDGET_REGISTRY,
  type CustomAddonKind,
  type CustomWidgetDefinition,
  type DeskWidgetInstance,
  type DeskWidgetType,
  type WidgetRegistryEntry,
} from "./vrWidgets";
import type { VirtualWorkspaceId } from "./vrMultiScreen";

type GalleryFilter = "all" | "core" | "addon" | "custom" | "mounted";

interface VRWidgetGalleryModalProps {
  open: boolean;
  activeWorkspaceName: string;
  activeWorkspaceId: VirtualWorkspaceId;
  widgets: DeskWidgetInstance[];
  customDefs: CustomWidgetDefinition[];
  maxFullSlots?: number;
  onChangeMaxFullSlots?: (slots: number) => void;
  onClose: () => void;
  onAddWidget: (type: DeskWidgetType, customDef?: CustomWidgetDefinition) => void;
  onCreateCustomDef: (def: CustomWidgetDefinition, mountNow: boolean) => void;
  onDeleteCustomDef: (defId: string) => void;
  onRemoveWidget: (id: string) => void;
  onPromoteWidget?: (id: string) => void;
  onMinimizeWidget?: (id: string) => void;
  onClearWorkspaceWidgets: () => void;
}

export function VRWidgetGalleryModal({
  open,
  activeWorkspaceName,
  activeWorkspaceId,
  widgets,
  customDefs,
  maxFullSlots: maxFullSlotsProp = MAX_FULL_WIDGET_SLOTS,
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
  const [filter, setFilter] = useState<GalleryFilter>("all");
  const [kind, setKind] = useState<CustomAddonKind>("metric_card");
  const [title, setTitle] = useState("");
  const [metricTarget, setMetricTarget] = useState("10");
  const [metricUnit, setMetricUnit] = useState("việc");
  const [linksRaw, setLinksRaw] = useState("");
  const [embedUrl, setEmbedUrl] = useState("");
  const [checklistRaw, setChecklistRaw] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  if (!open) return null;

  const { full: fullHere, minimal: minimalHere, fullIds, maxFullSlots } = partitionWorkspaceWidgets(
    widgets,
    activeWorkspaceId,
    maxFullSlotsProp,
  );
  const mountedHere = [...fullHere, ...minimalHere];
  const ownedHereCount = widgets.filter((w) => w.workspaceId === activeWorkspaceId).length;
  const atWidgetLimit = widgets.length >= MAX_WIDGET_INSTANCES;
  const atCustomLimit = customDefs.length >= MAX_CUSTOM_WIDGET_DEFS;
  const countByType = new Map<DeskWidgetType, number>();
  for (const w of mountedHere) {
    countByType.set(w.type, (countByType.get(w.type) ?? 0) + 1);
  }

  const catalogItems = WIDGET_REGISTRY.filter((entry: WidgetRegistryEntry) => {
    if (filter === "core") return entry.group === "core";
    if (filter === "addon") return entry.group === "addon";
    return true;
  });

  const handleCreateCustom = (e: FormEvent) => {
    e.preventDefault();
    if (atCustomLimit) {
      setFormError(`Đã đạt giới hạn ${MAX_CUSTOM_WIDGET_DEFS} widget tự tạo.`);
      return;
    }
    const cleanTitle = title.trim();
    if (!cleanTitle) {
      setFormError("Vui lòng nhập tên widget.");
      return;
    }

    const def: CustomWidgetDefinition = {
      id: `cdef_${Date.now()}_${Math.floor(Math.random() * 999)}`,
      kind,
      title: cleanTitle.slice(0, 40),
    };

    if (kind === "metric_card") {
      const targetNum = Number(metricTarget);
      def.metricValue = 0;
      def.metricTarget = Number.isFinite(targetNum) && targetNum > 0 ? targetNum : undefined;
      def.metricUnit = metricUnit.trim().slice(0, 16) || undefined;
    } else if (kind === "link_board") {
      const parsed = linksRaw
        .split("\n")
        .map((line, idx) => {
          const parts = line.split("|").map((p) => p.trim());
          const url = sanitizeSafeHttpUrl(parts.length > 1 ? parts[1] : parts[0]);
          if (!url) return null;
          return { id: `lnk_${Date.now()}_${idx}`, label: (parts[0] || url).slice(0, 40), url };
        })
        .filter((x): x is NonNullable<typeof x> => Boolean(x));
      if (parsed.length === 0) {
        setFormError("Nhập ít nhất 1 link hợp lệ (định dạng: Tên | https://...).");
        return;
      }
      def.links = parsed;
    } else if (kind === "embed_frame") {
      const safe = sanitizeSafeHttpUrl(embedUrl);
      if (!safe) {
        setFormError("URL nhúng phải bắt đầu bằng https:// hoặc http://.");
        return;
      }
      def.embedUrl = safe;
    } else if (kind === "checklist_custom") {
      def.items = checklistRaw
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 30)
        .map((text, idx) => ({ id: `ci_${Date.now()}_${idx}`, text: text.slice(0, 120), done: false }));
    }

    setFormError(null);
    onCreateCustomDef(def, true);
    setTitle("");
    setLinksRaw("");
    setEmbedUrl("");
    setChecklistRaw("");
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#040812]/72 p-4"
      onPointerDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      data-testid="vr-widget-gallery-modal"
    >
      <div className="flex max-h-[84vh] w-full max-w-[660px] flex-col overflow-hidden rounded-2xl border border-slate-200/18 bg-[#0b1222] shadow-2xl">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200/12 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Kho Widget & Add-ons tùy chỉnh</h2>
            <p className="text-[11px] tabular-nums text-slate-400">
              {`Không gian "${activeWorkspaceName}" · Đầy đủ: ${fullHere.length}/${maxFullSlots} · Minimal: ${minimalHere.length} · `}
              <span className={atWidgetLimit ? "text-rose-300" : widgets.length >= MAX_WIDGET_INSTANCES - 4 ? "text-amber-300" : ""}>
                {`Tổng: ${widgets.length}/${MAX_WIDGET_INSTANCES}`}
              </span>
              {" · Alt+W"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng kho widget"
            className="rounded-md px-2 py-1 text-base text-slate-400 hover:bg-white/10 hover:text-white"
          >
            ×
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/10 px-4 py-2">
          <div className="flex flex-wrap items-center gap-1">
            {(
              [
                { id: "all", label: "Tất cả" },
                { id: "core", label: "Core" },
                { id: "addon", label: "Add-ons" },
                { id: "custom", label: `Tạo riêng (${customDefs.length})` },
                { id: "mounted", label: `Đang gắn (${mountedHere.length})` },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilter(tab.id)}
                data-testid={`vr-widget-tab-${tab.id}`}
                className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium ${
                  filter === tab.id
                    ? "border-sky-400/50 bg-sky-500/20 text-white"
                    : "border-transparent text-slate-300 hover:bg-white/8 hover:text-white"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {onChangeMaxFullSlots && (
              <div className="flex items-center gap-1 rounded-lg border border-white/10 bg-white/[0.03] px-1.5 py-0.5 text-[10.5px] text-slate-300">
                <span>Slot:</span>
                {[2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => onChangeMaxFullSlots(n)}
                    data-testid={`vr-widget-slot-limit-${n}`}
                    className={`rounded px-1.5 py-0.5 font-mono text-[10.5px] tabular-nums ${
                      maxFullSlots === n
                        ? "bg-sky-500/25 font-semibold text-sky-100"
                        : "text-slate-400 hover:bg-white/10 hover:text-white"
                    }`}
                  >
                    {n}
                  </button>
                ))}
              </div>
            )}
            {ownedHereCount > 0 && (
              <button
                type="button"
                onClick={onClearWorkspaceWidgets}
                title={`Chỉ gỡ ${ownedHereCount} widget thuộc "${activeWorkspaceName}" (giữ nguyên widget ghim từ không gian khác)`}
                className="rounded-lg border border-rose-400/30 bg-rose-500/10 px-2.5 py-1 text-[11px] text-rose-200 hover:bg-rose-500/20"
              >
                {`Gỡ ${ownedHereCount} widget`}
              </button>
            )}
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {filter === "custom" ? (
            <div className="flex flex-col gap-4">
              <form
                onSubmit={handleCreateCustom}
                className="flex flex-col gap-2.5 rounded-xl border border-slate-200/12 bg-white/[0.03] p-3.5 text-xs"
                data-testid="vr-custom-widget-form"
              >
                <div className="text-[12px] font-semibold text-slate-100">Tạo Widget Add-on riêng</div>
                <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                  {(
                    [
                      { id: "metric_card", label: "Chỉ số đếm" },
                      { id: "link_board", label: "Bảng lối tắt" },
                      { id: "embed_frame", label: "Nhúng web" },
                      { id: "checklist_custom", label: "Checklist riêng" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => {
                        setKind(opt.id);
                        setFormError(null);
                      }}
                      className={`rounded-lg border px-2 py-1.5 text-[11px] font-medium ${
                        kind === opt.id
                          ? "border-emerald-400/50 bg-emerald-500/18 text-white"
                          : "border-white/10 bg-white/[0.02] text-slate-300 hover:bg-white/10"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Tên widget (ví dụ: PR hôm nay, Dashboard Grafana…)"
                  className="rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                  data-testid="vr-custom-widget-title"
                />

                {kind === "metric_card" && (
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="number"
                      min={1}
                      value={metricTarget}
                      onChange={(e) => setMetricTarget(e.target.value)}
                      placeholder="Mục tiêu (tùy chọn)"
                      className="rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                    />
                    <input
                      value={metricUnit}
                      onChange={(e) => setMetricUnit(e.target.value)}
                      placeholder="Đơn vị (việc, PR, ticket…)"
                      className="rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                    />
                  </div>
                )}

                {kind === "link_board" && (
                  <textarea
                    rows={3}
                    value={linksRaw}
                    onChange={(e) => setLinksRaw(e.target.value)}
                    placeholder={"Mỗi dòng 1 lối tắt:\nJira | https://jira.example.com\nDocs | https://docs.example.com"}
                    className="resize-none rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                  />
                )}

                {kind === "embed_frame" && (
                  <input
                    value={embedUrl}
                    onChange={(e) => setEmbedUrl(e.target.value)}
                    placeholder="https://dashboard.example.com/..."
                    className="rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                  />
                )}

                {kind === "checklist_custom" && (
                  <textarea
                    rows={3}
                    value={checklistRaw}
                    onChange={(e) => setChecklistRaw(e.target.value)}
                    placeholder={"Mỗi dòng 1 đầu việc:\nKiểm tra CI\nXác nhận rollback"}
                    className="resize-none rounded-lg border border-slate-200/12 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 outline-none"
                  />
                )}

                {formError && <p className="text-[11px] text-rose-300">{formError}</p>}

                <button
                  type="submit"
                  data-testid="vr-custom-widget-create"
                  className="rounded-lg border border-emerald-400/50 bg-emerald-500/20 py-1.5 text-[11.5px] font-semibold text-white hover:bg-emerald-500/30"
                >
                  + Tạo & gắn ngay lên bàn
                </button>
              </form>

              {customDefs.length > 0 && (
                <div className="flex flex-col gap-2">
                  <div className="text-[11px] font-semibold text-slate-300">Widget riêng đã lưu</div>
                  {customDefs.map((def) => (
                    <div
                      key={def.id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="truncate font-semibold text-slate-100">{def.title}</div>
                        <div className="text-[10px] text-slate-400">{def.kind}</div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        <button
                          type="button"
                          disabled={atWidgetLimit}
                          title={atWidgetLimit ? `Đã đạt trần ${MAX_WIDGET_INSTANCES} widget` : undefined}
                          onClick={() => onAddWidget("custom_addon", def)}
                          className="rounded-lg border border-sky-400/45 bg-sky-500/18 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-sky-500/30 disabled:cursor-not-allowed disabled:opacity-45"
                        >
                          + Gắn
                        </button>
                        <button
                          type="button"
                          onClick={() => onDeleteCustomDef(def.id)}
                          className="rounded-lg border border-rose-400/30 px-2 py-1 text-[11px] text-rose-200 hover:bg-rose-500/18"
                        >
                          Xóa
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : filter === "mounted" ? (
            mountedHere.length === 0 ? (
              <div className="rounded-xl border border-white/10 bg-white/[0.03] p-6 text-center text-xs text-slate-400">
                Chưa có widget nào được gắn ở không gian này.
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {mountedHere.map((w) => {
                  const def = w.customDefId ? customDefs.find((d) => d.id === w.customDefId) : null;
                  const meta = getWidgetMeta(w.type, def);
                  const isFull = fullIds.has(w.id);
                  return (
                    <div
                      key={w.id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-white/10 bg-white/[0.035] px-3 py-2 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5 font-semibold text-slate-100">
                          <span>{meta.title}</span>
                          <span
                            className={`rounded px-1.5 py-px text-[9px] font-semibold uppercase ${
                              isFull ? "bg-sky-500/22 text-sky-200" : "bg-slate-500/25 text-slate-300"
                            }`}
                          >
                            {isFull ? "Đầy đủ" : "Minimal"}
                          </span>
                          <span className="rounded bg-white/10 px-1.5 py-px text-[9px] uppercase text-slate-300">
                            {meta.group}
                          </span>
                          {w.pinnedAcrossWorkspaces && (
                            <span className="rounded bg-emerald-500/20 px-1.5 py-px text-[9px] text-emerald-200">
                              {w.workspaceId === activeWorkspaceId ? "Ghim" : `Ghim từ ${w.workspaceId}`}
                            </span>
                          )}
                        </div>
                        <div className="font-mono text-[10px] text-slate-400">
                          {`${w.width}×${w.height} · (${w.x}, ${w.y})`}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {isFull
                          ? onMinimizeWidget && (
                              <button
                                type="button"
                                onClick={() => onMinimizeWidget(w.id)}
                                className="rounded-lg border border-slate-300/25 bg-white/[0.06] px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:bg-white/14"
                              >
                                Thu gọn
                              </button>
                            )
                          : onPromoteWidget && (
                              <button
                                type="button"
                                onClick={() => onPromoteWidget(w.id)}
                                className="rounded-lg border border-sky-400/40 bg-sky-500/18 px-2.5 py-1 text-[11px] font-medium text-sky-100 hover:bg-sky-500/30"
                              >
                                Mở đầy đủ
                              </button>
                            )}
                        <button
                          type="button"
                          onClick={() => onRemoveWidget(w.id)}
                          className="rounded-lg border border-rose-400/35 bg-rose-500/12 px-2.5 py-1 text-[11px] font-medium text-rose-100 hover:bg-rose-500/24"
                        >
                          Gỡ
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )
          ) : (
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {catalogItems.map((entry: WidgetRegistryEntry) => {
                const activeCount = countByType.get(entry.type) ?? 0;
                return (
                  <div
                    key={entry.type}
                    className="flex flex-col justify-between gap-2.5 rounded-xl border border-slate-200/12 bg-white/[0.035] p-3"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[12.5px] font-semibold text-slate-100">{entry.title}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[9.5px] font-semibold uppercase ${
                            entry.group === "core"
                              ? "bg-sky-500/20 text-sky-200"
                              : "bg-emerald-500/18 text-emerald-200"
                          }`}
                        >
                          {entry.group === "core" ? "Core" : "Add-on"}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{entry.shortDesc}</p>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] text-slate-500">
                        {activeCount > 0 ? `Đang gắn: ${activeCount}` : `${entry.defaultWidth}×${entry.defaultHeight}`}
                      </span>
                      <button
                        type="button"
                        disabled={atWidgetLimit}
                        title={atWidgetLimit ? `Đã đạt trần ${MAX_WIDGET_INSTANCES} widget` : undefined}
                        onClick={() => onAddWidget(entry.type)}
                        data-testid={`vr-widget-add-${entry.type}`}
                        className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-3 py-1 text-[11px] font-semibold text-white hover:bg-sky-500/32 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        {atWidgetLimit ? "Đã đầy" : "+ Gắn"}
                      </button>
                    </div>
                  </div>
                );
              })}
              {filter === "addon" &&
                customDefs.map((def) => (
                  <div
                    key={def.id}
                    className="flex flex-col justify-between gap-2.5 rounded-xl border border-emerald-400/25 bg-emerald-500/[0.06] p-3"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-[12.5px] font-semibold text-slate-100">{def.title}</span>
                        <span className="rounded bg-emerald-500/22 px-1.5 py-0.5 text-[9.5px] font-semibold uppercase text-emerald-200">
                          Riêng
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-400">{`Custom Add-on · ${def.kind}`}</p>
                    </div>
                    <div className="flex justify-end">
                      <button
                        type="button"
                        disabled={atWidgetLimit}
                        title={atWidgetLimit ? `Đã đạt trần ${MAX_WIDGET_INSTANCES} widget` : undefined}
                        onClick={() => onAddWidget("custom_addon", def)}
                        className="rounded-lg border border-emerald-400/45 bg-emerald-500/22 px-3 py-1 text-[11px] font-semibold text-white hover:bg-emerald-500/34 disabled:cursor-not-allowed disabled:opacity-45"
                      >
                        {atWidgetLimit ? "Đã đầy" : "+ Gắn"}
                      </button>
                    </div>
                  </div>
                ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
