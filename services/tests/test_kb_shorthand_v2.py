"""Dictionary v2 invariants (spec kb-doc-faq-lifecycle v2 R-42…R-47, ADR-0098).

PG-backed (per-test clone): the routes, the store and ``kb_query_norm`` share ONE DB.

Red-when-removed map:

* ``TestAccess``        — the v2 level matrix (``dictionary_access``): Cấp 1 only proposes,
                          a kb.admin holder without a KB level and an ``eval``-only
                          lead get 403, Quản trị manages the dictionary.
* ``TestAbbreviation``  — 1-1 (409 ``TERM_EXISTS``), shared entries read-only (409
                          ``SHARED_ENTRY_READONLY``), a rejected row is REUSED.
* ``TestSets``          — 2–10 terms (422 ``SYNONYM_SET_SIZE``), a term in ≤ 1 set (409
                          ``SYNONYM_TERM_TAKEN`` on create / edit / approve / reuse),
                          no merge path, stale version 409, invalid transition 409.
* ``TestQueryNorm``     — ``kb_query_norm`` (unchanged) widens to exactly the live set;
                          a pending addition widens nothing; the group migration does
                          not relabel a v2 set.
* ``TestSharedUntouched`` — the shared rows are byte-identical after every way in.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.ai import kb_query_norm
from services.runtime.ai import kb_shorthand_store as store
from services.runtime.ai import kb_synonym_sets as sets
from services.runtime.migrations import kb_shorthand_group

from ._kb_shorthand_fixtures import (  # noqa: F401 - fixtures are collected by name
    ADMIN, AUTHOR, NO_LEVEL, OTHER_TENANT, PLATFORM, READER, TENANT,
    _fresh_dictionary_cache, _hdr, _put, _rows, client,
)

SETS = "/kb/shorthand/synonym-sets"


def _set(client, terms, user=ADMIN, **extra):  # noqa: F811
    return client.post(SETS, headers=_hdr(user), json={"terms": terms, **extra})


def _shared_snapshot() -> list[tuple]:
    return [(r["id"], r["term"], r["expansion"], r["kind"], r["status"], r["group_id"],
             r["updated_at"]) for r in _rows("WHERE tenant_id IS NULL")]


def _audits(event_like: str = "kb.shorthand.%") -> list[dict]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT actor, event_type, payload_json FROM audit_events "
                    "WHERE event_type LIKE %s AND tenant_id = %s ORDER BY id",
                    (event_like, TENANT))
        return [dict(r) for r in cur.fetchall()]


class TestAccess:
    def test_author_proposes_and_cannot_add_active(self, client):  # noqa: F811
        res = client.post("/kb/shorthand", headers=_hdr(AUTHOR),
                          json={"term": "ctv", "expansion": "cộng tác viên"})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "proposed"
        refused = client.post("/kb/shorthand", headers=_hdr(AUTHOR), json={
            "term": "pgd", "expansion": "phó giám đốc", "status": "active"})
        assert refused.status_code == 403
        assert refused.json()["detail"]["error"] == "DICTIONARY_LEAD_REQUIRED"

    @pytest.mark.parametrize("call", [
        ("patch", "/kb/shorthand/1", {"status": "rejected"}),
        ("post", "/kb/shorthand/mine", {}),
        ("post", "/kb/shorthand/synonyms/mine", {}),
        ("put", f"{SETS}/1", {"terms": ["a b", "c d"]}),
        ("post", f"{SETS}/1/approve", {}),
        ("post", f"{SETS}/1/reject", {}),
        ("post", f"{SETS}/1/reuse", {}),
    ])
    def test_author_cannot_review_or_run_tools(self, client, call):  # noqa: F811
        method, path, body = call
        res = getattr(client, method)(path, headers=_hdr(AUTHOR), json=body)
        assert res.status_code == 403, res.text
        assert res.json()["detail"]["error"] == "DICTIONARY_LEAD_REQUIRED"

    def test_author_cannot_import(self, client):  # noqa: F811
        res = client.post("/kb/shorthand/import", headers=_hdr(AUTHOR),
                          files={"file": ("a.csv", b"ctv | x\n", "text/csv")})
        assert res.status_code == 403

    @pytest.mark.parametrize("user,code", [
        (NO_LEVEL, "DICTIONARY_FORBIDDEN"), ("dict.eval", "DICTIONARY_FORBIDDEN")])
    def test_no_level_in_any_department_is_403(self, client, user, code):  # noqa: F811
        res = client.get("/kb/shorthand", headers=_hdr(user))
        assert res.status_code == 403
        assert res.json()["detail"]["error"] == code

    def test_a_reader_is_403(self, client):  # noqa: F811
        assert client.get("/kb/shorthand", headers=_hdr(READER)).status_code == 403

    @pytest.mark.parametrize("user,level", [(AUTHOR, "author"), (ADMIN, "lead"),
                                            (PLATFORM, "admin")])
    def test_my_level_is_reported(self, client, user, level):  # noqa: F811
        res = client.get("/kb/shorthand", headers=_hdr(user))
        assert res.status_code == 200 and res.json()["my_level"] == level

    def test_platform_admin_manages_the_dictionary(self, client):  # noqa: F811
        res = client.post("/kb/shorthand", headers=_hdr(PLATFORM),
                          json={"term": "ctv", "expansion": "cộng tác viên"})
        assert res.status_code == 200 and res.json()["status"] == "active"


class TestAbbreviation:
    def test_a_second_meaning_is_409(self, client):  # noqa: F811
        first = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                            json={"term": "ctv", "expansion": "cộng tác viên"})
        again = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                            json={"term": "CTV", "expansion": "chi tiêu vặt"})
        assert first.status_code == 200
        assert again.status_code == 409
        assert again.json()["detail"]["error"] == "TERM_EXISTS"
        assert len(_rows("WHERE tenant_id = %s AND term = 'ctv'", (TENANT,))) == 1

    @pytest.mark.parametrize("term", ["ko", "phép năm"])
    def test_a_shared_term_or_shared_set_member_is_409(self, client, term):  # noqa: F811
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                          json={"term": term, "expansion": "khác"})
        assert res.status_code == 409
        assert res.json()["detail"]["error"] == "SHARED_ENTRY_READONLY"

    def test_patching_a_shared_row_is_409_even_for_admin(self, client):  # noqa: F811
        shared_id = _rows("WHERE tenant_id IS NULL AND term = 'ko'")[0]["id"]
        res = client.patch(f"/kb/shorthand/{shared_id}", headers=_hdr(PLATFORM),
                           json={"expansion": "không đâu"})
        assert res.status_code == 409
        assert res.json()["detail"]["error"] == "SHARED_ENTRY_READONLY"

    def test_a_rejected_row_is_reused_not_duplicated(self, client):  # noqa: F811
        old = _put("ctv", "cũ", status="rejected", tenant=TENANT)
        res = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                          json={"term": "ctv", "expansion": "cộng tác viên"})
        assert res.status_code == 200 and res.json()["id"] == old
        assert res.json()["status"] == "active"

    def test_approving_without_a_meaning_is_422(self, client):  # noqa: F811
        row_id = _put("ksx", "", status="proposed", tenant=TENANT)
        res = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                           json={"status": "active"})
        assert res.status_code == 422
        assert res.json()["detail"]["error"] == "EXPANSION_REQUIRED"
        ok = client.patch(f"/kb/shorthand/{row_id}", headers=_hdr(ADMIN),
                          json={"status": "active", "expansion": "kế hoạch sản xuất"})
        assert ok.status_code == 200 and ok.json()["status"] == "active"

    def test_every_change_is_audited_with_before_and_after(self, client):  # noqa: F811
        row = client.post("/kb/shorthand", headers=_hdr(ADMIN),
                          json={"term": "ctv", "expansion": "cộng tác viên"}).json()
        client.patch(f"/kb/shorthand/{row['id']}", headers=_hdr(ADMIN),
                     json={"expansion": "cộng tác viên bán hàng"})
        events = _audits()
        assert [e["actor"] for e in events] == [ADMIN, ADMIN]
        review = events[-1]["payload_json"]
        assert review["before"]["expansion"] == "cộng tác viên"
        assert review["after"]["expansion"] == "cộng tác viên bán hàng"


class TestSets:
    @pytest.mark.parametrize("terms", [["lên lương"], [f"từ số {chr(97 + i)}" for i in range(11)]])
    def test_size_outside_2_to_10_is_422(self, client, terms):  # noqa: F811
        res = _set(client, terms)
        assert res.status_code == 422
        assert res.json()["detail"]["error"] == "SYNONYM_SET_SIZE"
        assert _rows("WHERE tenant_id = %s", (TENANT,)) == []

    def test_create_writes_the_whole_set_live(self, client):  # noqa: F811
        res = _set(client, ["lên lương", "tăng lương", "nâng lương"])
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["status"] == "active" and sorted(body["terms"]) == sorted(
            ["lên lương", "tăng lương", "nâng lương"])
        rows = _rows("WHERE tenant_id = %s", (TENANT,))
        assert {r["group_id"] for r in rows} == {body["group_id"]} == {min(r["id"] for r in rows)}

    def test_a_term_of_another_set_is_409_with_its_group(self, client):  # noqa: F811
        first = _set(client, ["lên lương", "tăng lương"]).json()
        res = _set(client, ["tăng lương", "nâng lương"])
        assert res.status_code == 409
        detail = res.json()["detail"]
        assert (detail["error"], detail["group_id"]) == ("SYNONYM_TERM_TAKEN",
                                                         first["group_id"])
        assert len(_rows("WHERE tenant_id = %s", (TENANT,))) == 2   # no merge

    def test_an_edit_cannot_pull_a_term_out_of_another_set(self, client):  # noqa: F811
        a = _set(client, ["lên lương", "tăng lương"]).json()
        _set(client, ["thôi việc ngang", "nghỉ ngang"])
        res = client.put(f"{SETS}/{a['group_id']}", headers=_hdr(ADMIN),
                         json={"terms": ["lên lương", "tăng lương", "nghỉ ngang"]})
        assert res.status_code == 409
        assert res.json()["detail"]["error"] == "SYNONYM_TERM_TAKEN"

    def test_a_set_with_a_shared_or_abbreviation_term_is_409(self, client):  # noqa: F811
        shared = _set(client, ["thai sản", "đẻ"])
        client.post("/kb/shorthand", headers=_hdr(ADMIN),
                    json={"term": "ctv", "expansion": "cộng tác viên"})
        abbr = _set(client, ["ctv", "cộng tác viên"])
        assert shared.json()["detail"]["error"] == "SHARED_ENTRY_READONLY"
        assert abbr.json()["detail"]["error"] == "TERM_EXISTS"

    def test_edit_drops_a_member_to_rejected_and_reuses_it_later(self, client):  # noqa: F811
        a = _set(client, ["lên lương", "tăng lương", "nâng lương"]).json()
        edited = client.put(f"{SETS}/{a['group_id']}", headers=_hdr(ADMIN),
                            json={"terms": ["lên lương", "tăng lương"],
                                  "row_version": a["row_version"]})
        assert edited.status_code == 200, edited.text
        dropped = _rows("WHERE tenant_id = %s AND term = 'nâng lương'", (TENANT,))[0]
        assert (dropped["status"], dropped["group_id"]) == ("rejected", None)
        b = _set(client, ["nâng lương", "nâng bậc lương"]).json()
        with kb_connection() as conn:
            members = sets.get_set(conn, TENANT, b["group_id"])["members"]
        assert dropped["id"] in [m["id"] for m in members]

    def test_a_stale_version_is_409(self, client):  # noqa: F811
        a = _set(client, ["lên lương", "tăng lương"]).json()
        client.put(f"{SETS}/{a['group_id']}", headers=_hdr(ADMIN),
                   json={"terms": ["lên lương", "tăng lương", "nâng lương"]})
        stale = client.put(f"{SETS}/{a['group_id']}", headers=_hdr(ADMIN),
                           json={"terms": ["lên lương", "tăng lương"],
                                 "row_version": a["row_version"]})
        assert stale.status_code == 409
        assert stale.json()["detail"]["error"] == "STALE_VERSION"

    def test_author_proposal_is_approved_rejected_and_reused(self, client):  # noqa: F811
        prop = _set(client, ["lên lương", "tăng lương"], user=AUTHOR).json()
        assert prop["status"] == "proposed"
        gid = prop["group_id"]
        for verb, expected in (("approve", "active"), ("reject", "rejected"),
                               ("reuse", "active")):
            res = client.post(f"{SETS}/{gid}/{verb}", headers=_hdr(ADMIN), json={})
            assert res.status_code == 200, res.text
            assert res.json()["status"] == expected
        again = client.post(f"{SETS}/{gid}/approve", headers=_hdr(ADMIN), json={})
        assert again.status_code == 409
        assert again.json()["detail"]["error"] == "INVALID_TRANSITION"

    def test_reuse_is_refused_when_a_member_joined_another_set(self, client):  # noqa: F811
        a = _set(client, ["lên lương", "tăng lương"]).json()
        client.post(f"{SETS}/{a['group_id']}/reject", headers=_hdr(ADMIN), json={})
        _set(client, ["tăng lương", "nâng lương"])        # reuses the rejected row
        res = client.post(f"{SETS}/{a['group_id']}/reuse", headers=_hdr(ADMIN), json={})
        assert res.status_code == 404, res.text   # the old set shrank below 2: gone

    def test_a_shared_set_is_read_only(self, client):  # noqa: F811
        shared = next(s for s in client.get(SETS, headers=_hdr(ADMIN)).json()["sets"]
                      if s["shared"])
        res = client.put(f"{SETS}/{shared['group_id']}", headers=_hdr(ADMIN),
                         json={"terms": [*shared["terms"], "thêm"]})
        assert res.status_code == 409
        assert res.json()["detail"]["error"] == "SHARED_ENTRY_READONLY"

    def test_list_finds_a_set_by_any_member(self, client):  # noqa: F811
        _set(client, ["lên lương", "tăng lương", "nâng lương"])
        found = client.get(SETS, headers=_hdr(AUTHOR), params={"q": "NÂNG"}).json()
        assert [sorted(s["terms"]) for s in found["sets"]] == [
            sorted(["lên lương", "tăng lương", "nâng lương"])]


class TestQueryNorm:
    def test_a_live_set_widens_to_all_of_its_members(self, client):  # noqa: F811
        _set(client, ["lên lương", "tăng lương", "nâng lương"])
        out = kb_query_norm.expand_query("khi nào được lên lương", tenant_id=TENANT)
        assert "tăng lương" in out and "nâng lương" in out

    def test_two_sets_never_merge(self, client):  # noqa: F811
        _set(client, ["lên lương", "tăng lương"])
        _set(client, ["nghỉ ngang", "bỏ việc"])
        out = kb_query_norm.expand_query("lên lương", tenant_id=TENANT)
        assert "bỏ việc" not in out and "nghỉ ngang" not in out

    def test_a_pending_addition_widens_nothing_until_approved(self, client):  # noqa: F811
        a = _set(client, ["lên lương", "tăng lương"]).json()
        with kb_connection() as conn:
            with conn.cursor() as cur:
                result = sets.suggest_set(cur, TENANT, ["tăng lương", "nâng lương"],
                                          actor="ai", source="mined")
            conn.commit()
        store.invalidate()
        assert result["action"] == "added_to" and result["group_id"] == a["group_id"]
        assert "nâng lương" not in kb_query_norm.expand_query("lên lương", tenant_id=TENANT)
        pending = _rows("WHERE tenant_id = %s AND term = 'nâng lương'", (TENANT,))[0]
        res = client.patch(f"/kb/shorthand/{pending['id']}", headers=_hdr(ADMIN),
                           json={"status": "active"})
        assert res.status_code == 200, res.text
        assert "nâng lương" in kb_query_norm.expand_query("lên lương", tenant_id=TENANT)

    def test_the_group_migration_does_not_relabel_v2_sets(self, client):  # noqa: F811
        _set(client, ["lên lương", "tăng lương", "nâng lương"])
        _set(client, ["nghỉ ngang", "bỏ việc"], user=AUTHOR)
        with kb_connection() as conn:
            assert kb_shorthand_group.schema_complete(conn)


class TestSharedUntouched:
    def test_no_way_in_changes_a_shared_row(self, client):  # noqa: F811
        before = _shared_snapshot()
        for term in ("ko", "phép năm", "nghỉ việc"):
            client.post("/kb/shorthand", headers=_hdr(ADMIN),
                        json={"term": term, "expansion": "x"})
            _set(client, [term, "từ mới"])
        client.post("/kb/shorthand/import", headers=_hdr(ADMIN),
                    data={"dry_run": "false", "mode": "overwrite"},
                    files={"file": ("a.csv", "ko | khác\nphép năm ; nghỉ năm\n".encode(),
                                    "text/csv")})
        assert _shared_snapshot() == before
        assert _rows("WHERE tenant_id = %s AND term IN ('ko', 'phép năm', 'nghỉ việc')",
                     (TENANT,)) == []

    def test_other_tenant_writes_do_not_cross(self, client):  # noqa: F811
        _set(client, ["lên lương", "tăng lương"], user="dict.other")
        assert _set(client, ["lên lương", "tăng lương"]).status_code == 200
        assert {r["tenant_id"] for r in _rows("WHERE term = 'lên lương'")} == {
            TENANT, OTHER_TENANT}


class TestSuggestions:
    def _suggest(self, terms):
        with kb_connection() as conn:
            with conn.cursor() as cur:
                out = sets.suggest_set(cur, TENANT, terms, actor="ai", source="mined")
            conn.commit()
        return out

    def test_touching_two_live_sets_is_skipped_with_a_reason(self, client):  # noqa: F811
        _set(client, ["lên lương", "tăng lương"])
        _set(client, ["nghỉ ngang", "bỏ việc"])
        out = self._suggest(["tăng lương", "bỏ việc"])
        assert (out["action"], out["reason"]) == ("skipped", "touches_multiple_sets")

    def test_a_live_set_below_two_active_members_is_skipped_not_a_crash(self, client):  # noqa: F811
        """S11 (kind): a pre-v2 set with one active survivor + proposals made the WHOLE
        "Gợi ý đồng nghĩa từ kho" scan 500 (write_set SET_SIZE). The pair is skipped."""
        assert _set(client, ["phê chuẩn", "chuẩn y"]).status_code == 200
        with kb_connection() as conn, conn.cursor() as cur:
            cur.execute("UPDATE kb_shorthand SET status = 'proposed' WHERE tenant_id = %s "
                        "AND term = 'chuẩn y'", (TENANT,))
            conn.commit()
        count = len(_rows("WHERE tenant_id = %s", (TENANT,)))
        out = self._suggest(["phê chuẩn", "thông qua"])
        assert (out["action"], out["reason"]) == ("skipped", "set_invalid")
        assert len(_rows("WHERE tenant_id = %s", (TENANT,))) == count

    def test_a_shared_or_abbreviation_term_is_skipped(self, client):  # noqa: F811
        client.post("/kb/shorthand", headers=_hdr(ADMIN),
                    json={"term": "ctv", "expansion": "cộng tác viên"})
        assert self._suggest(["phép năm", "năm phép"])["reason"] == "shared_entry"
        assert self._suggest(["ctv", "cộng tác"])["reason"] == "term_is_abbreviation"

    def test_a_rerun_is_idempotent_and_never_live(self, client):  # noqa: F811
        first = self._suggest(["lên lương", "tăng lương"])
        count = len(_rows("WHERE tenant_id = %s", (TENANT,)))
        second = self._suggest(["tăng lương", "lên lương"])
        assert first["action"] == "created" and second["reason"] == "already_in_dictionary"
        assert len(_rows("WHERE tenant_id = %s", (TENANT,))) == count
        assert {r["status"] for r in _rows("WHERE tenant_id = %s", (TENANT,))} == {
            "proposed"}


class TestLevelOf:
    @pytest.mark.parametrize("roles,groups,departments,level", [
        (["kb.author"], ["/kb/hr/author", "/kb/qa/lead"], [], "lead"),
        (["hr.lead"], [], ["hr"], "lead"),
        (["kb.author"], [], ["finance"], "author"),
        (["kb.lead"], [], [], None),               # a role without a department
        (["kb.lead"], ["/kb/eval/lead"], [], None),  # eval grants nothing (D-17)
        (["platform.admin"], [], [], "admin"),
        (["finance.tax_lead"], [], [], None),
    ])
    def test_level_is_the_highest_department_level(self, roles, groups, departments,
                                                   level):
        from services.runtime.knowledge import dictionary_access as access
        from services.runtime.knowledge.kb_claims import KbClaims

        claims = KbClaims(roles, groups=groups, departments=departments)
        assert access.level_of(claims) == level
