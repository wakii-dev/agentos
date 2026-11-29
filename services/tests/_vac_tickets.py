"""Real-shaped VADS tickets (shapes of the real tickets read 2026-11-29, handoff report-ams-answers.md Q1-Q2) with the order code
and the «Mô tả» bit each one must yield — SYNTHETIC values, PII-free. Used by the SR-02.1 VAC tests."""
A, B, C, F = "58032873381795656441390", "58123089031795331479379", "58244175261791963149652", "58130584571736221342908"
TK, LP, KM = "TK58105007441794017173936", "LP580181720765110848", "KM-1125-0088"
DESC = "Nhờ anh chị kiểm tra giúp em đơn này thực tế user nào thao tác hoàn tất ạ"


def wiki(so=None, desc=DESC, shop="58032"):
    """The new RSA form: a Jira wiki table (SO/Chứng từ row absent in 3 of 7 real tickets)."""
    rows = [f"||*Shop*|{shop}|"]
    if so is not None:
        rows.append(f"||*SO/Chứng từ*|{so}|")
    rows += [f"||*Mô tả*|{desc}|", "||*Người báo*|sangpt19|", "||*OA*|1234567890123456789|"]
    return "\n".join(rows)


def old(so, desc="Không hoàn tất được đơn"):
    """The old incident form: Mã shop / SO / Mô tả lỗi (Actual) / User / OA."""
    return f"||Mã shop|58243|\n||SO|{so}|\n||Mô tả lỗi (Actual)|{desc}|\n||User 87333|NgocHT17|\n||OA|1234567890123456789|"


def comment(body, author="sangpt19"):
    return {"body": body, "author": author, "created": "2026-11-28T10:00:00Z"}


#: (name, ticket, order code yielded, «Mô tả» present)
VECTORS = [
    ("so_row_and_title", dict(summary=f"Check thao tác trên đơn {A}", description=wiki(A)), A, 1),
    ("so_row_title_without_code", dict(summary="Kiểm tra thao tác xử lý đơn hàng", description=wiki(A)), A, 1),
    ("no_so_row_two_codes_in_description", dict(summary="[80743] Kiểm tra đơn nào thao tác trước giữa A và B", description=wiki(None, f"{A} đơn cọc VT, {B} đơn tiêm")), "", 1),
    ("no_so_row_one_code", dict(summary="Check thao tác user", description=wiki(None, f"đơn {A} user nào hoàn tất")), A, 1),
    ("same_code_title_and_description", dict(summary=f"Check thao tác {A}", description=wiki(None, f"đơn {A}")), A, 1),
    ("so_row_plus_other_code_in_description", dict(summary="Check thao tác", description=wiki(A, f"so với đơn {B}")), A, 1),
    ("empty_so_one_code_in_description", dict(summary="Check thao tác", description=wiki("", f"đơn {A}")), A, 1),
    ("so_cell_two_codes_comma", dict(summary="Check thao tác", description=wiki(f"{A}, {B}")), "", 1),
    ("so_cell_two_codes_jira_break", dict(summary="Check thao tác", description=wiki(f"{A}\\\\{B}")), "", 1),
    ("only_tk_code", dict(summary="Check thao tác", description=wiki(None, f"phiếu khám {TK}")), "", 1),
    ("only_lp_code", dict(summary="Check thao tác", description=wiki(None, f"khách {LP}")), "", 1),
    ("so_plus_tk_plus_lp", dict(summary="Check thao tác", description=wiki(A, f"{TK} {LP}")), A, 1),
    ("no_code_at_all", dict(summary="Check thao tác user", description=wiki(None)), "", 1),
    ("22_digits", dict(summary="Check thao tác", description=wiki("5803287338179565644139")), "", 1),
    ("24_digits", dict(summary="Check thao tác", description=wiki("580328733817956564413901")), "", 1),
    ("letters_stuck_to_the_code", dict(summary="Check thao tác", description=wiki(None, f"ma{A}")), "", 1),
    ("km_code_plus_two_orders", dict(summary="Kiểm tra thao tác", description=wiki(None, f"{KM} đơn {A} {B}")), "", 1),
    ("so_row_reporter_corrects", dict(summary="Check thao tác", description=wiki(A), comments=[comment(f"Số đơn đúng: {B}")]), "", 1),
    ("so_row_reporter_repeats", dict(summary="Check thao tác", description=wiki(A), comments=[comment(f"Mã đơn hàng: {A}")]), A, 1),
    ("no_code_reporter_supplies", dict(summary="Check thao tác", description=wiki(None), comments=[comment(f"Mã đơn hàng: {C}")]), C, 1),
    ("other_person_comment_ignored", dict(summary="Check thao tác", description=wiki(None), comments=[comment(f"Mã đơn hàng: {C}", "duylvs")]), "", 1),
    ("old_template_so", dict(summary="Check thao tác trên đơn", description=old(F)), F, 1),
    ("old_template_two_codes_newline", dict(summary="Check thao tác", description=old(f"{A}\n{B}")), "", 1),
    ("free_text_email", dict(summary="Nhờ kiểm tra thao tác", description=f"Dear chị, nhờ chị kiểm tra user thao tác trên đơn hàng V1 mã RSA {C} giúp em.\nCảm ơn chị."), C, 1),
    ("label_so_colon", dict(summary="Check thao tác", description=f"Số đơn: {A}\nMô tả: user nào hoàn tất"), A, 1),
    ("column_table", dict(summary="Check thao tác", description=f"||Shop||SO/Chứng từ||Mô tả||\n|58032|{A}|user nào hoàn tất|"), A, None),  # column form: the code is found, «Mô tả» not asserted (all real tickets use the row form)
    ("single_row_so", dict(summary="Check thao tác", description=f"|SO/Chứng từ|{A}|\n||*Mô tả*|user nào hoàn tất|"), A, 1),
    ("code_on_the_row_below_the_label", dict(summary="Check thao tác", description=f"||*SO/Chứng từ*|\n|{A}|\n||*Mô tả*|user nào|"), A, 1),
    ("desc_empty_cell", dict(summary="Check thao tác", description=wiki(A, "")), A, 0),
    ("desc_spaces_only", dict(summary="Check thao tác", description=wiki(A, "   ")), A, 0),
    ("desc_old_template_present", dict(summary="Check thao tác", description=old(F, "Lỗi không xem được")), F, 1),
    ("desc_old_template_empty", dict(summary="Check thao tác", description=old(F, "")), F, 0),
    ("desc_bold_colon", dict(summary="Check thao tác", description=f"||*SO/Chứng từ*|{A}|\n*Mô tả:* kiểm tra user"), A, 1),
    ("our_own_question_is_not_read_as_the_description", dict(summary="Check thao tác", description="", comments=[comment(
        "[~sangpt19] AMS đã tiếp nhận ticket VADS-95003. Để xử lý tiếp, nhờ anh/chị bổ sung/làm rõ: ghi nội dung cần kiểm tra ở mục Mô tả.", "ams.bot")]), "", 0),
    ("desc_empty_then_text_next_line", dict(summary="Check thao tác", description=f"||*SO/Chứng từ*|{A}|\n||*Mô tả*||\nvài chữ dòng sau"), A, 0),
]
