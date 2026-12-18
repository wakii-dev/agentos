"""#3353 (TADS-69133): the requester's «confirm» (Hà Ngọc Mơ, a person who is not the requester and not the bot)
landed 8 s AFTER the scan read the ticket (s01a 14:50:18, reread s05r 14:51:29), so the verdict
(``missing_access_confirmation``, built on the s01a snapshot) was stale — but s05h_reask_hold (#3252) only compared
the required-field score and the attachments, found nothing changed, and the card + comment «AMS đã nhận phản hồi
nhưng thông tin chưa hợp lệ» went out 4 min later (run_3e62b5839c4541fc). Also: the card waits for AMS, and nothing
read the ticket again before posting (run_ed34fa1d / run_0c963062 posted the SAME ask twice).

Fix (generic tier, every use case): s05h_reask_hold also holds on a NEW comment of a person between the two reads
(bot comments = the s05l ledger indexes are not counted); the new steps s05p_reread_before_post + s05q_post_check make
s05 skip, with a visible reason, when the ticket gained a comment after s05r (a person's, or the identical ask).

Offline replay of the REAL W1-01 steps over the recorded outputs of run_3e62b5839c4541fc; no DB. Red when the fix is
reverted: s05h gives hold = 0 (and s05p / s05q do not exist).
"""
from __future__ import annotations

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests.test_ams_2333_required_data import _derive, _steps

ASK = ("[~66656] AMS đã tiếp nhận ticket TADS-69133. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: thiếu xác nhận đồng ý "
       "cấp quyền của người có thẩm quyền khác người tạo ticket (trưởng bộ phận/owner hệ thống) — người đó bình luận "
       "đồng ý trực tiếp trên ticket, hoặc anh/chị đính kèm ảnh chụp email/chat đồng ý của người đó.")
BOT1 = {"body": ASK, "author": "Trương Trọng Duy", "created": "2026-12-17T14:50:15.646+0700", "author_name": "106178"}
BOT2 = {"body": ASK, "author": "Trương Trọng Duy", "created": "2026-12-17T14:50:18.967+0700", "author_name": "106178"}
CONFIRM = {"body": "confirm", "author": "Hà Ngọc Mơ", "created": "2026-12-17T14:51:29.826+0700",
           "author_name": "71176"}
BOT3 = {"body": ASK, "author": "Trương Trọng Duy", "created": "2026-12-17T14:51:40.100+0700", "author_name": "106178"}


def _vars(old: list, new: list, excluded: str, ask_body: str = ASK) -> dict:
    """The recorded step outputs of run_3e62b583 (s03r_required / s05l present [1], link_only 0 ⇒ the score did not
    change), with the comments each read returned."""
    return {"s03r_required": {"rows_derived": [{"present": [1], "image_link_only": 0}]},
            "s05l_comment_history": {"rows_derived": [{"present": [1], "image_link_only": 0,
                                                       "_excluded_indexes": excluded}]},
            "s01a_jira_get_issue": {"comments": old, "attachments": []},
            "s05r_reread_comments": {"comments": new, "attachments": []},
            "s05a_ask_text": {"rows_derived": [{"body": ask_body}]}}


def _hold(old, new, excluded) -> dict:
    return _derive(_steps()["s05h_reask_hold"], _vars(old, new, excluded))


def test_run_3e62_a_confirm_between_the_reads_holds_the_ask():
    got = _hold([BOT1, BOT2], [BOT1, BOT2, CONFIRM], "0\n1")  # the recorded s05l _excluded_indexes: '0\n1'
    assert got["score_changed"] == 0 and got["new_files"] == []  # why #3252 did not hold
    assert got["new_comments_human"] == [2] and got["hold"] == 1


def test_nothing_new_between_the_reads_does_not_hold():
    got = _hold([BOT1, BOT2], [BOT1, BOT2], "0\n1")
    assert got["new_comments_human"] == [] and got["hold"] == 0


def test_a_bot_comment_between_the_reads_is_not_a_person():
    """A parallel run's ask (in the s05l ledger indexes) is not a reply; the ledger index is what tells."""
    got = _hold([BOT1, BOT2], [BOT1, BOT2, BOT3], "0\n1\n2")
    assert got["new_comments_human"] == [] and got["hold"] == 0


def test_no_ledger_every_new_comment_is_a_person_s():
    got = _hold([], [CONFIRM], "")
    assert got["new_comments_human"] == [0] and got["hold"] == 1


def test_the_hold_blocks_the_card_and_the_comment():
    steps = _steps()
    v = {"s05h_reask_hold": {"rows_derived": [_hold([BOT1, BOT2], [BOT1, BOT2, CONFIRM], "0\n1")]}}
    for sid in ("s04_approval", "s05_jira_add_comment"):
        assert "not s05h_reask_hold.rows_derived.0.hold" in steps[sid]["guard"]
    # the clause alone, on the recorded hold
    assert eval_guard_tristate("not s05h_reask_hold.rows_derived.0.hold", v) is False


# ── after the AMS approval: read again right before posting ─────────────────
def _post_vars(seen: list, now: list, excluded: str = "", read_key: str | None = "TADS-69133") -> dict:
    v = _vars([], seen, "")
    v["s05p_reread_before_post"] = {"comments": now, "key": read_key}
    v["s05pl_post_history"] = {"rows_derived": [{"_excluded_indexes": excluded}]}
    return v


def _post(seen: list, now: list, excluded: str = "") -> dict:
    return _derive(_steps()["s05q_post_check"], _post_vars(seen, now, excluded))


def test_run_ed34_the_identical_ask_posted_meanwhile_is_not_posted_again():
    got = _post([], [BOT1], "0")  # run_0c963062 posted BOT1 while run_ed34's card waited (bot = ledger index 0)
    assert got["skip"] == 1 and "giống hệt" in got["reason"] and got["person_idx"] == []


def test_a_person_answered_while_the_card_waited():
    got = _post([BOT1], [BOT1, CONFIRM], "0")
    assert got["skip"] == 1 and "bình luận mới của người" in got["reason"] and got["same_ask"] == []


def test_another_runs_bot_comment_that_is_not_the_ask_does_not_skip():
    """Review P2: only a PERSON's newer comment skips; a bot comment (the s05pl ledger index) of another text does not."""
    other = {**BOT3, "body": "AMS đã chuyển ticket cho team xử lý."}
    got = _post([BOT1], [BOT1, other], "0\n1")
    assert got["person_idx"] == [] and got["same_ask"] == [] and got["skip"] == 0


def test_nothing_new_after_the_approval_posts():
    got = _post([BOT1], [BOT1], "0")
    assert got["skip"] == 0 and got["reason"] == ""


def test_the_post_guard_is_closed_by_the_check_and_follows_the_card():
    steps = _steps()
    s05, p, q = steps["s05_jira_add_comment"], steps["s05p_reread_before_post"], steps["s05q_post_check"]
    assert s05["guard"].endswith(" and not s05q_post_check.rows_derived.0.skip")
    assert "s05q_post_check" in s05["depends_on"] and "s04_approval" in p["depends_on"]
    assert p["guard"] == q["guard"] and p["guard"] in s05["guard"]


def test_the_bot_exclusion_is_the_w1_01_source_not_a_new_list():
    """The post-read uses the SAME skill + ledger as s05l (ams_ticket_required_check over ticket_agent_comments)."""
    steps = _steps()
    assert steps["s05pl_post_history"]["skill_ref"] == steps["s05l_comment_history"]["skill_ref"]
    assert steps["s05pk_post_agent_comments"]["skill_ref"] == steps["s05k_required_agent_comments"]["skill_ref"]
    assert "s05pl_post_history" in steps["s05q_post_check"]["depends_on"]


def test_a_failed_post_read_fails_loud_never_posts_blind():
    """Review P2: the re-read before posting must have produced the ticket; its absence is a step ERROR (the executor
    resolves step inputs with fail_loud), not an empty list that lets the comment through."""
    from services.runtime.executor import UnresolvedReferenceError, _resolve_value

    row = _steps()["s05q_post_check"]["inputs"]["rows"][0]
    ok = _post_vars([], [BOT1])
    assert _resolve_value(row, ok, fail_loud=True)["read_key"] == "TADS-69133"
    bad = {k: v for k, v in ok.items() if k != "s05p_reread_before_post"}
    with pytest.raises(UnresolvedReferenceError):
        _resolve_value(row, bad, fail_loud=True)


# ── the skip is VISIBLE on the run (degrade_when_skipped of the hand-off steps) ──────────────
def _reasons(step_id: str, v: dict) -> list[str]:
    from services.runtime.specs.run_terminal import _case_reasons

    return [t for t, _, _ in _case_reasons(_steps()[step_id]["degrade_when_skipped"], v)]


def _run_vars(hold: int, skip: int, reason: str = "") -> dict:
    return {"s03_evaluator": {"verdict": {"blocked": 1}}, "s07d_fields": {"rows_derived": [{"applies": 0}]},
            "s07b_route": {"rows_mapped": [{"workflow_id": "wf_ams_sr_10_1"}]},
            "s01t_tracking": {"rows_derived": [{"skip": 0}]},
            "s05h_reask_hold": {"rows_derived": [{"hold": hold}]},
            "s05q_post_check": {"rows_derived": [{"skip": skip, "reason": reason}]}}


@pytest.mark.parametrize("sid", ["s07c_action", "s07c_exam_action", "s07c_order_action"])
def test_the_hold_and_the_post_skip_say_why_and_never_claim_the_ask_went_out(sid):
    held = _reasons(sid, _run_vars(1, 0))
    assert len(held) == 1 and "chưa hỏi lại requester" in held[0] and "đã hỏi lại" not in held[0]
    skipped = _reasons(sid, _run_vars(0, 1, "Chưa đăng câu hỏi lại: ticket có bình luận mới của người."))
    assert len(skipped) == 1 and "bình luận mới của người" in skipped[0] and "đã hỏi lại" not in skipped[0]
    asked = _reasons(sid, _run_vars(0, 0))
    assert len(asked) == 1 and "đã hỏi lại requester" in asked[0]


def test_s05pl_runs_the_real_skill_and_finds_the_bot_comments_by_ledger_time():
    """The REAL s05pl row through the shipped skill: the ledger holds the UTC time of the bot's own comments."""
    from services.runtime.executor import _resolve_value
    from services.tests._ams_required_check import required_check

    row = _resolve_value(_steps()["s05pl_post_history"]["inputs"]["rows"][0], {
        "s05p_reread_before_post": {"comments": [BOT1, CONFIRM]},
        "s05pk_post_agent_comments": {"rows": [{"created": "2026-12-17T07:50:15.646000Z", "id": "1", "unresolved": 0}]}},
        fail_loud=True)
    assert required_check([row])[0]["_excluded_indexes"] == "0"  # BOT1 is the bot's, the confirm is a person's
