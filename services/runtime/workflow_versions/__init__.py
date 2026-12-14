"""Phiên bản Quy trình: semver + ghim (pin) + nạp định nghĩa đã ghim (R-21, T-26).

Bề mặt import DUY NHẤT cho việc đánh số, ghim và nạp phiên bản. Mọi nơi cần
"publish bản mới", "ca làm này chạy bản nào", "nạp định nghĩa của bản đã ghim"
phải đi qua đây — không tự ``INSERT INTO workflow_versions`` và không tự tính số
phiên bản (§13.1.3 canonical path).

Xem :mod:`services.runtime.workflow_versions.store` cho lý do kiến trúc,
:mod:`~.gate` cho chữ ký cổng chất lượng, :mod:`~.seed` cho seed bản mẫu không
ghi đè.
"""
from __future__ import annotations

from ._common import definition_hash
from .gate import (
    DEFAULT_GATE_TTL_SECONDS,
    GateKeyUnavailable,
    GateVerdict,
    sign_gate,
    verify_gate,
)
from .publish import PublishRefused, assert_gate, existing_versions, next_version_for, publish_version
from .published import (
    PublishContext,
    Published,
    is_row_resolvable,
    refresh_published_examples,
    register_pre_publish_hook,
    set_published,
    unregister_pre_publish_hook,
)
from .seed import SEED_PUBLISHED_BY, seed_workflow_templates
from .semver import INITIAL_VERSION, bump_minor, latest, next_version, parse
from .store import (
    DEFAULT_PIN_POLICY,
    PIN_POLICIES,
    SNAPSHOT_PUBLISHED_BY,
    VersionNotFound,
    ensure_pin,
    insert_draft_version,
    is_draft_version,
    load_pinned_definition,
    next_published_version,
    pin_for_request,
    pin_for_run,
    pinned_definition_for_run,
    resolve_pin,
    resolve_pin_for_schedule,
    version_of,
)

__all__ = [
    "DEFAULT_GATE_TTL_SECONDS",
    "DEFAULT_PIN_POLICY",
    "INITIAL_VERSION",
    "PIN_POLICIES",
    "SEED_PUBLISHED_BY",
    "SNAPSHOT_PUBLISHED_BY",
    "GateKeyUnavailable",
    "GateVerdict",
    "PublishContext",
    "PublishRefused",
    "Published",
    "VersionNotFound",
    "assert_gate",
    "bump_minor",
    "definition_hash",
    "ensure_pin",
    "existing_versions",
    "insert_draft_version",
    "is_draft_version",
    "is_row_resolvable",
    "latest",
    "load_pinned_definition",
    "next_published_version",
    "next_version",
    "next_version_for",
    "parse",
    "pin_for_request",
    "pin_for_run",
    "pinned_definition_for_run",
    "publish_version",
    "refresh_published_examples",
    "register_pre_publish_hook",
    "resolve_pin",
    "resolve_pin_for_schedule",
    "seed_workflow_templates",
    "set_published",
    "sign_gate",
    "unregister_pre_publish_hook",
    "verify_gate",
    "version_of",
]
