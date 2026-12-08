"""Chế độ cộng đồng (client): gọi đúng RPC, nhận lỗi 'chưa có hàm' → hướng dẫn chạy schema 17."""
import pytest
from infrastructure.cloud_sync import CloudSync, CloudSyncError
from infrastructure.community import Community, NEED_V17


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
        self.calls.append((method, path, json_body))
        return self.routes[path]


def test_list_decks_merges_counts_and_defaults_kind():
    s = Stub({"starter_decks": R(200, [{"id": "a", "name": "A"}, {"id": "b", "name": "B", "kind": "community"}]),
              "rpc/starter_counts": R(200, [{"deck_id": "a", "n": 7}])})
    rows = Community(s).list_decks()
    assert [(r["id"], r["kind"], r["n"]) for r in rows] == [("a", "official", 7), ("b", "community", 0)]


def test_list_works_without_counts_function():
    s = Stub({"starter_decks": R(200, [{"id": "a", "name": "A"}]),
              "rpc/starter_counts": R(404, {"code": "42883", "message": "function starter_counts does not exist"})})
    assert Community(s).list_decks()[0]["n"] == 0


def test_publish_sends_expected_body():
    s = Stub({"rpc/publish_community_deck": R(200, "sid")})
    assert Community(s).publish("d1", "T", "mô tả", "Tên", "N5") == "sid"
    assert s.calls[0][2] == {"p_deck": "d1", "p_title": "T", "p_description": "mô tả", "p_display_name": "Tên", "p_level": "N5"}


def test_publish_empty_level_is_null():
    s = Stub({"rpc/publish_community_deck": R(200, "sid")})
    Community(s).publish("d1", "T", "", "", "")
    assert s.calls[0][2]["p_level"] is None


def test_add_unpublish_report():
    s = Stub({"rpc/import_starter_deck": R(200, {"deck_id": "x", "name": "N", "added": 3, "linked": 1}),
              "rpc/unpublish_community_deck": R(200, None), "rpc/report_starter": R(200, None)})
    c = Community(s)
    assert c.add("sid")["added"] == 3
    c.unpublish("sid"); c.report("sid", "spam")
    assert [x[1] for x in s.calls] == ["rpc/import_starter_deck", "rpc/unpublish_community_deck", "rpc/report_starter"]
    assert s.calls[2][2] == {"p_id": "sid", "p_reason": "spam"}


def test_missing_function_gives_schema_hint():
    s = Stub({"rpc/publish_community_deck": R(404, {"code": "42883", "message": "function public.publish_community_deck does not exist"})})
    with pytest.raises(CloudSyncError) as e:
        Community(s).publish("d", "t", "", "", "")
    assert str(e.value) == NEED_V17


def test_server_error_message_is_passed_through():
    s = Stub({"rpc/publish_community_deck": R(400, {"message": "Bộ thẻ chưa có thẻ nào để đăng"})})
    with pytest.raises(CloudSyncError, match="chưa có thẻ nào"):
        Community(s).publish("d", "t", "", "", "")


def test_my_id():
    assert Community(Stub({})).my_id() == "u1"


def test_publish_cards_body():
    s = Stub({"rpc/publish_community_cards": R(200, "sid")})
    assert Community(s).publish_cards(["a", "b"], "T", "", "Tên", "") == "sid"
    assert s.calls[0][2] == {"p_cards": ["a", "b"], "p_title": "T", "p_description": "", "p_display_name": "Tên", "p_level": None}


def test_category_calls():
    s = Stub({"rpc/publish_community_category": R(200, 3), "rpc/import_starter_category": R(200, {"decks": 2, "added": 5, "linked": 0})})
    c = Community(s)
    assert c.publish_category("cat1", "Tên", "") == 3
    assert s.calls[0][2] == {"p_category": "cat1", "p_display_name": "Tên", "p_level": None}
    assert c.add_category("u2", "Bài 1")["decks"] == 2
    assert s.calls[1][2] == {"p_owner": "u2", "p_category": "Bài 1"}


def test_suggest_body_add_and_edit():
    s = Stub({"rpc/suggest_starter_card": R(200, "sg1")})
    c = Community(s)
    assert c.suggest("st1", {"type": "vocab", "character": "犬", "meaning_vi": "chó", "extra": "bị bỏ"}, None, "ghi chú", "Tên") == "sg1"
    b = s.calls[0][2]
    assert b["p_starter"] == "st1" and b["p_target_type"] is None and b["p_target_character"] is None
    assert b["p_card"]["character"] == "犬" and "extra" not in b["p_card"] and b["p_card"]["reading_kana"] == ""
    assert b["p_note"] == "ghi chú" and b["p_display_name"] == "Tên"
    c.suggest("st1", {"type": "vocab", "character": "猫", "meaning_vi": "mèo"}, ("vocab", "猫"))
    b = s.calls[1][2]
    assert (b["p_target_type"], b["p_target_character"]) == ("vocab", "猫") and b["p_note"] is None


def test_decide_withdraw_lists():
    s = Stub({"rpc/decide_suggestion": R(200, {"status": "accepted", "local": True}), "rpc/withdraw_suggestion": R(200, None),
              "starter_suggestions": R(200, [{"id": "x"}]), "starter_cards": R(200, [{"character": "猫"}])})
    c = Community(s)
    assert c.decide("sg1", True) == {"status": "accepted", "local": True}
    assert s.calls[0][2] == {"p_id": "sg1", "p_accept": True}
    c.withdraw("sg1")
    assert c.list_suggestions() == [{"id": "x"}] and c.list_cards("st1")[0]["character"] == "猫"


def test_missing_suggestion_table_gives_v18_hint():
    from infrastructure.community import NEED_V18
    s = Stub({"starter_suggestions": R(404, {"code": "42P01", "message": 'relation "public.starter_suggestions" does not exist'})})
    with pytest.raises(CloudSyncError) as e:
        Community(s).list_suggestions()
    assert str(e.value) == NEED_V18
    s2 = Stub({"rpc/decide_suggestion": R(404, {"code": "PGRST202", "message": "Could not find the function public.decide_suggestion(p_accept, p_id)"})})
    with pytest.raises(CloudSyncError) as e2:
        Community(s2).decide("a", True)
    assert str(e2.value) == NEED_V18


def test_diff_lines():
    pytest.importorskip("tkinter")
    from ui.contrib_dialog import diff_lines
    add = diff_lines({"kind": "add", "type": "vocab", "character": "犬", "meaning_vi": "chó"}, None)
    assert "Chữ / từ: 犬" in add and "Loại: Từ vựng" in add and not any("Âm On" in x for x in add)
    edit = diff_lines({"kind": "edit", "character": "猫", "meaning_vi": "con mèo", "type": "vocab"}, {"character": "猫", "meaning_vi": "mèo", "type": "vocab"})
    assert edit == ["Nghĩa: mèo → con mèo"]
