/**
 * Form tạo / sửa mục tiêu (`POST /goals`, `POST /goals/from-bottleneck`, `PATCH /goals/{id}`).
 *
 * Validate là của BACKEND (`goals_store.validate`): nó trả
 * `400 {error:"VALIDATION", field, message}` cho field đầu tiên sai. FE hiện lại lỗi
 * **đúng ô** đó (`parseGoalFieldError`) thay vì một thông báo chung, và nhắc trước hai
 * luật dễ vướng nhất: `tăng ⇒ đích > mốc`, `giảm ⇒ đích < mốc`; `hạn` phải sau `mốc`.
 */
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Button, Card, ErrorNote, Field, TextInput } from "@/components/ui";
import {
  insightsApi, metricLabel, parseGoalFieldError, type Bottleneck, type CreateObjectiveBody,
  type GoalDirection, type Objective,
} from "@/lib/insightsApi";

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export interface GoalFormProps {
  /** Điểm nghẽn nguồn (tab "Điểm nghẽn" bấm "Đặt mục tiêu") — gửi kèm `bottleneck_ref`. */
  fromBottleneck?: Bottleneck | null;
  onDone: (objective: Objective) => void;
  onCancel: () => void;
}

export function GoalForm({ fromBottleneck, onDone, onCancel }: GoalFormProps) {
  const metrics = useQuery({
    queryKey: ["insights", "goals", "metrics"],
    queryFn: () => insightsApi.trackableMetrics(),
  });

  const [title, setTitle] = useState(fromBottleneck ? `Giảm tắc ở ${fromBottleneck.label}` : "");
  const [metricKey, setMetricKey] = useState("");
  const [direction, setDirection] = useState<GoalDirection>("decrease");
  const [baseline, setBaseline] = useState("");
  const [baselineAt, setBaselineAt] = useState(today());
  const [target, setTarget] = useState("");
  const [horizon, setHorizon] = useState("");
  const [domain, setDomain] = useState("");

  const options = metrics.data?.metrics ?? [];
  const effectiveMetric = metricKey || options[0]?.key || "";

  const submit = useMutation<Objective>({
    mutationFn: () => {
      const body: CreateObjectiveBody = {
        title: title.trim(),
        metric_key: effectiveMetric,
        direction,
        baseline_value: Number(baseline),
        baseline_at: baselineAt,
        target_value: Number(target),
        horizon_date: horizon,
        domain: domain.trim() || undefined,
      };
      if (fromBottleneck) {
        return insightsApi.createGoalFromBottleneck({
          ...body,
          bottleneck_ref: { ref: fromBottleneck.ref, kind: fromBottleneck.kind },
        });
      }
      return insightsApi.createGoal(body);
    },
    onSuccess: onDone,
  });

  const fieldError = parseGoalFieldError(submit.error);
  const errFor = (field: string) => (fieldError?.field === field ? fieldError.message : undefined);

  return (
    <Card className="mb-4">
      <h3 className="text-sm font-semibold text-ink">
        {fromBottleneck ? `Mục tiêu cho điểm nghẽn: ${fromBottleneck.label}` : "Mục tiêu mới"}
      </h3>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field id="goal-title" label="Tên mục tiêu" hint={errFor("title")}>
          <TextInput id="goal-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ví dụ: giảm thời gian chờ duyệt" />
        </Field>

        <Field id="goal-metric" label="Số đo theo dõi" hint={errFor("metric_key")}>
          <select id="goal-metric" className={SELECT_CLS} value={effectiveMetric} onChange={(e) => setMetricKey(e.target.value)}>
            {options.length === 0 && <option value="">Đang tải…</option>}
            {options.map((m) => (
              <option key={m.key} value={m.key}>{metricLabel(m.key)}</option>
            ))}
          </select>
        </Field>

        <Field id="goal-direction" label="Hướng mong muốn" hint={errFor("direction")}>
          <select id="goal-direction" className={SELECT_CLS} value={direction} onChange={(e) => setDirection(e.target.value as GoalDirection)}>
            <option value="decrease">Giảm xuống</option>
            <option value="increase">Tăng lên</option>
          </select>
        </Field>

        <Field id="goal-domain" label="Nghiệp vụ (không bắt buộc)">
          <TextInput id="goal-domain" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="finance" />
        </Field>

        <Field
          id="goal-baseline"
          label="Mốc hiện tại"
          hint={errFor("baseline_value") ?? "Số đang đo được hôm nay"}
        >
          <TextInput id="goal-baseline" type="number" value={baseline} onChange={(e) => setBaseline(e.target.value)} />
        </Field>

        <Field
          id="goal-target"
          label="Đích cần đạt"
          hint={errFor("target_value") ?? (direction === "decrease" ? "Phải NHỎ hơn mốc hiện tại" : "Phải LỚN hơn mốc hiện tại")}
        >
          <TextInput id="goal-target" type="number" value={target} onChange={(e) => setTarget(e.target.value)} />
        </Field>

        <Field id="goal-baseline-at" label="Ngày lấy mốc" hint={errFor("baseline_at")}>
          <TextInput id="goal-baseline-at" type="date" value={baselineAt} onChange={(e) => setBaselineAt(e.target.value)} />
        </Field>

        <Field id="goal-horizon" label="Hạn đạt mục tiêu" hint={errFor("horizon_date") ?? "Phải sau ngày lấy mốc"}>
          <TextInput id="goal-horizon" type="date" value={horizon} onChange={(e) => setHorizon(e.target.value)} />
        </Field>
      </div>

      {submit.isError && !fieldError && (
        <div className="mt-3">
          <ErrorNote message="Không lưu được mục tiêu — có thể bạn thiếu quyền goals.write." />
        </div>
      )}

      <div className="mt-4 flex items-center gap-3">
        <Button disabled={submit.isPending} onClick={() => submit.mutate()}>
          {submit.isPending ? "Đang lưu…" : "Lưu mục tiêu"}
        </Button>
        <Button variant="ghost" onClick={onCancel}>Hủy</Button>
      </div>
    </Card>
  );
}
