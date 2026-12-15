"""Spec work-intake T-10 — the deterministic duplicate check (R-14, R-15).

Real PostgreSQL + pgvector (``pg_conn``). The embedder is a double that returns a fixed
unit vector ``Q``; seeded vectors are ``cos·e0 + sin·e1`` so each row's cosine to ``Q``
is exactly the number the test names. Rules covered (each red when removed):

* source A reads only generated/seed workflow examples without ``owner_sub`` of
  published, non-ephemeral workflows, across tenants;
* source B reads other tickets, never drafts / withdrawn / itself; signals;
* source C (lexical) covers workflows without an embedded example — all of them when
  the embedder is down;
* levels strong / possible / none; the embedder failing ⇒ ``unavailable`` (visible),
  and the ack gate still asks; ``strong`` never blocks anything here.
"""
from __future__ import annotations

import json
import math

import pytest

from services.runtime.work_intake import duplicates as dup

T1, T2 = "t_wi_dup_a", "t_wi_dup_b"
SELF = "wi_00000000000000ff"
STORY = {"steps": [{"key": "s1", "where": "internal_system", "system_name": "Bravo",
                    "actions": ["Xuất bảng kê TK 111"], "have_after": "File chênh lệch"}],
         "pain": "mất 3 giờ", "recipient": "Nhóm kế toán"}
TITLE = "Đối soát tiền mặt Bravo"


@pytest.fixture(autouse=True)
def _default_taus(monkeypatch):
    monkeypatch.delenv("AGENTOS_WORK_INTAKE_DUP_TAU_WARN", raising=False)
    monkeypatch.delenv("AGENTOS_WORK_INTAKE_DUP_TAU_STRONG", raising=False)


def _dim(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT format_type(a.atttypid, a.atttypmod) AS t FROM pg_attribute a "
                    "JOIN pg_class c ON c.oid = a.attrelid WHERE c.relname = 'work_intake' "
                    "AND a.attname = 'embedding'")
        return int(cur.fetchone()["t"].split("(")[1].rstrip(")"))


def _vec(dim: int, cos: float) -> list[float]:
    v = [0.0] * dim
    v[0], v[1] = cos, math.sqrt(max(0.0, 1 - cos * cos))
    return v


def _lit(v: list[float]) -> str:
    return "[" + ",".join(str(x) for x in v) + "]"


class _Seed:
    def __init__(self, conn) -> None:
        self.conn, self.dim = conn, _dim(conn)
        with conn.cursor() as cur:
            # The clone may carry boot-seeded rows: start from an empty candidate space.
            cur.execute("DELETE FROM intent_example")
            cur.execute("UPDATE workflows SET ephemeral = TRUE")
            for slug, name in ((T1, "Long Châu"), (T2, "FPTShop")):
                cur.execute("INSERT INTO tenants (slug, display_name) VALUES (%s, %s) "
                            "ON CONFLICT (slug) DO NOTHING", (slug, name))

    def workflow(self, wid: str, *, tenant: str = T1, name: str = "Quy trình",
                 status: str = "published", ephemeral: bool = False, owner: str = "") -> None:
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO workflows (id, tenant_id, name, status, ephemeral, "
                        "owner_sub) VALUES (%s, %s, %s, %s, %s, %s)",
                        (wid, tenant, name, status, ephemeral, owner))

    def example(self, wid: str, cos: float, *, tenant: str = T1, origin: str = "generated",
                owner_sub: str | None = None, text: str | None = None) -> None:
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO intent_example (tenant_id, label, text, origin, "
                        "owner_sub, embedding) VALUES (%s, %s, %s, %s, %s, %s::vector)",
                        (tenant, f"workflow:{wid}", text or f"chạy {wid} {cos}", origin,
                         owner_sub, _lit(_vec(self.dim, cos))))

    def intake(self, iid: str, cos: float, *, status: str = "submitted", tenant: str = T2,
               sub: str = "bob", story: dict | None = None, title: str = "Phiếu khác",
               code: str | None = "", result_files: tuple[str, ...] = ()) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO work_intake (intake_id, code, tenant_id, submitter_sub, "
                "workplace_mode, title, status, story, embedding, assignee_sub, created_at, "
                "updated_at) VALUES (%s, %s, %s, %s, 'office', %s, %s, %s::jsonb, "
                "%s::vector, 'lead.x', NOW(), NOW())",
                (iid, "OS-" + iid[-4:] if code == "" else code, tenant, sub, title, status, json.dumps(story or {}),
                 _lit(_vec(self.dim, cos))))
            for i, name in enumerate(result_files):
                cur.execute("INSERT INTO work_intake_attachments (attachment_id, intake_id, "
                            "tenant_id, role, object_key, file_name, content_type, "
                            "size_bytes, sha256, created_at) VALUES (%s, %s, %s, 'result', "
                            "'k', %s, 't', 1, 'ab', NOW())",
                            (f"wia_{iid[-8:]}{i:08d}", iid, tenant, name))

    def run(self, *, embed=None, title: str = TITLE, story: dict | None = None,
            result_files: tuple[str, ...] = ()):
        self.conn.commit()
        return dup.run_check(self.conn, intake_id=SELF, tenant_id=T2, submitter_sub="bob",
                             title=title, story=STORY if story is None else story,
                             result_files=result_files,
                             embed=embed or (lambda _t: _vec(self.dim, 1.0)))


def _refs(result) -> dict[str, dict]:
    return {c["ref"]: c for c in result.check["candidates"]}


# ── source A ─────────────────────────────────────────────────────────────────

def test_published_workflows_score_by_their_best_example_across_tenants(pg_conn):
    s = _Seed(pg_conn)
    s.workflow("wf_strong", tenant=T1, owner="ann")
    s.example("wf_strong", 0.95, tenant=T1)
    s.example("wf_strong", 0.30, tenant=T1)
    s.workflow("wf_possible", tenant=T2)
    s.example("wf_possible", 0.83, tenant=T2, origin="seed")
    s.workflow("wf_far", tenant=T1)
    s.example("wf_far", 0.40, tenant=T1)
    result = s.run()
    refs = _refs(result)
    assert set(refs) == {f"workflow:{T1}/wf_strong", f"workflow:{T2}/wf_possible"}
    strong = refs[f"workflow:{T1}/wf_strong"]
    assert strong["similarity"] == pytest.approx(0.95, abs=1e-3)
    assert (strong["kind"], strong["tenant_name"], strong["owner"], strong["status"]) == (
        "workflow", "Long Châu", "ann", "published")
    assert result.check["level"] == "strong" and result.check["status"] == "ok"
    assert result.check["candidates"][0]["ref"] == f"workflow:{T1}/wf_strong"
    assert result.embedding is not None and len(result.embedding) == s.dim


def test_typed_or_personal_examples_and_unpublished_workflows_never_match(pg_conn):
    s = _Seed(pg_conn)
    s.workflow("wf_owner")
    s.example("wf_owner", 0.99, owner_sub="alice")          # a person's own example
    s.workflow("wf_confirmed")
    s.example("wf_confirmed", 0.99, origin="confirmed")     # a sentence typed in chat
    s.workflow("wf_draft", status="draft")
    s.example("wf_draft", 0.99)
    s.workflow("wf_eph", ephemeral=True)
    s.example("wf_eph", 0.99)
    result = s.run(title="zzz")  # no lexical hit either
    assert result.check["candidates"] == [] and result.check["level"] == "none"
    assert dup.needs_ack(result.check) is False


# ── source B ─────────────────────────────────────────────────────────────────

def test_other_tickets_but_never_drafts_withdrawn_or_itself(pg_conn):
    s = _Seed(pg_conn)
    s.intake("wi_0000000000000001", 0.90, status="submitted", sub="bob")
    s.intake("wi_0000000000000002", 0.99, status="draft", code=None)
    s.intake("wi_0000000000000003", 0.99, status="withdrawn")
    s.intake(SELF, 0.99, status="asking", code=None)
    refs = _refs(s.run(title="zzz"))
    assert set(refs) == {"intake:wi_0000000000000001"}
    hit = refs["intake:wi_0000000000000001"]
    assert hit["same_submitter"] is True and hit["owner"] == "lead.x"
    assert hit["name"] == "OS-0001 · Phiếu khác" and hit["tenant_name"] == "FPTShop"


def test_systems_and_output_lift_a_warn_similarity_to_strong(pg_conn):
    s = _Seed(pg_conn)
    same = {"steps": [{"key": "a", "system_name": "BRAVO", "have_after": "file chênh lệch"}]}
    s.intake("wi_0000000000000011", 0.82, story=same, result_files=("CL_Thu.xlsx",))
    s.intake("wi_0000000000000012", 0.82, story={"steps": [{"key": "a",
                                                            "system_name": "Inside"}]})
    refs = _refs(s.run(title="zzz", result_files=("CL_Chi.xlsx",)))
    lifted, plain = refs["intake:wi_0000000000000011"], refs["intake:wi_0000000000000012"]
    assert lifted["systems_overlap"] == 1.0 and lifted["output_match"] is True
    assert plain["systems_overlap"] == 0.0 and plain["output_match"] is False
    levels = {c["ref"]: dup.level_of(similarity=c["similarity"], lexical=c["lexical"],
                                     systems_overlap=c["systems_overlap"],
                                     output_match=c["output_match"], tau_warn=0.80,
                                     tau_strong=0.88) for c in refs.values()}
    assert levels == {"intake:wi_0000000000000011": "strong",
                      "intake:wi_0000000000000012": "possible"}


# ── source C + degrade ───────────────────────────────────────────────────────

def test_lexical_covers_workflows_without_an_example(pg_conn):
    s = _Seed(pg_conn)
    s.workflow("wf_named", name="Đối soát tiền mặt Bravo")     # no example ⇒ lexical
    s.workflow("wf_embedded", name="Đối soát tiền mặt Bravo")  # has one ⇒ scored by A only
    s.example("wf_embedded", 0.10)
    result = s.run()
    refs = [c["ref"] for c in result.check["candidates"]]
    assert sorted(refs) == [f"workflow:{T1}/wf_embedded", f"workflow:{T1}/wf_named"]  # once each
    named, embedded = (_refs(result)[f"workflow:{T1}/{w}"] for w in ("wf_named", "wf_embedded"))
    assert named["similarity"] is None and named["lexical"] == 1.0       # from C
    assert embedded["similarity"] == pytest.approx(0.10, abs=1e-3)       # from A, lexical hit
    assert result.check["level"] == "possible"


def test_embedder_down_is_unavailable_visible_and_still_asks(pg_conn):
    s = _Seed(pg_conn)
    s.workflow("wf_embedded", name="Đối soát tiền mặt Bravo")
    s.example("wf_embedded", 0.99)
    s.intake("wi_0000000000000021", 0.99)

    def broken(_text):
        raise RuntimeError("embedding service down")

    result = s.run(embed=broken)
    assert result.check["status"] == "unavailable" and result.embedding is None
    assert set(_refs(result)) == {f"workflow:{T1}/wf_embedded"}  # C over every workflow
    assert dup.needs_ack(result.check) is True
    empty = s.run(embed=lambda _t: [], title="zzz")
    assert empty.check["status"] == "unavailable" and empty.check["level"] == "none"
    assert dup.needs_ack(empty.check) is True


def test_the_result_has_the_contract_shape_and_is_capped(pg_conn):
    s = _Seed(pg_conn)
    for i in range(8):
        s.workflow(f"wf_{i}")
        s.example(f"wf_{i}", 0.81 + i / 100)
    check = s.run().check
    assert set(check) == {"check_id", "input_hash", "level", "status", "candidates", "note",
                          "checked_at"}
    assert len(check["candidates"]) == dup.MAX_SHOWN
    sims = [c["similarity"] for c in check["candidates"]]
    assert sims == sorted(sims, reverse=True)
    assert check["input_hash"] == dup.input_hash(dup.check_text(TITLE, STORY))
    assert check["check_id"].startswith("wdc_") and check["checked_at"].endswith("Z")


# ── pure rules ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sim, lex, sys_, out, want", [
    (0.88, None, None, None, "strong"), (0.85, None, 0.5, True, "strong"),
    (0.85, None, 0.5, False, "possible"), (0.85, None, 0.4, True, "possible"),
    (0.80, None, None, None, "possible"), (0.79, 0.6, None, None, "possible"),
    (0.79, 0.59, 1.0, True, "none"), (None, None, None, None, "none")])
def test_level_rule(sim, lex, sys_, out, want):
    assert dup.level_of(similarity=sim, lexical=lex, systems_overlap=sys_, output_match=out,
                        tau_warn=0.80, tau_strong=0.88) == want


def test_needs_ack_asks_unless_a_clean_ok_check():
    assert dup.needs_ack(None) is True
    assert dup.needs_ack({"status": "ok", "level": "none"}) is False
    assert dup.needs_ack({"status": "ok", "level": "possible"}) is True
    assert dup.needs_ack({"status": "ok", "level": "strong"}) is True
    assert dup.needs_ack({"status": "unavailable", "level": "none"}) is True


def test_check_text_is_normalised_capped_and_hashable():
    text = dup.check_text("  ĐỐI   Soát ", {"steps": [{"key": "a", "actions": ["x" * 3000]}]})
    assert text.startswith("đối soát x") and len(text) == dup.MAX_TEXT
    assert dup.input_hash(text) == dup.input_hash(text) and len(dup.input_hash(text)) == 64
    assert dup.jaccard(set(), {"a"}) is None
    assert dup.systems_in_text(set(), "a") is None
