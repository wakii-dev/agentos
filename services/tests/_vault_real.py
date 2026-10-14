"""Loader for the REAL ``SessionVault`` from inside the tests package.

``conftest`` rebinds ``services.runtime.session_vault.SessionVault`` to the in-memory
``TestSessionVault`` at import time so route tests need no database. A suite that must
exercise the PRODUCTION vault (real SQL, real Fernet at rest) therefore loads the
module from source under a private name.

That loader existed twice already (``test_session_vault_entity`` and
``test_session_relogin_inherit``); it lives here so new suites reuse ONE copy.
"""
from __future__ import annotations

import importlib.util
from typing import Any


def load_real_vault_module() -> Any:
    """Exec ``services/runtime/session_vault.py`` under a private module name.

    Does not touch the shared, conftest-monkeypatched module object other tests
    depend on.
    """
    import services.runtime.session_vault as patched

    # Load under a QUALIFIED private name so ``__package__`` is ``services.runtime``:
    # the vault's lazy in-method relative imports (``from .policy import …``,
    # ``from .session_state import …``) then resolve exactly as in production. The
    # module is NOT registered in ``sys.modules``, so the conftest-patched attribute
    # other tests rely on is untouched.
    spec = importlib.util.spec_from_file_location(
        "services.runtime._real_session_vault", patched.__file__
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_real_vault_class() -> Any:
    """The unmonkeypatched ``SessionVault`` class."""
    return load_real_vault_module().SessionVault


def real_vault(*, dsn: str, key: str, monkeypatch: Any) -> Any:
    """A REAL ``SessionVault`` constructed against ``dsn`` with vault key ``key``.

    Goes through the production ``__init__`` (DSN guard + key load + Fernet cipher),
    so the returned object encrypts/decrypts exactly as it does in a pod.
    """
    monkeypatch.setenv("AGENTOPS_DB_URL", dsn)
    monkeypatch.setenv("AGENTOPS_VAULT_KEY", key)
    return load_real_vault_class()()
