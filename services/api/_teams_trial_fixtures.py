"""Mode-A trial input fixtures — persisted intake row samples → upload-source skills.

Extracted from ``routes_teams_trial`` (MR !394 package 2B, operation 3) so the route
owner stays inside the 400-LOC route budget. ``routes_teams_trial`` re-imports
``_inject_intake_sample_fixtures`` so its historical import surface keeps resolving.

TD-0053: each upload skill must receive ITS OWN uploaded sample. The persisted
``sample_columns`` is keyed by SLOT id (``intake:<source>`` or the raw input name or a
filename), while a skill is matched by its INPUT NAME (``<skill_id>_upload``) — the two
vocabularies only coincide by luck. The prior code fell back to the FIRST sample in
dict-iteration order for any name it could not match, which is harmless with one source but
cross-assigns source #1's sample to source #2 with ≥2 sources (→ a false downstream
"column absent"). This module now resolves each input to its own slot via a small alias
index and, when ≥2 upload sources are present, FAILS LOUD on an input it cannot resolve
instead of silently taking the first sample.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from services.runtime.ai.sample_source_binding import (
    bind_upload_inputs,
    read_uploaded_samples,
)

logger = logging.getLogger("agentos.api.routes_teams")


class SampleFixtureResolutionError(ValueError):
    """NO upload source could resolve a sample, so the run has nothing to verify.

    Originally (TD-0053) this fired whenever ANY of ≥2 upload inputs could not resolve its own
    sample, because the alternative then was silently assigning the FIRST sample — a
    cross-assignment that feeds source #2's skill the columns of source #1 and surfaces as a
    misleading downstream "column absent".

    spec trial-sample-grounding R-2 (OQ-1 = 1-B) removed the cross-assign entirely: an input
    with no sample is simply left ABSENT, and the trial runner reports THAT skill as
    ``simulated`` with the source named. So a PARTIAL miss no longer refuses the run — the
    branches that do have samples still earn a real verdict. This exception now marks the one
    case where running is pointless: every upload source is missing its sample. Carries the
    first unresolved input so the route can render one actionable "missing sample for source X"
    verdict (degrade-to-resolvable, never silent-wrong)."""

    def __init__(self, *, input_name: str, skill_id: str, skill_name: str,
                 code: str = "MISSING_SAMPLE_FOR_SOURCE") -> None:
        self.input_name = input_name
        self.skill_id = skill_id
        self.skill_name = skill_name
        self.code = code
        super().__init__(
            f"no uploaded sample resolves upload input {input_name!r} (skill {skill_id!r}); "
            "with ≥2 upload sources the first sample is NOT a safe fallback"
        )


def _slot_aliases(slot_key: str, file_entries: list[dict]) -> set[str]:
    """Every input-name a sample slot can legitimately serve (TD-0053).

    A slot may be keyed by (a) the upload INPUT NAME directly (``<skill_id>_upload`` — the
    ``sample-columns`` route's ``input_name`` fallback), (b) a FILENAME, or (c) the FE's
    ``intake:<source>`` convention. For (c) the canonical upload-input name the deterministic
    intake builder emits is ``slugify(<source>)_upload`` (``_intake_build_parts.build_ingest_skill``),
    so recover the source and slugify it — matching the skill's input WITHOUT guessing."""
    aliases = {str(slot_key)}
    for entry in file_entries:
        filename = entry.get("filename")
        if filename:
            aliases.add(str(filename))
    key = str(slot_key)
    if key.startswith("intake:"):
        # slugify lives in the deterministic intake builder (the SAME transform that named
        # the skill's input) — reuse it, do not re-implement (DRY). Lazy import: only paid
        # when a trial actually injects intake samples, not at module import.
        from services.runtime.ai._intake_build_parts import slugify

        canonical = f"{slugify(key[len('intake:'):], fallback='')}_upload"
        if canonical != "_upload":  # skip an empty-slug source
            aliases.add(canonical)
    return aliases


def _slot_frames_and_index(raw_samples: dict) -> tuple[list, dict[str, Any]]:
    """ONE representative frame per slot (first file with a row_sample wins, mirroring the
    prior first-wins ``setdefault``) + an alias→frame index (slot id / filename / canonical
    input name → frame) so an upload input resolves its OWN slot."""
    import pandas as pd

    slot_frames: list = []
    by_alias: dict[str, Any] = {}
    for slot_key, info in raw_samples.items():
        if not isinstance(info, dict):
            continue
        # New shape stores files under ``files[]``; a legacy slot IS the single file entry.
        file_entries = info.get("files")
        if not isinstance(file_entries, list):
            file_entries = [info]
        entries = [e for e in file_entries if isinstance(e, dict)]
        frame = None
        for entry in entries:
            rows = entry.get("row_sample")
            if rows:
                frame = pd.DataFrame(rows)
                break
        if frame is None:
            continue
        slot_frames.append(frame)
        for alias in _slot_aliases(slot_key, entries):
            by_alias.setdefault(alias, frame)
    return slot_frames, by_alias


def _inject_durable_fixtures(
    sample_fixtures: dict, skill_specs: list[dict], sess: dict,
    tenant_id: str, session_id: str, template_files: dict | None = None,
) -> bool:
    """Production intake trial uses exactly the persisted source identity resolver.

    ``template_files`` (when given) collects the resolver's ``{input_name: workbook bytes}``
    so a template report deliverable can fill the uploaded sample (parity with dry-run)."""
    from ._source_sample_resolver import (
        SourceSampleResolutionError, bind_persisted_samples, load_persisted_samples,
    )
    from ._intake_dry_run_read import RECONCILE_DRY_RUN_ROW_CAP

    # spec R-6: a fetch/recording-only team has NO upload source, so there is no persisted
    # UPLOAD sample to resolve — its data comes from the recording replay, not an uploaded
    # file. Skip the persisted-sample gate for it (parity with the non-durable path's
    # ``if not upload_skills: return False``), else the resolver fails the whole Mode-B
    # trial ``not_ready`` even though the taught recording is bound (RC-6 regression).
    _has_upload_source = any(
        isinstance(s, dict) and s.get("skill_type") == "form_upload"
        and any(isinstance(i, dict) and i.get("source") == "upload"
                for i in (s.get("inputs") or []))
        for s in skill_specs
    )
    if not _has_upload_source:
        return False

    intake_spec = sess["intake_spec"]
    try:
        bundle = load_persisted_samples(
            intake_spec, tenant_id, session_id, phase="trial",
            row_cap=RECONCILE_DRY_RUN_ROW_CAP,
        )
        definition = {"steps": [
            {"id": spec.get("skill_id"), "config": {"skill_spec": spec}}
            for spec in skill_specs if isinstance(spec, dict) and spec.get("skill_id")
        ]}
        bound = bind_persisted_samples(bundle, definition)
    except SourceSampleResolutionError as exc:
        from services.runtime.ai._intake_build_parts import slugify

        input_name = f"{slugify(exc.source_name, fallback='')}_upload"
        owner = next((
            spec for spec in skill_specs if isinstance(spec, dict)
            and any(isinstance(inp, dict) and inp.get("name") == input_name
                    for inp in spec.get("inputs") or [])
        ), {})
        raise SampleFixtureResolutionError(
            input_name=input_name, skill_id=str(owner.get("skill_id") or exc.source_name),
            skill_name=exc.source_name, code=exc.code,
        ) from exc
    for skill_id, fixture in bound.fixtures.items():
        current = sample_fixtures.setdefault(skill_id, {})
        inputs = dict(current.get("inputs") or {})
        inputs.update(fixture.get("inputs") or {})
        current["inputs"] = inputs
    if template_files is not None:
        template_files.update(bound.template_files)
    return bool(bound.fixtures)


def _inject_intake_sample_fixtures(
    sample_fixtures: dict, skill_specs: list[dict], sess: dict,
    *, tenant_id: str | None = None, session_id: str | None = None,
    template_files: dict | None = None,
) -> bool:
    """Inject persisted intake row samples into upload-source skills (each its OWN slot).

    Returns ``True`` when at least one real uploaded sample was injected. Raises
    :class:`SampleFixtureResolutionError` when ≥2 upload sources are present and an upload
    input cannot resolve its own uploaded sample (fail-loud vs. cross-assignment)."""
    intake_spec = sess.get("intake_spec") if isinstance(sess, dict) else None
    if (tenant_id and session_id and isinstance(intake_spec, dict)
            and isinstance(intake_spec.get("intake"), dict)):
        return _inject_durable_fixtures(
            sample_fixtures, skill_specs, sess, tenant_id, session_id, template_files,
        )
    raw_samples: dict = {}
    if isinstance(intake_spec, dict):
        raw_samples = intake_spec.get("sample_columns") or {}
    if not raw_samples:
        raw_samples = (sess.get("sample_columns") or {}) if isinstance(sess, dict) else {}
    if not isinstance(raw_samples, dict):
        raw_samples = {}

    slot_frames, by_alias = _slot_frames_and_index(raw_samples)

    # AD-5: the deterministic file↔source link. The Portal stores a taught job's samples
    # under ITS slot ids (``upload_1``) while the composer names the input after the
    # business source (``slugify(name)_upload``), so the alias index above can only match
    # by luck. ``bind_upload_inputs`` resolves the pairing from EVIDENCE (slot id,
    # source-named slot, the filename appearing in the source's own words, or a forced
    # residual) and leaves anything ambiguous unbound — never an order-based assignment.
    bound_samples = bind_upload_inputs(skill_specs, read_uploaded_samples(sess))

    # Upload SOURCES = form_upload skills carrying an ``upload`` input. A team with none (a
    # fetch/recording-only team) is unaffected by everything below (spec R-6).
    upload_skills = [
        s for s in skill_specs
        if isinstance(s, dict) and s.get("skill_type") == "form_upload"
        and any(isinstance(i, dict) and i.get("source") == "upload"
                for i in (s.get("inputs") or []))
    ]
    if not upload_skills:
        return False
    multi_source = len(upload_skills) >= 2

    injected = False
    unresolved: list[tuple[str, str, str]] = []  # (input_name, skill_id, skill_name)
    for spec in upload_skills:
        skill_id = spec.get("skill_id")
        if not skill_id:
            continue
        fixture = sample_fixtures.setdefault(skill_id, {})
        inputs = dict(fixture.get("inputs") or {})
        for inp in spec.get("inputs") or []:
            if not isinstance(inp, dict) or inp.get("source") != "upload":
                continue
            iname = inp.get("name")
            if not iname:
                continue
            frame = by_alias.get(str(iname))
            if frame is None:
                # The AD-5 link: this input's OWN slot, resolved by evidence.
                sample = bound_samples.get(str(iname))
                if sample is not None:
                    frame = by_alias.get(sample.slot_id)
            if frame is None and not multi_source and slot_frames:
                # Exactly ONE upload source ⇒ the lone sample is unambiguously ITS sample
                # (the historical ``intake:<source>``↔``<skill_id>_upload`` alias mismatch).
                # With one frame there is nothing to cross-assign it to.
                frame = slot_frames[0]
            if frame is None:
                # spec trial-sample-grounding R-2 (OQ-1 = 1-B): leave this input ABSENT and
                # record it. Two things this deliberately does NOT do: assign another
                # source's sample (the TD-0053 cross-assign, which surfaces downstream as a
                # bogus "column absent"), and refuse the whole run — the runner marks THIS
                # skill ``simulated`` with the source named, so branches that DO have a
                # sample still earn a real verdict in the same run.
                unresolved.append(
                    (str(iname), str(skill_id), str(spec.get("name") or skill_id))
                )
                inputs.pop(str(iname), None)
                continue
            itype = str(inp.get("type") or "").lower()
            inputs[iname] = [frame] if itype.endswith("[]") else frame
            injected = True
        fixture["inputs"] = inputs

    if not injected and unresolved:
        # NOTHING is verifiable: every upload source is missing its sample, so running would
        # produce a screen of "Mô phỏng" rows and no signal. Refuse the run up front instead
        # (R-2 (b)) — one actionable verdict naming a source to upload.
        iname, skill_id, skill_name = unresolved[0]
        raise SampleFixtureResolutionError(
            input_name=iname, skill_id=skill_id, skill_name=skill_name,
        )
    return injected


async def prepare_trial_sample_fixtures(
    skill_specs: list[dict], sess: dict, *, tenant_id: str, session_id: str,
) -> tuple[dict, bool, dict[str, bytes]]:
    """Synthesize fallback inputs, then overlay exact durable source fixtures.

    Returns ``(fixtures, sample_available, template_files)`` — the last is the uploaded
    sample workbooks keyed by upload input name (empty on the legacy row-sample path,
    which keeps no file bytes)."""
    from services.runtime.ai.sample_data_generator import generate_pipeline_fixtures

    fixtures: dict = {}
    if skill_specs:
        try:
            fixtures = await asyncio.to_thread(generate_pipeline_fixtures, skill_specs)
        except Exception as exc:  # noqa: BLE001 - synthesis is best-effort only
            logger.info("sample-fixture synth failed (%s) — skills run with empty inputs", exc)
    template_files: dict[str, bytes] = {}
    available = _inject_intake_sample_fixtures(
        fixtures, skill_specs, sess, tenant_id=tenant_id, session_id=session_id,
        template_files=template_files,
    )
    return fixtures, available, template_files


def sample_resolution_not_ready(exc: SampleFixtureResolutionError, *, mode: str) -> dict:
    """The fail-loud Mode-A/B trial verdict for an unresolvable upload sample (TD-0053).

    Same ``not_ready`` shape the readiness pre-check emits, so the FE renders it through the
    existing path. Names the source so the user knows WHICH sample to upload."""
    label = exc.skill_name or exc.skill_id
    if exc.code == "AMBIGUOUS_SOURCE_SAMPLE":
        message = f"Nguồn '{label}' có nhiều tệp mẫu nhưng chưa xác định tệp cần dùng."
    elif exc.code == "OBJECT_STORE_UNAVAILABLE":
        message = f"Chưa đọc được tệp mẫu của nguồn '{label}' từ kho lưu trữ. Hãy thử lại."
    else:
        message = f"Tệp mẫu cho nguồn '{label}' chưa sẵn sàng. Hãy tải lại tệp rồi chạy thử."
    return {
        "overall_status": "not_ready",
        "not_ready": True,
        "mode": mode,
        "real_pass": False,
        "any_simulated": False,
        "blocking": [{
            "code": exc.code,
            "severity": "error",
            "where": f"trial.sample.{exc.skill_id}",
            "message": message,
        }],
        "results": [],
    }
