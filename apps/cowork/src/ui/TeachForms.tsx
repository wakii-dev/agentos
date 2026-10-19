/**
 * The two forms of "Dạy việc": what to teach, and who owns it afterwards.
 *
 * Presentational only — every value comes in as a prop and every action goes
 * out as a callback, so the panel keeps the one piece of state and these stay
 * readable (and under the component size budget).
 */
import { FolderOpen, GraduationCap, Undo2 } from "lucide-react";

import { Badge, Button, Card, Field, TextInput } from "@/components/ui";

import type { OfferedFile, TeachWorker } from "../ipc";

export function TeachStartCard({
  name,
  description,
  files,
  busy,
  onName,
  onDescription,
  onPick,
  onStart,
}: {
  name: string;
  description: string;
  files: readonly OfferedFile[];
  busy: boolean;
  onName: (value: string) => void;
  onDescription: (value: string) => void;
  onPick: () => void;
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
        <Field label="Mô tả cách làm" id="teach-description" hint="Kể như đang dặn người mới.">
          <TextInput
            id="teach-description"
            data-testid="teach-description"
            placeholder="Mỗi sáng 8h tải sổ phụ MB rồi đối soát với sổ nội bộ"
            value={description}
            onChange={(event) => onDescription(event.target.value)}
          />
        </Field>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ghost" data-testid="teach-pick" onClick={onPick}>
            <FolderOpen className="h-4 w-4" aria-hidden="true" />Chọn tệp mẫu
          </Button>
          {files.map((file) => (
            <span key={file.token} data-testid="teach-file">
              <Badge className="bg-card-2 text-muted">{file.name}</Badge>
            </span>
          ))}
        </div>
        <Button data-testid="teach-start" disabled={busy} onClick={onStart}>
          Bắt đầu dạy
        </Button>
      </div>
    </Card>
  );
}

export function TeachActivateCard({
  workers,
  workerId,
  schedule,
  busy,
  onLoadWorkers,
  onWorker,
  onSchedule,
  onActivate,
  onReset,
}: {
  workers: readonly TeachWorker[];
  workerId: string;
  schedule: string;
  busy: boolean;
  onLoadWorkers: () => void;
  onWorker: (value: string) => void;
  onSchedule: (value: string) => void;
  onActivate: () => void;
  onReset: () => void;
}) {
  return (
    <Card>
      <h3 className="text-sm font-semibold text-ink">Giao cho ai, chạy khi nào</h3>
      <div className="mt-3 flex flex-col gap-3">
        <Field
          label="Nhân viên số phụ trách"
          id="teach-worker"
          hint="Bắt buộc — người phụ trách quyết định quyền chạy và quyền duyệt."
        >
          <select
            id="teach-worker"
            data-testid="teach-worker"
            className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent"
            value={workerId}
            onFocus={() => {
              if (workers.length === 0) {
                onLoadWorkers();
              }
            }}
            onChange={(event) => onWorker(event.target.value)}
          >
            <option value="">— chọn nhân viên số —</option>
            {workers.map((worker) => (
              <option key={worker.worker_id} value={worker.worker_id}>
                {worker.display_name}
                {worker.job_role ? ` · ${worker.job_role}` : ""}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Lịch chạy" id="teach-schedule" hint="Để trống nếu chỉ chạy khi anh chị bấm.">
          <TextInput
            id="teach-schedule"
            data-testid="teach-schedule"
            placeholder="mỗi sáng 8h"
            value={schedule}
            onChange={(event) => onSchedule(event.target.value)}
          />
        </Field>
        <div className="flex gap-2">
          <Button data-testid="teach-activate" disabled={busy || !workerId} onClick={onActivate}>
            Kích hoạt
          </Button>
          <Button variant="ghost" data-testid="teach-reset" onClick={onReset}>
            <Undo2 className="h-4 w-4" aria-hidden="true" />Dạy việc khác
          </Button>
        </div>
      </div>
    </Card>
  );
}
