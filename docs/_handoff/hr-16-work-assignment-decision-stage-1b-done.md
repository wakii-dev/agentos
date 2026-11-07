# hr-16-work-assignment-decision — Stage 1 agent B done (T-2: G-1 + G-4)

Plan: `docs/specs/hr-16-work-assignment-decision.html` §Design G-1/G-4. Branch `feat/1930-hr-16-work-assignment-decision`. No commit.

## Exit gate status
- **EKS gate NOT run**: `scripts/test-eks.sh` stops with
  `kube context eks-agentos-dev not found (KUBECONFIG=/Users/llg94th/.kube/agentos-eks-dev.yaml)`.
  The file `~/.kube/agentos-eks-dev.yaml` does not exist on this machine (only `~/.kube/config`).
- Ran locally instead (no DB, `--noconftest`): `test_template_docx_marker.py`, `test_template_marker.py`,
  `test_report_delivery.py`, `test_s2a_library_defs.py` → **118 passed, 1 error**. The error is the
  `pg_store` fixture missing without the repo conftest (needs the EKS PG), not a failure.
- `ruff check` on `services/runtime/report_delivery` + the new test: clean.
- Still to run on EKS: `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_template_docx_marker.py services/tests/test_template_marker.py services/tests/test_report_delivery.py services/tests/test_s2a_library_defs.py -n 4`.

## Files
- new `services/runtime/report_delivery/template_docx_marker.py` (352 lines)
- new `services/tests/test_template_docx_marker.py` (251 lines, 17 tests)
- `renderers.py` (+`_docx_template_bytes`, docx + template branch in `render_delivery`)
- `capabilities.py` (`_template`: docx allowed, requires `mode: "marker"`, needs `input` only)
- `template_store.py` (500 lines, at budget): `.docx` in `ALLOWED_SUFFIXES`, docx fingerprint, `first_difference` branch, object name/content type by suffix
- `template_source.py`: unchanged (`check_header` is reused as is; it runs for `mode == "marker"`).

## Public API (`template_docx_marker`)
- `fill_docx_marker(frame, template: bytes, *, label=...) -> TemplateFill` (`sheet=""`, `rows=len(frame)`)
- `docx_marker_names(content, label) -> list[str]`, `docx_fingerprint(content, label) -> {"document": {"marker_names": [...]}}`,
  `docx_difference(saved, current) -> str | None`, `is_docx(content)`, `object_name_of`, `content_type_of`
- constants `DOCX_PART`, `DOCX_SUFFIX`, `DOCX_TYPE`

## Marker grammar
`{{[a-z0-9_]+}}` in paragraphs (body, table cells). Split over runs is joined per paragraph; value goes in the
first run (format kept); highlight removed from every run the marker touched.
- Repeating row = table row whose every non-empty cell is exactly one `{{name}}`; copied per record, removed for 0
  records; ≥2 such rows → `ValueError`. Rows mixing markers with prose are scalar rows.
- Scalar markers take the group's value; differing values across records → `ValueError` naming the field.
- Marker set ≠ frame columns → `ValueError` naming each field. Malformed `{{…}}`, markers in header/footer,
  `.docm`/vbaProject, oversized, zip-bomb (shared `_guard_decompressed_size`), DTD/entity (defusedxml + lxml no-resolve) → `ValueError`.
- Only `word/document.xml` changes; the rest is byte-identical, re-checked on the produced bytes; leftover marker → error.
- Values: dates `dd/mm/yyyy`, numbers plain, XML-illegal control chars dropped. No CSV-formula prefixing for Word.

## Deviations / notes
- `capabilities.py` change is 8 lines in `_template`; `split_by` is untouched (stage 2).
- The stored-template fingerprint for docx has one pseudo-sheet key `document`; `check_header` compares the marker-name set.
- Real fixture `qdpc-tttc-marked-template.docx` is covered (9 distinct names; 2 records fill in order; 0 records drops the row).
