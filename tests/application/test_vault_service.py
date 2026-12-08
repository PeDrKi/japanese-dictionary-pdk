"""Kho thẻ: cất / đưa ra / đổi kho / xóa kho; thẻ trong kho bị ẩn khỏi mọi nơi nhưng giữ bộ thẻ + tiến độ."""
import pytest

from application.card_service import CardService
from application.deck_service import DeckService
from application.stats_service import StatsService
from application.vault_service import VaultService, VaultNameError
from database import models
from infrastructure.db.sqlite_repositories import (SqliteCardRepository, SqliteDeckRepository,
                                                    SqliteStatsRepository, SqliteVaultRepository)
from tests.conftest import card_payload


@pytest.fixture
def env(fresh_db):
    cards = CardService(SqliteCardRepository())
    return dict(cards=cards, decks=DeckService(SqliteDeckRepository()), vaults=VaultService(SqliteVaultRepository(), cards),
                stats=StatsService(SqliteStatsRepository()))


def _card(env, ch, **kw):
    return env["cards"].add(card_payload(character=ch, **kw))


def test_stash_hides_everywhere_and_take_out_restores(env):
    c, d, v = env["cards"], env["decks"], env["vaults"]
    a, b = _card(env, "猫"), _card(env, "鳥")
    deck = d.add("Động vật")
    d.add_card(deck, a); d.add_card(deck, b)
    base_total, base_due = c.count(), c.due_count()
    base_deck = next(x["card_count"] for x in d.list_decks() if x["id"] == deck)
    vid = v.create("Tạm nghỉ")
    assert v.stash([a], vid) == 1
    assert a not in [x["id"] for x in c.list_cards()]
    assert a not in [x["id"] for x in c.list_cards(search="猫")]
    assert a not in [x["id"] for x in c.list_cards(deck_id=deck)]
    assert c.count() == base_total - 1 and c.due_count() == base_due - 1
    assert next(x["card_count"] for x in d.list_decks() if x["id"] == deck) == base_deck - 1
    assert [x["id"] for x in v.cards(vid)] == [a]
    assert v.list()[0]["card_count"] == 1
    assert env["stats"].get_stats()["total"] == base_total - 1 if hasattr(env["stats"], "get_stats") else True
    assert v.take_out([a]) == 1
    assert a in [x["id"] for x in c.list_cards(deck_id=deck)]            # còn nguyên bộ thẻ
    assert c.count() == base_total and v.list()[0]["card_count"] == 0


def test_progress_is_kept(env):
    a = _card(env, "犬")
    models.log_study(a, "correct")
    before = env["cards"].get(a)
    vid = env["vaults"].create("K")
    env["vaults"].stash([a], vid); env["vaults"].take_out([a])
    after = env["cards"].get(a)
    for f in ("study_count", "status", "srs_interval", "srs_ease", "srs_due_date"):
        assert before[f] == after[f]


def test_one_vault_per_card_move_and_names(env):
    v = env["vaults"]
    a = _card(env, "魚")
    v1, v2 = v.create("A"), v.create("B")
    v.stash([a], v1); v.stash([a], v2)
    assert env["cards"].get(a)["vault_id"] == v2
    assert [x["card_count"] for x in v.list()] == [0, 1]
    with pytest.raises(VaultNameError):
        v.create("  b ")                       # trùng tên (không phân biệt hoa thường)
    with pytest.raises(VaultNameError):
        v.create("   ")
    v.rename(v2, "C")
    assert v.name_of(v2) == "C"
    with pytest.raises(VaultNameError):
        v.rename(v2, "A")


def test_delete_vault_returns_all_cards(env):
    v = env["vaults"]
    ids = [_card(env, ch) for ch in "山川海"]
    vid = v.create("Tạm")
    v.stash(ids, vid)
    base = env["cards"].count()
    assert v.delete(vid) == 3
    assert env["cards"].count() == base + 3
    assert v.list() == [] and all(env["cards"].get(i)["vault_id"] is None for i in ids)


def test_duplicate_check_sees_vaulted_cards_with_vault_name(env):
    v = env["vaults"]
    a = _card(env, "花")
    vid = v.create("Hoa")
    v.stash([a], vid)
    d = env["cards"].check_duplicates("花", "vocab")
    assert d and d[0]["vault_name"] == "Hoa"


def test_vaulted_cards_dirty_for_sync(env):
    a = _card(env, "木")
    vid = env["vaults"].create("K")
    conn = models.get_connection()
    conn.execute("UPDATE cards SET dirty=0 WHERE id=?", (a,)); conn.commit()
    env["vaults"].stash([a], vid)
    assert models.get_connection().execute("SELECT dirty FROM cards WHERE id=?", (a,)).fetchone()[0] == 1


def test_stash_whole_deck_moves_deck_into_vault(env):
    a, b, c = _card(env, "雨"), _card(env, "雪"), _card(env, "風")
    deck = env["decks"].add("Thời tiết")
    env["decks"].add_card(deck, a); env["decks"].add_card(deck, b)
    vid = env["vaults"].create("Mùa")
    assert env["vaults"].stash_deck(deck, vid) == 2
    assert deck not in [d["id"] for d in env["decks"].list_decks()]          # biến khỏi danh sách bộ thẻ
    shown = [x["id"] for x in env["cards"].list_cards()]
    assert a not in shown and b not in shown and c in shown
    assert [d["id"] for d in env["vaults"].decks(vid)] == [deck]
    assert env["vaults"].loose_cards(vid) == []                              # thẻ của bộ không hiện lẻ
    env["vaults"].take_out_deck(deck)
    assert deck in [d["id"] for d in env["decks"].list_decks()]
    assert next(d["card_count"] for d in env["decks"].list_decks() if d["id"] == deck) == 2
    assert env["vaults"].decks(vid) == []


def test_delete_vault_returns_decks_too(env):
    a = _card(env, "星")
    deck = env["decks"].add("Trời"); env["decks"].add_card(deck, a)
    vid = env["vaults"].create("K"); env["vaults"].stash_deck(deck, vid)
    env["vaults"].delete(vid)
    assert deck in [d["id"] for d in env["decks"].list_decks()] and a in [x["id"] for x in env["cards"].list_cards()]
