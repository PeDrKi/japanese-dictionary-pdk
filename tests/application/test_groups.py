"""Schema bản 16: nhóm "từ riêng" tự tạo (card_groups) + cards.extra: lưu, màu, trường riêng, xóa nhóm, lọc, CSV, đồng bộ."""
import pytest

from application.card_service import CardService
from database import models
from domain import groups as G
from infrastructure import cloud_sync, csv_handler
from infrastructure.db.sqlite_repositories import SqliteCardRepository


@pytest.fixture
def svc(fresh_db):
    G.invalidate()
    return CardService(SqliteCardRepository())


def _add(svc, ch, vi, **kw):
    data, _ = svc.validate_and_build(card_type="vocab", character=ch, meaning_vi=vi, **kw)
    return svc.add(data)


def test_four_builtin_groups_and_override(svc):
    gs = models.list_card_groups()
    assert [g["key"] for g in gs] == ["surname", "given", "place", "org"]
    models.save_card_group("surname", "Họ", "#112233", [{"label": "Hán tự"}])
    g = G.name_group("surname")
    assert g["color"] == "#112233" and [f["label"] for f in g["fields"]] == ["Hán tự"]
    models.reset_card_group("surname"); assert G.name_group("surname")["color"] == "#E5738B"


def test_custom_group_card_with_extra_and_delete(svc):
    key = models.save_card_group(None, "Món ăn", "#aa3311", [{"label": "Vùng miền"}])
    assert G.name_kind_color(key) == "#aa3311"
    fk = G.name_group(key)["fields"][0]["k"]
    cid = _add(svc, "ラーメン", "mì ramen", name_kind=key, extra={fk: "Fukuoka"})
    c = svc.get(cid)
    assert c["name_kind"] == key and G.parse_extra(c["extra"]) == {fk: "Fukuoka"}
    assert models.delete_card_group(key) == 1
    c = svc.get(cid)
    assert c["name_kind"] is None and c["extra"] is None


def test_duplicate_group_name_and_validation(svc):
    models.save_card_group(None, "Món ăn", "#aa3311", [])
    with pytest.raises(models.GroupError):
        models.save_card_group(None, "món ăn", "#000000", [])
    with pytest.raises(models.GroupError):
        models.save_card_group(None, "  ", "#000000", [])
    key = models.save_card_group(None, "Nhiều trường", "bad", [{"label": f"t{i}"} for i in range(9)])
    g = G.name_group(key)
    assert g["color"] == G.DEFAULT_COLOR and len(g["fields"]) == 6


def test_unknown_group_dropped(svc):
    cid = _add(svc, "犬", "chó", name_kind="khong-co-nhom")
    assert svc.get(cid)["name_kind"] is None


def test_sync_field_lists_cover_groups():
    assert cloud_sync.SCHEMA_MIN >= 16
    assert "extra" in cloud_sync.CARD_FIELDS and "card_groups" in cloud_sync.FIELDS
    assert "card_groups" in cloud_sync.VERSIONED


def test_builtin_group_can_be_deleted_and_restored(svc):
    cid = _add(svc, "田中", "Tanaka", name_kind="surname")
    assert models.delete_card_group("surname") == 1
    assert svc.get(cid)["name_kind"] is None
    assert "surname" not in [g["key"] for g in models.list_card_groups()]
    # tên "Họ" giờ dùng được cho nhóm khác, nhóm bị xóa không chặn trùng tên
    k = models.save_card_group(None, "Họ", "#000000", [])
    with pytest.raises(models.GroupError):
        models.restore_card_group("surname")
    models.delete_card_group(k)
    models.restore_card_group("surname")
    g = G.name_group("surname")
    assert g and g["name"] == "Họ" and g["color"] == "#E5738B"
    assert G.safe_name_kind("surname") == "surname"
