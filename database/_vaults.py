"""
_vaults.py — Kho thẻ (bảng vaults + cards.vault_id), cùng cấu trúc với Supabase schema bản 13 / bản web.

Thẻ nằm trong kho bị ẩn khỏi mọi nơi (danh sách, tìm kiếm, bộ thẻ, ôn tập, thống kê); chỉ hiện trong màn Kho.
Thẻ giữ nguyên bộ thẻ + tiến độ SRS. Mỗi thẻ ở tối đa 1 kho. Xóa kho = đưa toàn bộ thẻ ra ngoài rồi xóa (xóa cứng, có tombstone).
"""
from ._common import get_connection, _db_op
from infrastructure.id_gen import uuid7
from domain.natural_sort import natural_key

_NOW = "datetime('now','localtime')"


class VaultNameError(ValueError):
    pass


def _clean(name):
    n = " ".join((name or "").split())
    if not n:
        raise VaultNameError("Hãy nhập tên kho")
    if len(n) > 60:
        raise VaultNameError("Tên kho tối đa 60 ký tự")
    return n


def _check_unique(conn, name, exclude_id=None):
    q = "SELECT id FROM vaults WHERE lower(name)=lower(?)"
    p = [name]
    if exclude_id:
        q += " AND id != ?"; p.append(exclude_id)
    if conn.execute(q, p).fetchone():
        raise VaultNameError(f"Đã có kho tên “{name}”")


@_db_op
def list_vaults():
    rows = get_connection().execute("""
        SELECT v.*, (SELECT COUNT(*) FROM cards c WHERE c.vault_id = v.id AND c.deleted_at IS NULL) AS card_count
        FROM vaults v ORDER BY v.sort_order, v.created_at, v.id""").fetchall()
    return [dict(r) for r in rows]


@_db_op
def get_vault(vault_id):
    r = get_connection().execute("SELECT * FROM vaults WHERE id=?", (vault_id,)).fetchone()
    return dict(r) if r else None


@_db_op
def add_vault(name, icon=""):
    conn = get_connection()
    name = _clean(name)
    _check_unique(conn, name)
    vid = uuid7()
    nxt = conn.execute("SELECT COALESCE(MAX(sort_order),0)+1 FROM vaults").fetchone()[0]
    conn.execute(f"INSERT INTO vaults (id,name,icon,sort_order,created_at,updated_at) VALUES (?,?,?,?,{_NOW},{_NOW})",
                 (vid, name, (icon or "")[:16], nxt))
    conn.commit()
    return vid


@_db_op
def rename_vault(vault_id, name, icon=None):
    conn = get_connection()
    name = _clean(name)
    _check_unique(conn, name, vault_id)
    if icon is None:
        conn.execute(f"UPDATE vaults SET name=?, updated_at={_NOW} WHERE id=?", (name, vault_id))
    else:
        conn.execute(f"UPDATE vaults SET name=?, icon=?, updated_at={_NOW} WHERE id=?", (name, (icon or "")[:16], vault_id))
    conn.commit()


@_db_op
def delete_vault(vault_id):
    """Đưa toàn bộ thẻ ra khỏi kho rồi xóa kho. Trả số thẻ đã được đưa ra."""
    conn = get_connection()
    conn.execute(f"UPDATE decks SET vault_id=NULL, updated_at={_NOW} WHERE vault_id=?", (vault_id,))
    n = conn.execute("SELECT COUNT(*) FROM cards WHERE vault_id=?", (vault_id,)).fetchone()[0]
    conn.execute(f"UPDATE cards SET vault_id=NULL, updated_at={_NOW} WHERE vault_id=?", (vault_id,))
    conn.execute("DELETE FROM vaults WHERE id=?", (vault_id,))
    conn.commit()
    return n


@_db_op
def move_cards_to_vault(card_ids, vault_id):
    """vault_id=None → đưa ra khỏi kho. Giữ nguyên bộ thẻ và tiến độ. Trả số thẻ đã đổi."""
    ids = list(card_ids or [])
    if not ids:
        return 0
    conn = get_connection()
    if vault_id and not conn.execute("SELECT 1 FROM vaults WHERE id=?", (vault_id,)).fetchone():
        raise VaultNameError("Kho này không còn tồn tại")
    ph = ",".join("?" * len(ids))
    cur = conn.execute(f"UPDATE cards SET vault_id=?, updated_at={_NOW} WHERE id IN ({ph}) AND deleted_at IS NULL "
                       f"AND COALESCE(vault_id,'') != COALESCE(?,'')", [vault_id, *ids, vault_id])
    conn.commit()
    return cur.rowcount


@_db_op
def list_vault_decks(vault_id):
    """Bộ thẻ đang nằm trong kho (kèm số thẻ chưa xóa của bộ)."""
    rows = get_connection().execute("""
        SELECT d.*, (SELECT COUNT(*) FROM deck_cards dc JOIN cards c ON c.id = dc.card_id
                     WHERE dc.deck_id = d.id AND dc.deleted_at IS NULL AND c.deleted_at IS NULL) AS card_count
        FROM decks d WHERE d.vault_id = ? AND d.deleted_at IS NULL ORDER BY d.name""", (vault_id,)).fetchall()
    return sorted((dict(r) for r in rows), key=lambda d: natural_key(d["name"]))


@_db_op
def move_deck_to_vault(deck_id, vault_id):
    """Chuyển CẢ BỘ THẺ vào kho (vault_id) hoặc đưa ra (None). Các thẻ của bộ đi cùng bộ; trả số thẻ đã đổi."""
    conn = get_connection()
    d = conn.execute("SELECT vault_id FROM decks WHERE id=? AND deleted_at IS NULL", (deck_id,)).fetchone()
    if not d:
        raise VaultNameError("Không tìm thấy bộ thẻ")
    if vault_id and not conn.execute("SELECT 1 FROM vaults WHERE id=?", (vault_id,)).fetchone():
        raise VaultNameError("Kho này không còn tồn tại")
    old = d[0]
    ids = [r[0] for r in conn.execute(
        """SELECT c.id FROM deck_cards dc JOIN cards c ON c.id = dc.card_id
           WHERE dc.deck_id=? AND dc.deleted_at IS NULL AND c.deleted_at IS NULL
             AND (c.vault_id IS ? OR c.vault_id IS NULL)""", (deck_id, old)).fetchall()] if vault_id else \
        [r[0] for r in conn.execute(
        """SELECT c.id FROM deck_cards dc JOIN cards c ON c.id = dc.card_id
           WHERE dc.deck_id=? AND dc.deleted_at IS NULL AND c.deleted_at IS NULL AND c.vault_id IS ?""", (deck_id, old)).fetchall()]
    if ids:
        ph = ",".join("?" * len(ids))
        conn.execute(f"UPDATE cards SET vault_id=?, updated_at={_NOW} WHERE id IN ({ph})", [vault_id, *ids])
    conn.execute(f"UPDATE decks SET vault_id=?, updated_at={_NOW} WHERE id=?", (vault_id, deck_id))
    conn.commit()
    return len(ids)
