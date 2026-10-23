/**
 * The "Dạy việc" start form: what to teach + sample files. The activation stepper
 * (who owns it, when it runs) lives in TeachActivateCard.tsx.
 *
 * Presentational only — every value comes in as a prop and every action goes
 * out as a callback, so the panel keeps the one piece of state and these stay
 * readable (and under the component size budget).
 */
import { FolderOpen, GraduationCap, X } from "lucide-react";

import { Badge, Button, Card, Field, TextInput } from "@/components/ui";

import type { OfferedFile } from "../ipc";

/** Loại khối tệp — khớp `content_kind`/slot backend (spec R-2). */
export type TeachFileKind = "document" | "input" | "output";

function FileBlock({
  label,
  hint,
  testid,
  files,
  onPick,
  onRemove,
}: {
  label: string;
  hint: string;
  testid: string;
  files: readonly OfferedFile[];
  onPick: () => void;
  onRemove: (token: string) => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <div>
        <p className="text-sm font-medium text-ink">{label}</p>
        <p className="text-xs text-muted">{hint}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" data-testid={`teach-pick-${testid}`} onClick={onPick}>
          <FolderOpen className="h-4 w-4" aria-hidden="true" />Chọn tệp
        </Button>
        {files.map((file) => (
          <span
            key={file.token}
            data-testid={`teach-file-${testid}`}
            className="inline-flex items-center gap-1 rounded-full bg-card-2 px-2 py-0.5"
          >
            <Badge className="bg-transparent text-muted">{file.name}</Badge>
            <button
              type="button"
              data-testid={`teach-file-remove-${testid}`}
              aria-label={`Bỏ tệp ${file.name}`}
              onClick={() => onRemove(file.token)}
              className="rounded p-0.5 text-muted hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <X className="h-3 w-3" aria-hidden="true" />
            </button>
          </span>
        ))}
      </div>
    </div>
  );
}

export function TeachStartCard({
  name,
  description,
  documentFiles,
  inputFiles,
  outputFiles,
  busy,
  blocker,
  onName,
  onDescription,
  onPick,
  onRemoveFile,
  onStart,
}: {
  name: string;
  description: string;
  documentFiles: readonly OfferedFile[];
  inputFiles: readonly OfferedFile[];
  outputFiles: readonly OfferedFile[];
  busy: boolean;
  /** `null` ⇒ cho start; chuỗi ⇒ lý do chưa start được (hiện cạnh nút). */
  blocker: string | null;
  onName: (value: string) => void;
  onDescription: (value: string) => void;
  onPick: (kind: TeachFileKind) => void;
  onRemoveFile: (kind: TeachFileKind, token: string) => void;
  onStart: () => void;
}) {
  return (
    <Card>
      <div className="flex items-center gap-2">
        <GraduationCap className="h-5 w-5 text-accent" aria-hidden="true" />
        <h3 className="text-sm font-semibold text-ink">Dạy một việc mới</h3>
      </div>
      <div className="mt-3 flex flex-col gap-3">
        <Field label="Tên việc" id="teach-name">
          <TextInput
            id="teach-name"
            data-testid="teach-name"
            placeholder="Đối soát sổ phụ MB"
            value={name}
            onChange={(event) => onName(event.target.value)}
          />
        </Field>
        <Field label="Mô tả công việc" id="teach-description" hint="Kể như đang dặn người mới (hoặc đưa tài liệu mô tả bên dưới).">
          <TextInput
            id="teach-description"
            data-testid="teach-description"
            placeholder="Mỗi sáng 8h tải sổ phụ MB rồi đối soát với sổ nội bộ"
            value={description}
            onChange={(event) => onDescription(event.target.value)}
          />
        </Field>

        <FileBlock
          label="Tài liệu mô tả công việc"
          hint="Tùy chọn — .pdf, .docx, .txt, .md"
          testid="document"
          files={documentFiles}
          onPick={() => onPick("document")}
          onRemove={(token) => onRemoveFile("document", token)}
        />
        <FileBlock
          label="Dữ liệu đầu vào mẫu"
          hint="Bảng tính .xlsx, .xls, .csv"
          testid="input"
          files={inputFiles}
          onPick={() => onPick("input")}
          onRemove={(token) => onRemoveFile("input", token)}
        />
        <FileBlock
          label="Dữ liệu đầu ra mẫu"
          hint="Kết quả mong muốn — .xlsx, .xls, .csv"
          testid="output"
          files={outputFiles}
          onPick={() => onPick("output")}
          onRemove={(token) => onRemoveFile("output", token)}
        />

        {blocker && (
          <p className="text-xs text-status-warn" data-testid="teach-start-blocker" role="status">
            {blocker}
          </p>
        )}
        <Button data-testid="teach-start" disabled={busy || blocker !== null} onClick={onStart}>
          Bắt đầu dạy
        </Button>
      </div>
    </Card>
  );
}
