#!/usr/bin/env python3
"""provision-kb-replay-scope.py — the KB regression-replay identity scope, on any realm.

Spec kb-learning-loop R-3 (handoff ``kb-learning-loop-stage-3-replay.md`` §service identity).
The nightly replay asks the REAL chat door (``POST /kb/chat``) as the tenant's runtime
service identity ``agentos-runtime-<chain>`` (client-credentials, secret
``AGENTOS_KEYCLOAK_CLIENT_SECRET_<CHAIN>``), minted with ``scope=kb-regression-replay``
(``services/runtime/knowledge/kb_regression_replay.py`` → ``keycloak_client.
get_runtime_keycloak_client(tenant, scope=REPLAY_SCOPE)``). The API
(``services/api/_kb_replay_principal.py``) admits ONLY a service principal whose verified
token carries that scope NAME in its ``scope`` claim plus a tenant (the runtime client's
existing ``chain-claim`` mapper) — the audience stays ``agentos-api`` (the runtime client's
existing ``agentos-api-audience`` mapper). So the desired state is:

1. client scope ``kb-regression-replay`` (openid-connect, ``include.in.token.scope=true`` —
   that attribute is what puts the name in the ``scope`` claim; not on the consent screen),
   with NO protocol mapper (it adds no audience and no claim);
2. OPTIONAL on every runtime client — a DEFAULT runtime token (session reads, MCP) never
   carries it, so no other worker call can reach the chatbot as the replay. Found among a
   client's DEFAULT scopes ⇒ FAIL, fixed by hand (this provisioner never removes);
3. verified with Keycloak's own example token of each runtime client's service account:
   ``kb-regression-replay`` in ``scope`` WITH the request, absent WITHOUT it (fail-loud).

Same reconcile, guards and targets as ``provision-mcp-external-scope.py`` (``_optional_scope.py``):

    KC_URL=https://<keycloak> python3 provision-kb-replay-scope.py --plan  < creds
    KC_URL=https://<keycloak> python3 provision-kb-replay-scope.py --apply < creds
    python3 provision-kb-replay-scope.py --apply              # kind, realm agentos

Remote: master-admin creds from env ``KC_ADMIN_USER``/``KC_ADMIN_PASS`` or stdin
``user\\npass`` (never on the CLI, never printed); realm defaults to ain-dev, any other needs
``--allow-realm <same>``. ``--apply`` writes, re-plans (all ``= ok``) and verifies. Exit 1 on
any failure.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))  # sibling modules

import _optional_scope as optional  # noqa: E402
import provision_ain_realm as ain  # noqa: E402,F401 - re-exported for the ops tests

#: MUST equal ``services.runtime.knowledge.kb_regression_identity.REPLAY_SCOPE`` (pinned by
#: ``services/tests/test_kb_replay_scope_provision.py``; ops CLIs do not import services/).
SCOPE = "kb-regression-replay"
RUNTIME_CLIENTS = optional.RUNTIME_CLIENTS

SPEC = optional.OptionalScope(
    name=SCOPE,
    description="KB nightly regression replay identity (spec kb-learning-loop R-3). "
                "OPTIONAL scope of the runtime clients only; the API admits the scope name.",
    mappers=(),
    present=lambda token: SCOPE in optional.token_scopes(token),
    evidence="scope claim %s" % SCOPE,
    observed=lambda token: sorted(optional.token_scopes(token)),
)


def desired_scope() -> dict:
    return SPEC.desired_scope()


def main(argv=None) -> int:
    return optional.main(SPEC, __doc__.splitlines()[0], argv)


if __name__ == "__main__":
    sys.exit(main())
