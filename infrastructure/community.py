"""
infrastructure/community.py — Chế độ cộng đồng (schema Supabase 17): xem / thêm / đăng / gỡ / báo cáo bộ thẻ.

Dùng chung bảng `starter_decks` / `starter_cards` với "Bộ thẻ mẫu" của bản web (kind='community').
Chỉ đăng các trường an toàn (chữ, cách đọc, nghĩa, ví dụ…) — KHÔNG đăng ghi chú, nguồn, tiến độ SRS, thẻ trong kho riêng.
Mọi lệnh chạy qua các hàm RPC phía máy chủ nên quyền (đăng nhập, giới hạn 2000 thẻ / 30 bộ, ≥3 báo cáo thì ẩn) do máy chủ kiểm.
"""
from infrastructure.cloud_sync import CloudSyncError

NEED_V18 = ("Máy chủ chưa có chức năng đề xuất / duyệt thẻ: hãy chạy lại TOÀN BỘ file schema.sql (bản 18) "
            "trong Supabase → SQL Editor rồi thử lại.")
NEED_V17 = ("Máy chủ chưa có chế độ cộng đồng: hãy chạy lại TOÀN BỘ file schema.sql (bản 17) "
            "trong Supabase → SQL Editor rồi thử lại.")


class Community:
    def __init__(self, syncer):
        self.s = syncer

    def _fail(self, r, what):
        code, msg = self.s._err(r)
        if code in ("42883", "PGRST202", "42P01", "PGRST205") or "does not exist" in msg or "Could not find the" in msg:
            raise CloudSyncError(NEED_V18 if "suggest" in msg.lower() or "decide" in msg.lower() or "withdraw" in msg.lower() else NEED_V17)
        if r.status_code == 401:
            raise CloudSyncError("Phiên đăng nhập không hợp lệ — hãy đăng nhập lại trong hộp thoại Sync.")
        raise CloudSyncError(f"{what}: {msg}")

    def _rpc(self, name, body, what):
        r = self.s._request("POST", f"rpc/{name}", json_body=body)
        if r.status_code >= 400:
            self._fail(r, what)
        try:
            return r.json()
        except Exception:
            return None

    # ── đọc ──
    def list_decks(self):
        """→ list dict (id, name, description, icon, color, level, kind, owner_name, created_by, published, n)"""
        r = self.s._request("GET", "starter_decks", {"select": "*", "order": "created_at.desc", "limit": 500})
        if r.status_code >= 400:
            self._fail(r, "Tải danh sách bộ thẻ")
        rows = r.json()
        counts = {}
        try:
            for c in self._rpc("starter_counts", {}, "Đếm thẻ") or []:
                counts[c.get("deck_id")] = c.get("n", 0)
        except CloudSyncError:
            pass                                   # chưa có starter_counts → vẫn liệt kê, không có số thẻ
        for d in rows:
            d.setdefault("kind", "official")
            d["n"] = counts.get(d["id"], 0)
        return rows

    def my_id(self):
        try:
            self.s.auth.token()                    # đăng nhập nếu chưa → có user_id
            return getattr(self.s.auth, "user_id", None)
        except Exception:
            return None

    # ── ghi ──
    def add(self, starter_id):
        """Thêm bản sao về tài khoản mình → dict {deck_id, name, added, linked}. Sau đó cần đồng bộ để kéo về máy."""
        return self._rpc("import_starter_deck", {"p_starter": starter_id}, "Thêm bộ thẻ") or {}

    def publish(self, deck_id, title, description, display_name, level):
        return self._rpc("publish_community_deck", {
            "p_deck": deck_id, "p_title": title, "p_description": description or "",
            "p_display_name": display_name or "", "p_level": level or None}, "Đăng bộ thẻ")

    def publish_cards(self, card_ids, title, description, display_name, level):
        """Đăng các thẻ đã chọn (không cần bộ thẻ) thành một bộ cộng đồng mới."""
        return self._rpc("publish_community_cards", {
            "p_cards": list(card_ids), "p_title": title, "p_description": description or "",
            "p_display_name": display_name or "", "p_level": level or None}, "Đăng thẻ")

    def publish_category(self, category_id, display_name, level):
        """Đăng mọi bộ thẻ (có thẻ) trong danh mục → số bộ đã đăng."""
        return self._rpc("publish_community_category", {
            "p_category": category_id, "p_display_name": display_name or "", "p_level": level or None}, "Đăng danh mục")

    def add_category(self, owner_id, category_name):
        """Thêm mọi bộ cộng đồng cùng (người đăng, danh mục) → {decks, added, linked}."""
        return self._rpc("import_starter_category", {"p_owner": owner_id, "p_category": category_name}, "Thêm danh mục") or {}

    def unpublish(self, starter_id):
        self._rpc("unpublish_community_deck", {"p_id": starter_id}, "Gỡ bộ thẻ")

    def report(self, starter_id, reason):
        self._rpc("report_starter", {"p_id": starter_id, "p_reason": reason}, "Báo cáo")


    # ── Đóng góp (schema 18): đề xuất thêm / sửa thẻ, chủ bộ duyệt ──
    CARD_FIELDS = ("type", "character", "reading_kana", "reading_on", "reading_kun", "reading_hanviet", "romaji",
                   "meaning_vi", "meaning_en", "example_jp", "example_vi", "jlpt_level", "pos")

    def list_cards(self, starter_id):
        r = self.s._request("GET", "starter_cards", {"select": "*", "deck_id": f"eq.{starter_id}", "order": "sort_order", "limit": 2000})
        if r.status_code >= 400:
            self._fail(r, "Tải thẻ của bộ")
        return r.json()

    def list_suggestions(self):
        """Đề xuất mình gửi + đề xuất gửi cho bộ của mình (RLS lọc sẵn). Chưa có bảng → CloudSyncError."""
        r = self.s._request("GET", "starter_suggestions", {"select": "*", "order": "created_at.desc", "limit": 500})
        if r.status_code >= 400:
            self._fail(r, "Tải đề xuất")
        return r.json()

    def suggest(self, starter_id, card, target=None, note="", display_name=""):
        """card: dict các trường thẻ; target = (type, character) của thẻ gốc khi đề xuất SỬA, None khi đề xuất THÊM."""
        body = {"p_starter": starter_id, "p_card": {k: (card.get(k) or "") for k in self.CARD_FIELDS},
                "p_target_type": target[0] if target else None, "p_target_character": target[1] if target else None,
                "p_note": note or None, "p_display_name": display_name or None}
        return self._rpc("suggest_starter_card", body, "Gửi đề xuất")

    def withdraw(self, suggestion_id):
        self._rpc("withdraw_suggestion", {"p_id": suggestion_id}, "Rút đề xuất")

    def decide(self, suggestion_id, accept):
        """→ {status, local}. local=True: bộ thẻ gốc của chủ bộ cũng đã đổi (cần đồng bộ để kéo về máy)."""
        return self._rpc("decide_suggestion", {"p_id": suggestion_id, "p_accept": bool(accept)}, "Duyệt đề xuất") or {}
