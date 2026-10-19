/**
 * Form khai "giả định quy đổi tiền" (ROI) — `PUT /metrics/value/assumptions`.
 *
 * Backend trả **400 `NO_FIELDS`** nếu body rỗng, nên nút Lưu bị tắt tới khi có ít nhất
 * một ô được điền (không gửi request chắc chắn lỗi). Quyền ghi: `metrics.write`.
 */
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button, ErrorNote, Field, TextInput } from "@/components/ui";
import { insightsApi, type AssumptionsBody, type ValueAssumptions } from "@/lib/insightsApi";

export function ValueAssumptionsForm({
  current, onSaved,
}: {
  current?: ValueAssumptions;
  onSaved: () => void;
}) {
  const [minutes, setMinutes] = useState("");
  const [rate, setRate] = useState("");
  const [tokenPrice, setTokenPrice] = useState("");

  const body: AssumptionsBody = {};
  if (minutes.trim()) body.manual_minutes_per_step = Number(minutes);
  if (rate.trim()) body.loaded_labor_rate_usd = Number(rate);
  if (tokenPrice.trim()) body.token_price_per_1k = Number(tokenPrice);
  const invalid = Object.values(body).some((v) => typeof v === "number" && (Number.isNaN(v) || v < 0));
  const empty = Object.keys(body).length === 0;

  const save = useMutation({
    mutationFn: () => insightsApi.putAssumptions(body),
    onSuccess: () => {
      setMinutes("");
      setRate("");
      setTokenPrice("");
      onSaved();
    },
  });

  return (
    <div className="rounded-xl border border-line p-4">
      <h3 className="text-sm font-semibold text-ink">Khai giả định quy đổi tiền</h3>
      <p className="mt-1 text-xs leading-5 text-muted">
        Chỉ cần điền ô muốn đổi; ô để trống giữ giá trị hiện tại. Giá trị đang áp dụng:{" "}
        {current
          ? `${current.manual_minutes_per_step} phút/bước · ${current.loaded_labor_rate_usd} USD/giờ · ${current.token_price_per_1k_usd} USD/1k token`
          : "chưa tải được"}
        .
      </p>

      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Field id="roi-minutes" label="Phút làm tay mỗi bước">
          <TextInput id="roi-minutes" type="number" min={0} value={minutes} onChange={(e) => setMinutes(e.target.value)} />
        </Field>
        <Field id="roi-rate" label="Chi phí nhân công (USD/giờ)">
          <TextInput id="roi-rate" type="number" min={0} value={rate} onChange={(e) => setRate(e.target.value)} />
        </Field>
        <Field id="roi-token" label="Giá token (USD/1k)">
          <TextInput id="roi-token" type="number" min={0} step="0.001" value={tokenPrice} onChange={(e) => setTokenPrice(e.target.value)} />
        </Field>
      </div>

      {save.isError && (
        <div className="mt-3">
          <ErrorNote message="Không lưu được giả định — có thể bạn thiếu quyền metrics.write." />
        </div>
      )}
      {invalid && (
        <div className="mt-3">
          <ErrorNote message="Giá trị phải là số không âm." />
        </div>
      )}

      <div className="mt-3 flex items-center gap-3">
        <Button disabled={empty || invalid || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? "Đang lưu…" : "Lưu giả định"}
        </Button>
        {save.isSuccess && <span className="text-xs text-status-ok" role="status">Đã lưu.</span>}
      </div>
    </div>
  );
}
