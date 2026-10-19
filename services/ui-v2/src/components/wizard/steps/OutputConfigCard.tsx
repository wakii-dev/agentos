import { Card, Field, TextInput } from "@/components/ui";
import type { OutputConfig, OutputFormat } from "@/lib/types";

const FORMAT_OPTIONS: { value: OutputFormat; label: string }[] = [
  { value: "xlsx", label: "Excel (.xlsx)" }, { value: "csv", label: "CSV (.csv)" },
  { value: "pdf", label: "PDF (.pdf)" }, { value: "docx", label: "Word (.docx)" },
  { value: "md", label: "Markdown (.md)" }, { value: "txt", label: "Văn bản (.txt)" },
];

/** §j: user-owned report delivery surface. Expected upload seeds a suggestion; user decides. */
export function OutputConfigCard({ config, disabled, onChange }: {
  config: OutputConfig; disabled: boolean; onChange: (config: OutputConfig) => void;
}) {
  return <Card className="mb-4">
    <h3 className="mb-1 font-semibold text-ink">📄 Kết quả xuất ra</h3>
    <p className="mb-3 text-sm text-muted">Gợi ý dựa trên file kết quả mẫu. Bạn có thể đổi tên và định dạng trước khi tạo nhân viên số.</p>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Tên file" id="output-filename">
        <TextInput id="output-filename" value={config.filename} disabled={disabled}
          onChange={(e) => onChange({ ...config, filename: e.target.value })} />
      </Field>
      <Field label="Định dạng file" id="output-format">
        <select id="output-format" value={config.format} disabled={disabled}
          className="w-full rounded-xl border border-line bg-card px-3 py-2 text-sm text-ink outline-none focus:border-accent"
          onChange={(e) => onChange({ ...config, format: e.target.value as OutputFormat, filename: withExtension(config.filename, e.target.value as OutputFormat) })}>
          {FORMAT_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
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
