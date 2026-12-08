# redactor_names — is this span a person's name? (GitLab #2840)

Synthetic, PII-free rows (invented names built from "Mẫu" / "Thử" / "Sample" / "Mock…",
invented unit and product names). One JSON object per line in `cases.jsonl`:

| field | meaning |
|---|---|
| `kind` | `full_name_*`, `single_name` and `lower_name_no_marker` are people; every other kind is not a person |
| `text` | the question as a user types it |
| `span` | the substring the row is about |
| `needs` | non-names only: what keeps the span in the clear — `detection` (the redactor's own rules), `vocabulary` (the tenant vocabulary, R-9), `residual` (still masked; a known false positive) |

Scoring (`services/tests/test_redactor_name_detection.py`): a `full_name_*` row passes
when `span` is gone after redaction (recall must be 100%); a non-name row passes when the
redacted text holds no sentinel. `single_name` rows are reported, not gated: one
capitalised word is not a NAME for the redactor by design. `lower_name_no_marker` rows
(a lower-case name whose middle word is not a marker: "lê thu thử") are reported, not
gated either: the lower-case rule needs a middle-name marker (`redactor_patterns.json`
`name_markers`), and these were not masked before #2840 either. `full_name_lower_toned`
rows (middle word "vân") are gated.
