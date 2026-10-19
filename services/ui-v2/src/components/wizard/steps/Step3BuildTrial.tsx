import { useEffect, useMemo } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Card, Spinner, ErrorNote, Button } from "@/components/ui";
import { WizardNav } from "@/components/wizard/WizardShell";
import type { DescribeColumn, DescribeResponse, DeriveColumnSource, DeriveResponse, FullValidateStatus, OutputConfig } from "@/lib/types";
import { DescribeColumnsTable } from "@/components/wizard/steps/DescribeColumnsTable";
import { OutputConfigCard } from "@/components/wizard/steps/OutputConfigCard";
import { FullValidatePanel } from "@/components/wizard/steps/FullValidatePanel";
import { UnderstandingTable } from "@/components/wizard/steps/UnderstandingTable";
import { VerifyClusterCard } from "@/components/wizard/steps/VerifyClusterCard";
import { sampleSlotSelection } from "@/components/wizard/wizardResume";
import type { TeachBuildState } from "@/components/teach/teachReducer";

/**
 * Bước 3 — Dựng báo cáo (spec portal-v2-setup-from-data §g/§j).
 * 3.1 describe: on mount gọi describe-columns → LLM mô tả bằng LỜI per cột (nguồn + cách tính).
 * 3.2 edit: user sửa chip nguồn (thêm/xóa) + mô tả (DescribeColumnsTable). Không build/verify.
 * 3.3 build: user chốt CẢ output delivery (format+filename) → build-from-columns; LLM chỉ sinh
 *     calculation, engine canonicalize delivery deterministically → verify + đội persist.
 *
 * State của bước này (cách tính, đội đã dựng, phán quyết dữ liệu thật) KHÔNG ở đây:
 * nó là state bền của phiên nên sống trong `teachReducer` và vào đây qua `build` +
 * các callback ghi (R-5 · INV-1 §3.4). Nhờ vậy mở lại phiên hay đóng/mở biểu mẫu là
 * thấy đúng thứ server đang giữ, thay vì một bản sao sống-chết theo lần mount này.
 */
export function Step3BuildTrial({
  sessionId,
  build,
  onColumnsChange,
  onOutputConfigChange,
  onOutputConfigSeed,
  onBuilt,
  onBuildCleared,
  onFullValidateChange,
  onBack,
  onNext,
}: {
  sessionId: string;
  build: TeachBuildState;
  onColumnsChange: (columns: DescribeColumn[]) => void;
  onOutputConfigChange: (config: OutputConfig) => void;
  /** Mầm mặc định suy từ file kết quả mẫu — reducer bỏ qua nếu đã có lựa chọn. */
  onOutputConfigSeed: (config: OutputConfig) => void;
  onBuilt: (built: DeriveResponse) => void;
  onBuildCleared: () => void;
  /** PHẢI ổn định (`useCallback`): `FullValidatePanel` gọi từ trong `useEffect`. */
  onFullValidateChange: (status: FullValidateStatus | undefined) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const { columns: cols, outputConfig, built, nonce: buildNonce, fullValidate: fvStatus } = build;
  const queryClient = useQueryClient();

  // Kết quả chạy trên dữ liệu thật của cách tính CŨ phải biến mất khỏi cache (server
  // cũng xoá bản persist). Cờ trạng thái + nonce remount do reducer lo khi đội đổi.
  const dropStaleFullValidate = () => {
    queryClient.removeQueries({ queryKey: ["full-validate", sessionId] });
  };

  // Nguồn cột khả dụng (cho picker thêm nguồn) — từ sample_columns đã persist ở bước 1/2.
  const { data: intakeResp } = useQuery({
    queryKey: ["intake", sessionId],
    queryFn: () => api.getIntake(sessionId),
  });
  const available = useMemo<DeriveColumnSource[]>(() => flattenAvailable(intakeResp), [intakeResp]);
  const { inputSlots, expectedSlot } = useMemo(() => sampleSlotSelection(intakeResp), [intakeResp]);

  // 3.1 — mô tả bằng lời (LLM nhẹ). Output config do USER sở hữu, seed từ expected filename.
  const describe = useMutation({
    mutationFn: (): Promise<DescribeResponse> =>
      api.describeColumns(sessionId, { input_slots: inputSlots, expected_slot: expectedSlot }),
    onSuccess: (d) => onColumnsChange(d.columns ?? []),
  });
  useEffect(() => {
    // Chờ response intake vì mầm "tên file kết quả" suy từ nó. KHÔNG phải chờ bản
    // nháp: `WizardFlow` chỉ render bước này khi phiên đã hydrate, nên `build` ở đây
    // đã mang đúng thứ server giữ (không có cửa sổ nào gọi describe đè lên nó).
    if (!intakeResp || describe.status !== "idle") return;
    onOutputConfigSeed(defaultOutputConfig(intakeResp));
    if (built || cols?.length) return;
    describe.mutate();
    // Chạy một lần cho mỗi phiên/intake; `onOutputConfigSeed` không re-seed bản đã có.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, intakeResp]);

  // Durable before build: resume preserves user edits AND delivery choice.
  useEffect(() => {
    if (!cols && !outputConfig) return;
    const timer = window.setTimeout(() => {
      void api.patchV2Setup(sessionId, {
        ...(cols ? { columns: cols } : {}),
        ...(outputConfig ? { output_config: outputConfig } : {}),
      });
    }, 400);
    return () => window.clearTimeout(timer);
  }, [cols, outputConfig, sessionId]);

  // 3.3 — sinh đội từ cột + output delivery user đã chốt, rồi verify.
  const buildTeam = useMutation({
    mutationFn: (): Promise<DeriveResponse> =>
      api.buildFromColumns(sessionId, {
        input_slots: inputSlots,
        expected_slot: expectedSlot,
        columns: cols ?? [],
        output_config: outputConfig ?? defaultOutputConfig(intakeResp),
      }),
    onSuccess: (d) => {
      dropStaleFullValidate();
      onBuilt(d);
    },
  });

  // 3.4 — áp dụng gợi ý sửa cho 1 nhóm lệch (verify-only, không re-infer) → cập nhật kết quả.
  const applyFix = useMutation({
    mutationFn: (vars: { cluster_id: string; params?: Record<string, unknown> }): Promise<DeriveResponse> =>
      api.applyFix(sessionId, vars),
    // A successful deterministic fix supersedes a prior LLM/build failure; never leave stale "504" visible.
    onSuccess: (d) => {
      buildTeam.reset();
      dropStaleFullValidate();
      onBuilt(d);
    },
  });

  // ── View SAU build (3.3): kết quả verify + đội đã tạo ──
  if (built) {
    const hasIssues = (built.readiness?.issues?.length ?? 0) > 0;
    const steps = builtSteps(built.intake);
    // §i: blocker (lỗi build, chưa tính được) hiện TRƯỚC mismatch (lệch giá trị verify §h).
    const fixables = [...(built.verify?.blockers ?? []), ...(built.verify?.clusters ?? [])];
    // Gate: no unresolved fixables AND a green full-data validation (proof on real data).
    const canProceed = fixables.length === 0 && fvStatus === "passed";
    return (
      <div>
        <div className="mb-3 rounded-xl bg-status-ok-bg px-4 py-3 text-sm font-semibold text-status-ok">
          ✓ Đã tạo nhân viên số từ cách tính bạn chốt. Kết quả đối chiếu với dữ liệu mẫu bên dưới.
        </div>
        {steps.length > 0 && (
          <Card className="mb-4">
            <h3 className="mb-1 font-semibold text-ink">⚙️ Các bước xử lý (theo dòng)</h3>
            <p className="mb-2 text-sm text-muted">
              Ngoài cách tính từng cột, đội còn tự thực hiện các bước dưới đây (suy từ dữ liệu mẫu).
              Kiểm tra xem có đúng ý không — sai thì bấm “Sửa lại cách tính”.
            </p>
            <ol className="list-decimal pl-5 text-sm text-ink">
              {steps.map((s, i) => (
                <li key={i} className="mb-1">
                  <span className="font-medium">{s.label}</span>
                  {s.description ? <span className="text-muted"> — {s.description}</span> : null}
                </li>
              ))}
            </ol>
          </Card>
        )}
        <UnderstandingTable columns={built.columns} verify={built.verify} />
        {fixables.length > 0 && (
          <Card className="mb-4">
            <h3 className="mb-1 font-semibold text-status-warn">Cần sửa — gợi ý bên dưới</h3>
            <p className="mb-3 text-sm text-muted">
              Bấm “Áp dụng gợi ý” (hoặc chọn một phương án) để trợ lý tự sửa rồi đối chiếu lại, hoặc
              “Sửa lại cách tính” nếu muốn chỉnh nguồn/mô tả.
            </p>
            {applyFix.isError && (
              <div className="mb-3"><ErrorNote message={(applyFix.error as Error)?.message || "Không áp dụng được gợi ý. Thử lại hoặc sửa lại cách tính."} /></div>
            )}
            {fixables.map((c) => (
              <VerifyClusterCard
                key={c.cluster_id}
                cluster={c}
                applying={applyFix.isPending}
                onApply={(params) => applyFix.mutate({ cluster_id: c.cluster_id, params })}
              />
            ))}
          </Card>
        )}
        {hasIssues && (
          <Card className="mb-4">
            <h3 className="mb-2 font-semibold text-status-warn">Cần lưu ý</h3>
            <ul className="list-disc pl-5 text-sm text-muted">
              {built.readiness.issues.map((it, i) => <li key={i}>{it}</li>)}
            </ul>
          </Card>
        )}
        {fixables.length === 0 && (
          <FullValidatePanel key={buildNonce} sessionId={sessionId} onStatusChange={onFullValidateChange} />
        )}
        <div className="mb-4">
          <Button variant="ghost" onClick={() => {
            dropStaleFullValidate();
            onBuildCleared();
            void api.patchV2Setup(sessionId, { columns: cols ?? built.columns, clear_built: true });
          }}>← Sửa lại cách tính</Button>
        </div>
        {!canProceed && (
          <p className="mb-3 text-sm text-status-warn">
            {fixables.length > 0
              ? "Hãy xử lý các mục cần sửa ở trên trước khi tiếp tục."
              : "Hãy “Kiểm chứng trên dữ liệu thật” và đạt kết quả khớp trước khi tiếp tục."}
          </p>
        )}
        <WizardNav onBack={onBack} onNext={onNext} nextDisabled={!canProceed} />
      </div>
    );
  }

  // ── View 3.1/3.2: describe + edit ──
  return (
    <div>
      <p className="mb-4 text-sm text-muted">
        Nhân viên số đọc dữ liệu bạn đưa và mô tả cách tính từng cột kết quả. Kiểm tra, chỉnh nguồn/cách tính
        rồi bấm “Tạo nhân viên số”.
      </p>

      {describe.isPending && <Spinner label="Đang đọc dữ liệu và mô tả cách tính…" />}
      {describe.isError && (
        <ErrorNote message={(describe.error as Error)?.message || "Không mô tả được cách tính từ dữ liệu. Kiểm tra file input/kết quả mẫu rồi thử lại."} />
      )}

      {cols && (
        <DescribeColumnsTable columns={cols} available={available} onChange={onColumnsChange} disabled={buildTeam.isPending} />
      )}

      {cols && outputConfig && (
        <OutputConfigCard config={outputConfig} disabled={buildTeam.isPending} onChange={onOutputConfigChange} />
      )}

      {cols && outputConfig && cols.length > 0 && (
        <div className="mb-4 flex items-center gap-3">
          <Button disabled={buildTeam.isPending} onClick={() => buildTeam.mutate()}>
            {buildTeam.isPending ? "Đang tạo nhân viên số…" : "Tạo nhân viên số →"}
          </Button>
          <span className="text-xs text-muted">Nhân viên số sẽ được dựng theo cách tính và file kết quả bạn đã chốt.</span>
        </div>
      )}
      {buildTeam.isError && (
        <div className="mb-4"><ErrorNote message={(buildTeam.error as Error)?.message || "Không tạo được nhân viên số. Kiểm tra lại cách tính rồi thử lại."} /></div>
      )}

      <WizardNav onBack={onBack} onNext={onNext} nextDisabled />
    </div>
  );
}

const OP_LABELS: Record<string, string> = {
  filter: "Lọc dòng", join: "Gộp/Nối nguồn", merge: "Gộp/Nối nguồn",
  group: "Gộp nhóm & tổng hợp", reconcile: "Đối soát", derive: "Tính cột mới",
  pivot: "Xoay bảng", unpivot: "Bung bảng", normalize: "Chuẩn hóa", extract: "Trích xuất",
};

/** intake.transforms → danh sách bước xử lý bằng lời (minh bạch logic theo-dòng cho user). */
function builtSteps(intake: Record<string, unknown>): { label: string; description: string }[] {
  const t = intake?.transforms;
  return (Array.isArray(t) ? t : [])
    .filter((x): x is Record<string, unknown> => !!x && typeof x === "object")
    .map((o) => {
      const op = String(o.op ?? "");
      return { label: OP_LABELS[op] || op || "Bước xử lý", description: String(o.description ?? "") };
    });
}

/** sample_columns (getIntake) → danh sách {file, col} phẳng, dedup — nguồn cho picker thêm cột. */
function flattenAvailable(resp: Record<string, unknown> | undefined): DeriveColumnSource[] {
  const data = (resp?.data ?? resp) as Record<string, unknown> | undefined;
  const sc = (data?.sample_columns ?? {}) as Record<string, unknown>;
  const out: DeriveColumnSource[] = [];
  const seen = new Set<string>();
  for (const slot of Object.values(sc)) {
    const files = (slot as Record<string, unknown>)?.files;
    for (const f of Array.isArray(files) ? files : []) {
      const fr = f as Record<string, unknown>;
      const file = String(fr.filename ?? "");
      for (const col of Array.isArray(fr.columns) ? fr.columns : []) {
        const cs = String(col);
        const key = `${file}\u0000${cs}`;
        if (file && cs && !seen.has(key)) {
          seen.add(key);
          out.push({ file, col: cs });
        }
      }
    }
  }
  return out;
}

/** Expected upload is a suggestion, not a constraint: derive a friendly default output delivery. */
function defaultOutputConfig(resp: Record<string, unknown> | undefined): OutputConfig {
  const data = (resp?.data ?? resp) as Record<string, unknown> | undefined;
  const sampleMap = (data?.sample_columns ?? {}) as Record<string, unknown>;
  const expected = sampleMap.expected as Record<string, unknown> | undefined;
  const firstFile = Array.isArray(expected?.files) ? expected.files[0] as Record<string, unknown> : undefined;
  const filename = String(firstFile?.filename ?? "Bao_cao.xlsx");
  const ext = filename.includes(".") ? filename.split(".").pop()?.toLowerCase() : "";
  const format: OutputConfig["format"] = ext === "csv" ? "csv" : ext === "pdf" ? "pdf"
    : ext === "docx" || ext === "doc" ? "docx" : ext === "md" ? "md"
      : ext === "txt" ? "txt" : "xlsx";
  const stem = filename.replace(/\.[^.]+$/, "") || "Bao_cao";
  return { format, filename: `${stem}.${format}` };
}
