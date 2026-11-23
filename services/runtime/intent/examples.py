"""Ground the T0 corpus in REAL data: examples generated from the user's workflows.

Spec tax-reconciliation-onboarding R-2 (closes v3-digital-workforce T-30 for the
workflow half, and TD-0439 "intent corpus empty on the cluster" for the labels
this spec owns). Harness component: **Context** — the router can only route to a
workflow it has examples for, and before this module NOTHING wrote them: a
freshly activated workflow was unreachable from chat except by a pinned label.

Two sources, both DATA, never prompt text:

* **generated** (``origin='generated'``) — when a workflow becomes ``published``
  (teach activation, publish, restore), :func:`refresh_workflow_examples` writes
  ``workflow:<id>`` examples from its NAME + DESCRIPTION and ``status:<id>``
  examples from its name, through deterministic templates. Re-running it
  replaces that workflow's generated rows (an edited name must not leave the old
  wording routing to it); a workflow that is no longer runnable loses them.
* **platform packs** (``origin='seed'``, ``source_ref=pack:platform-chat``) —
  the bare ``teach``, ``status`` and ``out_of_scope`` labels, which no workflow can
  produce.
  Inserted once per tenant (missing rows only), so a warm tenant pays one SELECT.
* **the KB corpus** (``origin='generated'``, ``source_ref=kb_intent_example``) —
  the tenant's real policy questions, mirrored from the KB router's table so
  ``kb:default`` can compete in the same kNN (:func:`sync_kb_examples`).

Every write goes through ``intent.events.upsert_example`` — the ONE writer of
``intent_example`` — and every embedding through ``router.embed`` (same model and
``query`` prefix the gateway embeds a turn with; anything else makes cosine
meaningless, §6.4). Rows are tenant-wide (``owner_sub IS NULL``): RBAC is applied
by the router's ``label = ANY(allowed)``, so an example for a workflow the caller
may not run is never even scored.

Templates are a CLASS of phrasings, not transcripts: the independent golden
(``services/tests/fixtures/intent_golden/chat_routes.json``) is written blind to
them, so the eval measures generalisation (rules §7.3).
"""
from __future__ import annotations

import logging
import re
from typing import Any, Callable, Iterable, Sequence

from prometheus_client import Counter

from .schema_ddl import TABLE_EXAMPLE

logger = logging.getLogger("agentos.runtime.intent.examples")

ORIGIN_GENERATED = "generated"
ORIGIN_SEED = "seed"
#: ``source_ref`` of the platform pack rows (one statement removes them).
PACK_SOURCE_REF = "pack:platform-chat"

#: Commands. ``{name}`` is the workflow name, lower-cased.
WORKFLOW_TEMPLATES: tuple[str, ...] = (
    "{name}", "chạy {name}", "chạy quy trình {name}", "thực hiện {name}",
    "làm {name} giúp em", "bắt đầu {name} hôm nay", "chạy {name} cho em nhé",
)
#: Progress / latest result of ONE named workflow (read-only).
STATUS_TEMPLATES: tuple[str, ...] = (
    "{name} chạy tới đâu rồi", "{name} xong chưa", "{name} đã chạy xong chưa",
    "lần chạy gần nhất của {name}", "kết quả {name} lần gần nhất",
    "{name} có bị lỗi không", "tiến độ {name} hiện tại",
)
#: The same classes typed WITHOUT diacritics ("chay doi soat thue") — a common
#: way people type in chat, and one the embedder places far from the accented
#: form. ``{folded}`` is the name lower-cased and diacritic-folded
#: (``kb_scope.fold``, the KB's own folding). Applied to commands and status.
FOLDED_WORKFLOW_TEMPLATES: tuple[str, ...] = (
    "{folded}", "chay {folded}", "chay quy trinh {folded}", "lam {folded} giup em",
)
FOLDED_STATUS_TEMPLATES: tuple[str, ...] = (
    "{folded} chay toi dau roi", "{folded} xong chua",
)
#: A workflow named by its CODE ("INC-15.1 - Đơn hàng hủy …"): people say the code, not
#: the title ("chạy quy trình INC-15.1 cho ticket TADS-67090"), and a long title is far
#: from that sentence in embedding space. ``{code}`` is the leading code of the name
#: (:data:`CODE_RE`), lower-cased; names without one get none of these (#2147).
CODE_WORKFLOW_TEMPLATES: tuple[str, ...] = (
    "chạy quy trình {code}", "chạy quy trình {code} cho ticket", "khởi chạy {code} cho ticket",
    "làm quy trình {code} cho ticket",
)
CODE_STATUS_TEMPLATES: tuple[str, ...] = ("{code} chạy tới đâu rồi", "{code} xong chưa")
#: ``INC-15.1`` / ``SR-24.01`` / ``WF-W1-01`` (one optional letters+digits block in the middle,
#: spec ams-workflow-name-prefix D-5). Also read by ``grounding.strip_code``.
CODE_RE = re.compile(r"^\s*([A-Za-z]{2,6}(?:-[A-Za-z]{1,4}\d+)?-\d+(?:\.\d+)*)(?=\s|$|[-–:])")
#: Bare labels no workflow can produce. Classes, not transcripts.
PLATFORM_PACK: dict[str, tuple[str, ...]] = {
    "teach": (
        "dạy em một quy trình mới", "em muốn dạy hệ thống một việc mới",
        "tạo một quy trình tự động mới", "dạy việc cho nhân viên số",
        "em muốn tự động hoá việc em làm hằng ngày",
        "tạo nhân viên số mới làm việc này", "thêm một quy trình mới cho em",
        "ghi lại cách em làm để máy làm thay",
        "em muốn giao việc này cho nhân viên số làm",
    ),
    "status": (
        "việc của em chạy tới đâu rồi", "các lượt chạy gần đây của em",
        "việc em vừa giao xong chưa", "kiểm tra tiến độ công việc của em",
        "có việc nào đang chạy không", "hôm qua các việc chạy có lỗi không",
        "lần chạy gần nhất kết quả ra sao", "xem trạng thái các quy trình của em",
    ),
    # TD-2201: requests for work NO capability of the company does — translation,
    # writing code or prose, recipes, food / film / travel tips. Phrased as REQUESTS
    # ("… giúp em", "… nhé") on purpose: a request mood demotes the question family,
    # so without these rows such a turn had no reading but the nearest workflow and
    # was asked "Anh chị muốn làm việc nào ạ?". Classes, not transcripts: the golden
    # turns (``kb_golden_r8_turns.json``, ``factory.jsonl``) are not copied here. An
    # end-turn label still needs ``tau_short_circuit`` on its nearest example to end
    # the turn; below it the turn goes to the KB cascade (stage_a_decide).
    "out_of_scope": (
        "dịch đoạn văn này sang tiếng Anh giúp em", "dịch hộ em email này sang tiếng Hàn nhé",
        "dịch câu này ra tiếng Trung", "viết giúp em một hàm javascript tính tổng các số",
        "viết code java đọc file csv", "viết một đoạn script bash đổi tên file",
        "viết hộ em một bài thơ tặng mẹ", "viết cho em bài văn tả cảnh mùa thu nhé",
        "viết lời chúc sinh nhật cho bạn thân", "gợi ý cho em vài món ăn tối dễ làm",
        "tìm giúp em nhà hàng ngon cho buổi hẹn tối nay", "chỉ em cách nấu canh chua cá",
        "công thức làm bánh flan tại nhà", "cách làm gà kho gừng ngon",
        "gợi ý vài bộ phim hay để xem cuối tuần",
        "lên lịch trình du lịch Đà Lạt 3 ngày giúp em",
    ),
}

#: Description sentences longer than this are cut (the corpus wants a phrase).
_DESC_CHARS = 140

INTENT_EXAMPLES_WRITTEN = Counter(
    "agentos_intent_examples_written_total",
    "intent_example rows written by source (generated from workflows / platform pack)",
    ["source"],
)
INTENT_EXAMPLES_ERRORS = Counter(
    "agentos_intent_examples_errors_total",
    "Failures generating intent examples (the workflow stays reachable by a pinned label)",
    ["stage"],
)

Embed = Callable[[str], Sequence[float]]


def _clean(text: str) -> str:
    return " ".join(str(text or "").split())


def _first_sentence(description: str) -> str:
    text = _clean(description)
    if not text:
        return ""
    head = re.split(r"(?<=[.!?;])\s", text, maxsplit=1)[0].rstrip(".!?; ")
    return head[:_DESC_CHARS].strip()


def workflow_example_texts(name: str, description: str = "") -> dict[str, tuple[str, ...]]:
    """``{"workflow": (...), "status": (...)}`` for one workflow (PURE).

    Deterministic and de-duplicated, so the same row always yields the same
    corpus and a re-run is a no-op at the SQL level.
    """
    from services.runtime.ai.kb_scope import fold

    lowered = _clean(name).lower()
    if not lowered:
        return {"workflow": (), "status": ()}
    folded = fold(lowered)
    commands = [t.format(name=lowered) for t in WORKFLOW_TEMPLATES]
    sentence = _first_sentence(description)
    if sentence:
        commands.append(sentence[0].lower() + sentence[1:])
    commands += [t.format(folded=folded) for t in FOLDED_WORKFLOW_TEMPLATES]
    status = [t.format(name=lowered) for t in STATUS_TEMPLATES]
    code = CODE_RE.match(name or "")
    if code:
        coded = code.group(1).lower()
        commands += [t.format(code=coded) for t in CODE_WORKFLOW_TEMPLATES]
        status += [t.format(code=coded) for t in CODE_STATUS_TEMPLATES]
    status += [t.format(folded=folded) for t in FOLDED_STATUS_TEMPLATES]
    return {"workflow": tuple(dict.fromkeys(commands)),
            "status": tuple(dict.fromkeys(status))}


def _delete_generated(conn: Any, *, tenant_id: str, workflow_id: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            f"DELETE FROM {TABLE_EXAMPLE} WHERE tenant_id = %s AND origin = %s "
            "AND owner_sub IS NULL AND source_ref = %s",
            (tenant_id, ORIGIN_GENERATED, f"workflow:{workflow_id}"))
        removed = cur.rowcount or 0
    conn.commit()
    return int(removed)


def _write(conn: Any, *, tenant_id: str, rows: Iterable[tuple[str, str]],
           origin: str, source_ref: str, embed: Embed) -> int:
    from . import events

    written = 0
    for label, text in rows:
        events.upsert_example(
            conn, tenant_id=tenant_id, label=label, text=text,
            embedding=list(embed(text)), origin=origin, owner_sub=None,
            source_ref=source_ref)
        written += 1
    return written


def ensure_platform_pack(conn: Any, *, tenant_id: str, embed: Embed | None = None) -> int:
    """Insert the missing ``teach`` / ``status`` / ``out_of_scope`` pack rows."""
    from . import router

    wanted = [(label, _clean(text)) for label, texts in PLATFORM_PACK.items()
              for text in texts]
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT label, text FROM {TABLE_EXAMPLE} WHERE tenant_id = %s "
            "AND owner_sub IS NULL AND source_ref = %s",
            (tenant_id, PACK_SOURCE_REF))
        have = {(str(r["label"]), str(r["text"])) for r in cur.fetchall()}
    todo = [pair for pair in wanted if pair not in have]
    if not todo:
        return 0
    written = _write(conn, tenant_id=tenant_id, rows=todo, origin=ORIGIN_SEED,
                     source_ref=PACK_SOURCE_REF, embed=embed or router.embed)
    INTENT_EXAMPLES_WRITTEN.labels(source="platform_pack").inc(written)
    return written


#: Cap on KB rows mirrored per tenant per sync (bounded kNN scan per turn).
MAX_KB_EXAMPLES = 2000


def sync_kb_examples(conn: Any, *, tenant_id: str) -> int:
    """Mirror the tenant's grounded KB questions into the gateway corpus.

    The KB side of the router needs examples as much as the workflow side: with
    ``kb:*`` empty, a policy question can only reach the KB by scoring BELOW
    ``tau_route`` against every workflow example — and same-domain Vietnamese
    sentences rarely do (measured in the stage-1a handoff). See
    ``events.import_kb_examples``.
    """
    from . import events

    added = events.import_kb_examples(conn, tenant_id=tenant_id, cap=MAX_KB_EXAMPLES)
    INTENT_EXAMPLES_WRITTEN.labels(source="kb_corpus").inc(added)
    return added


def refresh_tenant_examples(conn: Any, *, tenant_id: str, embed: Embed | None = None
                            ) -> dict[str, int]:
    """The TENANT-level half of a refresh: the platform pack + the KB mirror.

    Independent of any one workflow (TD-1962), so a batch over N workflows
    (:mod:`.backfill`) runs it ONCE instead of re-syncing ≤ 2 000 KB rows N times.
    Idempotent (missing rows only)."""
    from . import router

    return {"pack": ensure_platform_pack(conn, tenant_id=tenant_id,
                                         embed=embed or router.embed),
            "kb": sync_kb_examples(conn, tenant_id=tenant_id)}


def write_workflow_examples(
    conn: Any, *, tenant_id: str, workflow_id: str, embed: Embed | None = None,
) -> dict[str, int]:
    """The WORKFLOW-level half: regenerate ``workflow:<id>`` + ``status:<id>`` rows.

    Reads the row itself (tenant-scoped) rather than trusting a caller's copy of
    the name, so the corpus describes what is actually stored. A row that is not
    runnable from chat (not ``published``, ephemeral, missing) keeps NO generated
    examples. Returns ``{"removed", "workflow", "status"}``.
    """
    from . import router

    embed_fn = embed or router.embed
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, description, status, ephemeral FROM workflows "
            "WHERE id = %s AND tenant_id = %s", (workflow_id, tenant_id))
        row = cur.fetchone()
    removed = _delete_generated(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    if row is None or str(row["status"]) != "published" or row["ephemeral"]:
        return {"removed": removed, "workflow": 0, "status": 0}
    texts = workflow_example_texts(str(row["name"] or ""), str(row["description"] or ""))
    ref = f"workflow:{workflow_id}"
    counts = {"removed": removed}
    for family in ("workflow", "status"):
        counts[family] = _write(
            conn, tenant_id=tenant_id,
            rows=[(f"{family}:{workflow_id}", text) for text in texts[family]],
            origin=ORIGIN_GENERATED, source_ref=ref, embed=embed_fn)
        INTENT_EXAMPLES_WRITTEN.labels(source="workflow").inc(counts[family])
    return counts


def refresh_workflow_examples(
    conn: Any, *, tenant_id: str, workflow_id: str, embed: Embed | None = None,
) -> dict[str, int]:
    """One publish: :func:`write_workflow_examples` + :func:`refresh_tenant_examples`.

    The publish door's post-commit half calls this (one workflow at a time). A row that
    is not runnable from chat removes its generated examples and skips the tenant half
    (``pack``/``kb`` = 0). Caller decides how to treat an exception; see
    :func:`refresh_workflow_examples_safely` for the activation path.
    """
    counts = write_workflow_examples(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                     embed=embed)
    if counts["workflow"] or counts["status"]:
        counts.update(refresh_tenant_examples(conn, tenant_id=tenant_id, embed=embed))
    else:
        counts.update({"pack": 0, "kb": 0})
    logger.info("intent examples for %s (tenant %s): %s", workflow_id, tenant_id, counts)
    return counts


def refresh_workflow_examples_safely(
    *, tenant_id: str, workflow_id: str, connection: Callable[[], Any],
) -> dict[str, int] | None:
    """Activation-path wrapper: never fails the activation, always counts a miss.

    Degrade-to-resolvable (rules §0 inv. 4): a workflow whose examples could not
    be written is still runnable from chat by a pinned label / clarify choice and
    from ``/runs``; the miss is a metric + an ERROR log, never silent. The
    connection opens HERE (not borrowed from the caller's transaction) so a
    failure cannot roll back the activation it follows.
    """
    try:
        with connection() as conn:
            return refresh_workflow_examples(
                conn, tenant_id=tenant_id, workflow_id=workflow_id)
    except Exception as exc:  # noqa: BLE001 — see docstring; metered + logged
        INTENT_EXAMPLES_ERRORS.labels(stage="refresh").inc()
        logger.error("intent examples for %s (tenant %s) not written: %s",
                     workflow_id, tenant_id, exc)
        return None


__all__ = [
    "CODE_RE", "CODE_STATUS_TEMPLATES", "CODE_WORKFLOW_TEMPLATES", "FOLDED_STATUS_TEMPLATES", "FOLDED_WORKFLOW_TEMPLATES", "MAX_KB_EXAMPLES",
    "ORIGIN_GENERATED", "PACK_SOURCE_REF", "PLATFORM_PACK",
    "STATUS_TEMPLATES", "WORKFLOW_TEMPLATES", "ensure_platform_pack",
    "refresh_tenant_examples", "refresh_workflow_examples",
    "refresh_workflow_examples_safely", "sync_kb_examples", "workflow_example_texts",
    "write_workflow_examples",
]
