"""Phòng thi thử (client): logic thuần khớp bản web + gọi đúng bảng / RPC, lỗi thiếu schema → hướng dẫn chạy schema 20."""
import random

import pytest

from infrastructure import exams as ex
from infrastructure.cloud_sync import CloudSync, CloudSyncError


def Q(o, c, **kw):
    return {"question": "Q", "options": o, "correct": c, "explanation": "", **kw}


# ── logic thuần ──
def test_normalize_drops_blank_options_and_renumbers_correct():
    r = ex.normalize({"question": "  Hỏi ", "options": ["  A ", "", "B", "   ", "C"], "correct": [2, 4, 1, 9], "explanation": " gt "})
    assert r == {"question": "Hỏi", "options": ["A", "B", "C"], "correct": [1, 2], "explanation": "gt", "difficulty": None}


@pytest.mark.parametrize("o,c,ok", [
    (["a", "b"], [0], True), (["a", "b", "c"], [0, 2], True), (["a", "b", "c", "d"], [1, 3], True),
    (["a"], [0], False), (["a", "b", "c", "d", "e"], [0], False), (["a", "b"], [], False),
    (["a", "b"], [0, 1], False), (["a", "b", "c", "d"], [0, 1, 2], False), (["a", "a"], [0], False)])
def test_validate_question_rules(o, c, ok):
    assert (ex.validate_question({"question": "Q", "options": o, "correct": c, "explanation": ""}) == "") is ok


def test_validate_question_needs_text():
    assert "nội dung" in ex.validate_question({"question": "", "options": ["a", "b"], "correct": [0], "explanation": ""})


def test_validate_whole_exam():
    base = {"id": None, "title": " Đề 1 ", "description": "", "time_limit_min": "", "show_count": True,
            "shuffle_questions": False, "shuffle_options": True, "questions": [Q(["a", "b"], [0])]}
    err, at, p = ex.validate(base)
    assert err == "" and p["title"] == "Đề 1" and p["time_limit_min"] is None and "id" not in p and p["shuffle_options"] is True
    assert ex.validate({**base, "time_limit_min": "30"})[2]["time_limit_min"] == 30
    assert ex.validate({**base, "time_limit_min": 15})[2]["time_limit_min"] == 15
    assert "tên đề" in ex.validate({**base, "title": "  "})[0].lower()
    for bad in ["0", "301", "1.5", "abc", "-3", "inf", "nan"]:
        assert "phút" in ex.validate({**base, "time_limit_min": bad})[0], bad
    assert "ít nhất 1 câu" in ex.validate({**base, "questions": []})[0]
    err, at, _ = ex.validate({**base, "questions": [Q(["a", "b"], [0]), Q(["x", "y"], [])]})
    assert at == 1 and err.startswith("Câu 2:")
    assert ex.validate({**base, "id": "abc"})[2]["id"] == "abc"
    assert ex.validate({**base, "questions": [Q(["a", "", "b"], [2])]})[2]["questions"][0]["correct"] == [1]


def test_grade_requires_all_and_only_correct():
    one, two = {"o": list("abc"), "c": [1]}, {"o": list("abcd"), "c": [0, 2]}
    assert ex.grade(one, [1]) and not ex.grade(one, [0]) and not ex.grade(one, []) and not ex.grade(one, [0, 1])
    assert ex.grade(two, [2, 0])
    assert not ex.grade(two, [0]) and not ex.grade(two, [0, 1]) and not ex.grade(two, [0, 2, 3])


def test_toggle_and_max_pick():
    assert ex.toggle([], 1, 1) == [1] and ex.toggle([1], 2, 1) == [2] and ex.toggle([2], 2, 1) == []
    assert ex.toggle([0], 2, 2) == [0, 2] and ex.toggle([0, 2], 3, 2) == [2, 3] and ex.toggle([0, 2], 0, 2) == [2]
    assert ex.max_pick({"o": list("abc"), "c": [1]}, True) == 1
    assert ex.max_pick({"o": list("abc"), "c": [0, 1]}, True) == 2
    assert ex.max_pick({"o": list("abc"), "c": [1]}, False) == 2
    assert ex.max_pick({"o": list("ab"), "c": [1]}, False) == 2


def test_build_run_plain_and_shuffled_keep_answers_correct():
    qs = [Q(list("ABCD"), [1, 3], question="q1", explanation="e1"), Q(list("XY"), [0], question="q2"), Q(list("MNO"), [2], question="q3")]
    plain = ex.build_run({"shuffle_questions": False, "shuffle_options": False}, qs)
    assert [i["q"] for i in plain] == ["q1", "q2", "q3"] and plain[0] == {"q": "q1", "o": list("ABCD"), "c": [1, 3], "e": "e1", "d": None}
    right = {"q1": ["B", "D"], "q2": ["X"], "q3": ["O"]}
    for seed in range(1, 40):
        rng = random.Random(seed)
        run = ex.build_run({"shuffle_questions": True, "shuffle_options": True}, qs, rng.random)
        assert sorted(i["q"] for i in run) == ["q1", "q2", "q3"]
        for it in run:
            assert sorted(it["o"][k] for k in it["c"]) == right[it["q"]] and it["c"] == sorted(it["c"]) and len(set(it["o"])) == len(it["o"])
    assert qs[0]["options"] == list("ABCD")        # không đổi đề gốc


def test_score_detail_and_formatting():
    items = [{"q": "a", "o": list("123"), "c": [0], "e": ""}, {"q": "b", "o": list("1234"), "c": [1, 2], "e": "gt"}, {"q": "c", "o": list("12"), "c": [1], "e": ""}]
    ans = [[0], [2, 1], []]
    assert ex.score(items, ans) == 2
    d = ex.detail(items, ans)
    assert d[1] == {"q": "b", "o": list("1234"), "c": [1, 2], "a": [1, 2], "e": "gt", "d": None} and [ex.detail_ok(x) for x in d] == [True, True, False]
    assert ex.fmt_dur(0) == "0:00" and ex.fmt_dur(65) == "1:05" and ex.fmt_dur(3725) == "1:02:05" and ex.fmt_dur(-5) == "0:00"
    assert ex.pct(7, 10) == 70 and ex.pct(1, 3) == 33 and ex.pct(1, 2) == 50 and ex.pct(0, 0) == 0


def test_attempt_row_caps_duration_when_timed_out():
    items = [{"q": "a", "o": list("12"), "c": [0], "e": ""}]
    r = ex.Exams.attempt_row("e1", "Đề", items, [[0]], 1000.0, 1000.0 + 5000, 5, True)
    assert r["duration_sec"] == 300 and r["timed_out"] is True and r["score"] == 1 and r["limit_min"] == 5 and r["detail"][0]["a"] == [0]
    r = ex.Exams.attempt_row("e1", "Đề", items, [[]], 1000.0, 1000.0 + 90, None, False)
    assert r["duration_sec"] == 90 and r["limit_min"] is None and r["score"] == 0
    assert ex.Exams.attempt_row("e1", "Đề", items, [[]], 0, 10 ** 9, None, False)["duration_sec"] == 86400


# ── mạng (giả lập) ──
class R:
    def __init__(self, status=200, data=None):
        self.status_code, self._d, self.text = status, data, str(data)

    def json(self):
        return self._d


class Auth:
    user_id = "u1"

    def token(self):
        return "t"


class Stub(CloudSync):
    def __init__(self, routes):
        super().__init__(supabase_url="http://x", anon_key="k", auth=Auth())
        self.routes, self.calls = routes, []

    def _request(self, method, path, params=None, json_body=None, prefer=None, _retry=True):
        self.calls.append((method, path, params, json_body, prefer))
        r = self.routes[(method, path)]
        return r(params) if callable(r) else r


def test_list_exams_counts_questions_and_pages():
    s = Stub({("GET", "exams"): R(200, [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]),
              ("GET", "exam_questions"): R(200, [{"exam_id": "a"}, {"exam_id": "a"}, {"exam_id": "b"}])})
    rows = ex.Exams(s).list_exams()
    assert [(r["id"], r["n"]) for r in rows] == [("a", 2), ("b", 1)]


def test_paging_continues_until_short_page():
    pages = [[{"exam_id": "a"}] * 1000, [{"exam_id": "a"}] * 3]
    s = Stub({("GET", "exams"): R(200, [{"id": "a"}]), ("GET", "exam_questions"): lambda p: R(200, pages[p["offset"] // 1000])})
    assert ex.Exams(s).list_exams()[0]["n"] == 1003


def test_save_calls_rpc_with_p_and_returns_id():
    s = Stub({("POST", "rpc/save_exam"): R(200, "new-id")})
    assert ex.Exams(s).save({"title": "x"}) == "new-id"
    assert s.calls[0][3] == {"p": {"title": "x"}}


def test_add_attempt_posts_row_without_returning():
    s = Stub({("POST", "exam_attempts"): R(201, None)})
    ex.Exams(s).add_attempt({"exam_title": "x"})
    assert s.calls[0][3] == {"exam_title": "x"} and s.calls[0][4] == "return=minimal"


def test_questions_and_attempt_filters():
    s = Stub({("GET", "exam_questions"): R(200, []), ("GET", "exam_attempts"): R(200, [{"id": "t1"}])})
    e = ex.Exams(s)
    e.questions("E1")
    assert s.calls[0][2]["exam_id"] == "eq.E1" and s.calls[0][2]["order"] == "position"
    assert e.attempt("t1") == {"id": "t1"}


def test_delete_uses_eq_filter():
    s = Stub({("DELETE", "exams"): R(204, None), ("DELETE", "exam_attempts"): R(204, None)})
    ex.Exams(s).delete_exam("E1"); ex.Exams(s).delete_attempt("T1")
    assert s.calls[0][2] == {"id": "eq.E1"} and s.calls[1][2] == {"id": "eq.T1"}


@pytest.mark.parametrize("body", [{"code": "42P01", "message": 'relation "exams" does not exist'},
                                  {"code": "PGRST205", "message": "Could not find the table 'public.exams' in the schema cache"},
                                  {"code": "PGRST202", "message": "Could not find the function public.save_exam"}])
def test_missing_schema_explains_how_to_fix(body):
    s = Stub({("GET", "exams"): R(404, body), ("POST", "rpc/save_exam"): R(404, body)})
    with pytest.raises(CloudSyncError) as e1:
        ex.Exams(s).list_exams()
    with pytest.raises(CloudSyncError) as e2:
        ex.Exams(s).save({})
    assert "schema.sql (bản 23)" in str(e1.value) and ex.NEED_V23 == str(e2.value)


def test_other_errors_keep_server_message():
    s = Stub({("POST", "rpc/save_exam"): R(400, {"code": "P0001", "message": "Câu 2: cần 2–4 lựa chọn khác nhau"})})
    with pytest.raises(CloudSyncError) as e:
        ex.Exams(s).save({})
    assert "Câu 2" in str(e.value) and str(e.value).startswith("Lưu đề")


# ── mức độ + ngân hàng câu hỏi (schema 21) ──
def test_level_and_names():
    assert [ex.level(v) for v in (1, "3", 4, 2.0)] == [1, 3, 4, 2]
    for bad in (0, 5, -1, 1.5, "", None, "x", True):
        assert ex.level(bad) is None, bad
    assert ex.level_name(2) == "Trung bình" and ex.level_name(4) == "Rất khó" and ex.level_name(None) == "Chưa gán"


def test_auto_level_rounds_up_and_ignores_unassigned():
    a = ex.auto_level
    assert a([]) is None and a([None, None]) is None
    assert a([1, 1, 1]) == 1 and a([4, 4]) == 4 and a([1, 2]) == 2 and a([1, 4]) == 3 and a([1, 1, 2]) == 1 and a([1, None, 3]) == 2
    assert ex.exam_level({"difficulty": 4}, [1, 1]) == 4 and ex.exam_level({"difficulty": None}, [1, 3]) == 2 and ex.exam_level({}, []) is None


def test_normalize_validate_keep_levels():
    assert ex.normalize({"question": "q", "options": ["a", "b"], "correct": [0], "difficulty": "3"})["difficulty"] == 3
    assert ex.normalize({"question": "q", "options": ["a", "b"], "correct": [0], "difficulty": 9})["difficulty"] is None
    ed = {"id": None, "title": "T", "description": "", "time_limit_min": "", "show_count": True, "shuffle_questions": False,
          "shuffle_options": False, "difficulty": 2,
          "questions": [Q(["a", "b"], [0], difficulty=4), Q(["a", "b"], [1])]}
    err, _, p = ex.validate(ed)
    assert err == "" and p["difficulty"] == 2 and [q["difficulty"] for q in p["questions"]] == [4, None]
    assert ex.validate({**ed, "difficulty": None})[2]["difficulty"] is None and ex.validate({**ed, "difficulty": 7})[2]["difficulty"] is None


def test_run_and_detail_carry_levels():
    qs = [Q(["a", "b"], [0], question="q1", difficulty=3), Q(["x", "y"], [1], question="q2")]
    run = ex.build_run({"shuffle_questions": False, "shuffle_options": False}, qs)
    assert [i["d"] for i in run] == [3, None] and [d["d"] for d in ex.detail(run, [[0], []])] == [3, None]


def test_level_stats_filter_counts():
    def D(d, ok):
        return {"q": "q", "o": ["a", "b"], "c": [0], "a": [0] if ok else [1], "e": "", "d": d}
    st = ex.level_stats([D(1, True), D(1, True), D(1, False), D(3, False), D(None, True), D(4, True)])
    assert st == [{"v": 1, "total": 3, "ok": 2}, {"v": 3, "total": 1, "ok": 0}, {"v": 4, "total": 1, "ok": 1}, {"v": 0, "total": 1, "ok": 1}]
    assert ex.level_stats([D(None, True), {"q": "q", "o": ["a"], "c": [0], "a": [], "e": ""}]) == []   # bài cũ (trước schema 21)
    qs = [{"difficulty": 1}, {"difficulty": 2}, {"difficulty": None}, {"difficulty": 2}, {}]
    assert ex.level_counts(qs) == {0: 2, 1: 1, 2: 2, 3: 0, 4: 0}
    assert len(ex.filter_levels(qs, {2})) == 2 and len(ex.filter_levels(qs, {0, 1})) == 3 and ex.filter_levels(qs, set()) == []


def test_draw_counts_no_duplicates_and_shortage():
    bank = [{"question": f"e{i}", "difficulty": 1} for i in range(5)] + [{"question": f"h{i}", "difficulty": 3} for i in range(2)] + [{"question": "u", "difficulty": None}]
    for seed in range(1, 30):
        picked, short = ex.draw(bank, {1: 3, 2: 0, 3: 2, 4: 0}, random.Random(seed).random)
        names = [q["question"] for q in picked]
        assert len(names) == 5 and len(set(names)) == 5 and "u" not in names and short == {}
        assert sum(n.startswith("e") for n in names) == 3 and sum(n.startswith("h") for n in names) == 2
    picked, short = ex.draw(bank, {1: 9, 2: 2, 3: 1, 4: 0})
    assert len(picked) == 6 and short == {1: 4, 2: 2}
    assert len(ex.draw(bank, {1: -3, 2: "x", 3: 1.9, 4: None})[0]) == 1


def test_q_key_and_copy():
    assert ex.q_key({"question": " Q ", "options": ["a", "b"]}) == ex.q_key({"question": "Q", "options": ["b", " a"]})
    assert ex.q_key({"question": "Q", "options": ["a", "b"]}) != ex.q_key({"question": "Q2", "options": ["a", "b"]})
    assert ex.q_key({"question": "Q", "options": ["a", "b"]}) != ex.q_key({"question": "Q", "options": ["a", "c"]})
    src = {"id": "x", "user_id": "u", "question": "q", "options": ["a", "b"], "correct": [1], "explanation": None, "difficulty": 2}
    c = ex.copy_q(src)
    assert c == {"question": "q", "options": ["a", "b"], "correct": [1], "explanation": "", "difficulty": 2}
    c["options"].append("z")
    assert len(src["options"]) == 2


def test_list_exams_collects_levels():
    s = Stub({("GET", "exams"): R(200, [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]),
              ("GET", "exam_questions"): R(200, [{"exam_id": "a", "difficulty": 1}, {"exam_id": "a", "difficulty": 3}, {"exam_id": "b", "difficulty": None}])})
    rows = ex.Exams(s).list_exams()
    assert rows[0]["levels"] == [1, 3] and rows[0]["n"] == 2 and rows[1]["levels"] == [None]
    assert s.calls[1][2]["select"] == "exam_id,difficulty"


def test_bank_client_calls():
    s = Stub({("GET", "exam_bank"): R(200, [{"id": "b1"}]), ("POST", "exam_bank"): R(201, None),
              ("PATCH", "exam_bank"): R(204, None), ("DELETE", "exam_bank"): R(204, None)})
    e = ex.Exams(s)
    assert e.list_bank() == [{"id": "b1"}]
    e.bank_add([{"question": "q"}]); e.bank_update("b1", {"difficulty": 2}); e.bank_delete(["b1", "b2"]); e.bank_delete([])
    assert s.calls[1][:2] == ("POST", "exam_bank") and s.calls[1][3] == [{"question": "q"}] and s.calls[1][4] == "return=minimal"
    assert s.calls[2][:3] == ("PATCH", "exam_bank", {"id": "eq.b1"}) and s.calls[2][3] == {"difficulty": 2}
    assert s.calls[3][2] == {"id": "in.(b1,b2)"} and len(s.calls) == 4     # xóa rỗng không gọi mạng


def test_bank_missing_schema_message():
    body = {"code": "42P01", "message": 'relation "exam_bank" does not exist'}
    s = Stub({("GET", "exam_bank"): R(404, body)})
    with pytest.raises(CloudSyncError) as e:
        ex.Exams(s).list_bank()
    assert "schema.sql (bản 23)" in str(e.value)


# ── nhãn + chia sẻ (schema 22) ──
def test_parse_tags_matches_web():
    p = ex.parse_tags
    assert p("  ngữ pháp ,N3;; kanji\nNgữ  Pháp , ") == ["ngữ pháp", "N3", "kanji"]
    assert p(["a", " A ", "b"]) == ["a", "b"] and p("") == [] and p(None) == [] and p("、，") == []


def test_validate_tags_limits():
    assert ex.validate_tags(["a", "b"]) == "" and ex.validate_tags([]) == ""
    assert "tối đa 10" in ex.validate_tags([f"t{i}" for i in range(11)])
    assert ex.validate_tags(["x" * 30]) == "" and "30 ký tự" in ex.validate_tags(["x" * 31])


def test_all_tags_filter_and_copy_keep_tags():
    bank = [{"tags": ["N3", "ngữ pháp"]}, {"tags": ["n3"]}, {"tags": []}, {}]
    assert ex.all_tags(bank) == [("N3", 2), ("ngữ pháp", 1)]
    assert len(ex.filter_tag(bank, "N3")) == 2 and len(ex.filter_tag(bank, "")) == 4 and ex.filter_tag(bank, "kanji") == []
    assert ex.copy_q({"question": "q", "options": ["a", "b"], "correct": [0], "tags": [" x ", "X"]})["tags"] == ["x"]
    assert "tags" not in ex.copy_q({"question": "q", "options": ["a", "b"], "correct": [0]})


def test_extract_token_and_share_link():
    t = "0123456789abcdef01234567"
    assert ex.extract_token(f"https://x.github.io/app/?thi={t}") == t
    assert ex.extract_token(f"  {t.upper()} ") == t and ex.extract_token(f"https://a/b?x=1&thi={t}#top") == t
    for bad in ("", "abc", t + "0", "https://a/?thi=" + t[:-1], None):
        assert ex.extract_token(bad) == "", bad
    assert ex.share_link("https://x.io/app/index.html?old=1#h", t) == f"https://x.io/app/index.html?thi={t}"
    assert ex.share_link("x.io/app", t) == f"https://x.io/app?thi={t}" and ex.share_link("", t) == t


def test_bank_update_ids_and_shares_client_calls():
    t = "0123456789abcdef01234567"
    s = Stub({("PATCH", "exam_bank"): R(204, None), ("GET", "exam_shares"): R(200, [{"exam_id": "E1", "token": t}]),
              ("POST", "rpc/share_exam"): R(200, t), ("DELETE", "exam_shares"): R(204, None),
              ("POST", "rpc/get_shared_exam"): R(200, {"title": "T", "questions": []}), ("POST", "rpc/import_shared_exam"): R(200, "new")})
    e = ex.Exams(s)
    e.bank_update_ids(["a", "b"], {"tags": ["x"]}); e.bank_update_ids([], {"tags": []})
    assert s.calls[0][2] == {"id": "in.(a,b)"} and s.calls[0][3] == {"tags": ["x"]} and len(s.calls) == 1
    assert e.list_shares() == {"E1": t}
    assert e.share("E1") == t and s.calls[-1][3] == {"p_exam": "E1"}
    e.unshare("E1"); assert s.calls[-1][2] == {"exam_id": "eq.E1"}
    assert e.get_shared(t)["title"] == "T" and s.calls[-1][3] == {"p_token": t}
    assert e.import_shared(t) == "new" and s.calls[-1][3] == {"p_token": t}


def test_list_shares_missing_schema_is_empty_not_error():
    s = Stub({("GET", "exam_shares"): R(404, {"code": "42P01", "message": 'relation "exam_shares" does not exist'}),
              ("POST", "rpc/share_exam"): R(404, {"code": "PGRST202", "message": "Could not find the function public.share_exam"})})
    assert ex.Exams(s).list_shares() == {}
    with pytest.raises(CloudSyncError) as e:
        ex.Exams(s).share("E1")
    assert "bản 23" in str(e.value)


def test_plan_tag_changes_groups_and_limits():
    qs = [{"id": "1", "tags": ["a"]}, {"id": "2", "tags": ["a", "b"]}, {"id": "3", "tags": []}, {"id": "4", "tags": ["x"]}]
    g, err = ex.plan_tag_changes(qs, ["N3"], ["a"])
    assert err == ""
    d = {tuple(t): ids for t, ids in g}
    assert d == {("N3",): ["1", "3"], ("b", "N3"): ["2"], ("x", "N3"): ["4"]}
    assert ex.plan_tag_changes(qs, [], ["zzz"]) == ([], "")                               # không có gì đổi
    assert ex.plan_tag_changes([{"id": "1", "tags": ["A"]}], ["a"], []) == ([], "")      # thêm nhãn đã có (khác hoa thường)
    full = [{"id": "1", "tags": [f"t{i}" for i in range(10)]}]
    assert "tối đa 10" in ex.plan_tag_changes(full, ["more"], [])[1]


# ── cộng đồng (schema 23) ──
def _cx_data(**kw):
    d = {"title": "Đề cộng đồng", "description": "mô tả", "time_limit_min": 15, "show_count": False, "shuffle_questions": True, "shuffle_options": False, "difficulty": 2,
         "questions": [{"question": "Q1", "options": ["a", "b"], "correct": [1], "explanation": "gt", "difficulty": 1},
                       {"question": "", "options": ["a", "b"], "correct": [0]},                 # hỏng → bị bỏ
                       {"question": "Q2", "options": ["a", "b", "c"], "correct": [0, 2]}]}
    d.update(kw)
    return d


def test_shared_to_exam_filters_bad_questions_and_builds_exam():
    e, qs = ex.shared_to_exam(_cx_data())
    assert [q["question"] for q in qs] == ["Q1", "Q2"] and qs[0]["explanation"] == "gt" and qs[1]["difficulty"] is None
    assert e == {"id": None, "title": "Đề cộng đồng", "description": "mô tả", "time_limit_min": 15, "show_count": False, "shuffle_questions": True,
                 "shuffle_options": False, "difficulty": 2}


def test_shared_to_exam_edge_cases():
    assert ex.shared_to_exam(None) == (None, []) and ex.shared_to_exam({"questions": []}) == (None, [])
    assert ex.shared_to_exam(_cx_data(questions=[{"question": "", "options": ["a"]}])) == (None, [])
    e, _ = ex.shared_to_exam(_cx_data(time_limit_min="abc", title="x" * 500, difficulty=9, show_count=None))
    assert e["time_limit_min"] is None and len(e["title"]) == ex.EX_MAX["title"] and e["difficulty"] is None and e["show_count"] is True


def test_community_client_calls():
    s = Stub({("GET", "community_exams"): R(200, [{"id": "c1", "source_exam": "E1", "published": True}, {"id": "c2", "source_exam": None, "published": False}]),
              ("POST", "rpc/publish_community_exam"): R(200, "c1"), ("POST", "rpc/unpublish_community_exam"): R(204, None), ("POST", "rpc/report_community_exam"): R(204, None)})
    e = ex.Exams(s)
    rows, more = e.list_community()
    assert len(rows) == 2 and more is False and s.calls[-1][2]["select"].startswith("id,created_by") and s.calls[-1][2]["limit"] == 21 and s.calls[-1][2]["offset"] == 0
    assert e.get_community("c1")["id"] == "c1" and s.calls[-1][2]["id"] == "eq.c1"
    assert e.my_published("U1") == {"E1": {"id": "c1", "published": True}} and s.calls[-1][2]["created_by"] == "eq.U1"
    assert e.uid() == "u1" and ex.Exams(object()).uid() is None
    assert e.publish("E1", "  Cô Lan ") == "c1" and s.calls[-1][3] == {"p_exam": "E1", "p_display_name": "Cô Lan"}
    e.publish("E1", ""); assert s.calls[-1][3]["p_display_name"] is None
    e.unpublish("c1"); assert s.calls[-1][3] == {"p_id": "c1"}
    e.report("c1", " sai "); assert s.calls[-1][3] == {"p_id": "c1", "p_reason": "sai"}


def test_community_errors_and_missing_schema():
    s = Stub({("GET", "community_exams"): R(404, {"code": "42P01", "message": 'relation "community_exams" does not exist'}),
              ("POST", "rpc/publish_community_exam"): R(400, {"code": "P0001", "message": "Mỗi người đăng tối đa 30 đề — hãy gỡ bớt đề cũ"})})
    e = ex.Exams(s)
    assert e.my_published("U1") == {}
    with pytest.raises(CloudSyncError) as a:
        e.list_community()
    assert "bản 23" in str(a.value)
    with pytest.raises(CloudSyncError) as b:
        e.publish("E1")
    assert "tối đa 30 đề" in str(b.value)


def test_community_term_sanitizes():
    assert ex.community_term('  50%_(),"*x  y ') == "50 x y" and ex.community_term(None) == "" and len(ex.community_term("a" * 200)) == 60


def test_list_community_paging_search_sort_level():
    rows = [{"id": f"c{i}"} for i in range(21)]
    s = Stub({("GET", "community_exams"): R(200, rows)})
    e = ex.Exams(s)
    got, more = e.list_community()
    assert len(got) == 20 and more is True and got[-1]["id"] == "c19"                      # hàng thứ 21 chỉ để biết còn trang sau
    p = s.calls[-1][2]
    assert p["limit"] == 21 and p["offset"] == 0 and p["order"] == "updated_at.desc,id" and "or" not in p and "difficulty" not in p
    e.list_community(q=' Kanji, (N5)% ', level="0", sort="size", offset=40)
    p = s.calls[-1][2]
    assert p["offset"] == 40 and p["difficulty"] == "is.null" and p["order"].startswith("n_questions.desc")
    assert p["or"] == "(title.ilike.*Kanji N5*,owner_name.ilike.*Kanji N5*,description.ilike.*Kanji N5*)"
    e.list_community(level="3", sort="name"); p = s.calls[-1][2]
    assert p["difficulty"] == "eq.3" and p["order"] == "title.asc,id"
    e.list_community(level="9", sort="bogus", offset=-5); p = s.calls[-1][2]
    assert "difficulty" not in p and p["order"] == "updated_at.desc,id" and p["offset"] == 0
    s2 = Stub({("GET", "community_exams"): R(200, rows[:3])})
    assert ex.Exams(s2).list_community()[1] is False
