/**
 * Tab "Cấu hình" — vỏ sub-tab (spec kb-doc-faq-lifecycle v2 R-48 thứ tự, T-23): Danh mục ·
 * Phạm vi · Chuỗi duyệt · Mã lý do huỷ · Ngưỡng cảnh báo AI · SLA & lịch job. Sub-tab Kill
 * switch (R-41, nhóm S9-I) do trang gắn vào đầu danh sách qua `leading` (S10).
 *
 * Danh sách sub-tab là DỮ LIỆU (`CONFIG_SECTIONS`: id → nhãn → panel), không phải chuỗi `if`.
 * Id tiếng Anh kebab-case (đi trên `?section=` do S10 nối — rules §13.1); nhãn tiếng Việt.
 * Controlled (`section` + `onSectionChange`) khi trang giữ sub-tab trên URL, tự giữ khi không.
 *
 * Mọi panel tự đọc quyền: không có `kb.config` ⇒ ghi chú "chỉ đọc", ô khoá / ẩn nút ghi (R-26,
 * R-27, R-48). ADR-0097: không có quản lý thành viên phòng ban — quyền đến từ SSO / Keycloak.
 */
import { useState, type ComponentType } from "react";
import { CONFIG_SECTION_LABELS, type ConfigSectionId } from "@/lib/kbQualityLabels";
import { cn } from "@/lib/format";
import { ApprovalStagesTab } from "@/components/kb/ApprovalStagesTab";
import { CancelReasonSection } from "@/components/kb/CancelReasonSection";
import { CategoriesTab } from "@/components/kb/CategoriesTab";
import { LifecycleSettingSection } from "@/components/kb/LifecycleSettingSection";
import { ScopesTab } from "@/components/kb/ScopesTab";
import { ThresholdSection } from "@/components/kb/ThresholdSection";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  tabs: { id: "kb.lifecycle-config-tab.tabs", defaultMessage: "Mục cấu hình", description: "aria-label" },
});

export interface ConfigSectionEntry {
  id: string;
  label: string;
  Panel: ComponentType;
}

/** Sáu sub-tab của S9-J, đúng thứ tự R-48 (sau Kill switch). */
export const CONFIG_SECTIONS: readonly ConfigSectionEntry[] = (
  [
    ["categories", CategoriesTab],
    ["scopes", ScopesTab],
    ["approval-chain", ApprovalStagesTab],
    ["cancel-reasons", CancelReasonSection],
    ["thresholds", ThresholdSection],
    ["sla-schedule", LifecycleSettingSection],
  ] as const satisfies readonly (readonly [ConfigSectionId, ComponentType])[]
// `label` là getter: bảng này dựng MỘT lần lúc nạp module, đọc `CONFIG_SECTION_LABELS[id]` ngay ở đó
// sẽ chốt chữ theo ngôn ngữ lúc nạp (#1670). Getter dịch lại mỗi lần render.
).map(([id, Panel]) => ({ id, get label() { return CONFIG_SECTION_LABELS[id]; }, Panel }));

export function LifecycleConfigTab({ section, onSectionChange, leading = [] }: {
  /** Sub-tab đang mở (id lạ / thiếu ⇒ sub-tab đầu). */
  section?: string | null;
  onSectionChange?: (id: string) => void;
  /** Sub-tab gắn trước sáu sub-tab của màn này (Kill switch — R-48). */
  leading?: readonly ConfigSectionEntry[];
} = {}) {
  const all = [...leading, ...CONFIG_SECTIONS];
  const [own, setOwn] = useState<string>(all[0].id);
  const wanted = section ?? own;
  const active = all.find((s) => s.id === wanted) ?? all[0];
  const select = (id: string) => (onSectionChange ? onSectionChange(id) : setOwn(id));
  const Panel = active.Panel;

  return (
    <div className="flex flex-col gap-4">
      <div role="tablist" aria-label={t(MSG.tabs)} className="flex flex-wrap gap-1">
        {all.map((s) => (
          <button
            key={s.id} type="button" role="tab" id={`kb-config-tab-${s.id}`}
            aria-selected={active.id === s.id} aria-controls={`kb-config-panel-${s.id}`}
            onClick={() => select(s.id)}
            className={cn(
              "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              active.id === s.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink",
            )}
          >
            {s.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`kb-config-panel-${active.id}`} aria-labelledby={`kb-config-tab-${active.id}`}>
        <Panel />
      </div>
    </div>
  );
}
