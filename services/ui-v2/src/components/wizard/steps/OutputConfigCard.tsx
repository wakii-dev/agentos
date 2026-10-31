import { Card, Field, TextInput } from "@/components/ui";
import type { OutputConfig, OutputFormat } from "@/lib/types";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

const MSG = defineMessages({
  formatTxt: { id: "teach.output-config-card.format-txt", defaultMessage: "Văn bản (.txt)", description: "Tên định dạng file văn bản thuần" },
  title: { id: "teach.output-config-card.title", defaultMessage: "📄 Kết quả xuất ra", description: "Tiêu đề thẻ cấu hình file kết quả xuất ra" },
  hint: { id: "teach.output-config-card.hint", defaultMessage: "Gợi ý dựa trên file kết quả mẫu. Bạn có thể đổi tên và định dạng trước khi tạo nhân viên số.", description: "Giải thích dưới tiêu đề thẻ kết quả xuất ra" },
  filename: { id: "teach.output-config-card.filename", defaultMessage: "Tên file", description: "Nhãn ô tên file kết quả" },
  format: { id: "teach.output-config-card.format", defaultMessage: "Định dạng file", description: "Nhãn ô chọn định dạng file kết quả" },
});

const FORMAT_OPTIONS: { value: OutputFormat; label: string | MessageDescriptor }[] = [
  { value: "xlsx", label: "Excel (.xlsx)" }, { value: "csv", label: "CSV (.csv)" },
  { value: "pdf", label: "PDF (.pdf)" }, { value: "docx", label: "Word (.docx)" },
  { value: "md", label: "Markdown (.md)" }, { value: "txt", label: MSG.formatTxt },
];

/** §j: user-owned report delivery surface. Expected upload seeds a suggestion; user decides. */
export function OutputConfigCard({ config, disabled, onChange }: {
  config: OutputConfig; disabled: boolean; onChange: (config: OutputConfig) => void;
}) {
  return <Card className="mb-4">
    <h3 className="mb-1 font-semibold text-ink">{t(MSG.title)}</h3>
    <p className="mb-3 text-sm text-muted">{t(MSG.hint)}</p>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t(MSG.filename)} id="output-filename">
        <TextInput id="output-filename" value={config.filename} disabled={disabled}
          onChange={(e) => onChange({ ...config, filename: e.target.value })} />
      </Field>
      <Field label={t(MSG.format)} id="output-format">
        <select id="output-format" value={config.format} disabled={disabled}
          className="w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink outline-none focus:border-accent"
          onChange={(e) => onChange({ ...config, format: e.target.value as OutputFormat, filename: withExtension(config.filename, e.target.value as OutputFormat) })}>
          {FORMAT_OPTIONS.map((option) => <option key={option.value} value={option.value}>{typeof option.label === "string" ? option.label : t(option.label)}</option>)}
        </select>
      </Field>
    </div>
  </Card>;
}

export function outputExtension(format: OutputFormat): string {
  return `.${format}`;
}

function withExtension(filename: string, format: OutputFormat): string {
  const stem = filename.replace(/\.[^.]+$/, "") || "Bao_cao";
  return `${stem}.${format}`;
}
