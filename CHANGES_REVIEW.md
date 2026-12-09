# Sửa lỗi sau đợt rà soát (đồng bộ & backup)

| Lỗi | Hậu quả trước khi sửa | Đã sửa |
|---|---|---|
| Xóa / khôi phục / ★ / đổi trạng thái hàng loạt / **ôn tập** không cập nhật `updated_at` của thẻ | Sync coi là "không đổi": xóa & tiến độ không sang máy khác, bản xóa có thể bị bản cũ trên cloud "hồi sinh" | `database/_cards.py`, `database/_study.py` |
| Sync không mang theo `srs_interval / srs_ease / srs_due_date` | Thẻ kéo về mất lịch ôn (đang "Đã nhớ" nhưng đến hạn ôn ngay) | `infrastructure/supabase_sync.py` (`_CARD_COLS`) |
| `deck_categories` không được đồng bộ | Bộ thẻ kéo về có `category_id` mồ côi | `_merge_categories` (gộp theo tên) |
| Sync chèn `deck_cards` / `radical_cards` / `study_sessions` với `id = NULL` | Dòng không có khoá chính; nhập vào bản web bị lỗi NOT NULL | Cấp UUIDv7 khi chèn + `init_db` tự vá dữ liệu cũ |
| Backup chép file `.db` thô khi đang bật WAL | **File backup thiếu dữ liệu mới nhất (có thể rỗng)** | Dùng SQLite Backup API |
| Restore thay file thô khi app còn mở | Khi thoát, file `-wal` cũ bị áp lên bản khôi phục → bản khôi phục bị hủy/hỏng | Restore bằng Backup API + kiểm tra `integrity_check` trước |
| Backup chứa `settings.json` kèm khoá Supabase | Gửi file backup cho người khác là lộ khoá | Loại các khoá `supabase_*` khỏi backup; restore giữ cấu hình Supabase hiện tại |

Test hồi quy: `tests/infrastructure/test_sync_and_backup_fixes.py` (17 test fail trên code cũ, pass trên code mới). Toàn bộ: 246 test pass.


## Đợt 2 — đồng nhất desktop ↔ web
- Desktop đồng bộ vào CÙNG Postgres/schema v3 với web (`infrastructure/cloud_sync.py`, `cloud_config.py`, `ui/sync_dialog.py`): đăng nhập Supabase Auth, khoá anon + RLS, CAS theo `version`, gộp theo trường, tombstone, `log_study` phía server, UTC.
- Thay thế sync file `.db` qua Storage (khoá anon không ghi được → lỗi RLS bạn gặp; dùng service_role thì lộ toàn quyền).
- Backup/restore: dùng SQLite Backup API; settings xuất ra bỏ mọi khoá bí mật `cloud_*`.
- CSV: `status` lạ → `new` (như web) để không vi phạm CHECK khi sync.
- Kiểm chứng: giới hạn độ dài, hằng số SRS, nhãn trạng thái đã đối chiếu khớp web; test tích hợp engine ↔ Postgres+PostgREST thật; e2e desktop↔web (Playwright) 9/9.
- CHƯA kiểm chứng: giao diện Tkinter/Qt (không chạy được GUI ở đây), đăng nhập GoTrue thật trên Supabase thật.

## Đợt 3 — rà soát lại toàn bộ (web + desktop)
Đã sửa (đều có test hồi quy, `tests/infrastructure/test_audit_fixes.py`):
- Đổi tài khoản/máy chủ trên cùng DB: trước đây xoá sạch dữ liệu tài khoản cũ khỏi máy và đẩy dữ liệu chưa gửi sang tài khoản mới. Nay engine **từ chối** (lưu `user_id` + URL ở lần sync đầu); hộp thoại hỏi "Đặt lại liên kết" → cấp ID mới và gửi dữ liệu trên máy lên tài khoản mới.
- Khôi phục backup bị lần sync sau ghi đè bằng trạng thái máy chủ → sau khi khôi phục, trạng thái đồng bộ được đặt lại (bản khôi phục được coi là chưa gửi).
- Danh mục bị xoá ở nơi khác khiến sync lỗi lặp vô hạn (FOREIGN KEY) → bỏ tham chiếu rồi xoá; lỗi từng hàng không còn chặn cả lần sync.
- UNIQUE tên bộ thẻ/ký tự bộ thủ tính cả hàng đã xoá mềm (xoá "A" rồi tạo lại "A" báo lỗi) → chỉ mục duy nhất có điều kiện + tự migrate DB cũ (không mất liên kết thẻ).
- Chữ ký đồng bộ lưu ở cuối lần sync có thể nuốt thay đổi của máy khác → chỉ lưu chữ ký đọc trước khi kéo và chỉ khi lần đó không ghi gì.
- Hai lần sync chạy chồng (hộp thoại + tự sync/khi thoát) → khoá toàn cục; sync lúc thoát có hạn tổng 20 giây.
- Phân trang không phụ thuộc max-rows; mục đã xoá vĩnh viễn nhưng DELETE lỗi không bị tạo lại; ghi settings.json nguyên tử + khoá.
- Yêu thích hàng loạt: cả nhóm cùng một trạng thái (như web); CSV: JLPT ngoài N1–N5 bỏ.
Chưa làm (ghi nhận): `after()` gọi từ luồng nền (Tk thường chịu được), sync lúc thoát vẫn chặn cửa sổ tối đa ~20 giây.

## Đợt 4 — Từ loại (pos)
Thẻ từ vựng có thêm từ loại (Danh từ, Động từ [hoặc nhóm 1/2/3], Tính từ đuôi い/な, Đại từ, Trợ từ, Trạng từ, Liên từ, Thán từ), đồng bộ cùng bản web. Có: cột DB `cards.pos` (tự thêm khi mở app), ô chọn trong form thẻ, dòng trong chi tiết thẻ, cột "Từ loại" trong bảng, bộ lọc trên thanh công cụ, CSV (cột `pos`), đồng bộ đám mây. Schema Supabase lên phiên bản 5 → phải chạy lại `docs/supabase_schema.sql`; app từ chối đồng bộ nếu chưa nâng cấp.

## Đợt 5 — Giao diện (UX)
- Bảng: cột Ký tự → Kana → On/Kun → Nghĩa → Từ loại → JLPT → Status hiện ngay không cần cuộn ngang; STT/Hán Việt/Romaji/Nguồn/Ngày thêm ẩn mặc định. **Chuột phải vào tiêu đề cột** để bật/tắt cột (lưu lại).
- Thanh công cụ: gom Import/Export CSV, Anki, Template vào menu "📁 Nhập / Xuất"; ô lọc gọn lại để không bị cắt khi cửa sổ hẹp (≥ 980px).
- Thanh điều hướng: nút lớn/rõ hơn. Panel chi tiết: tiêu đề không còn bị cắt.

## Đợt 6 — Xử lý giới hạn đã biết
- Sync lúc thoát chạy ở luồng nền: cửa sổ chính ẩn ngay, hộp nhỏ báo "Đang đồng bộ lần cuối…", tối đa ~22s, không còn "Not Responding".
- Mọi callback từ luồng nền (sync, tra Jisho, dịch gợi ý, thống kê) về giao diện qua hàng đợi `ui/threadsafe.py` thay vì gọi `after()` từ luồng nền.
- `docs/supabase_schema.sql` cập nhật theo bản web (log_study chặn giờ tương lai) — chạy lại 1 lần trên Supabase.

## Đợt 7 — Đồng bộ chạy ngầm sau khi đóng app
- Đóng cửa sổ → app lưu trạng thái, ẩn ngay và bật `main.pyw --sync-only` (tiến trình tách rời, không cửa sổ). Tiến trình này đồng bộ tới khi xong (tối đa ~2 phút) rồi tự thoát. Nếu không bật được → dự phòng đồng bộ trong app như trước.
- `infrastructure/sync_lock.py`: khoá liên-tiến-trình (file `japanese.db.sync.lock`, tự dọn khi tiến trình chết/quá 10 phút) — mở lại app khi sync ngầm còn chạy sẽ không chạy chồng (app im lặng, lần sau bù).
- `settings.py` đọc lại file trước khi ghi để không ghi đè refresh token do tiến trình ngầm vừa xoay.
- Log của tiến trình ngầm nằm trong `app.log`.

## Đợt 8 — Sau khi có phân quyền
- Thông báo rõ khi tài khoản bị khóa (thay vì lỗi RLS thô); dữ liệu trên máy giữ nguyên, tự gửi lại khi được mở khóa.
- `docs/supabase_schema.sql` = schema bản 6 (vai trò user/admin).

## Đợt 9 — Phím tắt
- Ctrl+1/2/3 chuyển tab; Ctrl+R ôn hôm nay; F2/F3/F4 Thẻ ghi nhớ/Quiz/Luyện gõ; F9 Sync; Ctrl+B Backup; Enter sửa thẻ đang chọn; F1 (hoặc nút ⌨ trên thanh trên cùng) mở bảng phím tắt. Phím mở công cụ bỏ qua khi đang có hộp thoại modal hoặc giữ phím.
- Danh sách nằm ở `constants.py` (`KB_*`, `SHORTCUT_HELP`) — thêm/sửa phím ở đó.

## Đợt 10 — UX desktop ngang bản web
- Form thêm thẻ: gõ ký tự Nhật → sau 0,65s tự tra Jisho và điền ô còn trống (nghĩa Anh, cách đọc, romaji, JLPT, nguồn). Không ghi đè ô bạn đã gõ; lỗi mạng thì im lặng.
- Ví dụ, trạng thái, nguồn, ảnh/âm thanh, ghi chú nằm trong mục "Tùy chọn thêm" (thu gọn khi thêm mới, mở sẵn khi sửa).
- Hộp "Bắt đầu ôn" của Flashcard/Quiz/Gõ nhớ lại lựa chọn lần trước (`ui/launcher_prefs.py`, lưu trong settings.json; bộ thẻ đã xóa thì bỏ qua).
- Nhãn thống nhất với web: "Trạng thái", "Bộ thẻ".
- Kiểm tra: pytest 300 pass; thử GUI trên Xvfb (tự điền, không ghi đè, nhớ cài đặt) pass. Chưa thử trên Windows thật / Jisho thật.

## Đợt 11 — Khớp bản web v3.35
- **Quy tắc trạng thái theo số lần học**: đúng +1, sai −1 (không âm); ≥ 20 = Đã thuộc, 0 = Mới, còn lại = Đang học. Trạng thái giờ tự tính, không sửa tay trong form (chỉ xem); đổi trạng thái hàng loạt sẽ quy về số lần học. Server vẫn là nơi tính SRS, máy chỉ phản chiếu (`domain/srs.py`, kiểm tra khớp web bằng `tests/fixtures/web_parity.json`).
- **Chọn icon lớn** cho Deck/Danh mục (`ui/icon_picker.py`, nhóm icon ở `constants.ICON_GROUPS`).
- **Tab mới**: Ngữ pháp (Ctrl+4), Chia động từ (Ctrl+5), Bản dịch (Ctrl+6, hai bên + từ vựng, chọn từ để thêm vào bộ thẻ, chọn câu/đoạn làm ví dụ ngữ pháp).
- **Đồng bộ thêm 5 bảng**: grammar_points, translations, conj_forms, conj_verbs, conj_cells (xóa cứng có tombstone; conj_cells không có version, ghi sau thắng).
- **Bắt buộc**: chạy lại toàn bộ `docs/supabase_schema.sql` (schema v12) trong Supabase; app yêu cầu schema ≥ 12.
- Thanh tab gọn lại (cửa sổ tối thiểu 1040px); sửa lỗi tab đang chọn không được tô màu; tự tải lại sau khi Sync.
- Kiểm tra: pytest 320 pass (có Postgres 16 + PostgREST thật), thử GUI trên Xvfb pass. Chưa thử trên Supabase thật / Windows thật / Jisho thật. Chưa port: nhiều âm On/Kun, menu "Khác" gọn.

## Đợt 12 — Đưa động từ từ tab Thẻ sang Chia động từ (khớp web v3.36)
- Tab Thẻ: chọn một hoặc nhiều thẻ → nút **活 Chia ĐT** trên thanh chọn nhiều thẻ, hoặc chuột phải → "Thêm vào Chia động từ". Hộp thoại liệt kê động từ kèm nhóm 1/2/3 (đổi nhóm → thể ます đổi theo), bỏ tích từ không muốn thêm, rồi **Thêm vào bảng** (tự điền các ô theo cột hiện có).
- Thẻ đã đặt từ loại Động từ nhóm 1/2/3 dùng đúng nhóm đó; chưa đặt thì đoán từ cách đọc (có danh sách ngoại lệ 帰る, 切る, 入る…). Thẻ không giống động từ bị bỏ qua; từ đã có trong bảng bị khóa.
- Mới: `domain/conjugation.py` (`guess_verb_group`, `verb_from_card`), `ui/to_conj_dialog.py`, `MaterialService.picks_from_cards`. Chuột phải vào hàng đang nằm trong vùng chọn nhiều thì giữ nguyên lựa chọn.
- Không cần chạy lại schema.sql.

## Đợt 13 — Từ loại 2 cấp
- `domain/pos.py` (cây từ loại, `pos_sql`), `ui/pos_picker.py` (PosPicker), dùng trong toolbar, form thẻ, chi tiết thẻ.
- Lọc `verb*` / `adj*` = mọi con (SQL `IN`). Giá trị lưu vẫn phẳng, schema giữ v12.
- Test: tests/domain/test_pos.py, test_models, tests/ui (xvfb).

## Đợt 14 — Thêm/Sửa bản dịch chia đôi màn
- Bỏ popup dọc `TranslationDialog`; thay bằng màn soạn ngay trong tab Bản dịch (`TranslationsView._show_editor`): trái = tiếng Nhật (cao hết màn), phải = tiếng Việt + từ vựng + ghi chú. Thanh trên: ←, tiêu đề, JLPT, Xóa, Lưu. Ctrl+S lưu, Esc quay lại.
- Đồng bộ nền không làm mới/phá màn đang soạn (`_editing`).
- Bổ sung (cùng đợt): chế độ "Dịch từng câu" (mỗi câu tiếng Nhật tách theo 。！？ một ô dịch; lưu mỗi câu một dòng, câu trống = "…"), ghép cặp theo đoạn hoặc theo câu (`domain/notes.pair_info`), trang đọc phân biệt gốc ▍ vàng / dịch ▎ xanh nền nhạt. Khung gốc viền vàng, khung dịch viền xanh.
- Đợt 14b: Flashcard hiện Hán Việt ở mặt sau (`_hanviet_lbl`).

## Đợt 15 — Kho thẻ (cần schema bản 13)
- Nhiều kho có tên; mỗi thẻ ở tối đa 1 kho. Thẻ trong kho bị ẨN khỏi mọi nơi (thư viện, tìm kiếm, bộ thẻ + số đếm, bộ thủ, ôn hôm nay, Flashcard/Quiz/Gõ, thống kê); giữ nguyên bộ thẻ + tiến độ SRS; đưa ra thì như cũ.
- DB: bảng `vaults`, cột `cards.vault_id` (`database/db.py`, `database/_vaults.py`); mọi truy vấn thẻ thêm `vault_id IS NULL` (`get_all_cards(vault_id=…)` để xem trong 1 kho).
- Service: `application/vault_service.py`; UI: `ui/vault_ui.py` (tab 📦 Kho, hộp chọn kho), nút 📦 ở chi tiết thẻ, thanh thao tác nhiều thẻ, menu chuột phải, và nút "📦 Cất" trong Flashcard/Quiz/Gõ (luôn hỏi chọn kho, loại thẻ khỏi phiên).
- Cảnh báo trùng (form thẻ, thêm nhanh, import CSV) có tính cả thẻ trong kho và nêu tên kho.
- Xóa kho = đưa toàn bộ thẻ ra (không mất thẻ).
- Đồng bộ: `SCHEMA_MIN = 13`; `vaults` đồng bộ TRƯỚC `cards`; `vault_id` là trường của thẻ. `docs/supabase_schema.sql` = schema bản 13 (phải chạy lại trên Supabase).
- Lưu ý: bản desktop/web cũ chưa biết Kho sẽ vẫn hiện thẻ đang cất → cập nhật cả hai.
- Test: tests/application/test_vault_service.py, tests/infrastructure/test_vault_sync.py (cần Postgres), tests/ui.
- Cất cả bộ thẻ vào kho: menu chuột phải của bộ thẻ trong thanh bên (`VaultService.stash_deck`). Danh sách thẻ xếp cũ → mới.

## Đợt 15b — Chuyển cả bộ thẻ vào kho (schema bản 14)
- Menu chuột phải bộ thẻ → "Chuyển cả bộ thẻ vào kho": bộ thẻ biến khỏi thanh bên/danh mục, nằm trong tab Kho cùng các thẻ của nó. Trong Kho: "Đưa ra" / "Chuyển kho" cho từng bộ thẻ; xóa kho trả cả bộ thẻ và thẻ.
- DB: cột `decks.vault_id`; `SCHEMA_MIN = 14`, `vault_id` trong `DECK_FIELDS`; `docs/supabase_schema.sql` = bản 14 (phải chạy lại trên Supabase).
- Âm Kun-yomi hiển thị trước Âm On-yomi ở chi tiết thẻ, form thẻ, bảng thẻ, ôn tập, thống kê, xuất Anki.

## Đợt 16 — Ghép thẻ
- Nút "🧩 Ghép" trên thanh trên: hộp cài đặt (kiểu cặp, số cặp 5–25, bộ lọc) → màn ghép hai cột (`ui/match_game.py`); logic chia lượt ở `domain/match.py` (test `tests/domain/test_match.py`).
- Tính vào tiến độ: đúng ngay lần đầu = đúng; nối nhầm = cả hai thẻ ghi sai (mỗi thẻ 1 lần/phiên).
- Luyện gõ nghĩa: nghĩa nhiều vế (ngăn bởi , ; /) chỉ cần nhập 1 vế.

## Đợt 17 — Giảm icon mặc định
- Bảng chọn icon còn 4 nhóm (~30 icon); bộ thẻ/danh mục/kho mới không có icon mặc định.
- Bỏ emoji trang trí đầu nhãn nút/menu (giữ ký hiệu trạng thái ✓ ✗ ★ ⚠️ ☁️ và nút chỉ có icon).
- Icon đã có giữ nguyên; không cần chạy lại schema.

## Đợt 18 — Ghép kanji
- `domain/compound.py` (cùng logic với web `js/compound.js`): từ ghép của 1 kanji, dựng từ mới từ các kanji đã chọn, gợi ý Hán Việt / cách đọc.
- `ui/compound_dialog.py`: nút "Từ ghép" trên thanh trên và nút "Ghép với kanji khác" ở chi tiết thẻ kanji; tạo thẻ qua form thêm thẻ có điền sẵn.
- Chi tiết thẻ kanji có mục "Từ ghép". Không đổi cơ sở dữ liệu.
- Hộp thoại Ghép kanji cho phép gõ/dán thêm kanji chưa có thẻ (Hán Việt / cách đọc để trống, có ghi chú).
- Tên bộ thẻ sắp xếp theo số ở các danh sách theo tên (domain/natural_sort.py).

## Đợt 19 — Tên riêng + một từ nhiều nghĩa / từ loại (schema bản 15)
- Schema: `cards.name_kind` (surname/given/place/org hoặc NULL) và `cards.senses` (chuỗi JSON các nghĩa PHỤ `[{pos,reading,meaning}]`; nghĩa chính vẫn ở pos / reading_kana / meaning_vi nên ôn tập, Ghép thẻ, Gõ… không đổi). SQLite tự thêm 2 cột khi mở app; `SCHEMA_MIN=15` (cần chạy lại `docs/supabase_schema.sql`); `CARD_FIELDS` có thêm 2 trường.
- `domain/senses.py`: parse/dump/clean nghĩa phụ (tối đa 8, JSON gọn khớp `JSON.stringify` bên web), `NAME_KINDS` (nhãn + màu), `card_pos_match`, `senses_sql`.
- Form thẻ (chỉ loại từ vựng): ô "Tên riêng" và khu "Nghĩa / từ loại khác" (mỗi dòng: từ loại 2 cấp + cách đọc + nghĩa, nút + / ✕).
- Tab Thẻ: dòng tên riêng tô màu theo nhóm + nhãn `[Họ]`, thẻ có nghĩa phụ ghi `(+N nghĩa)`; lọc "Tên riêng" trong Lọc nâng cao; lọc từ loại khớp cả nghĩa phụ; tìm kiếm khớp cả nghĩa phụ. Chi tiết thẻ: nhãn "Tên riêng · …" và mục "Nghĩa khác".
- CSV nhập/xuất có thêm cột `name_kind`, `senses`. Sao lưu là file DB nên tự có.
- Sửa kèm: màu dòng chẵn/lẻ/yêu thích của bảng thẻ trước đây chỉ áp sau khi đổi giao diện (tree tạo sau `_apply_style`) → nay áp ngay từ đầu.
- Không làm: lọc tên riêng ở màn Ôn tập (màn Ôn desktop không có bộ lọc từ loại); `infrastructure/supabase_sync.py` (đường đồng bộ cũ, vốn đã không có pos/vault).
- Bỏ dòng ví dụ ở mục "Nghĩa / từ loại khác" của form thẻ.

## Đợt 20 — Ôn gõ: nhiều âm on/kun
- `ui/typing_practice.py`: mỗi kanji chỉ 1 câu hỏi; gõ bất kỳ âm on/kun nào (hiragana/katakana đều được) là đúng, sau đó hiện các âm còn lại (đúng thì chờ lâu hơn 2,5 giây để đọc). Bỏ nhãn (1/3) và ô "Tách riêng từng âm" (tham số split_readings còn lại nhưng không có tác dụng).
- Test: `tests/ui/test_typing_multi_reading.py` (tự bỏ qua nếu máy không có tkinter).

## Đợt 21 — Nhóm từ riêng tự tạo (schema 16)
- `domain/groups.py`, `database/_groups.py`: bảng `card_groups` (4 nhóm có sẵn đổi tên/màu/trường qua hàng ghi đè + nhóm tự tạo), cột `cards.extra` (JSON giá trị trường riêng); `cards.name_kind` giờ là khoá nhóm bất kỳ.
- `ui/groups_dialog.py` (nút "Nhóm" trên thanh trên): tạo/sửa/xóa nhóm, chọn màu, tối đa 6 trường riêng, nút Xem lọc thẻ theo nhóm. Form thẻ có ô nhóm + các trường riêng; bảng tô màu theo nhóm; chi tiết thẻ hiện giá trị trường; bộ lọc "Tên riêng" liệt kê mọi nhóm.
- `infrastructure/cloud_sync.py`: SCHEMA_MIN = 16, đồng bộ bảng card_groups + cột extra (cần chạy schema.sql bản 16 trên Supabase).
- Test: `tests/application/test_groups.py`. Chưa thử giao diện thật (máy này không có tkinter) và chưa chạy test đồng bộ với Postgres.
- Đợt 21b: nhóm có sẵn cũng xóa được (hàng ghi đè hidden=1, thẻ trong nhóm thành thẻ thường) và khôi phục được; thêm nút "Về mặc định" riêng. Cột card_groups.hidden (SQLite + schema 16).
- Đợt 22: thẻ động từ (từ loại chính hoặc nghĩa phụ) tự vào Chia động từ + tự điền thể khi lưu thẻ (CardService.on_saved → MaterialService.auto_add_verbs); ô bật / tắt ở tab Chia ĐT (settings.json: auto_conj). Thẻ cũ vẫn dùng "Lấy từ thẻ". Chưa thử giao diện thật.
- Đợt 22b: tự thêm động từ vào Chia động từ giờ mặc định TẮT (ô tích ở tab Chia ĐT); chi tiết thẻ động từ có nút "Chuyển sang Chia động từ".

## Đợt 23 — Chế độ cộng đồng (schema 17)
- `infrastructure/community.py` + `ui/community_dialog.py` (nút "Cộng đồng" trên thanh trên): xem bộ mẫu / bộ cộng đồng, tìm kiếm, Thêm bản sao (rồi tự đồng bộ kéo về máy), Đăng bộ của tôi (đồng bộ trước, có ô xác nhận quyền chia sẻ, tên hiển thị được nhớ), Gỡ bộ của mình, ⚑ Báo cáo. Quyền/giới hạn do máy chủ kiểm (RPC).
- Chỉ đăng trường an toàn: chữ, cách đọc, nghĩa, ví dụ, số nét, JLPT, từ loại. Không đăng ghi chú, nguồn, tiến độ SRS, thẻ trong kho riêng.
- `SCHEMA_MIN` giữ 16 (chức năng cộng đồng tự báo "chạy schema bản 17" nếu thiếu hàm).
- Test: `tests/infrastructure/test_community.py` (client với máy chủ giả). Chưa thử giao diện thật (không có tkinter) và chưa chạy với Postgres thật.
- Đăng thẻ lẻ: chọn thẻ trong bảng → nút "🌐 Đăng" (PublishCardsDialog, RPC publish_community_cards) tạo bộ cộng đồng mới từ các thẻ đã chọn.
- Đăng cả danh mục: nút "🌐 Đăng danh mục" (RPC publish_community_category) + bộ cộng đồng mang nhãn danh mục + nút "Cả danh mục" (RPC import_starter_category) tạo lại danh mục cùng tên khi thêm.
- Đóng góp cho bộ công khai (schema 18): `ui/contrib_dialog.py` (xem bộ, đề xuất thêm/sửa, chủ bộ duyệt) + nút Xem / Duyệt (n) trong hộp thoại Cộng đồng; `infrastructure/community.py` thêm list_cards/list_suggestions/suggest/withdraw/decide. Chấp nhận → máy chủ cập nhật bộ công khai và bộ thẻ gốc của chủ bộ; desktop tự đồng bộ để kéo về. Test: client với máy chủ giả; giao diện chưa thử (không có tkinter). SCHEMA_MIN vẫn 16.
- Schema 19 (danh mục ngữ pháp, chỉ web): bảng grammar_categories + grammar_points.category_id. Desktop không đọc/ghi cột này; upsert chỉ gửi các cột nó biết nên không làm mất danh mục đặt từ web. SCHEMA_MIN vẫn 16.

## Đợt 24 — Phòng thi thử (schema 20, web + desktop cùng lúc)
- Đề trắc nghiệm tự soạn: mỗi câu 2–4 lựa chọn, 1–2 đáp án đúng (chấm "đủ và chỉ đúng", không cộng điểm một phần). Tùy chọn mỗi đề: giới hạn thời gian 1–300 phút (trống = không giới hạn, hết giờ tự nộp), hiện "Chọn 1 / Chọn 2", trộn câu, trộn lựa chọn, giải thích từng câu (hiện sau khi nộp). Làm bài được quay lại sửa; đúng/sai chỉ hiện sau khi nộp; không có điểm đạt.
- `infrastructure/exams.py`: logic thuần khớp từng hàm với `js/exam.js` (normalize / validate / build_run / toggle / grade / detail …) + lớp `Exams` gọi bảng `exams`, `exam_questions`, `exam_attempts` và RPC `save_exam` qua `CloudSync._request`. Thiếu schema → báo "chạy lại schema.sql (bản 20)".
- `ui/exam_dialog.py` (nút "Thi thử" trên thanh trên): danh sách đề (Thi / Sửa / Xóa), soạn đề, làm bài có đồng hồ + bảng số câu, kết quả + xem lại (lọc câu sai), lịch sử (xem / xóa).
- `docs/supabase_schema.sql` = schema bản 20 (chạy lại TOÀN BỘ file trên Supabase). `SCHEMA_MIN` giữ 16 (chức năng tự báo nếu thiếu bảng).
- Giới hạn máy chủ: 50 đề / tài khoản, 200 câu / đề, 500 bài thi / tài khoản. Chỉ dùng khi có mạng. Không nằm trong file sao lưu. Chưa có: tạo câu hỏi từ thẻ từ vựng, chia sẻ đề.
- Khác bản web: bài đang làm dở không được giữ khi đóng cửa sổ; kết quả chưa lưu được (mất mạng) chỉ thử lại được ngay trong cửa sổ kết quả.
- Test: `tests/infrastructure/test_exams.py` (logic + client với máy chủ giả). Phía máy chủ đã kiểm trên Postgres 16 thật (`tests/sql/exams.sql` ở dự án web, 49 PASS). Chưa thử giao diện thật (máy này không có tkinter) — mới chạy thử luồng logic của giao diện bằng widget giả.

## Đợt 25 — Mức độ câu hỏi + Ngân hàng câu hỏi (schema 21, web v3.90 + desktop cùng lúc)
- Mỗi câu (và mỗi đề) có mức: 1 Dễ, 2 Trung bình, 3 Khó, 4 Rất khó; được phép chưa gán (null). Mức của đề tự tính = trung bình các câu đã gán (làm tròn lên .5), có thể chọn tay để ghi đè.
- Ngân hàng câu hỏi (`exam_bank`, tối đa 2000 câu / tài khoản): thêm / sửa / xóa câu, lọc theo mức, chọn nhiều câu → "Tạo đề từ các câu đã chọn" / "Xóa các câu đã chọn". Ghép câu vào đề theo kiểu SAO CHÉP (sửa đề không đổi ngân hàng và ngược lại; trùng nội dung thì bỏ qua).
- Bốc ngẫu nhiên theo mức (vào đề đang soạn, hoặc "Thi ngẫu nhiên từ ngân hàng" có chọn số câu từng mức + thời gian); thống kê điểm theo mức trên màn kết quả; khi thi một đề có nhiều mức có thể chọn chỉ thi một vài mức (tiêu đề bài thi thêm hậu tố mức).
- `infrastructure/exams.py`: thêm LEVELS / level / auto_level / exam_level / level_stats / filter_levels / level_counts / draw / q_key / copy_q (khớp `js/exam.js`) và `Exams.list_bank / bank_add / bank_update / bank_delete`; `list_exams` trả thêm `levels`. Thiếu schema → báo "chạy lại schema.sql (bản 21)".
- `ui/exam_dialog.py`: 3 tab Đề thi / Ngân hàng / Lịch sử + lọc mức; hộp chọn từ ngân hàng (BankPicker), nhập số câu theo mức (CountsDialog), chọn mức khi bắt đầu thi (StartDialog); trình soạn có chế độ ngân hàng.
- `docs/supabase_schema.sql` = schema bản 21 (chạy lại TOÀN BỘ file). Dữ liệu cũ không đổi (câu/đề cũ = chưa gán mức).
- Khác bản web: không có "tiếp tục bài dở"; bấm "Lưu vào ngân hàng" từng câu hoặc cả đề trong trình soạn; thử lại lưu kết quả chỉ trong cửa sổ kết quả.
- Test: `tests/infrastructure/test_exams.py` (37 test); phía máy chủ kiểm trên Postgres 16 thật (75 PASS). Chưa thử giao diện thật (không có tkinter ở đây) — chỉ chạy thử luồng logic bằng widget giả.

## Đợt 26 — Nhãn, nhập file .xlsx/.csv, chia sẻ đề bằng link (schema 22, web v3.91 + desktop cùng lúc)
- Nhãn cho câu ngân hàng (`exam_bank.tags`, ≤ 10 nhãn/câu, mỗi nhãn 1–30 ký tự, không trùng không phân biệt hoa thường): ô "Nhãn" trong trình soạn câu ngân hàng (cách nhau bằng `;`), lọc theo nhãn ở tab Ngân hàng, nút "🏷 Gắn nhãn" thêm/gỡ hàng loạt cho các câu đã chọn, lọc nhãn trong hộp chọn từ ngân hàng, bốc ngẫu nhiên và thi ngẫu nhiên (số câu có sẵn đổi theo nhãn). Nhãn chỉ nằm ở câu ngân hàng; câu trong đề không mang nhãn.
- Nhập từ file: `infrastructure/exam_import.py` (khớp `js/eximport.js`: cùng cột, cùng quy tắc đáp án/mức/nhãn, cùng thông báo lỗi). Đọc .xlsx bằng `zipfile` + `xml` có sẵn (không thêm thư viện; từ chối XML có DOCTYPE; giới hạn 5 MB / 5000 dòng / 30 MB giải nén), .csv tự nhận dấu `, ; Tab`, BOM, ngoặc kép. Hộp "Nhập từ file" có xem trước, lỗi theo dòng, bỏ câu trùng, hai chế độ (thêm vào ngân hàng / tạo đề gom theo cột "Đề thi", tùy chọn lưu thêm vào ngân hàng) và nút tải file mẫu (`assets/mau-cau-hoi.xlsx`, `.csv`).
- Chia sẻ đề: nút 🔗 ở mỗi đề tạo / sao chép / thu hồi link công khai (`share_exam`, xóa dòng `exam_shares`). Link = địa chỉ web của ứng dụng + `?thi=<mã>`; địa chỉ web nhập một lần và ghi nhớ trong `settings.json` (`web_url`), chưa nhập thì hiện MÃ. "🔗 Nhận đề từ link / mã" dán link hoặc mã → xem trước → "Thi ngay" (kết quả vào Lịch sử, không gắn đề) hoặc "Lưu bản sao vào tài khoản" (`import_shared_exam`). Desktop không có trang làm bài cho người lạ (chỉ bản web có); người nhận cần đăng nhập Sync để nhận đề trong desktop.
- `infrastructure/exams.py`: thêm `parse_tags / validate_tags / tags_of / has_tag / filter_tag / all_tags / plan_tag_changes / extract_token / share_link`, `Exams.bank_update_ids / list_shares / share / unshare / get_shared / import_shared`; `copy_q` mang nhãn nếu câu có. Thiếu schema → "chạy lại schema.sql (bản 22)". Không gửi cột `tags` khi không cần (câu mới không nhãn) để máy chủ cũ vẫn lưu được.
- `docs/supabase_schema.sql` = schema bản 22 (chạy lại TOÀN BỘ file).
- Test: `tests/infrastructure/test_exams.py` (+ nhãn, link, client), `tests/infrastructure/test_exam_import.py` (file mẫu xlsx/csv, file kiểu Excel thật, file hỏng, giới hạn); phía máy chủ kiểm trên Postgres 16 thật (121 PASS). Chưa thử giao diện thật (không có tkinter ở đây) — chỉ chạy luồng giao diện bằng widget giả; chưa thử file Excel tạo bởi Excel thật ngoài các mẫu dựng sẵn.

## Đợt 27 — Đăng đề lên cộng đồng (schema 23, web v3.92 + desktop cùng lúc)
- Tab thứ tư "Cộng đồng" trong Phòng thi thử: danh sách đề người dùng khác đăng (lọc theo mức; hiện người đăng, số câu, giờ; "(bạn)" cho đề của mình; "đang bị ẩn" cho đề bị báo cáo, chỉ chủ đề thấy). Người khác CHỈ XEM VÀ THI — không có nút sao chép; bấm Thi tải đủ câu hỏi (`get_community`) → `shared_to_exam` → cùng màn làm bài với đề chia sẻ, kết quả vào Lịch sử của người thi.
- Nút 🌐 ở mỗi đề (xanh khi đã đăng): hộp "Đăng lên cộng đồng" — đăng / cập nhật bản đã đăng / gỡ, tên hiển thị nhớ trong `settings.json` (`community_name`, trống = phần đầu email), giải thích bản chụp, đáp án hiển thị, tối đa 30 đề/người. Xóa đề gốc không xóa bản đã đăng (xác nhận có nhắc). ⚑ báo cáo (lý do ≤ 300 ký tự, đủ 3 người thì tự ẩn); "Gỡ" cho đề của mình.
- `infrastructure/exams.py`: `shared_to_exam` (dùng chung cho nhận link và cộng đồng), `Exams.uid / list_community / get_community / my_published / publish / unpublish / report`; thiếu schema → "chạy lại schema.sql (bản 23)". Desktop không có giao diện quản trị cộng đồng (làm trên web).
- `docs/supabase_schema.sql` = schema bản 23 (chạy lại TOÀN BỘ file).
- Test: `tests/infrastructure/test_exams.py` (+ `shared_to_exam`, gọi client, lỗi / thiếu schema); phía máy chủ kiểm trên Postgres 16 thật (172 PASS). Chưa thử giao diện thật (không có tkinter / customtkinter ở đây) — chỉ chạy luồng giao diện bằng widget giả.

## Đợt 28 — Đóng gói thành phần mềm Windows (.exe)
- `app_paths.py` (mới): nơi duy nhất quyết định vị trí file. Chạy từ mã nguồn → giữ nguyên chỗ cũ (`database/japanese.db`, `settings.json`, `app.log`); chạy bản đóng gói → dữ liệu ở `%LOCALAPPDATA%\JapaneseDictionaryPDK`, tài nguyên chỉ đọc lấy từ gói (`sys._MEIPASS`); `portable.txt` cạnh .exe → dữ liệu ở `data\` cạnh .exe; biến môi trường `JPDIC_DATA_DIR` ghi đè. Đã chuyển `database/db.py`, `infrastructure/settings.py`, `backup.py`, `kanji_ids.py`, `ui/exam_dialog.py` (assets), `sync_worker.py` (thư mục chạy của tiến trình ngầm), `main.pyw` (log, không có stdout khi không console, icon cửa sổ) sang dùng module này; tên hằng cũ (`DB_PATH`, `_SETTINGS_PATH`, `_DB_PATH`) giữ nguyên nên test cũ vẫn chạy.
- `packaging/JapaneseDictionary.spec` (PyInstaller, kiểu thư mục, không console, gom theme của customtkinter + template genanki + certifi cho HTTPS; KHÔNG đóng gói japanese.db), `packaging/version_info.txt`, `packaging/installer.iss` (Inno Setup, cài không cần quyền admin), `build_windows.bat` (tạo môi trường riêng `.venv-build`, chạy test, build, tạo zip portable, tạo bộ cài nếu có Inno Setup), `assets/app.ico`.
- Tiến trình đồng bộ ngầm khi đóng app chạy lại chính file .exe với `--sync-only` (không mở giao diện).
- Test: `tests/test_app_paths.py` (5 test); 416 test đạt. Đã thử build thật bằng PyInstaller trên Linux (phần spec, gom dữ liệu) và chạy file đã build với `--sync-only` để kiểm vị trí dữ liệu mặc định / portable — đúng. CHƯA thử: build trên Windows (máy này không có Windows, tkinter, customtkinter), giao diện của bản .exe, bộ cài Inno Setup, SmartScreen / diệt virus.

## Đợt 29 — Phát hành tự động để tải từ trang web
- `.github/workflows/release-windows.yml`: chạy khi đẩy tag `v*` (hoặc chạy tay): test → ghi số phiên bản vào file .exe (`packaging/set_version.py`) → PyInstaller → chạy thử `--sync-only` → zip portable (kèm `portable.txt`) → Inno Setup (`/DAppVersion`) → `SHA256SUMS.txt` → đăng lên GitHub Releases (softprops/action-gh-release). `packaging/installer.iss` nhận `AppVersion` từ dòng lệnh.
- Phía web (v3.93): Khác → Tải ứng dụng Windows lấy bản mới nhất qua API GitHub, tên file khớp theo mẫu (`*Setup*.exe`, `*portable*.zip`) nên đổi số phiên bản không phải sửa web.
- CHƯA chạy thật: workflow (cần đẩy lên GitHub), build Windows, bộ cài. `set_version.py` đã thử cục bộ; cú pháp YAML đã kiểm.
- Sửa lỗi thật tìm ra nhờ chạy test trên Windows (CI): `infrastructure/sync_lock.py` coi tiến trình ĐÃ thoát là còn sống nếu nơi khác còn giữ handle tới nó (OpenProcess vẫn mở được) → khóa đồng bộ cũ không được dọn. Nay hỏi thêm `GetExitCodeProcess` (STILL_ACTIVE = 259) và khai báo kiểu cho các hàm ctypes (handle 64-bit). Test `test_stale_lock_of_dead_process_is_taken_over` trước đó lỗi trên Windows; chưa chạy lại trên Windows thật, chỉ chạy trên Linux.
- Lần chạy test Windows thứ hai: `tests/ui/test_views_smoke.py::test_pos_picker_two_level` lỗi vì kiểm tra `winfo_ismapped()` (chỉ đúng khi cửa sổ đã hiện hẳn trên màn hình, trên máy chủ CI thì chưa). `ui/pos_picker.py` và test đổi sang `winfo_manager()` (widget đã được pack hay chưa) — không phụ thuộc cửa sổ có hiện hay không. Test này bị bỏ qua trên máy tôi (không có customtkinter), nên chỉ lần chạy CI tới mới xác nhận được.

## Đợt 30 — Báo bản mới + tìm kiếm / phân trang tab Cộng đồng (web v3.94, desktop)
- Báo bản mới: `app_version.py` (APP_VERSION, UPDATE_REPO), `infrastructure/update_check.py` (đọc `releases/latest` của GitHub, chỉ nhận link https://github.com, so phiên bản dạng số, cache 12 giờ trong settings.json, lỗi mạng thì im lặng và dùng kết quả cũ, "Bỏ qua bản này", tắt bằng `update_check: false`), `ui/update_dialog.py`, nút cam trong thanh trên cùng của `ui/app.py` (hiện khi có bản mới). `packaging/set_version.py` ghi cả `app_version.py`; workflow chỉ gọi khi có tag. Không tự tải / tự cài.
- Tab Cộng đồng: tìm theo tên đề / người đăng / mô tả (ô tìm + Enter / nút Tìm), sắp xếp (Mới nhất, Cũ nhất, Tên A–Z, Nhiều câu nhất), lọc mức ở máy chủ, mỗi lần 20 đề + nút "Tải thêm". `Exams.list_community(q, level, sort, offset, limit)` trả `(rows, còn_nữa)` (lấy limit+1 hàng), từ khóa làm sạch bằng `community_term`. Kết quả cũ bị bỏ khi đổi từ khóa giữa chừng; chữ gõ dở giữ lại khi vẽ lại; lỗi tải thêm không làm kẹt nút.
- Test: `tests/infrastructure/test_update_check.py` (6), `test_exams.py` (+2); giao diện thử bằng widget giả (phân trang 20/40/45, tìm, sắp xếp, lọc, lỗi, hộp thoại bản mới). CHƯA thử trên customtkinter thật và trên Windows.
- Xóa `reset_db.py` (công cụ xóa sạch database) khỏi dự án; hai chú thích nhắc tới nó (supabase_sync.py, test_supabase_sync.py) đã sửa lời. Không ảnh hưởng chức năng.

## Đợt 31 — Học bảng chữ cái (web v3.95, desktop 3.95)
- `domain/kana_study.py` (thuần logic): bảng 208 chữ (hiragana + katakana: cơ bản 46, đục + bán đục 25, ghép 33), cách gõ khác (si, tu, hu, o cho を…), trạng thái chữ (chưa học / đang học / hay nhầm / đã nhớ), 4 phương án trắc nghiệm không mơ hồ (ぢ づ không xuất hiện ở câu "romaji → chọn chữ"), hàng đợi phiên (sai thì xếp lại sau 3 thẻ), làm sạch tiến độ đọc từ file.
- `ui/kana_dialog.py` + nút あア ở `ui/app.py`: tab Bảng (bấm chữ xem cách đọc, ẩn romaji, xóa tiến độ), Học (theo hàng, thẻ lật, ôn chữ khó, nối sang trắc nghiệm hàng), Luyện (loại chữ, phạm vi, kiểu, số câu; chọn đáp án hoặc gõ romaji; phím 1–4 / ← → / Space / Enter). Không có tập viết nét ở desktop (không có dữ liệu KanjiVG).
- Tiến độ + lựa chọn lưu ở `settings.json` (khóa `kana_progress`, `kana_cfg`), ghi khi hết phiên / đổi lựa chọn / đóng hộp thoại; dữ liệu hỏng hoặc chữ lạ bị bỏ qua. KHÔNG đồng bộ Supabase, không đổi schema (vẫn 23): bản web và desktop không chia sẻ tiến độ chữ cái.
- Phiên bản 3.95 (`app_version.py`, `installer.iss`, `version_info.txt`; README nhắc tag v3.95).
- Test: `tests/domain/test_kana_study.py` (10, gồm đối chiếu romaji với `domain/kana.py`), `tests/ui/test_views_smoke.py::test_kana_dialog_flow` (Tk thật, chạy trên Windows CI). Trên máy dựng thử không có customtkinter/tkinter nên giao diện mới chỉ thử bằng widget giả — cần chạy tay một lần trên Windows.

## Đợt 32 — Bấm giờ nhận diện chữ cái (web v3.96, desktop 3.96)
- Phần Luyện (chọn romaji, chọn chữ, gõ romaji) hiện đồng hồ từng câu; tùy chọn giới hạn 3 / 5 / 10 giây mỗi chữ (thanh đếm ngược; hết giờ tính là sai, hiện đáp án, không ghi thời gian). Thẻ lật và tập viết không bấm giờ.
- Chỉ câu trả lời đúng mới ghi tốc độ: `kana_times` = { chữ: [số lần, tổng ms, nhanh nhất ms] } trong `settings.json`; câu quá 30 giây coi như bỏ dở, không ghi. Kết quả phiên hiện tốc độ trung bình + 3 chữ chậm nhất; bấm chữ ở tab Bảng hiện trung bình / nhanh nhất / số lần. Xóa tiến độ cũng xóa thời gian. Dữ liệu hỏng hoặc chữ lạ bị bỏ qua, giới hạn lạ (không thuộc 0 / 3 / 5 / 10) về mặc định.
- `domain/kana_study.py`: `clean_times`, `record_time`, `avg_ms`, `fmt_sec`, `LIMITS`; `Session.answer(ok, ms)` giữ danh sách câu đúng có bấm giờ (`avg_time`, `slowest`).
- Phiên bản 3.96 (`app_version.py`, `installer.iss`, `version_info.txt`; README nhắc tag v3.96).
- Test: `test_kana_study.py` (+2), `test_kana_dialog_flow` (+ bấm giờ và hết giờ), giao diện thử bằng widget giả. Vẫn cần chạy tay một lần trên Windows.

