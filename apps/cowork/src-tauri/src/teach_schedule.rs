//! Structured schedule choice for the "Dạy việc" activation wizard.
//!
//! Split out of `teach.rs` to keep that file under the code-health size budget.
//! `TeachScheduleSpec` is validated host-side before it becomes part of the
//! activate body — a bad shape is a named 422, never a silently-wrong schedule.

use serde::{Deserialize, Serialize};

use crate::http::HttpError;

/// Structured schedule choice (freq + weekday/day-of-month + time). `day_of_month`
/// is a JSON number (1–28) or the string `"first"`/`"last"` — kept as a raw
/// `serde_json::Value` so both shapes pass through to the route unchanged.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TeachScheduleSpec {
    pub freq: String,
    pub time: String,
    #[serde(default)]
    pub day_of_week: Option<i64>,
    #[serde(default)]
    pub day_of_month: Option<serde_json::Value>,
}

/// Frequencies the wizard offers (mirrors BE `SCHEDULE_FREQS`).
pub const SCHEDULE_FREQS: &[&str] = &["daily", "weekly", "monthly"];

impl TeachScheduleSpec {
    /// Validates the spec before it becomes part of the activate body. `freq` must be
    /// known; `time` must be `HH:MM`; `weekly` needs a `day_of_week` 0–6; `monthly`
    /// needs a `day_of_month` that is an int 1–28 or `"first"`/`"last"`.
    pub fn validated(self) -> Result<Self, HttpError> {
        if !SCHEDULE_FREQS.contains(&self.freq.as_str()) {
            return Err(HttpError::InvalidInput(format!("freq:{}", self.freq)));
        }
        let t = self.time.trim();
        let ok_time = t.split_once(':').is_some_and(|(h, m)| {
            matches!((h.parse::<u8>(), m.parse::<u8>()), (Ok(h), Ok(m)) if h <= 23 && m <= 59)
        });
        if !ok_time {
            return Err(HttpError::InvalidInput("time".into()));
        }
        match self.freq.as_str() {
            "weekly" => {
                if !matches!(self.day_of_week, Some(d) if (0..=6).contains(&d)) {
                    return Err(HttpError::InvalidInput("day_of_week".into()));
                }
            }
            "monthly" => {
                let ok_dom = match &self.day_of_month {
                    Some(serde_json::Value::String(s)) => s == "first" || s == "last",
                    Some(serde_json::Value::Number(n)) => {
                        matches!(n.as_i64(), Some(d) if (1..=28).contains(&d))
                    }
                    _ => false,
                };
                if !ok_dom {
                    return Err(HttpError::InvalidInput("day_of_month".into()));
                }
            }
            _ => {}
        }
        Ok(self)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_structured_schedule_spec_is_validated_before_the_request() {
        let spec = |json: serde_json::Value| -> TeachScheduleSpec {
            serde_json::from_value(json).unwrap()
        };
        // Accepted shapes.
        assert!(
            spec(serde_json::json!({"freq": "daily", "time": "08:00"}))
                .validated()
                .is_ok()
        );
        assert!(
            spec(serde_json::json!({"freq": "weekly", "time": "08:30", "dayOfWeek": 3}))
                .validated()
                .is_ok()
        );
        for dom in [
            serde_json::json!(15),
            serde_json::json!("first"),
            serde_json::json!("last"),
        ] {
            assert!(
                spec(serde_json::json!({"freq": "monthly", "time": "09:00", "dayOfMonth": dom}))
                    .validated()
                    .is_ok()
            );
        }
        // Refused shapes — named field, never a silently-wrong schedule.
        let bad = [
            serde_json::json!({"freq": "yearly", "time": "08:00"}),
            serde_json::json!({"freq": "daily", "time": "25:00"}),
            serde_json::json!({"freq": "daily", "time": "8h"}),
            serde_json::json!({"freq": "weekly", "time": "08:00"}),
            serde_json::json!({"freq": "weekly", "time": "08:00", "dayOfWeek": 9}),
            serde_json::json!({"freq": "monthly", "time": "08:00"}),
            serde_json::json!({"freq": "monthly", "time": "08:00", "dayOfMonth": 31}),
            serde_json::json!({"freq": "monthly", "time": "08:00", "dayOfMonth": "mid"}),
        ];
        for b in bad {
            assert_eq!(
                spec(b.clone()).validated().unwrap_err().code(),
                "invalid_input",
                "{b}"
            );
        }
    }
}
