"""Đồng bộ Kho thẻ (schema bản 13): vaults đi trước cards; vault_id đồng bộ hai chiều; xóa kho đưa thẻ ra ở mọi máy."""
from application.card_service import CardService
from application.vault_service import VaultService
from infrastructure import cloud_sync
from infrastructure.db.sqlite_repositories import SqliteCardRepository, SqliteVaultRepository
from tests.conftest import card_payload
from tests.infrastructure.test_cloud_sync import mk, remote   # noqa: F401


def test_sync_config_orders_vaults_before_cards():
    assert cloud_sync.SCHEMA_MIN >= 14 and "vault_id" in cloud_sync.DECK_FIELDS
    v = cloud_sync.VERSIONED
    assert v.index("vaults") < v.index("cards")
    assert "vault_id" in cloud_sync.CARD_FIELDS and "vaults" in cloud_sync.HARD_DELETE_TABLES


def svcs():
    cards = CardService(SqliteCardRepository())
    return cards, VaultService(SqliteVaultRepository(), cards)


def test_vault_roundtrip_and_delete(mk, cloud):
    a, b = mk("a"), mk("b")
    a.use()
    cards, vaults = svcs()
    cid = cards.add(card_payload(character="猫"))
    vid = vaults.create("Tạm nghỉ")
    vaults.stash([cid], vid)
    a.sync()
    assert remote(cloud, "vaults")[0]["name"] == "Tạm nghỉ"
    assert remote(cloud, "cards")[0]["vault_id"] == vid
    b.sync(); b.use()
    cards, vaults = svcs()
    assert cards.get(cid)["vault_id"] == vid and cards.count() == 0 or cards.get(cid)["vault_id"] == vid
    vaults.take_out([cid])                         # b đưa ra
    b.sync(); a.sync(); a.use()
    cards, vaults = svcs()
    assert cards.get(cid)["vault_id"] is None
    vaults.stash([cid], vid)
    a.sync()
    vaults.delete(vid)                             # a xóa kho
    a.sync(); b.sync(); b.use()
    cards, vaults = svcs()
    assert vaults.list() == [] and cards.get(cid)["vault_id"] is None
    assert remote(cloud, "vaults") == [] and remote(cloud, "cards")[0]["vault_id"] is None
