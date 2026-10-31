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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  heading: { id: "misc.insights.assumptions.heading", defaultMessage: "Khai giả định quy đổi tiền", description: "Tiêu đề form giả định quy đổi tiền (ROI)" },
  intro: { id: "misc.insights.assumptions.intro", defaultMessage: "Chỉ cần điền ô muốn đổi; ô để trống giữ giá trị hiện tại. Giá trị đang áp dụng: {current}.", description: "Hướng dẫn form; {current} = các giá trị đang áp dụng hoặc 'chưa tải được'" },
  currentValues: { id: "misc.insights.assumptions.current", defaultMessage: "{minutes} phút/bước · {rate} USD/giờ · {price} USD/1k token", description: "Giá trị giả định đang áp dụng; {minutes}, {rate}, {price} = số" },
  notLoaded: { id: "misc.insights.assumptions.not-loaded", defaultMessage: "chưa tải được", description: "Khi chưa tải được giá trị hiện tại (chữ thường, ghép vào câu)" },
  minutes: { id: "misc.insights.assumptions.minutes", defaultMessage: "Phút làm tay mỗi bước", description: "Nhãn ô số phút làm tay mỗi bước" },
  rate: { id: "misc.insights.assumptions.rate", defaultMessage: "Chi phí nhân công (USD/giờ)", description: "Nhãn ô chi phí nhân công" },
  token: { id: "misc.insights.assumptions.token", defaultMessage: "Giá token (USD/1k)", description: "Nhãn ô giá token" },
  saveError: { id: "misc.insights.assumptions.save-error", defaultMessage: "Không lưu được giả định — có thể bạn thiếu quyền metrics.write.", description: "Lỗi lưu giả định" },
  invalid: { id: "misc.insights.assumptions.invalid", defaultMessage: "Giá trị phải là số không âm.", description: "Lỗi validate: phải là số không âm" },
  saving: { id: "misc.insights.assumptions.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  save: { id: "misc.insights.assumptions.save", defaultMessage: "Lưu giả định", description: "Nút lưu giả định" },
  saved: { id: "misc.insights.assumptions.saved", defaultMessage: "Đã lưu.", description: "Thông báo đã lưu" },
});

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
      <h3 className="text-sm font-semibold text-ink">{t(MSG.heading)}</h3>
      <p className="mt-1 text-xs leading-5 text-muted">
        {t(MSG.intro, {
          current: current
            ? t(MSG.currentValues, {
              minutes: String(current.manual_minutes_per_step),
              rate: String(current.loaded_labor_rate_usd),
              price: String(current.token_price_per_1k_usd),
            })
            : t(MSG.notLoaded),
        })}
      </p>

      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Field id="roi-minutes" label={t(MSG.minutes)}>
          <TextInput id="roi-minutes" type="number" min={0} value={minutes} onChange={(e) => setMinutes(e.target.value)} />
        </Field>
        <Field id="roi-rate" label={t(MSG.rate)}>
          <TextInput id="roi-rate" type="number" min={0} value={rate} onChange={(e) => setRate(e.target.value)} />
        </Field>
        <Field id="roi-token" label={t(MSG.token)}>
          <TextInput id="roi-token" type="number" min={0} step="0.001" value={tokenPrice} onChange={(e) => setTokenPrice(e.target.value)} />
        </Field>
      </div>

      {save.isError && (
        <div className="mt-3">
          <ErrorNote message={t(MSG.saveError)} />
        </div>
      )}
      {invalid && (
        <div className="mt-3">
          <ErrorNote message={t(MSG.invalid)} />
        </div>
      )}

      <div className="mt-3 flex items-center gap-3">
        <Button disabled={empty || invalid || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? t(MSG.saving) : t(MSG.save)}
        </Button>
        {save.isSuccess && <span className="text-xs text-status-ok" role="status">{t(MSG.saved)}</span>}
      </div>
    </div>
  );
}
