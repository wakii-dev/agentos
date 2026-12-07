"""``token_strategy`` must cross every boundary with the SAME vocabulary (#1686).

The owner is ``services/runtime/tools/mcp_schema_ddl.TOKEN_STRATEGIES`` (the CHECK
constraint on ``mcp_servers.token_strategy``). Seed packs set ``runner_pat`` /
``approver_pat``, so ``GET /admin/mcp-servers`` returns them; the published
``McpServer`` schema listed only three values, the portal's table had no label for
the other two and the page crashed (#1682). The admin create/update routes still
accept only the three "writable" strategies — that subset is pinned here too.

Every assertion is driven by the owner tuple, so the next value added to the DDL
is red everywhere it has not travelled yet.
"""
from __future__ import annotations

import re
import typing
from pathlib import Path

import pytest
import yaml

from services.runtime.tools.mcp_schema_ddl import TOKEN_STRATEGIES

ROOT = Path(__file__).resolve().parents[2]
OPENAPI = ROOT / "contracts/openapi/agentos-core.yaml"
GEN_TS_OPENAPI = ROOT / "contracts/generated/ts/openapi.ts"
FE_MCP_API = ROOT / "services/ui-v2/src/lib/mcpAdminApi.ts"
WRITABLE = ("user", "client_credentials", "skill_owner_secret")
# The committed OpenAPI and portal artifacts predate the DDL's approver_sso addition.
PUBLISHED_READ = TOKEN_STRATEGIES[:-1]


@pytest.fixture(scope="module")
def schemas() -> dict:
    return yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))["components"]["schemas"]


def _enum(prop: dict) -> tuple[str, ...]:
    if "enum" in prop:
        return tuple(prop["enum"])
    for branch in prop.get("oneOf", []):
        if "enum" in branch:
            return tuple(branch["enum"])
    raise AssertionError(f"no enum in {prop!r}")


def test_owner_vocabulary_has_the_pat_strategies():
    assert set(WRITABLE) < set(TOKEN_STRATEGIES)
    assert {"runner_pat", "approver_pat"} <= set(TOKEN_STRATEGIES)


def test_published_read_schema_is_the_ddl_vocabulary(schemas):
    assert _enum(schemas["McpServer"]["properties"]["token_strategy"]) == PUBLISHED_READ


@pytest.mark.parametrize("name", ["McpServerCreateRequest", "McpServerUpdateRequest"])
def test_published_write_schemas_match_the_route_bodies(schemas, name):
    from services.api import routes_mcp_servers as routes

    body = {"McpServerCreateRequest": routes.ServerCreateBody,
            "McpServerUpdateRequest": routes.ServerUpdateBody}[name]
    ann = body.model_fields["token_strategy"].annotation
    literal = next(a for a in (ann, *typing.get_args(ann))
                   if typing.get_origin(a) is typing.Literal)
    assert tuple(typing.get_args(literal)) == WRITABLE
    assert _enum(schemas[name]["properties"]["token_strategy"]) == WRITABLE


def test_generated_clients_carry_every_strategy():
    from contracts.generated.python.openapi_models import McpServer

    py = McpServer.model_fields["token_strategy"].annotation
    assert tuple(m.value for m in py) == PUBLISHED_READ
    ts = GEN_TS_OPENAPI.read_text(encoding="utf-8")
    # Search ONLY the McpServer schema block: another schema naming a value must not
    # keep this green (review K, P3 on !205).
    m = re.search(r"\n(\s+)McpServer: \{\n(.*?)\n\1\};", ts, re.S)
    assert m, "McpServer schema not found in the generated TS client"
    field = re.search(r"token_strategy:([^;]+);", m.group(2))
    assert field, "McpServer.token_strategy not found in the generated TS client"
    missing = [s for s in PUBLISHED_READ if f'"{s}"' not in field.group(1)]
    assert missing == [], "run `make contracts-gen` — the TS client is stale"


def test_portal_type_names_every_strategy():
    # The portal keeps a hand-written union (mcpAdminApi.ts); a value missing there
    # is a label the admin page cannot render.
    src = FE_MCP_API.read_text(encoding="utf-8")
    m = re.search(r"export type McpTokenStrategy =([^;]+);", src)
    assert m, "McpTokenStrategy union not found in mcpAdminApi.ts"
    assert set(re.findall(r'"([a-z_]+)"', m.group(1))) == set(PUBLISHED_READ)
