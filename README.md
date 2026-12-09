# 日本語 — Học Tiếng Nhật

Ứng dụng desktop học từ vựng tiếng Nhật (Python + CustomTkinter), lưu dữ liệu cục bộ bằng SQLite. Hỗ trợ Kanji, Hiragana, Katakana, và từ vựng, với các chế độ ôn tập theo phương pháp lặp lại ngắt quãng (spaced repetition).

## Tính năng

- **Quản lý thẻ từ vựng** — thêm/sửa/xóa, phân loại theo Kanji/Hiragana/Katakana/Từ vựng, gắn vào Deck và Danh mục, đánh dấu yêu thích, thùng rác (xóa mềm + khôi phục).
- **Ôn tập** — Flashcard, Quiz trắc nghiệm, Luyện gõ (typing practice), lịch ôn tập theo SRS (spaced repetition).
- **Nhập liệu nhanh** — tra cứu tự động qua Jisho.org, gợi ý dịch Anh→Việt, dán nhiều dòng để tạo hàng loạt thẻ, import/export CSV, export sang Anki (.apkg).
- **Ngữ pháp, Chia động từ, Bản dịch** (Ctrl+4/5/6) — giống bản web, đồng bộ chung dữ liệu. Trạng thái thẻ tự tính theo số lần học (≥ 20 = đã thuộc).
- **Học bảng chữ cái** (nút あア trên thanh trên) — tab Bảng (hiragana / katakana: âm cơ bản, đục, bán đục, ghép; bấm chữ để xem cách đọc, ẩn romaji để tự kiểm tra), Học theo hàng với thẻ lật và thẻ ôn chữ khó, Luyện chọn đáp án (chữ → romaji, romaji → chữ) hoặc gõ romaji. Chữ được tô theo mức nhớ (chưa học / đang học / hay nhầm / đã nhớ). Phần Luyện **bấm giờ từng chữ** (có thể giới hạn 3 / 5 / 10 giây, hết giờ tính sai); tốc độ trung bình và nhanh nhất của từng chữ được lưu và hiện khi bấm vào chữ. Tiến độ chỉ lưu trên máy này (`settings.json`), không đồng bộ; tập viết nét có ở bản web.
- **Bàn phím ảo** hiragana/katakana (bật bằng F8), gõ được vào bất kỳ ô nhập liệu nào đang mở, kể cả trong hộp thoại con.

## Cài đặt

Yêu cầu Python 3.10+.

```bash
pip install -r requirements.txt
python main.pyw
```

Lần đầu chạy, ứng dụng sẽ tự tạo database trống tại `database/japanese.db` — không có sẵn dữ liệu mẫu.

## Đóng gói thành phần mềm Windows (.exe)

Cần một máy Windows có Python 3.10+ (tick "Add Python to PATH"). Bấm đúp **`build_windows.bat`** (lần đầu mất vài phút vì tải thư viện). Kết quả nằm trong thư mục `dist\`:

| File | Dùng để |
|---|---|
| `dist\JapaneseDictionary\JapaneseDictionary.exe` | Chạy thẳng, không cần cài Python (phải giữ nguyên cả thư mục) |
| `dist\JapaneseDictionary-Setup-<phiên bản>.exe` | Bộ cài (Start Menu, Desktop, gỡ cài đặt) — chỉ tạo nếu máy đã cài [Inno Setup 6](https://jrsoftware.org/isdl.php) |
| `dist\JapaneseDictionary-portable.zip` | Bản mang đi (USB): giải nén là chạy, dữ liệu nằm ngay cạnh file .exe |

- **Dữ liệu người dùng** (database, cài đặt, nhật ký) của bản cài nằm ở `%LOCALAPPDATA%\JapaneseDictionaryPDK` (dán đường dẫn này vào thanh địa chỉ Explorer để mở). Cập nhật hoặc gỡ app không làm mất dữ liệu. Bản portable (có file `portable.txt` cạnh .exe) lưu ở thư mục `data\` cạnh .exe.
- **Chuyển dữ liệu từ bản đang chạy bằng Python sang bản .exe**: cách dễ nhất là mở bản .exe, đăng nhập Sync — dữ liệu tự kéo về. Hoặc chép `database\japanese.db` và `settings.json` của dự án vào thư mục dữ liệu ở trên (khi app đang đóng).
- Chạy từ mã nguồn (`python main.pyw`) vẫn dùng đúng các file cũ trong thư mục dự án; vị trí file được quyết định tại `app_paths.py`.
- **Phát hành cho người dùng tải từ trang web**: đẩy tag phiên bản lên GitHub (`git tag v3.96` rồi `git push origin v3.96`) → workflow `.github/workflows/release-windows.yml` tự chạy test, build .exe, tạo bộ cài + zip portable + `SHA256SUMS.txt` trên máy chủ Windows của GitHub và đăng lên **Releases**. Trang web (Khác → Tải ứng dụng Windows) tự lấy bản mới nhất. Điều kiện: repo `PeDrKi/japanese-dictionary-pdk` là **Public** (khớp `DESKTOP.repo` trong `js/desktopdl.js` của bản web), Actions đang bật (Settings → Actions → General), và tài khoản đẩy code có quyền sửa workflow (dùng Git Credential Manager đăng nhập trình duyệt thì mặc định đã có; nếu dùng token cá nhân thì token cần quyền `workflow`). Có thể chạy tay ở tab Actions để build thử (không đăng nếu bỏ trống tên tag).
- **Báo có bản mới trong app**: sau khi mở ~3 giây, app hỏi GitHub Releases (chạy nền, tối đa 12 giờ / lần, im lặng nếu mất mạng hoặc chưa có bản mới). Có bản mới hơn `APP_VERSION` (file `app_version.py`, tự ghi theo tên tag khi phát hành) thì thanh trên cùng hiện nút cam **⬆ Bản mới x.y**; bấm vào để xem ghi chú, **Tải bộ cài** (mở trang tải trong trình duyệt — app không tự tải hay tự cài) hoặc **Bỏ qua bản này**. Tắt hẳn: thêm `"update_check": false` vào `settings.json`.
- Windows SmartScreen có thể cảnh báo "Unknown publisher" vì file chưa được ký số — bấm **More info → Run anyway**. Muốn hết cảnh báo cần mua chứng chỉ ký mã.
- Mỗi lần ra phiên bản mới: sửa số phiên bản ở `packaging/installer.iss` và `packaging/version_info.txt` rồi chạy lại `build_windows.bat`.

## Chạy test

```bash
pip install -r requirements.txt
python -m pytest tests/ -q
```

## Kiến trúc

Dự án theo hướng Clean Architecture, tách 4 tầng theo hướng phụ thuộc:

```
ui/              → chỉ gọi application/, không đụng database/ trực tiếp
application/     → use-case (CardService, DeckService, StudyService, StatsService)
domain/          → business rule thuần (validators, SRS, kana, parser...) — không import ra ngoài
infrastructure/  → SQLite, Supabase Sync, Jisho API, export Anki/CSV, dịch thuật
database/        → tầng dữ liệu SQLite gốc, chỉ được infrastructure/ gọi tới
```

`domain/` và `application/` có 100% test coverage (`tests/domain/`, `tests/application/`, `tests/infrastructure/`). `ui/` hiện chưa có test tự động.

## Đồng bộ đám mây (dùng chung dữ liệu với bản web)

Bản desktop và bản web `jpdic-web` đồng bộ vào **cùng một Postgres Supabase** (schema v3, mỗi người dùng chỉ thấy dữ liệu của mình nhờ RLS). Học trên điện thoại → mở app desktop → thấy ngay, và ngược lại.

1. Chạy toàn bộ `docs/supabase_schema.sql` (cùng file với `schema.sql` của bản web) trong Supabase → SQL Editor (chạy lại nhiều lần vẫn an toàn).
2. Authentication → tạo/đăng ký tài khoản (cùng email với bản web).
3. Settings → API: lấy **Project URL** và khoá **anon / publishable**. **KHÔNG dùng service_role / secret** — app sẽ cảnh báo và từ chối.
4. Mở app → **☁️ Sync** → dán URL + khoá anon + email + mật khẩu → đăng nhập. Mật khẩu không được lưu; app chỉ giữ refresh token (thu hồi được) trong `settings.json`, và file này không đi vào bản backup.

Cách hoạt động: SQLite vẫn là bản làm việc offline; mỗi dòng có cờ "đã sửa", ảnh chụp gốc (`base_json`) và `server_version`. Khi sync: đẩy bằng so sánh phiên bản (CAS), nếu server đã đổi thì gộp theo **từng trường** (3 bên: gốc/máy này/server); chỉ khi cả hai sửa cùng một trường thì lấy bản **mới hơn** và ghi giá trị thua vào bảng `sync_conflicts` trong SQLite cục bộ (kèm thông báo sau khi sync). Xoá được đồng bộ bằng tombstone. Lịch sử học và SRS do hàm `log_study` trên server tính (không trùng, không mất khi 2 máy học cùng lúc). Giờ local được đổi sang UTC khi gửi.

Khác biệt còn lại so với bản web: file âm thanh/ảnh chỉ nằm cục bộ; desktop tự giải quyết xung đột cùng trường (web thì hỏi bạn); hai thẻ trùng nội dung nhưng khác id không tự gộp.

Cơ chế cũ (đẩy cả file `japanese.db` lên Storage bằng khoá anon) đã **ngừng dùng** vì không an toàn/không có khoá phiên bản; code vẫn còn trong `infrastructure/supabase_sync.py` nhưng giao diện không còn gọi.

Token đăng nhập (`database/drive_token.json`) và file database cá nhân (`database/japanese.db`) đã được `.gitignore` loại trừ — không bị commit lên GitHub.
