"""
_groups.py — Nhóm "từ riêng" tự tạo (bảng card_groups + cards.name_kind / cards.extra), khớp Supabase schema bản 16 / bản web.

Hàng builtin ∈ (surname, given, place, org) ghi đè tên / màu / trường riêng của nhóm có sẵn; builtin NULL = nhóm tự tạo
(cards.name_kind = id nhóm). Xóa nhóm tự tạo: thẻ trong nhóm thành thẻ thường (name_kind, extra = NULL).
"""
from ._common import get_connection, _db_op
from infrastructure.id_gen import uuid7
from domain import groups as G

_NOW = "datetime('now','localtime')"


class GroupError(ValueError):
    pass


def _rows():
    return [dict(r) for r in get_connection().execute("SELECT * FROM card_groups ORDER BY sort_order, created_at, id").fetchall()]


G.set_loader(_rows)


@_db_op
def list_card_groups():
    """Mọi nhóm (4 có sẵn + tự tạo) kèm số thẻ (card_count)."""
    conn = get_connection()
    G.set_name_groups(_rows())
    out = []
    for g in G.all_name_groups():
        n = conn.execute("SELECT COUNT(*) FROM cards WHERE name_kind=? AND deleted_at IS NULL AND vault_id IS NULL", (g["key"],)).fetchone()[0]
        out.append({**g, "card_count": n})
    return out


def _clean_name(name):
    n = " ".join((name or "").split())
    if not n:
        raise GroupError("Hãy nhập tên nhóm")
    if len(n) > G.MAX_GROUP_NAME:
        raise GroupError(f"Tên nhóm tối đa {G.MAX_GROUP_NAME} ký tự")
    return n


@_db_op
def save_card_group(key, name, color, fields):
    """key=None → tạo nhóm mới; key có sẵn chưa có hàng → tạo hàng ghi đè. Trả khoá nhóm."""
    conn = get_connection()
    G.set_name_groups(_rows())
    n = _clean_name(name)
    col = G.safe_color(color) or G.DEFAULT_COLOR
    if any(g["key"] != key and g["name"].lower() == n.lower() for g in G.all_name_groups()):
        raise GroupError(f"Đã có nhóm tên “{n}”")
    fj = G.dump_group_fields(fields)
    cur = G.name_group(key) if key else None
    if cur and cur["id"]:
        conn.execute(f"UPDATE card_groups SET name=?, color=?, fields=?, updated_at={_NOW}, dirty=1 WHERE id=?", (n, col, fj, cur["id"]))
        gid = cur["id"]
    else:
        gid = uuid7()
        nxt = conn.execute("SELECT COALESCE(MAX(sort_order),0)+1 FROM card_groups").fetchone()[0]
        conn.execute(f"INSERT INTO card_groups (id,name,color,builtin,fields,sort_order,created_at,updated_at) VALUES (?,?,?,?,?,?,{_NOW},{_NOW})",
                     (gid, n, col, cur["key"] if cur else None, fj, nxt))
    conn.commit()
    G.invalidate()
    return cur["key"] if cur else gid


@_db_op
def reset_card_group(key):
    """Nhóm có sẵn: bỏ ghi đè (về tên / màu / trường mặc định). Nhóm tự tạo: không làm gì."""
    conn = get_connection()
    G.set_name_groups(_rows())
    g = G.name_group(key)
    if not g or not g["builtin"] or not g["id"]:
        return
    conn.execute("DELETE FROM card_groups WHERE id=?", (g["id"],))
    conn.commit()
    G.invalidate()


@_db_op
def delete_card_group(key):
    """Xóa nhóm (cả nhóm có sẵn): thẻ trong nhóm thành thẻ thường. Nhóm tự tạo → xóa hàng; nhóm có sẵn → ẩn
    (hàng ghi đè hidden=1, tên đổi thành ~khoá để không trùng tên nhóm khác). Trả số thẻ bị bỏ nhóm."""
    conn = get_connection()
    G.set_name_groups(_rows())
    g = G.name_group(key)
    if not g:
        return 0
    n = conn.execute("SELECT COUNT(*) FROM cards WHERE name_kind=?", (key,)).fetchone()[0]
    conn.execute(f"UPDATE cards SET name_kind=NULL, extra=NULL, updated_at={_NOW} WHERE name_kind=?", (key,))
    if not g["builtin"]:
        conn.execute("DELETE FROM card_groups WHERE id=?", (g["id"],))
    elif g["id"]:
        conn.execute(f"UPDATE card_groups SET hidden=1, name=?, fields='[]', updated_at={_NOW}, dirty=1 WHERE id=?", ("~" + key, g["id"]))
    else:
        nxt = conn.execute("SELECT COALESCE(MAX(sort_order),0)+1 FROM card_groups").fetchone()[0]
        conn.execute(f"INSERT INTO card_groups (id,name,color,builtin,fields,sort_order,hidden,created_at,updated_at) VALUES (?,?,?,?,?,?,1,{_NOW},{_NOW})",
                     (uuid7(), "~" + key, G.DEFAULT_COLOR, key, "[]", nxt))
    conn.commit()
    G.invalidate()
    return n


@_db_op
def restore_card_group(key):
    """Khôi phục nhóm có sẵn đã xóa (về tên / màu mặc định, không trường riêng)."""
    conn = get_connection()
    G.set_name_groups(_rows())
    g = next((x for x in G.all_name_groups(include_hidden=True) if x["key"] == key and x["builtin"]), None)
    if not g or not g["id"] or not g["hidden"]:
        return
    d = next(x for x in G.BUILTIN_KINDS if x[0] == key)
    if any(x["name"].lower() == d[1].lower() for x in G.all_name_groups()):
        raise GroupError(f"Đã có nhóm tên “{d[1]}” — hãy đổi tên nhóm đó trước khi khôi phục")
    conn.execute(f"UPDATE card_groups SET hidden=0, name=?, color=?, fields='[]', updated_at={_NOW}, dirty=1 WHERE id=?", (d[1], d[2], g["id"]))
    conn.commit()
    G.invalidate()
