/**
 * Phần "Sửa trước khi duyệt" của hộp duyệt (spec access-request-chat-self-service R-10).
 *
 * Chỉ các ô bước duyệt khai `editable_inputs` (dữ liệu của quy trình — FE không biết tên ô
 * nào). Ô điền sẵn giá trị của lượt chạy; ô có lựa chọn từ server dùng ô chọn có tìm; giá
 * trị ngoài danh sách đề xuất được gắn cờ, KHÔNG chặn (R-11); ô chọn có tìm nhận cả chữ đã gõ
 * ("Dùng giá trị đã gõ", T-22). Server kiểm lại mọi giá trị
 * theo hợp đồng đầu vào và trả lỗi theo ô (`fieldErrors`).
 */
import { useId, useState } from "react";
import { defineMessages, t, tNode } from "@/lib/i18n";
import { Badge, RequiredMark, TextInput } from "@/components/ui";
import { ApprovalOptionPicker } from "@/components/approvals/ApprovalOptionPicker";
import {
  OFF_SUGGESTED_LABEL, currentValue, displayValue, isOffSuggested, labelOf, multiItems,
  type ApprovalAmendments, type ApprovalEditableField, type ApprovalOption,
} from "@/lib/approvalAmendments";

const MSG = defineMessages({
  leaveEmpty: { id: "work.approvals.amend.leave-empty", defaultMessage: "— Để trống —", description: "Lựa chọn để trống trong ô chọn không bắt buộc" },
  value: { id: "work.approvals.amend.value", defaultMessage: "Giá trị: <b>{value}</b>", description: "Giá trị hiện tại của ô sửa; {value} in đậm qua thẻ <b>" },
  noValue: { id: "work.approvals.amend.no-value", defaultMessage: "Chưa có giá trị", description: "Ô sửa chưa có giá trị" },
  changed: { id: "work.approvals.amend.changed", defaultMessage: "· Đã sửa (trước: {before})", description: "Ô đã đổi so với giá trị của ca làm; {before} = giá trị cũ" },
  empty: { id: "work.approvals.amend.empty", defaultMessage: "trống", description: "Giá trị cũ rỗng (chèn vào câu Đã sửa)" },
  suggested: { id: "work.approvals.amend.suggested", defaultMessage: "Đề xuất: {list}", description: "Danh sách giá trị quy trình đề xuất; {list} = các giá trị cách nhau dấu phẩy" },
  prefilled: { id: "work.approvals.amend.prefilled", defaultMessage: "· Điền sẵn theo đề xuất", description: "Ô được điền sẵn đề xuất duy nhất của quy trình, người duyệt chưa đổi (spec approval-card-prefill R-5)" },
  section: { id: "work.approvals.amend.section", defaultMessage: "Sửa trước khi duyệt", description: "Tiêu đề / aria-label khối sửa ô trước khi duyệt" },
  remove: { id: "work.approvals.amend.remove", defaultMessage: "Bỏ {value}", description: "aria-label nút bỏ một giá trị của ô nhiều giá trị; {value} = giá trị" },
  multiHint: { id: "work.approvals.amend.multi-hint", defaultMessage: "Chọn được nhiều giá trị — chọn thêm ở ô tìm, bấm × để bỏ.", description: "Gợi ý ô nhiều giá trị trên phiếu duyệt" },
  multiTickHint: { id: "work.approvals.amend.multi-tick-hint", defaultMessage: "Chọn được nhiều giá trị — tick để chọn, bỏ tick để bỏ.", description: "Gợi ý ô nhiều giá trị có danh sách cố định (ô tick) trên phiếu duyệt" },
  sectionHint: {
    id: "work.approvals.amend.section-hint",
    defaultMessage: "Chỉ các ô quy trình cho phép sửa. Giá trị mới được kiểm lại trước khi chạy tiếp và ghi vết (ai, lúc nào, cũ → mới).",
    description: "Giải thích khối sửa trước khi duyệt",
  },
});

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

function AmendField({ approvalId, field, value, edits, error, disabled, onChange, onTermChange }: {
  approvalId: string;
  field: ApprovalEditableField;
  value: string;
  /** Các ô đã sửa trên phiếu (chưa lưu) — gửi kèm khi nạp lựa chọn (#1831). */
  edits?: ApprovalAmendments;
  error?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
  onTermChange?: (term: string) => void;
}) {
  const id = `amend-${useId()}`;
  const before = currentValue(field);
  const changed = value.trim() !== before.trim();
  // giá trị chọn từ ô chọn: ngoài / trong các đề xuất server trả (gồm `suggested_from`, R-11)
  const [picked, setPicked] = useState<{ value: string; off: boolean; suggested: boolean } | null>(null);
  // tên của mã: `labels` server trả (giá trị lượt chạy + đề xuất) và tên của các lựa chọn vừa bấm
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const names = { ...field.labels, ...chosen };
  const remember = (option: ApprovalOption) => {
    if (option.label !== option.value) setChosen((prev) => ({ ...prev, [option.value]: option.label }));
  };
  const off = isOffSuggested(field, value) || (picked?.value === value && picked.off);
  const suggestedHere = (field.suggested ?? []).includes(value.trim()) || (picked?.value === value && picked.suggested);
  const singlePicker = Boolean(field.has_options) && !field.multiple;
  const hintId = `${id}-hint`;

  let control;
  const items = field.multiple ? multiItems(value) : [];
  // #2529: ô nhiều giá trị có danh sách cố định (`values`) và không có nguồn tra cứu ⇒ mỗi giá trị một ô tick
  const fixedList = Boolean(field.multiple && !field.has_options && field.values?.length);
  const fixedValues = fixedList ? (field.values ?? []) : [];
  // chip chỉ còn cho giá trị nằm ngoài danh sách cố định (để vẫn bỏ được)
  const chips = fixedList ? items.filter((item) => !fixedValues.includes(item)) : items;
  if (field.multiple) {
    // R-26: mỗi giá trị một chip; ô chọn có tìm THÊM giá trị, × bỏ từng giá trị.
    control = (
      <div className="flex flex-col gap-2">
        {chips.length > 0 && (
          <ul className="flex flex-wrap gap-2" aria-label={field.label}>
            {chips.map((item) => (
              <li key={item} className="flex items-center gap-1 rounded-full border border-line bg-card-2 px-3 py-1 text-sm text-ink">
                <span data-i18n="user-content">
                  {labelOf(names, item) ? <b>{labelOf(names, item)}</b> : item}
                  {labelOf(names, item) && <span className="ml-1.5 text-xs text-muted">{item}</span>}
                </span>
                <button type="button" disabled={disabled} aria-label={t(MSG.remove, { value: displayValue(names, item) })}
                  className="rounded-full px-1 text-muted hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  onClick={() => onChange(items.filter((x) => x !== item).join("\n"))}>×</button>
              </li>
            ))}
          </ul>
        )}
        {field.has_options ? (
          <ApprovalOptionPicker approvalId={approvalId} inputName={field.name} inputId={id} value=""
            mode="add" selectedValues={items}
            values={edits} disabled={disabled} describedBy={hintId} invalid={Boolean(error)}
            onPick={(option) => {
              remember(option);
              onChange(multiItems([...items, option.value].join("\n")).join("\n"));
            }}
            onTermChange={onTermChange} />
        ) : fixedList ? (
          <div id={id} role="group" aria-labelledby={`${id}-label`} aria-describedby={hintId} className="flex flex-wrap gap-x-4 gap-y-2">
            {fixedValues.map((v) => (
              <label key={v} className="flex items-center gap-2 text-sm text-ink">
                <input type="checkbox" value={v} checked={items.includes(v)} disabled={disabled}
                  className="accent-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  onChange={(e) => onChange([...chips, ...fixedValues.filter((x) => (x === v ? e.target.checked : items.includes(x)))].join("\n"))} />
                <span data-i18n="user-content">{v}</span>
              </label>
            ))}
          </div>
        ) : (
          <TextInput id={id} defaultValue="" disabled={disabled} aria-describedby={hintId} placeholder={t(MSG.multiHint)}
            onKeyDown={(e) => {
              const v = e.currentTarget.value.trim();
              if (e.key === "Enter" && v) { e.preventDefault(); onChange([...items, v].join("\n")); e.currentTarget.value = ""; }
            }} />
        )}
      </div>
    );
  } else if (field.has_options) {
    control = (
      <ApprovalOptionPicker approvalId={approvalId} inputName={field.name} inputId={id} value={value}
        valueLabel={labelOf(names, value)} tag={off ? "off" : suggestedHere ? "suggested" : null}
        values={edits} disabled={disabled} describedBy={hintId} invalid={Boolean(error)}
        onPick={(option) => {
          remember(option);
          setPicked({ value: option.value, off: option.suggested === false, suggested: option.suggested === true });
          onChange(option.value);
        }} onTermChange={onTermChange} />
    );
  } else if (field.values?.length) {
    control = (
      <select id={id} className={SELECT_CLS} value={value} disabled={disabled} aria-describedby={hintId}
        onChange={(e) => onChange(e.target.value)}>
        {!field.required && <option value="">{t(MSG.leaveEmpty)}</option>}
        {field.values.map((v) => <option key={v} value={v}>{v}</option>)}
      </select>
    );
  } else {
    control = (
      <TextInput id={id} value={value} disabled={disabled} aria-describedby={hintId}
        maxLength={field.max_length ?? undefined} aria-invalid={error ? true : undefined}
        onChange={(e) => onChange(e.target.value)} />
    );
  }

  return (
    <div className="flex flex-col gap-1.5" data-amend-field={field.name}>
      <label id={`${id}-label`} htmlFor={fixedList ? undefined : id} className="text-sm font-medium text-ink" data-i18n="user-content">
        {field.label}
        {field.required && <RequiredMark />}
      </label>
      {control}
      <div id={hintId} className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <span>
          {value
            ? tNode(MSG.value, {
                value: field.multiple ? items.map((v) => displayValue(names, v)).join(", ") : displayValue(names, value),
                b: (chunks) => <strong className="font-medium text-ink" data-i18n="user-content">{chunks}</strong>,
              })
            : t(MSG.noValue)}
        </span>
        {field.prefilled && !changed && <span>{t(MSG.prefilled)}</span>}
        {changed && <span>{t(MSG.changed, { before: (field.multiple ? multiItems(before).map((v) => displayValue(field.labels, v)).join(", ") : displayValue(field.labels, before)) || t(MSG.empty) })}</span>}
        {field.multiple && <span>{t(fixedList ? MSG.multiTickHint : MSG.multiHint)}</span>}
        {off && !singlePicker && <Badge className="bg-status-warn-bg text-status-warn">{t(OFF_SUGGESTED_LABEL)}</Badge>}
      </div>
      {field.suggested && field.suggested.length > 0 && (
        <p className="text-xs text-muted">{t(MSG.suggested, { list: field.suggested.map((v) => displayValue(field.labels, v)).join(", ") })}</p>
      )}
      {field.note && <p className="text-xs text-muted" data-i18n="user-content">{field.note}</p>}
      {error && <p className="text-xs text-status-err" role="alert">{error}</p>}
    </div>
  );
}

export function ApprovalAmendFields({
  approvalId, fields, edits, fieldErrors, disabled, onChange, onTermChange,
}: {
  approvalId: string;
  fields: ApprovalEditableField[];
  edits: ApprovalAmendments;
  fieldErrors?: Record<string, string>;
  disabled?: boolean;
  onChange: (name: string, value: string) => void;
  /** Chữ đang gõ (chưa chọn) trong ô chọn có tìm của từng ô (T-22). */
  onTermChange?: (name: string, term: string) => void;
}) {
  if (fields.length === 0) return null;
  const render = (field: ApprovalEditableField) => (
    <AmendField key={field.name} approvalId={approvalId} field={field}
      value={edits[field.name] ?? currentValue(field)} edits={edits} error={fieldErrors?.[field.name]}
      disabled={disabled} onChange={(v) => onChange(field.name, v)}
      onTermChange={(term) => onTermChange?.(field.name, term)} />
  );
  return (
    <section className="flex flex-col gap-3 border-t border-line pt-4" aria-label={t(MSG.section)}>
      <div>
        <h3 className="text-sm font-semibold text-ink">{t(MSG.section)}</h3>
        <p className="text-xs text-muted">{t(MSG.sectionHint)}</p>
      </div>
      {groupRuns(fields).map((run, index) =>
        run.group === null ? run.fields.map(render) : (
          // #3034 (AD-44): một khối mỗi shop; tiêu đề là chữ máy chủ gửi, đường ngăn giữa các khối
          <section key={`group-${index}`} aria-label={run.group}
            className={`flex flex-col gap-3${index > 0 ? " border-t border-line pt-3" : ""}`}>
            <h4 className="text-sm font-semibold text-ink" data-i18n="user-content">{run.group}</h4>
            {run.fields.map(render)}
          </section>
        ))}
    </section>
  );
}

/** Các ô liền nhau cùng `group` gom thành một khối, giữ nguyên thứ tự; ô không có `group` đứng riêng. */
function groupRuns(fields: ApprovalEditableField[]): { group: string | null; fields: ApprovalEditableField[] }[] {
  const runs: { group: string | null; fields: ApprovalEditableField[] }[] = [];
  for (const field of fields) {
    const group = field.group?.trim() || null;
    const last = runs[runs.length - 1];
    if (last && last.group === group) last.fields.push(field);
    else runs.push({ group, fields: [field] });
  }
  return runs;
}
