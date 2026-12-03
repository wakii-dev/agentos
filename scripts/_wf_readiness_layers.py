"""The 8 gap layers of ``scripts/wf_readiness.py`` (spec wf-readiness R-2, §Design table).

Each ``check_<layer>`` is a pure function ``(ctx, subject, sources) -> list[Gap]`` over
the COMPILED workflow (``loader.published_definition`` on the resolved usages — exactly
what pack_lint judges) and the loaded :class:`Sources`. A layer reads ONE evidence per
question and emits ``ok`` as well as ``missing`` / ``unknown`` (the report shows what was
checked). A rule pack_lint already owns is CALLED, never restated, and its ``Finding``
is wrapped into a ``Gap``: ``planned_tool`` + ``recording`` (``_pack_lint_readiness.
check_readiness``, asked as if the workflow were ``published`` — readiness for the real
run is the same question), ``skill_ref`` (``resolve_usages``), ``follow_up``
(``_pack_lint_follow_up``), ``golden`` (``_pack_lint_workflow.check_golden``), ``approval``
(``check_approvals``), ``rai`` (``check_rai`` / ``effective_level``).

Layer → evidence → owner (defaults in ``_wf_readiness_report.LAYER_OWNER``):

* ``tool`` (mcp_team) — per ``mcp_call`` step: catalog row · PLANNED · mock fixture
  (validated) has the tool · ``verified_against`` · registry endpoint status ·
  tenant server row enabled;
* ``skill`` (agentos) — usage resolves to a published library definition · follow-ups ·
  ``declared_gaps[kind=capability]``;
* ``table`` (data_owner) — every ``${table.<name>}`` the workflow binds: table exists ·
  ``provenance`` (absent ⇒ unknown, synthetic ⇒ missing) · ``declared_gaps[kind=data]``;
* ``file`` (business) — every ``definition.inputs[type=file|file[]]``: ``provenance`` ·
  ``declared_gaps[kind=file]``;
* ``structure`` (builder) — a template-built pack has its draft ·
  ``declared_gaps[kind=structure|other]``;
* ``env`` (devops) — per server: the env keys its transport needs are in every env.ci
  diff file · a credential pair per tenant;
* ``test`` (agentos) — golden + ``_broken`` sibling · an e2e lane names the workflow ·
  no replay step without a recording;
* ``governance`` (builder) — ``status`` published · approval steps carry ``approver_role``
  · gated writes have an approval ancestor · RAI record at L3+.

No use-case name lives here (P1.2): every subject is read from the pack.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from _pack_lint_checks import Finding
from _pack_lint_follow_up import check_follow_ups
from _pack_lint_readiness import check_readiness
from _pack_lint_workflow import (
    RAI_FLOOR, check_approvals, check_golden, check_rai, effective_level, mcp_targets,
)
from _wf_readiness_report import Gap, gap
from _wf_readiness_sources import (
    TEMPLATE_BUILDER, Sources, draft_path, e2e_mentions, env_keys_for, fixture_tool,
    load_fixture, tool_verified_against,
)

from services.runtime.workforce_seed import pack_v2

_TABLE_REF = re.compile(r"\$\{table\.([A-Za-z_][A-Za-z0-9_]*)\}")
_FILE_TYPES, _ENDPOINT_READY = ("file", "file[]"), "verified"
#: ``declared_gaps[].kind`` → layer (spec R-5: the only channel for a gap the pack cannot
#: infer; ``other`` is listed with the structure of the pack).
_DECLARED_KIND_LAYER = {"capability": "skill", "data": "table", "file": "file",
                        "structure": "structure", "other": "structure"}


@dataclass
class Subject:
    """One workflow as the layers see it (built once by the CLI)."""

    pack: dict
    workflow: dict
    #: usages resolved against the library on disk (``resolve_usages``)
    steps: list
    #: compiled definition (``loader.published_definition``)
    definition: dict
    #: findings of ``resolve_usages`` (``skill_ref``)
    usage_findings: list[Finding] = field(default_factory=list)
    where: str = "$.workflow"
    #: the tenant instance (``${tenant.*}`` bound, hr-12-fptshop-tenant R-2); None = all
    tenant: str | None = None

    @property
    def wf_id(self) -> str:
        return str(self.workflow.get("id"))

    @property
    def pack_id(self) -> str:
        return str(self.pack.get("pack_id"))

    @property
    def authoring_path(self) -> str:
        return f"services/runtime/workforce_seed/packs/authoring/{self.pack_id}.json"

    def tenants(self) -> list[str]:
        """Install tenants; an uncomputable scope raises (PackShapeError → CLI exit 4)."""
        return [self.tenant] if self.tenant else sorted(pack_v2.workflow_scope(self.pack,
                                                                              self.wf_id))


def _step_of(where: str) -> str | None:
    """The step id a pack_lint ``Finding.where`` names (``.steps.<id>`` / ``.step[<id>]``)."""
    match = re.search(r"\.steps?\.([A-Za-z0-9_]+)$|\.step\[([A-Za-z0-9_]+)\]", where)
    return (match.group(1) or match.group(2)) if match else None


def _step_at_index(subject: Subject, where: str) -> str | None:
    """The step id a ``.steps[<i>]`` finding points at (index into the raw steps)."""
    if not (match := re.search(r"\.steps\[(\d+)\]", where)):
        return _step_of(where)
    steps, i = (subject.workflow.get("definition") or {}).get("steps") or [], int(match.group(1))
    return str(steps[i].get("id")) if i < len(steps) and isinstance(steps[i], dict) else None


def _declared(subject: Subject, layer: str) -> list[Gap]:
    """``declared_gaps[]`` of the workflow that belong to ``layer`` — always ``missing``
    (an author lists a gap until it is closed and removed)."""
    out = []
    for i, item in enumerate(subject.workflow.get("declared_gaps") or []):
        kind = str((item if isinstance(item, dict) else {}).get("kind"))
        if kind not in _DECLARED_KIND_LAYER:
            raise ValueError(f"{subject.where}.declared_gaps[{i}].kind={kind!r} not in "
                             f"{sorted(_DECLARED_KIND_LAYER)}")
        if _DECLARED_KIND_LAYER[kind] != layer:
            continue
        ref = str(item.get("ref") or "")
        out.append(gap(layer, "missing", f"declared_gaps[{i}]", str(item.get("text") or ""),
                       ref or f"đóng rồi xoá khỏi workflows[].declared_gaps trong "
                              f"{subject.authoring_path}",
                       owner=str(item.get("owner") or "") or None))
    return out


# ── tool ─────────────────────────────────────────────────────────────────────


def _readiness_findings(ctx, subject: Subject) -> list[Finding]:
    """pack_lint's readiness rule, asked as if the workflow were published."""
    as_published = {**subject.workflow, "status": "published"}
    return check_readiness(as_published, subject.definition, ctx, subject.where)


def check_tool(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    planned = {_step_of(f.where): f for f in _readiness_findings(ctx, subject)
               if f.check == "planned_tool"}
    for step, server, tool in mcp_targets(subject.definition):  # bound: each allowed pair
        sid, name = str(step.get("id")), f"{server}.{tool}"
        if ctx.catalog_tool(server, tool) is None:
            out.append(gap("tool", "missing", name, "không có trong catalog dwf_catalog",
                           "thêm dòng server/tool vào docs/specs/_tools/dwf_catalog.py SERVERS",
                           step=sid))
        else:
            out.append(gap("tool", "ok", name, "có trong catalog dwf_catalog", "—", step=sid))
        if sid in planned:
            out.append(gap("tool", "missing", f"{server} (planned)", planned[sid].message,
                           "chờ đội sở hữu cung cấp MCP; theo dõi docs/integrations/README.md",
                           step=sid))
        out += _fixture_gaps(server, tool, sid)
        out += _endpoint_gaps(sources, server, sid)
        out += _server_gaps(sources, subject, server, sid)
    return out or [gap("tool", "ok", "(không có bước gọi MCP)", "workflow không gọi MCP", "—")]


def _fixture_gaps(server: str, tool: str, sid: str) -> list[Gap]:
    name = f"{server}.{tool}"
    fixture, problem = load_fixture(server)
    hint = (f"thêm tool vào tools/mcp_mock/fixtures/{server}.json "
            "(kiểm: pytest services/tests/test_mcp_mock_contract.py)")
    if fixture is None:
        return [gap("tool", "missing", name, str(problem), hint, step=sid)]
    decl = fixture_tool(fixture, tool)
    if decl is None:
        return [gap("tool", "missing", name, f"fixture {server}.json không có tool {tool}",
                    hint, step=sid)]
    out = [gap("tool", "ok", name, f"fixture {server}.json có tool (hợp đồng mock hợp lệ)",
               "—", step=sid)]
    declared, date = tool_verified_against(decl)
    verify_hint = (f"đối chiếu {name} với hệ thống thật rồi ghi verified_against: "
                   f"YYYY-MM-DD trong tools/mcp_mock/fixtures/{server}.json")
    if not declared:
        out.append(gap("tool", "unknown", f"{name} verified_against",
                       "fixture không có field verified_against", verify_hint, step=sid))
    elif date is None:
        out.append(gap("tool", "missing", f"{name} verified_against",
                       "verified_against=null — chưa đối chiếu với hệ thống thật",
                       verify_hint, step=sid))
    else:
        out.append(gap("tool", "ok", f"{name} verified_against",
                       f"verified_against={date}", "—", step=sid))
    return out


def _endpoint_gaps(sources: Sources, server: str, sid: str) -> list[Gap]:
    env = sources.environment
    subject = f"mcp_endpoints[{server},{env}]"
    hint = ("python scripts/import_mcp_endpoints.py <workbook> --apply --actor <user> "
            f"(status=verified cho {server}/{env})")
    if sources.endpoints is None:
        return [gap("tool", "unknown", subject, "không có export/DB registry (--endpoints/--db)",
                    "python scripts/import_mcp_endpoints.py --export <file> rồi chạy lại "
                    "với --endpoints", step=sid)]
    row = sources.endpoints.get((server, env))
    if row is None:
        return [gap("tool", "missing", subject, "không có dòng registry", hint, step=sid)]
    status = str(row.get("status"))
    evidence = f"status={status}, base_url_set={bool(row.get('base_url_set'))}"
    if row.get("cross_env_of"):
        evidence += f", cross_env_of={row['cross_env_of']}"
    if status != _ENDPOINT_READY:
        return [gap("tool", "missing", subject, evidence, hint, step=sid)]
    return [gap("tool", "ok", subject, evidence, "—", step=sid)]


def _server_gaps(sources: Sources, subject: Subject, server: str, sid: str) -> list[Gap]:
    out = []
    for tenant in subject.tenants():
        name = f"mcp_servers[{tenant},{server}]"
        if sources.servers is None:
            out.append(gap("tool", "unknown", name, "không có export/DB registry",
                           "chạy lại với --endpoints <export> hoặc --db", step=sid))
            continue
        row = sources.servers.get((tenant, server))
        if row is None:
            out.append(gap("tool", "missing", name, "tenant chưa có dòng mcp_servers",
                           f"cài pack {subject.pack_id} vào tenant {tenant} (seed)", step=sid))
        elif not row.get("enabled"):
            out.append(gap("tool", "missing", name, "enabled=false",
                           "bật server trên trang Kết nối hệ thống của tenant", step=sid))
        else:
            out.append(gap("tool", "ok", name,
                           f"enabled=true, transport={row.get('transport') or 'null'}", "—",
                           step=sid))
    return out


# ── skill ────────────────────────────────────────────────────────────────────


def check_skill(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    broken = {_step_at_index(subject, f.where): f for f in subject.usage_findings
              if f.check == "skill_ref"}
    for step in (subject.workflow.get("definition") or {}).get("steps") or []:
        if not (isinstance(step, dict) and "skill_ref" in step):
            continue
        ref = step.get("skill_ref") or {}
        sid, name = str(step.get("id")), f"{ref.get('skill_id')}@{ref.get('version')}"
        if sid in broken:
            out.append(gap("skill", "missing", name, broken[sid].message,
                           "publish definition đó trong library pack (hoặc --library <pack>)",
                           step=sid))
        else:
            out.append(gap("skill", "ok", name, "resolve được definition published trong "
                           "library", "—", step=sid))
    for f in check_follow_ups(subject.workflow, ctx, subject.where):
        out.append(gap("skill", "missing", "follow_up", f.message,
                       "sinh lại pack bằng scripts/pack_from_template.py --finish (bước "
                       "follow-up do library khai báo)", step=_step_at_index(subject, f.where)))
    return out + _declared(subject, "skill")


# ── table ────────────────────────────────────────────────────────────────────


def _provenance_gap(layer: str, name: str, item: dict, evidence_where: str, path: str,
                    step: str | None = None) -> Gap:
    provenance, owner = item.get("provenance"), item.get("owner")
    owner_note = f", owner={owner}" if owner else ", owner chưa ghi"
    if provenance is None:
        return gap(layer, "unknown", name, f"{evidence_where} không có provenance{owner_note}",
                   f"ghi provenance (synthetic|real) + owner cho {name} trong {path}", step=step)
    if provenance == "synthetic":
        return gap(layer, "missing", name, f"provenance=synthetic{owner_note}",
                   f"lấy bản thật từ chủ sở hữu rồi đổi provenance=real trong {path}",
                   step=step)
    if provenance != "real":
        return gap(layer, "unknown", name, f"provenance={provenance!r} không hợp lệ "
                   f"(synthetic|real){owner_note}",
                   f"sửa provenance thành synthetic|real cho {name} trong {path}", step=step)
    return gap(layer, "ok", name, f"provenance=real{owner_note}", "—", step=step)


def _referenced_tables(subject: Subject) -> dict[str, str]:
    """``table name → first step id`` of every ``${table.<name>}`` the workflow binds."""
    out: dict[str, str] = {}
    for step in (subject.workflow.get("definition") or {}).get("steps") or []:
        if not isinstance(step, dict):
            continue
        for name in _TABLE_REF.findall(json.dumps(step, ensure_ascii=False)):
            out.setdefault(name, str(step.get("id")))
    return out


def check_table(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    tables = {str(t.get("name")): t for t in subject.pack.get("tables") or []
              if isinstance(t, dict)}
    out: list[Gap] = []
    refs = _referenced_tables(subject)
    for name, sid in sorted(refs.items()):
        if name not in tables:
            out.append(gap("table", "missing", name, "workflow tham chiếu bảng không có "
                           "trong tables[]", f"thêm bảng vào tables[] của {subject.authoring_path}",
                           step=sid))
            continue
        out.append(_provenance_gap("table", name, tables[name], f"tables[{name}]",
                                   subject.authoring_path, step=sid))
    if not refs:
        out.append(gap("table", "ok", "(không có bảng)", "workflow không bind ${table.*}", "—"))
    return out + _declared(subject, "table")


# ── file ─────────────────────────────────────────────────────────────────────


def check_file(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    inputs = [i for i in (subject.workflow.get("definition") or {}).get("inputs") or []
              if isinstance(i, dict) and str(i.get("type")) in _FILE_TYPES]
    for item in inputs:
        name = str(item.get("name"))
        out.append(_provenance_gap("file", name, item, f"definition.inputs[{name}]",
                                   subject.authoring_path))
    if not inputs:
        out.append(gap("file", "ok", "(không có input file)",
                       "workflow không khai input kiểu file", "—"))
    return out + _declared(subject, "file")


# ── structure ────────────────────────────────────────────────────────────────


def check_structure(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    built_by = str(subject.pack.get("built_by") or "")
    if built_by == TEMPLATE_BUILDER:
        draft = draft_path(subject.pack_id)
        rel = f"services/runtime/workforce_seed/packs/drafts/{draft.name}"
        if draft.is_file():
            out.append(gap("structure", "ok", "draft", f"{rel} tồn tại (pack sinh từ "
                           "template, sửa qua overlay authoring/)", "—"))
        else:
            out.append(gap("structure", "unknown", "draft", f"{rel} không tồn tại — không "
                           "biết pack sinh từ bản xlsx nào",
                           "sinh lại draft bằng scripts/pack_from_template.py từ xlsx gốc"))
    else:
        out.append(gap("structure", "ok", "built_by", f"built_by={built_by or 'không ghi'} "
                       "(pack không sinh từ template)", "—"))
    return out + _declared(subject, "structure")


# ── env ──────────────────────────────────────────────────────────────────────


def _transports(sources: Sources, subject: Subject, server: str) -> set[str | None] | None:
    """Transports of ``server`` across the workflow's tenants; ``None`` without a registry."""
    if sources.servers is None:
        return None
    rows = [sources.servers.get((t, server)) for t in subject.tenants()]
    return {str(r.get("transport")) if r and r.get("transport") else None for r in rows if r}


def check_env(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    servers = sorted({server for _, server, _ in mcp_targets(subject.definition)})
    keys: dict[str, str] = {k: "luôn cần" for k in env_keys_for(None)}
    for server in servers:
        transports = _transports(sources, subject, server)
        if transports is None:
            for key in set(env_keys_for("aegis")) - set(keys):
                out.append(gap("env", "unknown", key, f"không có registry để biết transport "
                               f"của {server}", "chạy lại với --endpoints <export> hoặc --db"))
        else:
            for transport in sorted(t for t in transports if t):
                for key in env_keys_for(transport):
                    keys.setdefault(key, f"transport={transport} ({server})")
        out += _credential_gaps(sources, subject, server)
    diff_dir = "docs/devops-deployment/ci-factory-config-diffs/"
    for key, why in sorted(keys.items()):
        if sources.env_ci is None:
            out.append(gap("env", "unknown", key, f"{why}; không có file *.env.ci.add.yaml",
                           f"ghi {key} vào {diff_dir}<service>.env.ci.add.yaml"))
            continue
        lacking = sorted(f for f, doc in sources.env_ci.items() if key not in doc)
        if lacking:
            out.append(gap("env", "missing", key, f"{why}; thiếu trong {lacking}",
                           f"thêm {key} vào {diff_dir}{lacking[0]} và env.ci (DevOps)"))
        else:
            out.append(gap("env", "ok", key, f"{why}; có trong {sorted(sources.env_ci)}", "—"))
    return out


def _credential_gaps(sources: Sources, subject: Subject, server: str) -> list[Gap]:
    out = []
    for tenant in subject.tenants():
        name = f"mcp_credentials[{tenant},{server}]"
        if sources.credentials is None:
            out.append(gap("env", "unknown", name, "không có export/DB registry",
                           "chạy lại với --endpoints <export> hoặc --db"))
        elif (tenant, server) in sources.credentials:
            out.append(gap("env", "ok", name, "có credential", "—"))
        else:
            out.append(gap("env", "missing", name, "chưa có credential cho server",
                           "chủ kỹ năng gắn credential trên trang Kết nối hệ thống "
                           "(mcp_credentials)"))
    return out


# ── test ─────────────────────────────────────────────────────────────────────


def check_test(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    golden = str(subject.workflow.get("golden") or "")
    golden_hint = (f"tạo services/tests/fixtures/workflow_golden/{subject.wf_id}.jsonl và "
                   f"{subject.wf_id}_broken.jsonl, khai workflows[].golden")
    findings = check_golden(subject.pack, subject.workflow, ctx, subject.where)
    if findings:
        out += [gap("test", "missing", "golden", f.message, golden_hint) for f in findings]
    elif not golden:  # a v1 pack: pack_lint does not ask, readiness does
        out.append(gap("test", "missing", "golden", "không khai workflows[].golden", golden_hint))
    else:
        out.append(gap("test", "ok", "golden", f"{golden} tồn tại", "—"))
        broken = Path(sources.repo_root) / Path(golden).with_name(
            f"{Path(golden).stem}_broken.jsonl")
        rel = broken.relative_to(sources.repo_root)
        if broken.is_file():
            out.append(gap("test", "ok", "golden_broken", f"{rel} tồn tại", "—"))
        else:
            out.append(gap("test", "missing", "golden_broken", f"{rel} không tồn tại",
                           golden_hint))
    lanes = e2e_mentions(sources, subject.wf_id)
    if lanes:
        out.append(gap("test", "ok", "e2e_lane", f"{subject.wf_id} xuất hiện trong "
                       f"{lanes[:3]}", "—"))
    else:
        out.append(gap("test", "missing", "e2e_lane", f"không lane nào trong scripts/e2e/ "
                       f"nhắc {subject.wf_id}",
                       "thêm workflow vào một lane scripts/e2e/*.py (scripts/e2e-local.sh "
                       "LANES_ALL)"))
    recordings = [f for f in _readiness_findings(ctx, subject) if f.check == "recording"]
    for f in recordings:
        out.append(gap("test", "missing", "recording", f.message,
                       "gắn recording_id từ phiên thật (overlay steps.<id>.inputs."
                       "recording_id)", step=_step_of(f.where)))
    if not recordings:
        out.append(gap("test", "ok", "recording", "không có bước máy thiếu recording", "—"))
    return out


# ── governance ───────────────────────────────────────────────────────────────


def check_governance(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    out: list[Gap] = []
    status = str(subject.workflow.get("status") or "")
    if status == "published":
        out.append(gap("governance", "ok", "status", "status=published", "—"))
    else:
        out.append(gap("governance", "missing", "status", f"status={status or 'không ghi'}",
                       "đặt workflows[].status=published khi mọi lớp khác ok (pack_lint "
                       "planned_tool/recording chặn nếu chưa)"))
    for step in subject.definition.get("steps") or []:
        if not (isinstance(step, dict) and str(step.get("type")) == "approval"):
            continue
        sid, role = str(step.get("id")), step.get("approver_role")
        if role:
            out.append(gap("governance", "ok", "approver_role", f"approver_role={role}", "—",
                           step=sid))
        else:
            out.append(gap("governance", "missing", "approver_role", "bước approval không có "
                           "approver_role", "ghi approver_role cho bước duyệt", step=sid))
    for f in check_approvals(subject.definition, ctx, subject.where,
                             subject.workflow.get("data_classes")):
        out.append(gap("governance", "missing", "approval", f.message,
                       "thêm bước approval phía trên bước ghi L3+ (ADR-0053)",
                       step=_step_of(f.where)))
    level = effective_level(subject.pack, [subject.definition], ctx)
    if level < RAI_FLOOR:
        out.append(gap("governance", "ok", "rai", f"effective level L{level} < L{RAI_FLOOR}: "
                       "không cần RAI", "—"))
    else:
        findings = check_rai(subject.pack, [subject.definition], ctx)
        hint = f"A ký docs/governance/rai/{subject.pack_id}.json cho pack_version hiện tại"
        out += [gap("governance", "missing", "rai", f.message, hint) for f in findings] or [
            gap("governance", "ok", "rai", f"L{level}: RAI record hợp lệ", "—")]
    return out


LAYER_CHECKS: tuple[Any, ...] = (check_tool, check_skill, check_table, check_file,
                                 check_structure, check_env, check_test, check_governance)


def run_layers(ctx, subject: Subject, sources: Sources) -> list[Gap]:
    return [g for check in LAYER_CHECKS for g in check(ctx, subject, sources)]


__all__ = ["LAYER_CHECKS", "Subject", "check_env", "check_file", "check_governance",
           "check_skill", "check_structure", "check_table", "check_test", "check_tool",
           "run_layers"]
