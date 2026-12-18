"""The aegis (Higress) transport tier: where a ``transport='aegis'`` server is dialled and
how its tool errors read (spec mcp-aegis-jira-confluence R-5 prerequisite, R-14).

Harness component (rules.md §0): **Tool** — the hub reaches a company system through ONE
registry path; this module holds only what is particular to the aegis wire, so neither
``mcp_wire`` (generic MCP) nor a server name ever carries it.

Why it exists
=============
* **Endpoint at call time (R-14).** ``<AGENTOS_MCP_AEGIS_BASE_URL>/mcp/<aegis key>`` when
  the deployment sets the base, else the server row's own ``base_url`` (the kind mock).
  The aegis key is the server's ``server_key``, unless the pack declares ``aegis_server``
  (access-request-chat-self-service R-21: ``jira-requester-read`` is served at aegis's
  client-pat ``jira``); the seed writes that path onto the row, and the hub reads it back
  from the row (:func:`aegis_endpoint`), so no column records it. The seed writer and the
  hub both use :func:`aegis_endpoint`, so switching an environment from mock to real
  aegis is a setting change — no re-seed of the rows.
* **Upstream status (probe 2026-10-27, OQ-3).** aegis forwards an upstream HTTP error as
  a TOOL error (``isError: true``) whose text is ``call failed, status: <n>, response:
  <upstream body>`` — e.g. Jira ``404 {"errorMessages":["The user named 'x' does not
  exist"]}``. :func:`upstream_status` is the ONE parser of that text.
* **"Not found" is data, when the contract says so.** A READ tool whose platform contract
  (its stored ``output_schema``) declares :data:`ABSENT_KEY` — e.g. ``[404]`` on a user
  lookup — reads that upstream status as its ABSENT answer: the smallest object the
  contract accepts (every required array empty, nothing else). A deterministic guard can
  then say "the account does not exist" instead of the run failing with a technical
  error. A write never gets this (a failed write is never "nothing to do"), and an
  undeclared status stays the error it was.
* **Absent vs. empty, when the contract says so.** An absent answer can equal a real one
  (Confluence: an account with no group and a missing account both read ``{"items": []}``).
  A contract that declares :data:`PRESENCE_KEY` (a boolean property's name, e.g.
  ``"found"``) gets that field ``false`` on its absent answer and ``true`` on every other
  answer (:func:`presence_view`, applied by ``mcp_wire.contract_view`` — the one normaliser
  of the hub and the golden engine), so a guard reads ``<step>.found``.
* **Refused PAT.** Upstream 401/403 read as ``auth`` / ``not_permitted`` with the
  contract codes ``upstream_unauthorized`` / ``upstream_forbidden`` (the SDK vocabulary,
  ``mcp_wire.TOOL_ERROR_REASONS``), so the hub's person-PAT rule
  (``mcp_person_pat.refused_by_system``) tells "the system did not accept this PAT" (a
  wait: register it again) from "this PAT has no permission" (final, R-11 b).
* **Content refused / busy (#2420).** Upstream 422 reads as ``invalid_arguments`` (business,
  final) and 503 as ``upstream_unavailable`` (system, retried by the activity) —
  :data:`CALL_STATUS_REASONS`; the message text is unchanged.
* **The system's business code (#2302 F-101).** A refusal whose upstream body names an error
  code — ``{"code": …}`` or the ABP envelope ``{"error": {"code": …}}`` — of the bounded
  shape ``workflow_step_policy.UPSTREAM_CODE_RE`` (e.g. PIS ``PISCoreAPI:00404`` "no
  transaction") keeps THAT code on ``McpCallError.upstream_code`` (:func:`upstream_code`), so
  a step can still read it after the hub replaces the message with a neutral sentence
  (``mcp_item_actor_sso``, #2082). Nothing else of the body (message, details,
  validationErrors) is kept there; a code of any other shape is dropped.

Pure (no I/O); the offline golden engine applies the same :func:`absent_output`.
"""
from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any, Callable

from services.infra.object_key_scope import TENANT_ARG

if TYPE_CHECKING:
    from .mcp_policy import McpToolPolicy

#: Platform contract key (a READ tool's ``output_schema``): the upstream HTTP statuses
#: that mean "the thing looked up does not exist" — answered as :func:`absent_output`.
ABSENT_KEY = "x-agentos-absent-on"

#: Platform contract key (an ``output_schema``): the name of a boolean property that says
#: whether the thing looked up exists — ``false`` only on the absent answer.
PRESENCE_KEY = "x-agentos-presence"

#: aegis/Higress text of an upstream failure (probe 2026-10-27): ``call failed, status: 404,
#: response: {...}``. Anchored: an upstream body that merely mentions it is not a status.
_STATUS_RE = re.compile(r"^\s*call failed, status:\s*(\d{3})\b")
_ERROR_CODE_RE = re.compile(r"[A-Z][A-Z0-9_]{2,63}")
_MESSAGE_RE = re.compile(r'"message"\s*:\s*"((?:[^"\\]|\\.)*)("?)')

#: Upstream statuses that are about the CALLER's credential (R-11 b), not the call:
#: ``(reason, contract code)``.
STATUS_REASONS: dict[int, tuple[str, str]] = {401: ("auth", "upstream_unauthorized"),
                                              403: ("not_permitted", "upstream_forbidden")}

#: Upstream statuses about the CALL itself that carry a bounded class (#2420, aegis#311): a 422
#: is the system's final "cannot process this content" (e.g. jira-files ``image_not_shrinkable``
#: / ``image_unreadable`` / ``image_too_many_pixels``) ⇒ ``invalid_arguments`` — a business answer
#: (``run_faults``), never repeated (``mcp_args_check.call_is_final``); a 503 is the system's
#: "unavailable for now" (jira-files ``image_busy``) ⇒ ``upstream_unavailable`` — a system fault,
#: the reason stays ``http`` so the activity's own retries apply as before. A step reads the code
#: (``for_each`` ``report[].code``), never the text. Any other status keeps the generic path.
CALL_STATUS_REASONS: dict[int, tuple[str, str]] = {422: ("schema", "invalid_arguments"),
                                                   503: ("http", "upstream_unavailable")}

#: The path an aegis server is served at under the base (``/mcp/<aegis key>``).
MCP_PATH = "/mcp/"

#: Grammar of an aegis server key (``aegis_server``) — the pack's server-key grammar
#: (``WorkerPackSlug`` of ``contracts/schemas/worker-pack.schema.json``).
AEGIS_KEY_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def declared_aegis_server(server: dict[str, Any]) -> str | None:
    """A pack server's ``aegis_server`` (the aegis key it is served at), or ``None`` when
    it declares none. Raises ``ValueError`` on a key outside :data:`AEGIS_KEY_RE`, or on a
    server whose ``transport`` is not ``aegis`` (the field means nothing there)."""
    value = server.get("aegis_server")
    if value is None:
        return None
    key = server.get("server_key")
    if server.get("transport") != "aegis":
        raise ValueError(f"server {key!r} declares aegis_server but its transport is not "
                         "'aegis'")
    if not (isinstance(value, str) and AEGIS_KEY_RE.fullmatch(value)):
        raise ValueError(f"server {key!r}: aegis_server {value!r} must match "
                         f"{AEGIS_KEY_RE.pattern}")
    return value


def aegis_endpoint(server_key: str, row_base_url: str | None,
                   aegis_server: str | None = None) -> str:
    """Where ``server_key`` (``transport='aegis'``) is dialled NOW (``""`` when nowhere —
    the caller refuses).

    Deployment aegis base set: ``<base>/mcp/<aegis_server>`` when the caller passes the
    declared key (the seed); else the row's ``base_url`` when it already is
    ``<base>/mcp/<key>`` (the seed wrote the declared key there); else
    ``<base>/mcp/<server_key>``. No base: the row's own ``base_url`` (the kind mock)."""
    from services.api.config_integrations import get_mcp_aegis_base_url

    base = get_mcp_aegis_base_url()
    if not base:
        return str(row_base_url or "")
    served = f"{base}{MCP_PATH}"
    if aegis_server:
        return f"{served}{aegis_server}"
    row = str(row_base_url or "")
    if row.startswith(served) and AEGIS_KEY_RE.fullmatch(row[len(served):]):
        return row
    return f"{served}{server_key}"


def wire_arguments(policy: McpToolPolicy, arguments: dict[str, Any]) -> dict[str, Any]:
    """Copy the arguments and carry the run tenant to opted-in Aegis servers (mail-worker AD-8)."""
    outgoing = arguments.copy()
    if policy.transport == "aegis" and policy.zone != "external" and policy.tenant_via_args:
        outgoing[TENANT_ARG] = policy.tenant_id
    else:
        outgoing.pop(TENANT_ARG, None)
    return outgoing


def _texts(result: dict[str, Any]) -> list[str]:
    return [str(c.get("text") or "") for c in (result.get("content") or [])
            if isinstance(c, dict) and c.get("type") == "text"]


def upstream_status(result: dict[str, Any]) -> int | None:
    """The upstream HTTP status of an aegis tool error, else ``None`` (not an error, or a
    text that is not aegis's ``call failed, status: <n>`` form)."""
    if not isinstance(result, dict) or not result.get("isError"):
        return None
    texts = _texts(result)
    match = _STATUS_RE.match(texts[0]) if texts else None
    return int(match.group(1)) if match else None


def upstream_code(text: str) -> str:
    """The upstream business error code of an aegis error text (``call failed, status: <n>,
    response: <body>``): the body's ``code`` or ``error.code`` when it is a whole match of
    ``UPSTREAM_CODE_RE``, else ``""`` (no body, not JSON, no code, or any other shape)."""
    from ..workflow_step_policy import UPSTREAM_CODE_RE

    head, sep, body = text.partition("response:")
    if not sep or not _STATUS_RE.match(head):
        return ""
    try:
        parsed, _ = json.JSONDecoder().raw_decode(body.strip())
    except ValueError:
        return ""
    if not isinstance(parsed, dict):
        return ""
    nested = parsed.get("error")
    for code in (parsed.get("code"), nested.get("code") if isinstance(nested, dict) else None):
        if isinstance(code, str) and UPSTREAM_CODE_RE.fullmatch(code):
            return code
    return ""


def system_code(text: str) -> str:
    """``<status>:<errorCode>`` of an aegis error text whose body names an ``errorCode`` in
    capitals (``404:FILE_NOT_FOUND``); ``429:`` for a 429 that names none (the gateway in
    front of the system answers it too); else ``""``. For a caller that must tell the system's
    refusals apart (``folder_transfer_refusal.system_answer``); outside
    ``UPSTREAM_CODE_RE``, so a step report does not show it."""
    head, _, body = text.partition("response:")
    match = _STATUS_RE.match(head)
    if not match:
        return ""
    try:
        parsed, _ = json.JSONDecoder().raw_decode(body.strip())
    except ValueError:
        parsed = None
    code = parsed.get("errorCode") if isinstance(parsed, dict) else None
    if isinstance(code, str) and _ERROR_CODE_RE.fullmatch(code):
        return f"{match.group(1)}:{code}"
    return "429:" if match.group(1) == "429" else ""



def body_codes(text: str) -> frozenset[str]:
    """Every code the error body names, however it is written: ``errorCode``, ``code``,
    ``error.code``, and ``error`` when it is a code in capitals itself (Inside:
    ``{"error": "EMPLOYEE_NOT_FOUND", …}``), not a sentence."""
    try:
        parsed, _ = json.JSONDecoder().raw_decode(text.partition("response:")[2].strip())
    except ValueError:
        return frozenset()
    if not isinstance(parsed, dict):
        return frozenset()
    error = parsed.get("error")
    named = [parsed.get("errorCode"), parsed.get("code")]
    if isinstance(error, dict):
        named.append(error.get("code"))
    elif isinstance(error, str) and _ERROR_CODE_RE.fullmatch(error):
        named.append(error)
    return frozenset(str(code) for code in named if code not in (None, ""))


def system_message(text: str) -> str:
    """The ``message`` beside the ``errorCode`` in an aegis error text, as the system wrote it:
    outside text, to be shown and never decided on; ``""`` when there is none. The text may be
    cut (``[:300]``), so a body that no longer parses is searched for it, and a cut message
    loses its last word and ends in ``…``."""
    body = text.partition("response:")[2].strip()
    whole = json.JSONDecoder(strict=False)
    try:
        parsed, _ = whole.raw_decode(body)
        message = parsed.get("message") if isinstance(parsed, dict) else None
    except ValueError:
        match = _MESSAGE_RE.search(body)
        try:
            message = whole.decode(f'"{match.group(1)}"') if match else None
        except ValueError:  # an escape JSON does not know, or half of one
            message = None
        if message and not match.group(2):
            message = message.rpartition(" ")[0] + "…"  # half a word may be half an email
    return message if isinstance(message, str) else ""


def _is_array(prop: Any) -> bool:
    kind = prop.get("type") if isinstance(prop, dict) else None
    return kind == "array" or (isinstance(kind, list) and "array" in kind)


def absent_output(schema: Any, status: int | None,
                  codes: frozenset[str] = frozenset()) -> dict[str, Any] | None:
    """The ABSENT answer of a contract that declares ``status`` in :data:`ABSENT_KEY`, or
    ``"<status>:<CODE>"`` for every one of the body's ``codes`` (an op's ``absent_on``, #3307):
    ``{<required array>: []}`` (``{}`` when nothing is required). ``None`` when the status
    is not declared, or a required field is not an array (nothing honest to answer —
    the call stays an error)."""
    if not isinstance(schema, dict) or status is None:
        return None
    declared = schema.get(ABSENT_KEY)
    if not isinstance(declared, list) or not (
            status in declared
            or codes and all(f"{status}:{code}" in declared for code in codes)):
        return None
    props = schema.get("properties") or {}
    required = [str(name) for name in schema.get("required") or []]
    if not all(_is_array(props.get(name)) for name in required):
        return None
    absent: dict[str, Any] = {name: [] for name in required}
    presence = _presence_field(schema)
    if presence:
        absent[presence] = False
    return absent


def _presence_field(schema: Any) -> str | None:
    field = schema.get(PRESENCE_KEY) if isinstance(schema, dict) else None
    return field if isinstance(field, str) and field else None


def presence_view(output: Any, schema: Any) -> Any:
    """``output`` with the contract's presence field set to ``true`` when the answer did
    not already say (the absent answer carries ``false``), and every absent property that
    declares a ``default`` read as it (``mcp_output_defaults``, hr-07a AD-37). No
    declaration ⇒ unchanged."""
    from .mcp_output_defaults import fill_declared_defaults

    output = fill_declared_defaults(output, schema)
    field = _presence_field(schema)
    if not field or not isinstance(output, dict) or field in output:
        return output
    return {**output, field: True}


def tool_error_hook(*, qualified: str, output_schema: Any,
                    is_write: bool) -> Callable[[dict[str, Any]], dict[str, Any] | None]:
    """The hub's reading of an aegis tool error (``mcp_wire.tool_output(tool_error=…)``):
    a READ's declared absent status ⇒ the absent answer; 401/403 ⇒ the credential reasons;
    422/503 ⇒ :data:`CALL_STATUS_REASONS`; a body naming an ``errorCode`` ⇒ the generic error
    with it on ``upstream_code`` (:func:`system_code`); anything else ⇒ ``None`` (the generic
    path)."""
    from .mcp_client_hub import McpCallError
    from .mcp_wire import _tool_error_meta

    def hook(result: dict[str, Any]) -> dict[str, Any] | None:
        status = upstream_status(result)
        if status is None:
            return None
        text = (_texts(result) or [""])[0]
        absent = None if is_write else absent_output(output_schema, status, body_codes(text))
        if absent is not None:
            return absent
        refusal = STATUS_REASONS.get(status) or CALL_STATUS_REASONS.get(status)
        named = system_code(text)
        if refusal:
            raise McpCallError(f"{qualified} báo lỗi: {text[:300]}", reason=refusal[0],
                               code=refusal[1],
                               upstream_code=upstream_code(text) or named)
        if named:  # the generic error of ``mcp_wire.tool_output``, plus the system's code
            reason, retryable, code = _tool_error_meta(result)
            raise McpCallError(f"{qualified} báo lỗi: {text[:300]}", reason=reason,
                               retryable=retryable, code=code, upstream_code=named)
        return None

    return hook


__all__ = ["ABSENT_KEY", "AEGIS_KEY_RE", "CALL_STATUS_REASONS", "PRESENCE_KEY",
           "STATUS_REASONS", "absent_output",
           "aegis_endpoint", "body_codes", "declared_aegis_server", "presence_view",
           "tool_error_hook",
           "system_code", "system_message", "upstream_code", "upstream_status", "wire_arguments"]
