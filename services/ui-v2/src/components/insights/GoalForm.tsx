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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  defaultTitle: { id: "misc.insights.goal-form.default-title", defaultMessage: "Giảm tắc ở {label}", description: "Tên mục tiêu gợi ý khi tạo từ điểm nghẽn; {label} = tên điểm nghẽn" },
  forBottleneck: { id: "misc.insights.goal-form.heading-bottleneck", defaultMessage: "Mục tiêu cho điểm nghẽn: {label}", description: "Tiêu đề form khi tạo từ điểm nghẽn; {label} = tên điểm nghẽn" },
  newGoal: { id: "misc.insights.goal-form.heading-new", defaultMessage: "Mục tiêu mới", description: "Tiêu đề form tạo mục tiêu" },
  titleLabel: { id: "misc.insights.goal-form.title.label", defaultMessage: "Tên mục tiêu", description: "Nhãn ô tên mục tiêu" },
  titlePh: { id: "misc.insights.goal-form.title.placeholder", defaultMessage: "Ví dụ: giảm thời gian chờ duyệt", description: "Gợi ý ô tên mục tiêu" },
  metric: { id: "misc.insights.goal-form.metric.label", defaultMessage: "Số đo theo dõi", description: "Nhãn ô chọn số đo" },
  loading: { id: "misc.insights.goal-form.metric.loading", defaultMessage: "Đang tải…", description: "Lựa chọn tạm khi đang tải danh sách số đo" },
  direction: { id: "misc.insights.goal-form.direction.label", defaultMessage: "Hướng mong muốn", description: "Nhãn ô hướng mong muốn" },
  decrease: { id: "misc.insights.goal-form.direction.decrease", defaultMessage: "Giảm xuống", description: "Hướng: giảm" },
  increase: { id: "misc.insights.goal-form.direction.increase", defaultMessage: "Tăng lên", description: "Hướng: tăng" },
  domain: { id: "misc.insights.goal-form.domain.label", defaultMessage: "Nghiệp vụ (không bắt buộc)", description: "Nhãn ô nghiệp vụ" },
  baseline: { id: "misc.insights.goal-form.baseline.label", defaultMessage: "Mốc hiện tại", description: "Nhãn ô giá trị mốc" },
  baselineHint: { id: "misc.insights.goal-form.baseline.hint", defaultMessage: "Số đang đo được hôm nay", description: "Gợi ý ô mốc hiện tại" },
  target: { id: "misc.insights.goal-form.target.label", defaultMessage: "Đích cần đạt", description: "Nhãn ô đích" },
  targetLower: { id: "misc.insights.goal-form.target.hint-lower", defaultMessage: "Phải NHỎ hơn mốc hiện tại", description: "Gợi ý khi hướng giảm" },
  targetHigher: { id: "misc.insights.goal-form.target.hint-higher", defaultMessage: "Phải LỚN hơn mốc hiện tại", description: "Gợi ý khi hướng tăng" },
  baselineAt: { id: "misc.insights.goal-form.baseline-at.label", defaultMessage: "Ngày lấy mốc", description: "Nhãn ô ngày lấy mốc" },
  horizon: { id: "misc.insights.goal-form.horizon.label", defaultMessage: "Hạn đạt mục tiêu", description: "Nhãn ô hạn đạt mục tiêu" },
  horizonHint: { id: "misc.insights.goal-form.horizon.hint", defaultMessage: "Phải sau ngày lấy mốc", description: "Gợi ý ô hạn" },
  saveError: { id: "misc.insights.goal-form.save-error", defaultMessage: "Không lưu được mục tiêu — có thể bạn thiếu quyền goals.write.", description: "Lỗi chung khi lưu mục tiêu" },
  saving: { id: "misc.insights.goal-form.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  save: { id: "misc.insights.goal-form.save", defaultMessage: "Lưu mục tiêu", description: "Nút lưu mục tiêu" },
  cancel: { id: "misc.insights.goal-form.cancel", defaultMessage: "Hủy", description: "Nút hủy" },
});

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

  const [title, setTitle] = useState(fromBottleneck ? t(MSG.defaultTitle, { label: fromBottleneck.label }) : "");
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
        {fromBottleneck ? t(MSG.forBottleneck, { label: fromBottleneck.label }) : t(MSG.newGoal)}
      </h3>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field id="goal-title" label={t(MSG.titleLabel)} hint={errFor("title")}>
          <TextInput id="goal-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t(MSG.titlePh)} />
        </Field>

        <Field id="goal-metric" label={t(MSG.metric)} hint={errFor("metric_key")}>
          <select id="goal-metric" className={SELECT_CLS} value={effectiveMetric} onChange={(e) => setMetricKey(e.target.value)}>
            {options.length === 0 && <option value="">{t(MSG.loading)}</option>}
            {options.map((m) => (
              <option key={m.key} value={m.key}>{metricLabel(m.key)}</option>
            ))}
          </select>
        </Field>

        <Field id="goal-direction" label={t(MSG.direction)} hint={errFor("direction")}>
          <select id="goal-direction" className={SELECT_CLS} value={direction} onChange={(e) => setDirection(e.target.value as GoalDirection)}>
            <option value="decrease">{t(MSG.decrease)}</option>
            <option value="increase">{t(MSG.increase)}</option>
          </select>
        </Field>

        <Field id="goal-domain" label={t(MSG.domain)}>
          <TextInput id="goal-domain" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="finance" />
        </Field>

        <Field
          id="goal-baseline"
          label={t(MSG.baseline)}
          hint={errFor("baseline_value") ?? t(MSG.baselineHint)}
        >
          <TextInput id="goal-baseline" type="number" value={baseline} onChange={(e) => setBaseline(e.target.value)} />
        </Field>

        <Field
          id="goal-target"
          label={t(MSG.target)}
          hint={errFor("target_value") ?? (direction === "decrease" ? t(MSG.targetLower) : t(MSG.targetHigher))}
        >
          <TextInput id="goal-target" type="number" value={target} onChange={(e) => setTarget(e.target.value)} />
        </Field>

        <Field id="goal-baseline-at" label={t(MSG.baselineAt)} hint={errFor("baseline_at")}>
          <TextInput id="goal-baseline-at" type="date" value={baselineAt} onChange={(e) => setBaselineAt(e.target.value)} />
        </Field>

        <Field id="goal-horizon" label={t(MSG.horizon)} hint={errFor("horizon_date") ?? t(MSG.horizonHint)}>
          <TextInput id="goal-horizon" type="date" value={horizon} onChange={(e) => setHorizon(e.target.value)} />
        </Field>
      </div>

      {submit.isError && !fieldError && (
        <div className="mt-3">
          <ErrorNote message={t(MSG.saveError)} />
        </div>
      )}

      <div className="mt-4 flex items-center gap-3">
        <Button disabled={submit.isPending} onClick={() => submit.mutate()}>
          {submit.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
        <Button variant="ghost" onClick={onCancel}>{t(MSG.cancel)}</Button>
      </div>
    </Card>
  );
}
