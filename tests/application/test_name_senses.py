"""Schema bản 15: thẻ tên riêng (name_kind) + nhiều nghĩa / từ loại (senses): lưu, đọc lại, lọc, tìm kiếm, CSV, migration, danh sách trường sync."""
import sqlite3

import pytest

from application.card_service import CardService
from database import db as db_module, models
from domain import senses as S
from infrastructure import cloud_sync, csv_handler
from infrastructure.db.sqlite_repositories import SqliteCardRepository


@pytest.fixture
def svc(fresh_db):
    return CardService(SqliteCardRepository())


def _add(svc, ch, vi, **kw):
    data, _ = svc.validate_and_build(card_type="vocab", character=ch, meaning_vi=vi, **kw)
    return svc.add(data)


def test_roundtrip_name_kind_and_senses(svc):
    cid = _add(svc, "学", "học", pos="verb1", reading_kana="まなぶ", name_kind="surname",
               senses=[{"pos": "noun", "reading": "がく", "meaning": "học vấn"}, {"pos": "", "reading": "", "meaning": ""}])
    c = svc.get(cid)
    assert c["name_kind"] == "surname"
    assert S.parse_senses(c["senses"]) == [{"pos": "noun", "reading": "がく", "meaning": "học vấn"}]
    data, _ = svc.validate_and_build(card_type="vocab", character="学", meaning_vi="học", name_kind="", senses=[])
    svc.update(cid, data)
    c = svc.get(cid)
    assert c["name_kind"] is None and c["senses"] is None


def test_invalid_name_kind_dropped(svc):
    cid = _add(svc, "犬", "chó", name_kind="bogus")
    assert svc.get(cid)["name_kind"] is None


def test_filters_pos_matches_extra_senses_and_name_kind(svc):
    a = _add(svc, "学", "học", pos="verb1", senses=[{"pos": "noun", "reading": "がく", "meaning": "học vấn"}])
    b = _add(svc, "田中", "Tanaka", name_kind="surname")
    c = _add(svc, "東京", "Tokyo", name_kind="place", pos="noun")
    ids = lambda **kw: {x["id"] for x in svc.list_cards(**kw)}
    assert a in ids(pos_filter="noun") and a in ids(pos_filter="verb1") and a in ids(pos_filter="verb*")
    assert c in ids(pos_filter="noun") and b not in ids(pos_filter="noun")
    assert ids(name_kind_filter="*") == {b, c}
    assert ids(name_kind_filter="surname") == {b}
    assert svc.count(name_kind_filter="place") == 1 and svc.count(name_kind_filter="*") == 2
    assert a in ids(search="học vấn")       # tìm kiếm khớp cả nghĩa phụ
    assert a in ids(search="がく")


def test_csv_roundtrip(svc, tmp_path):
    _add(svc, "学", "học", name_kind="given", senses=[{"pos": "noun", "reading": "がく", "meaning": "học vấn"}])
    p = tmp_path / "x.csv"
    csv_handler.export_csv(svc.list_cards(search="学"), str(p))
    valid, errors = csv_handler.import_csv(str(p))
    assert not errors
    row = next(r for r in valid if r["character"] == "学")
    assert row["name_kind"] == "given" and S.parse_senses(row["senses"])[0]["meaning"] == "học vấn"


def test_migration_adds_columns_to_old_db(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    monkeypatch.setattr(db_module, "DB_PATH", str(path))
    models.close_thread_connection()
    db_module.init_db(seed_sample_data=False)
    models.close_thread_connection()
    con = sqlite3.connect(path)
    con.execute("DROP INDEX idx_cards_name_kind"); con.execute("ALTER TABLE cards DROP COLUMN senses"); con.execute("ALTER TABLE cards DROP COLUMN name_kind")
    con.commit(); con.close()
    db_module.init_db(seed_sample_data=False)       # chạy lại → tự thêm cột
    cols = {r[1] for r in models.get_connection().execute("PRAGMA table_info(cards)")}
    assert {"name_kind", "senses"} <= cols
    models.close_thread_connection()


def test_sync_fields_and_schema_min():
    assert "name_kind" in cloud_sync.CARD_FIELDS and "senses" in cloud_sync.CARD_FIELDS
    assert cloud_sync.SCHEMA_MIN == 16
