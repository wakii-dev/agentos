"""The typed ``form`` chat card (plan §2.4) — PURE, no I/O.

Harness component: **Context** (the form asks exactly what the plan still lacks) +
**Validation** (a submitted value is checked against the input's own contract before
it can reach a plan). Split out of :mod:`.chat_cards` (size budget, rules.md §6.2);
``chat_cards.form_from_definition`` re-exports :func:`form_from_definition`, so there
is still ONE form builder for every chat surface (Cowork ``/chat`` and Portal Tím
``/kb/chat``).

Spec ``access-request-chat-self-service``:

* **R-2** — called with ``only`` (the plan's ``missing``), the card holds ONLY the
  inputs the person still has to fill, plus every ``required_with`` input whose
  partner is given and which itself is still empty. Optional inputs are not shown;
  values read from the chat turn go on the confirm card instead. ``advanced`` is
  empty in this mode (every asked input is something the run cannot start without).
* **R-3** — an input flagged ``handoff_only: true`` is never a field, in any mode:
  it exists only so a dispatcher hand-off can pass it.
* **R-21** — an input read from another input that is asked on the same card is shown
  NOT required, with a note naming that input (:func:`derived_from_asked`).
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any, Collection, Iterable, Mapping

from .chat_card_samples import SAMPLE_REF_KEY
from .chat_card_schema import CARD_FORM, validate_card
from .chat_card_values import _coerce, _default_of, _field_type, derive_date

logger = logging.getLogger("agentos.runtime.ai.chat_card_form")

#: Hard cap so one odd definition cannot produce an unrenderable card.
MAX_FIELDS = 24
#: Note on a field whose value was computed from the person's sentence.
_DERIVED_NOTE = ("Suy ra từ câu của anh chị, tính theo múi giờ của đơn vị — "
                 "anh chị sửa được.")


def _name(spec: Mapping[str, Any]) -> str:
    return str(spec.get("name") or spec.get("key") or "").strip()


def _handoff_only(spec: Mapping[str, Any]) -> bool:
    from services.runtime.intent.slots import HANDOFF_ONLY_KEY

    return spec.get(HANDOFF_ONLY_KEY) is True


def _build_field(
    spec: Mapping[str, Any], *, params: Mapping[str, Any], text: str,
    today: date, note: str | None = None, required: bool | None = None,
) -> dict[str, Any]:
    name = _name(spec)
    field_type = _field_type(spec.get("type"))
    if required is None:
        from services.runtime.intent.slots import chat_required

        required = chat_required(spec) or not (spec.get("required") is False
                                               or spec.get("optional") is True)
    source = "default"
    if name in params and params[name] not in (None, ""):
        value: Any = params[name]
        source = "user"
    elif field_type == "date":
        derived = derive_date(text, today=today)
        value = derived.isoformat() if derived else ""
        if derived is not None:
            source = "derived"
            note = note or _DERIVED_NOTE
        else:
            value = _default_of(spec, today=today) or ""
    else:
        value = _default_of(spec, today=today)
    field: dict[str, Any] = {
        "name": name, "type": field_type,
        "label": str(spec.get("label") or spec.get("title") or name),
        "required": bool(required), "value": _coerce(value, field_type),
        "source": source,
    }
    if note:
        field["note"] = str(note)
    sample = spec.get(SAMPLE_REF_KEY)  # put there by chat_card_samples.with_samples
    if field_type == "file" and isinstance(sample, Mapping):
        field["sample"] = dict(sample)
    for key in ("min", "max", "max_length"):
        if spec.get(key) is not None:
            try:
                as_float = field_type == "number" and key != "max_length"
                field[key] = float(spec[key]) if as_float else int(spec[key])
            except (TypeError, ValueError):
                pass
    values = spec.get("values") or spec.get("enum")
    if isinstance(values, list) and values:
        field["values"] = [str(v) for v in values]
        # A field that offers choices IS a picker, whatever the input's declared scalar
        # type (a pack input sourced by ``x-agentos-options-from`` is ``string``): every
        # client draws a picker for ``enum`` only (Cowork FormCardView), so a ``text``
        # field with ``values`` rendered as a free text box (independent review, MR !95).
        if field_type == "text":
            field["type"] = "enum"
        hints = spec.get("value_hints")  # beside ``values`` (slot_options.with_choices)
        if isinstance(hints, list) and len(hints) == len(values):
            field["value_hints"] = [str(h) if h is not None else None for h in hints]
        elif hints is not None:
            logger.debug("form field %s: value_hints ignored (not a list as long as "
                         "values)", name)
    return field


def required_with_open(inputs: Iterable[Any], params: Mapping[str, Any]) -> set[str]:
    """R-2: ``required_with`` inputs a given partner switched on that are still empty.

    The SAME rule and the same "given" test the run-start gate applies
    (``tools/mcp_run_readiness.input_problems``), so the form asks for exactly what
    the run door would otherwise refuse.
    """
    from services.runtime.tools.mcp_run_readiness import REQUIRED_WITH_KEY, _given

    out: set[str] = set()
    for spec in inputs:
        if not isinstance(spec, Mapping):
            continue
        partners = spec.get(REQUIRED_WITH_KEY)
        name = _name(spec)
        if not name or not isinstance(partners, list) or _given(params.get(name)):
            continue
        if any(_given(params.get(str(p))) for p in partners):
            out.add(name)
    return out


def _label(spec: Mapping[str, Any]) -> str:
    return str(spec.get("label") or spec.get("title") or _name(spec))


def derived_from_asked(inputs: Iterable[Any], asked: set[str], params: Mapping[str, Any],
                       notes: Mapping[str, str]) -> dict[str, str]:
    """R-21: ``{input: source label}`` for each asked input declared to be read from
    ANOTHER input (``x-agentos-derive`` ``from_slot`` / ``{slot.x}``) whose source is
    asked on the same card and still empty — the person may leave it blank, the next
    turn reads it from the source. An input with a note (its read failed, or its value
    was refused) is asked as usual. The plan still counts it missing until it is read.
    """
    from services.runtime.intent.slot_derive_spec import (
        DERIVE_KEY, DeriveSpecError, parse, slot_based,
    )
    from services.runtime.tools.mcp_run_readiness import _given

    by_name = {_name(i): i for i in inputs if isinstance(i, Mapping) and _name(i)}
    out: dict[str, str] = {}
    for name in asked:
        raw = (by_name.get(name) or {}).get(DERIVE_KEY)
        if raw is None or name in notes:
            continue
        try:
            derive = parse(raw)
        except DeriveSpecError:
            continue  # refused at seed time; a malformed one is asked as usual
        if not slot_based(derive):
            continue
        source = next((s for s in derive.sources if s in asked and s in by_name
                       and not _given(params.get(s))), None)
        if source is not None:
            out[name] = _label(by_name[source])
    return out


def _derived_hints(inputs: Iterable[Any], from_source: Mapping[str, str]) -> dict[str, str]:
    """#2113: ONE note per source, on the first field read from it (definition order),
    naming the other fields read from the same source — never the same sentence under
    every field. The other fields carry no note (still not required)."""
    labels = {_name(i): _label(i) for i in inputs
              if isinstance(i, Mapping) and _name(i) and not _handoff_only(i)}
    groups: dict[str, list[str]] = {}
    for name in labels:
        if name in from_source:
            groups.setdefault(from_source[name], []).append(name)
    out: dict[str, str] = {}
    for source, names in groups.items():
        others = ", ".join(f"«{labels[n]}»" for n in names[1:])
        out[names[0]] = (f"Để trống ô này và {others}, em tự lấy từ «{source}»." if others
                         else f"Để trống, em tự lấy từ «{source}».")
    return out


def form_from_definition(
    definition: Mapping[str, Any] | None, *, form_id: str, turn_id: str,
    plan_hash: str, title: str, params: Mapping[str, Any] | None = None,
    text: str = "", today: date, submit_label: str = "Tiếp tục",
    only: Iterable[str] | None = None, notes: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """The typed form for a workflow, built from ``definition_json.inputs``.

    The definition is the contract (``intent/plan.py::_workflow_schema`` reads the
    SAME list to decide what is required), so form and plan cannot disagree about
    what the work needs.

    ``only=None`` — every input, ``advanced`` ones in the ``advanced`` bucket
    (friendly-first, rules.md §3.5). ``only=<names>`` — R-2: just those inputs plus
    the open ``required_with`` ones, all in ``fields``. ``notes`` = a reason per
    input (why it is asked again), shown under the field. ``handoff_only`` inputs are
    skipped in both modes (R-3).

    A ``source:"upload"`` input is reconciled to the FORM's file type through the
    SAME helper the Portal run form uses (``spec_inputs.normalize_upload_input_types``,
    spec cowork-run-form-file-upload R-3); the skill_spec's runtime ``type`` is left
    untouched — only the form contract is mapped.

    A ``file`` input carrying ``sample_ref`` (``chat_card_samples.with_samples``, the
    caller's I/O step) becomes the field's ``sample`` (spec run-input-sample-file R-5).
    """
    inputs = (definition or {}).get("inputs")
    if isinstance(inputs, list) and isinstance(definition, Mapping):
        from .spec_inputs import normalize_upload_input_types
        inputs = normalize_upload_input_types(dict(definition), inputs)
    inputs = inputs if isinstance(inputs, list) else []
    given = params or {}
    conditional = required_with_open(inputs, given) if only is not None else set()
    asked = None if only is None else {str(n) for n in only} | conditional
    from_source = {} if asked is None else derived_from_asked(inputs, asked - conditional,
                                                              given, notes or {})
    hints = _derived_hints(inputs, from_source)
    fields: list[dict[str, Any]] = []
    advanced: list[dict[str, Any]] = []
    for spec in inputs:
        if isinstance(spec, str):
            spec = {"name": spec}
        if not isinstance(spec, Mapping) or _handoff_only(spec):
            continue
        name = _name(spec)
        if not name or (asked is not None and name not in asked):
            continue
        hint = hints.get(name)
        built = _build_field(spec, params=given, text=text, today=today,
                             note=(notes or {}).get(name) or hint,
                             required=True if name in conditional
                             else (False if name in from_source else None))
        bucket = advanced if (asked is None and spec.get("advanced")) else fields
        if len(bucket) < MAX_FIELDS:
            bucket.append(built)
    return validate_card({
        "card": CARD_FORM, "form_id": str(form_id), "turn_id": str(turn_id),
        "plan_hash": str(plan_hash), "title": str(title),
        "submit_label": str(submit_label), "fields": fields,
        "advanced": advanced})


# ── a submitted form: check values, ask again (both chat surfaces) ───────────

def value_problems(definition: Mapping[str, Any] | None,
                   values: Mapping[str, Any] | None,
                   lists: Collection[str] = ()) -> dict[str, str]:
    """``{input: reason}`` for each submitted value its input's contract refuses.

    The slot's OWN check (``intent/slots``: ``pattern`` / month shape + ``max_length``,
    and a fixed ``values``/``enum`` list), applied to a value the person typed (a
    ``pattern`` miss reads the input's ``x-agentos-pattern-reason`` when it declares
    one) — a caller value is otherwise taken as is by the gateway. Choices loaded from a tool
    (``x-agentos-options-from``) are checked by ``slot_options.prepare``, not here.
    ``lists`` names the inputs whose text holds several values, one per line (an approval
    card's ``"multiple": true`` field, #2529): the fixed list is checked value by value.
    """
    from services.runtime.intent.slots import (
        KIND_PATTERN, KIND_PATTERN_LIST, KIND_TEXT, _pattern_ok, item_ok, list_values,
        spec_from_input,
    )

    by_name = {_name(i): i for i in (definition or {}).get("inputs") or ()
               if isinstance(i, Mapping) and _name(i)}
    out: dict[str, str] = {}
    for name, value in (values or {}).items():
        spec = spec_from_input(by_name.get(str(name)))
        if spec is not None and spec.kind == KIND_PATTERN_LIST:  # AD-51: each element
            bad = [v for v in list_values(value) if not item_ok(spec, v)]
            if bad:
                label = spec.description or spec.name
                out[spec.name] = (f"«{label}»: {spec.pattern_reason}" if spec.pattern_reason
                                  else f"«{label}»: «{bad[0]}» chưa đúng định dạng — anh chị "
                                  "kiểm tra rồi nhập lại giúp em.")
            continue
        if spec is None or not isinstance(value, str) or not value.strip():
            continue
        label = spec.description or spec.name
        items = [v.strip() for v in value.split("\n") if v.strip()] if name in lists else [value]
        off = next((v for v in items if v not in (spec.choices or ())), None)
        if spec.choices and spec.options_from is None and off is not None:
            out[spec.name] = (f"«{off}» không có trong danh sách «{label}», anh chị "
                              "chọn lại giúp em.")
        elif spec.kind == KIND_PATTERN and not _pattern_ok(spec, value.strip()) \
                and spec.pattern_reason:
            out[spec.name] = f"«{label}»: {spec.pattern_reason}"  # the input's own words
        elif (spec.kind == KIND_PATTERN and not _pattern_ok(spec, value.strip())) or (
                spec.kind == KIND_TEXT and spec.max_length is not None
                and len(value) > spec.max_length):
            out[spec.name] = (f"«{label}» chưa đúng định dạng — anh chị kiểm tra rồi "
                              "nhập lại giúp em.")
    return out


def missing_form(
    definition: Mapping[str, Any], plan: Any, *, title: str, text: str, today: date,
    submitted: Mapping[str, Any] | None = None,
    problems: Mapping[str, str] | None = None, turn_id: str | None = None,
) -> dict[str, Any] | None:
    """The form a chat surface shows when ``plan`` cannot run yet; ``None`` = no field
    to render (the caller keeps its own fallback: Portal's link, Cowork's clarify).
    ``turn_id`` = the turn the form answers (default ``plan.turn_id``).

    Asked: ``plan.missing`` (R-2), every input the person just SUBMITTED (a re-ask
    shows their own values again, so a value is never lost between two forms) and
    every refused one (prefilled with what they typed, with the reason as its note).
    Reasons the gateway attached (``slot_options`` ``slot_reasons``) are notes too.
    """
    from services.runtime.intent.slot_options import REASONS_KEY, shown_params, with_choices

    submitted, problems = dict(submitted or {}), dict(problems or {})
    reasons = dict((getattr(plan, "context_refs", None) or {}).get(REASONS_KEY) or {})
    params = {**shown_params(plan), **{k: submitted[k] for k in problems if k in submitted}}
    card = form_from_definition(
        with_choices(definition, plan), form_id=str(getattr(plan, "target", "")),
        turn_id=str(turn_id or getattr(plan, "turn_id", "")),
        plan_hash=str(getattr(plan, "plan_hash", "")), title=title, params=params,
        text=text, today=today, notes={**reasons, **problems},
        only=(*tuple(getattr(plan, "missing", ()) or ()), *submitted, *problems))
    return card if card["fields"] else None


#: Title/submit copy of the "Sửa" form on a confirm card.
EDIT_SUBMIT_LABEL = "Cập nhật"


def edit_form(
    definition: Mapping[str, Any] | None, plan: Any, *, title: str, today: date,
    text: str = "",
) -> dict[str, Any] | None:
    """The confirm card's "Sửa" form: EVERY input of the workflow, pre-filled with the
    parked plan's own values (``shown_params`` — a loaded choice as its label, the same
    display the confirm rows use). ``None`` = nothing to edit (no definition inputs).

    Display only: the plan and its hash are untouched. A submit re-enters the normal
    planner turn (``ChatBody.form`` → gateway → ``park_confirmation``), so the values
    are re-validated and a NEW plan_hash is minted; nothing here is trusted by confirm.
    """
    from services.runtime.intent.slot_options import shown_params, with_choices

    if not (definition or {}).get("inputs"):
        return None
    card = form_from_definition(
        with_choices(definition, plan), form_id=str(getattr(plan, "target", "")),
        turn_id=str(getattr(plan, "turn_id", "")),
        plan_hash=str(getattr(plan, "plan_hash", "")), title=title,
        params=shown_params(plan), text=text, today=today,
        submit_label=EDIT_SUBMIT_LABEL)
    return card if card["fields"] or card["advanced"] else None


__all__ = ["EDIT_SUBMIT_LABEL", "MAX_FIELDS", "derived_from_asked", "edit_form",
           "form_from_definition", "missing_form", "required_with_open", "value_problems"]
