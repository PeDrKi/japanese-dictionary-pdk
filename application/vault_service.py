"""
application/vault_service.py — Kho thẻ: cất thẻ vào kho (ẩn khỏi mọi nơi, giữ bộ thẻ + tiến độ), đưa ra, đổi kho,
tạo / đổi tên / xóa kho (xóa kho = đưa toàn bộ thẻ ra). Lỗi nhập liệu ném VaultNameError (thông điệp tiếng Việt).
"""
from database.models import VaultNameError  # noqa: F401  (UI bắt lỗi này)
from domain.repositories import VaultRepository


class VaultService:
    def __init__(self, repo: VaultRepository, card_service=None):
        self._r = repo
        self._cards = card_service

    def list(self):
        return self._r.list()

    def get(self, vault_id):
        return self._r.get(vault_id)

    def name_of(self, vault_id):
        v = self._r.get(vault_id) if vault_id else None
        return v["name"] if v else None

    def create(self, name, icon=""):
        return self._r.add(name, icon)

    def rename(self, vault_id, name, icon=None):
        self._r.rename(vault_id, name, icon)

    def delete(self, vault_id):
        """Trả số thẻ đã được đưa ra khỏi kho."""
        return self._r.delete(vault_id)

    def stash(self, card_ids, vault_id):
        return self._r.move_cards(card_ids, vault_id)

    def take_out(self, card_ids):
        return self._r.move_cards(card_ids, None)

    def cards(self, vault_id, search=None):
        return self._cards.list_cards(vault_id=vault_id, search=search) if self._cards else []

    def decks(self, vault_id):
        return self._r.decks(vault_id)

    def stash_deck(self, deck_id, vault_id):
        """Chuyển CẢ BỘ THẺ vào kho: bộ thẻ biến khỏi danh sách bộ thẻ, các thẻ của bộ cùng vào kho. Trả số thẻ đã cất."""
        return self._r.move_deck(deck_id, vault_id)

    def take_out_deck(self, deck_id):
        return self._r.move_deck(deck_id, None)

    def loose_cards(self, vault_id, search=None):
        """Thẻ trong kho không thuộc bộ thẻ nào đang nằm trong kho này."""
        inside = set()
        for d in self.decks(vault_id):
            inside |= {c["id"] for c in self._cards.list_cards(vault_id=vault_id, deck_id=d["id"])} if self._cards else set()
        return [c for c in self.cards(vault_id, search) if c["id"] not in inside]
