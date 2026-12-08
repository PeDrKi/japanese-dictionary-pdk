-- ════════════════════════════════════════════════════════════════════════════
-- 日本語 Web — schema Supabase (Postgres) · phiên bản 8 (xung đột nhiều thiết bị + từ loại + vai trò + ngữ pháp + kiểm tra dữ liệu ở server)
-- Chạy: Supabase Dashboard → SQL Editor → New query → dán TOÀN BỘ → Run
-- Dùng được cho cả cài mới LẪN nâng cấp từ bản đầu (an toàn khi chạy lại nhiều lần).
-- Cấu trúc bám sát japanese.db của bản desktop (8 bảng, khoá chính UUID),
-- thêm cột user_id + Row Level Security để mỗi tài khoản chỉ thấy dữ liệu của mình.
--
-- Phần xử lý xung đột (nhiều thiết bị cùng sửa):
--   • cards / decks / radicals có cột `version` do SERVER tăng sau mỗi lần sửa.
--     App gửi "chỉ sửa nếu version vẫn là N" → phát hiện được ai đó vừa sửa trước.
--   • updated_at do SERVER đặt ở mọi lần ghi (không tin đồng hồ điện thoại).
--   • log_study(): ghi 1 lượt ôn + cập nhật lịch SRS NGUYÊN TỬ trên server, nên 2 thiết
--     bị cùng ôn 1 thẻ không ghi đè lên nhau; gửi lại cùng 1 lượt ôn (mất mạng rồi gửi
--     lại) không bị tính 2 lần; lượt ôn cũ hơn lượt gần nhất không phá lịch mới; giờ ôn ở tương lai (đồng hồ máy nhanh) bị chặn bằng giờ server.
-- ════════════════════════════════════════════════════════════════════════════

-- ── Danh mục bộ thẻ ─────────────────────────────────────────────────────────
create table if not exists public.deck_categories (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name        text not null,
  icon        text default '🗂️',
  sort_order  integer not null default 0,
  created_at  timestamptz not null default now(),
  unique (user_id, name)
);

-- ── Bộ thẻ ──────────────────────────────────────────────────────────────────
create table if not exists public.decks (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name         text not null,
  description  text,
  color        text default '#4A90D9',
  icon         text default '📁',
  category_id  uuid references public.deck_categories(id) on delete set null,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  deleted_at   timestamptz
);
create unique index if not exists decks_user_name_alive
  on public.decks (user_id, name) where deleted_at is null;

-- ── Thẻ ─────────────────────────────────────────────────────────────────────
create table if not exists public.cards (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null default auth.uid() references auth.users(id) on delete cascade,
  type            text not null check (type in ('kanji','hiragana','katakana','vocab')),
  character       text not null,
  reading_on      text,
  reading_kun     text,
  reading_kana    text,
  reading_hanviet text,
  romaji          text,
  meaning_vi      text not null,
  meaning_en      text,
  example_jp      text,
  example_vi      text,
  stroke_count    integer,
  jlpt_level      text,
  status          text not null default 'new' check (status in ('new','learning','known')),
  is_favorite     boolean not null default false,
  source          text,
  notes           text,
  srs_interval    integer not null default 1,
  srs_ease        double precision not null default 2.5,
  srs_due_date    date,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  deleted_at      timestamptz
);
create index if not exists cards_user_created on public.cards (user_id, created_at desc);
create index if not exists cards_user_due     on public.cards (user_id, srs_due_date) where deleted_at is null;

-- ── Thẻ ↔ Bộ thẻ ────────────────────────────────────────────────────────────
create table if not exists public.deck_cards (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  deck_id     uuid not null references public.decks(id)  on delete cascade,
  card_id     uuid not null references public.cards(id)  on delete cascade,
  added_at    timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  deleted_at  timestamptz,
  unique (deck_id, card_id)
);
create index if not exists deck_cards_user on public.deck_cards (user_id);

-- ── Bộ thủ ──────────────────────────────────────────────────────────────────
create table if not exists public.radicals (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  character   text not null,
  name        text,
  color       text default '#4A90D9',
  sort_order  integer not null default 0,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  deleted_at  timestamptz
);
create unique index if not exists radicals_user_char_alive
  on public.radicals (user_id, character) where deleted_at is null;

create table if not exists public.radical_cards (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  radical_id  uuid not null references public.radicals(id) on delete cascade,
  card_id     uuid not null references public.cards(id)   on delete cascade,
  added_at    timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  deleted_at  timestamptz,
  unique (radical_id, card_id)
);
create index if not exists radical_cards_user on public.radical_cards (user_id);

-- ── Tách bộ do người dùng tự định nghĩa ─────────────────────────────────────
create table if not exists public.user_decompositions (
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  character   text not null,
  parts       text not null,
  updated_at  timestamptz not null default now(),
  deleted_at  timestamptz,
  primary key (user_id, character)
);

-- ── Lịch sử ôn tập ──────────────────────────────────────────────────────────
create table if not exists public.study_sessions (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  card_id     uuid not null references public.cards(id) on delete cascade,
  result      text not null check (result in ('correct','incorrect')),
  studied_at  timestamptz not null default now()
);
create index if not exists study_user_time on public.study_sessions (user_id, studied_at desc);
create index if not exists study_card_time on public.study_sessions (card_id, studied_at desc);

-- ── Ngữ pháp (v7) ──────────────────────────────────────────────────────────
create table if not exists public.grammar_points (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title        text not null check (length(title) between 1 and 200),   -- mẫu câu, vd 〜てから
  meaning_vi   text not null default '',
  structure    text,                                                      -- cấu tạo, vd V-て + から
  explanation  text,                                                      -- giải thích / cách dùng / lưu ý
  examples     text,                                                      -- mỗi dòng: câu tiếng Nhật | nghĩa tiếng Việt
  jlpt_level   text check (jlpt_level is null or jlpt_level in ('N5','N4','N3','N2','N1')),
  version      bigint not null default 1,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create index if not exists grammar_user on public.grammar_points (user_id);

-- ════════════ PHIÊN BẢN 2: XỬ LÝ XUNG ĐỘT ════════════════════════════════════

-- Số phiên bản của từng hàng (server tăng sau mỗi lần sửa)
alter table public.cards    add column if not exists version bigint not null default 1;
alter table public.decks    add column if not exists version bigint not null default 1;
alter table public.radicals add column if not exists version bigint not null default 1;

-- Bản đầu dùng kiểu real (float4); đổi sang double precision để phép tính SRS giống hệt
-- bản desktop (Python dùng double). Làm tròn về 1 chữ số thập phân vì ease luôn là bội của 0.1.
do $$
begin
  if exists (select 1 from information_schema.columns
             where table_schema = 'public' and table_name = 'cards'
               and column_name = 'srs_ease' and data_type = 'real') then
    alter table public.cards alter column srs_ease type double precision
      using round(srs_ease::numeric, 1)::double precision;
  end if;
end $$;

-- Trigger cho bảng có version: ép version=1 khi tạo, +1 khi sửa; updated_at do server đặt
create or replace function public.touch_versioned() returns trigger
language plpgsql as $$
begin
  if tg_op = 'INSERT' then
    new.version := 1;
  else
    new.version := old.version + 1;
  end if;
  new.updated_at := clock_timestamp();
  return new;
end $$;

-- Trigger cho bảng không có version: chỉ đặt updated_at do server
create or replace function public.touch_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at := clock_timestamp();
  return new;
end $$;

do $$
declare t text;
begin
  foreach t in array array['cards','decks','radicals','grammar_points']
  loop
    execute format('drop trigger if exists trg_touch on public.%I', t);
    execute format('create trigger trg_touch before insert or update on public.%I
                    for each row execute function public.touch_versioned()', t);
  end loop;
  foreach t in array array['deck_cards','radical_cards','user_decompositions']
  loop
    execute format('drop trigger if exists trg_touch on public.%I', t);
    execute format('create trigger trg_touch before insert or update on public.%I
                    for each row execute function public.touch_updated_at()', t);
  end loop;
end $$;

-- ══ PHIÊN BẢN 6: VAI TRÒ (user / admin) ═════════════════════════════════════════════════════════
--  • Mọi quyền được kiểm tra Ở SERVER (RLS + hàm security definer), giao diện chỉ ẩn/hiện nút.
--  • user : chỉ thấy và sửa dữ liệu CỦA MÌNH. Không tự đổi được vai trò / trạng thái của mình.
--  • admin: xem danh sách tài khoản + số liệu tổng (KHÔNG đọc được nội dung thẻ riêng của ai),
--           khóa/mở khóa, đổi vai trò, xóa tài khoản, quản lý "bộ thẻ mẫu" dùng chung.
--  • Tài khoản bị khóa: mọi truy vấn dữ liệu bị từ chối (RLS), đăng nhập vẫn được nhưng app báo bị khóa.
--  • Cấp quyền admin ĐẦU TIÊN: chạy trong SQL Editor (xem README):
--      update public.profiles set role = 'admin' where user_id = (select id from auth.users where email = 'ban@example.com');
create table if not exists public.profiles (
  user_id     uuid primary key references auth.users(id) on delete cascade,
  role        text not null default 'user' check (role in ('user', 'admin')),
  status      text not null default 'active' check (status in ('active', 'blocked')),
  created_at  timestamptz not null default now()
);
alter table public.profiles enable row level security;
drop policy if exists "read own profile" on public.profiles;
create policy "read own profile" on public.profiles for select to authenticated using (user_id = auth.uid());
-- Cố ý KHÔNG có policy insert/update/delete: người dùng không thể tự nâng quyền; mọi thay đổi đi qua hàm bên dưới.

insert into public.profiles (user_id) select id from auth.users on conflict do nothing;   -- tài khoản đã có từ trước = user

create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (user_id) values (new.id) on conflict do nothing;
  return new;
end $$;
drop trigger if exists trg_new_user on auth.users;
create trigger trg_new_user after insert on auth.users for each row execute function public.handle_new_user();

create or replace function public.jp_is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from profiles where user_id = auth.uid() and role = 'admin' and status = 'active') $$;

create or replace function public.jp_is_active() returns boolean
language sql stable security definer set search_path = public as $$
  select not exists (select 1 from profiles where user_id = auth.uid() and status = 'blocked') $$;

-- Thông tin vai trò của chính mình (tự tạo hồ sơ nếu thiếu, vd tài khoản tạo trước khi có trigger)
create or replace function public.jp_me() returns table (role text, status text)
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'Chưa đăng nhập'; end if;
  insert into profiles (user_id) values (auth.uid()) on conflict do nothing;
  return query select p.role, p.status from profiles p where p.user_id = auth.uid();
end $$;

create or replace function public.admin_list_users() returns table (
  user_id uuid, email text, role text, status text, created_at timestamptz, last_sign_in_at timestamptz,
  cards bigint, decks bigint, last_study timestamptz)
language plpgsql stable security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  return query
    select u.id, u.email::text, coalesce(p.role, 'user'), coalesce(p.status, 'active'), u.created_at, u.last_sign_in_at,
           (select count(*) from cards c where c.user_id = u.id and c.deleted_at is null),
           (select count(*) from decks d where d.user_id = u.id and d.deleted_at is null),
           (select max(s.studied_at) from study_sessions s where s.user_id = u.id)
    from auth.users u left join profiles p on p.user_id = u.id
    order by u.created_at desc;
end $$;

create or replace function public.admin_stats() returns json
language plpgsql stable security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  return json_build_object(
    'users',      (select count(*) from auth.users),
    'admins',     (select count(*) from profiles where role = 'admin'),
    'blocked',    (select count(*) from profiles where status = 'blocked'),
    'active_7d',  (select count(distinct user_id) from study_sessions where studied_at > now() - interval '7 days'),
    'cards',      (select count(*) from cards where deleted_at is null),
    'sessions',   (select count(*) from study_sessions),
    'starters',   (select count(*) from starter_decks));
end $$;

create or replace function public.admin_set_role(p_user uuid, p_role text) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  if p_role not in ('user', 'admin') then raise exception 'Vai trò không hợp lệ'; end if;
  if p_user = auth.uid() and p_role <> 'admin' then raise exception 'Không thể tự hạ quyền của chính mình'; end if;
  insert into profiles (user_id, role) values (p_user, p_role) on conflict (user_id) do update set role = excluded.role;
end $$;

create or replace function public.admin_set_status(p_user uuid, p_status text) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  if p_status not in ('active', 'blocked') then raise exception 'Trạng thái không hợp lệ'; end if;
  if p_user = auth.uid() then raise exception 'Không thể tự khóa tài khoản của chính mình'; end if;
  insert into profiles (user_id, status) values (p_user, p_status) on conflict (user_id) do update set status = excluded.status;
end $$;

create or replace function public.admin_delete_user(p_user uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  if p_user = auth.uid() then raise exception 'Không thể tự xóa tài khoản của chính mình ở đây'; end if;
  delete from auth.users where id = p_user;      -- toàn bộ dữ liệu của họ tự xóa theo (on delete cascade)
end $$;

-- Tự xóa tài khoản của mình (quyền của mọi người dùng, cần cho việc đáp ứng yêu cầu xóa dữ liệu)
create or replace function public.delete_my_account() returns void
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'Chưa đăng nhập'; end if;
  if (select role from profiles where user_id = auth.uid()) = 'admin'
     and (select count(*) from profiles where role = 'admin' and status = 'active') <= 1 then
    raise exception 'Bạn là quản trị viên duy nhất — hãy cấp quyền admin cho người khác trước khi xóa tài khoản';
  end if;
  delete from auth.users where id = auth.uid();
end $$;

-- ── Bộ thẻ mẫu (nội dung dùng chung do admin quản lý, ai cũng thêm được vào thẻ của mình) ──
create table if not exists public.starter_decks (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  description text,
  icon        text default '📘',
  color       text default '#4A90D9',
  level       text,
  published   boolean not null default true,
  created_by  uuid references auth.users(id) on delete set null default auth.uid(),
  created_at  timestamptz not null default now()
);
create table if not exists public.starter_cards (
  id              uuid primary key default gen_random_uuid(),
  deck_id         uuid not null references public.starter_decks(id) on delete cascade,
  type            text not null check (type in ('kanji','hiragana','katakana','vocab')),
  character       text not null,
  reading_on      text, reading_kun text, reading_kana text, reading_hanviet text, romaji text,
  meaning_vi      text not null,
  meaning_en      text, example_jp text, example_vi text,
  stroke_count    integer, jlpt_level text, pos text,
  sort_order      integer not null default 0
);
create index if not exists starter_cards_deck on public.starter_cards (deck_id);
alter table public.starter_decks enable row level security;
alter table public.starter_cards enable row level security;
drop policy if exists "read starters" on public.starter_decks;
drop policy if exists "read starter cards" on public.starter_cards;
create policy "read starters" on public.starter_decks for select to authenticated
  using (jp_is_active() and (published or jp_is_admin()));
create policy "read starter cards" on public.starter_cards for select to authenticated
  using (jp_is_active() and exists (select 1 from starter_decks d where d.id = deck_id and (d.published or jp_is_admin())));
-- Ghi: chỉ qua hàm admin_* bên dưới (không có policy ghi)

-- Admin đăng 1 bộ thẻ CỦA MÌNH làm bộ mẫu (chụp lại nội dung tại thời điểm đăng). Đăng lại = thay nội dung cũ.
create or replace function public.admin_publish_deck(p_deck uuid, p_name text default null, p_level text default null,
                                                      p_replace uuid default null) returns uuid
language plpgsql security definer set search_path = public as $$
declare d decks; sid uuid;
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  select * into d from decks where id = p_deck and user_id = auth.uid() and deleted_at is null;
  if not found then raise exception 'Không tìm thấy bộ thẻ của bạn'; end if;
  if p_replace is not null then
    update starter_decks set name = coalesce(nullif(p_name, ''), d.name), description = d.description, icon = d.icon,
           color = d.color, level = coalesce(p_level, level) where id = p_replace returning id into sid;
    if sid is null then raise exception 'Bộ mẫu cần thay không tồn tại'; end if;
    delete from starter_cards where deck_id = sid;
  else
    insert into starter_decks (name, description, icon, color, level)
    values (coalesce(nullif(p_name, ''), d.name), d.description, d.icon, d.color, p_level) returning id into sid;
  end if;
  insert into starter_cards (deck_id, type, character, reading_on, reading_kun, reading_kana, reading_hanviet, romaji,
                             meaning_vi, meaning_en, example_jp, example_vi, stroke_count, jlpt_level, pos, sort_order)
  select sid, c.type, c.character, c.reading_on, c.reading_kun, c.reading_kana, c.reading_hanviet, c.romaji,
         c.meaning_vi, c.meaning_en, c.example_jp, c.example_vi, c.stroke_count, c.jlpt_level, c.pos,
         row_number() over (order by dc.added_at, c.created_at)
  from deck_cards dc join cards c on c.id = dc.card_id
  where dc.deck_id = p_deck and dc.deleted_at is null and c.deleted_at is null and c.user_id = auth.uid();
  return sid;
end $$;

create or replace function public.admin_set_starter(p_id uuid, p_published boolean) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  update starter_decks set published = p_published where id = p_id;
end $$;

create or replace function public.admin_delete_starter(p_id uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  delete from starter_decks where id = p_id;
end $$;

-- Người dùng thêm 1 bộ mẫu vào thẻ của mình: tạo bộ thẻ mới, thẻ đã có (cùng loại + chữ) thì dùng lại thay vì nhân đôi.
create or replace function public.import_starter_deck(p_starter uuid) returns json
language plpgsql security definer set search_path = public as $$
declare s starter_decks; me uuid := auth.uid(); did uuid := gen_random_uuid(); nm text; k int := 1;
        r starter_cards; cid uuid; added int := 0; linked int := 0; catid uuid;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  select * into s from starter_decks where id = p_starter and (published or jp_is_admin());
  if not found then raise exception 'Không tìm thấy bộ thẻ mẫu'; end if;
  nm := s.name;
  while exists (select 1 from decks where user_id = me and name = nm and deleted_at is null) loop
    k := k + 1; nm := s.name || ' (' || k || ')';
  end loop;
  catid := null;
  if coalesce(s.category_name, '') <> '' then
    select id into catid from deck_categories where user_id = me and name = s.category_name;
    if catid is null then
      insert into deck_categories (user_id, name, icon, sort_order)
      values (me, s.category_name, coalesce(s.category_icon, '🗂️'), coalesce((select max(sort_order) + 1 from deck_categories where user_id = me), 0))
      returning id into catid;
    end if;
  end if;
  insert into decks (id, user_id, name, description, icon, color, category_id) values (did, me, nm, s.description, s.icon, s.color, catid);
  for r in select * from starter_cards where deck_id = p_starter order by sort_order loop
    select id into cid from cards where user_id = me and type = r.type and character = r.character and deleted_at is null limit 1;
    if cid is null then
      insert into cards (user_id, type, character, reading_on, reading_kun, reading_kana, reading_hanviet, romaji,
                         meaning_vi, meaning_en, example_jp, example_vi, stroke_count, jlpt_level, pos)
      values (me, r.type, r.character, r.reading_on, r.reading_kun, r.reading_kana, r.reading_hanviet, r.romaji,
              r.meaning_vi, r.meaning_en, r.example_jp, r.example_vi, r.stroke_count, r.jlpt_level, r.pos) returning id into cid;
      added := added + 1;
    else linked := linked + 1; end if;
    insert into deck_cards (user_id, deck_id, card_id) values (me, did, cid) on conflict do nothing;
  end loop;
  return json_build_object('deck_id', did, 'name', nm, 'added', added, 'linked', linked);
end $$;

revoke execute on function public.admin_list_users(), public.admin_stats(), public.admin_set_role(uuid, text),
  public.admin_set_status(uuid, text), public.admin_delete_user(uuid), public.admin_publish_deck(uuid, text, text, uuid),
  public.admin_set_starter(uuid, boolean), public.admin_delete_starter(uuid), public.import_starter_deck(uuid),
  public.delete_my_account(), public.jp_me() from public, anon;
grant execute on function public.admin_list_users(), public.admin_stats(), public.admin_set_role(uuid, text),
  public.admin_set_status(uuid, text), public.admin_delete_user(uuid), public.admin_publish_deck(uuid, text, text, uuid),
  public.admin_set_starter(uuid, boolean), public.admin_delete_starter(uuid), public.import_starter_deck(uuid),
  public.delete_my_account(), public.jp_me(), public.jp_is_admin(), public.jp_is_active() to authenticated;

-- ── Row Level Security ──────────────────────────────────────────────────────
do $$
declare t text;
begin
  foreach t in array array['deck_categories','decks','cards','deck_cards','radicals',
                           'radical_cards','user_decompositions','study_sessions','grammar_points']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "own rows" on public.%I', t);
    execute format('create policy "own rows" on public.%I for all to authenticated
                    using (user_id = auth.uid() and public.jp_is_active())
                    with check (user_id = auth.uid() and public.jp_is_active())', t);
  end loop;
end $$;

-- ── PHIÊN BẢN 4-5: từ loại (danh từ, động từ [nhóm 1-3], tính từ い/な, đại từ, trợ từ, trạng từ, liên từ, thán từ) ──────
alter table public.cards add column if not exists pos text;
-- (v5: mở rộng danh sách từ loại → xoá ràng buộc cũ rồi tạo lại; chạy lại nhiều lần vẫn an toàn)
alter table public.cards drop constraint if exists cards_pos_check;
alter table public.cards add constraint cards_pos_check
  check (pos is null or pos in ('noun', 'verb', 'verb1', 'verb2', 'verb3', 'adj_i', 'adj_na',
                                'pronoun', 'particle', 'adverb', 'conjunction', 'interjection'));

-- ── Phiên bản schema (app kiểm tra khi khởi động để báo "chưa chạy schema mới") ──
create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 7 $$;

-- Chữ ký nhẹ của toàn bộ dữ liệu của bạn: app hỏi cái này mỗi ~60 giây thay vì tải lại tất cả.
-- Đổi khi có thêm / xóa / sửa bất kỳ hàng nào (chạy với quyền của người gọi nên RLS chỉ tính dữ liệu của bạn).
create or replace function public.jp_sync_sig() returns text
language sql stable set search_path = public as $$
  select md5(concat_ws('|',
    (select count(*)::text || coalesce(max(updated_at)::text, '') from cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from decks),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radicals),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from deck_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radical_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from user_decompositions),
    (select count(*)::text || coalesce(max(studied_at)::text, '') from study_sessions),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from grammar_points),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from deck_categories)
  )) $$;

-- ── Ghi 1 lượt ôn + cập nhật lịch SRS, nguyên tử trên server ────────────────
-- Thuật toán y hệt domain/srs.py của bản desktop (SM-2 rút gọn), dùng cùng kiểu số thực
-- double và cùng cách làm tròn (.5 về số chẵn) nên cho đúng kết quả của Python.
--   p_id     : UUID do thiết bị tạo cho lượt ôn này → gửi lại cùng id thì KHÔNG tính lần 2
--   p_at     : thời điểm ôn thật (khi ôn lúc offline, gửi muộn)
--   p_today  : ngày hiện tại theo giờ máy người dùng (server dùng UTC nên không tự biết)
-- Trả về hàng thẻ sau khi cập nhật (hoặc null nếu thẻ không còn).
create or replace function public.log_study(
  p_id uuid, p_card uuid, p_result text,
  p_at timestamptz default now(), p_today date default current_date
) returns public.cards
language plpgsql
set search_path = public
as $$
declare
  c public.cards;
  last_at timestamptz;
  iv int; ez double precision; ne double precision; ni int; ns text;
begin
  if p_result not in ('correct', 'incorrect') then
    raise exception 'p_result phải là correct hoặc incorrect';
  end if;

  if not public.jp_is_active() then raise exception 'Tài khoản đang bị khóa' using errcode = '42501'; end if;
  if p_at > now() then p_at := now(); end if;          -- đồng hồ máy chạy nhanh: không cho lượt ôn "ở tương lai" làm các lượt thật sau đó bị coi là cũ
  select * into c from public.cards where id = p_card for update;   -- khoá hàng: 2 thiết bị xếp hàng lần lượt
  if not found then return null; end if;

  select max(studied_at) into last_at from public.study_sessions where card_id = p_card;

  insert into public.study_sessions (id, card_id, result, studied_at)
  values (p_id, p_card, p_result, p_at)
  on conflict (id) do nothing;
  if not found then return c; end if;                  -- lượt này đã được ghi trước đó (gửi lại)

  if last_at is not null and p_at < last_at then       -- lượt ôn cũ hơn lượt gần nhất: giữ lịch mới
    return c;
  end if;

  iv := coalesce(nullif(c.srs_interval, 0), 1);
  ez := coalesce(nullif(c.srs_ease, 0), 2.5::double precision);

  if p_result = 'correct' then
    ne := least(ez + 0.1::double precision, 2.8::double precision);   -- ease tối đa 2.8
    ni := least(greatest(iv + 1, round(iv * ne)::int), 90);           -- luôn tăng, tối đa 90 ngày
    ns := case when c.status = 'new' then 'learning' else 'known' end;
  else
    ne := greatest(ez - 0.2::double precision, 1.3::double precision);   -- ease tối thiểu 1.3
    ni := 1;
    ns := case when c.status = 'known' then 'learning' else 'new' end;
  end if;

  update public.cards
     set status = ns, srs_interval = ni, srs_ease = ne, srs_due_date = p_today + ni
   where id = p_card
  returning * into c;
  return c;
end $$;

grant execute on function public.log_study(uuid, uuid, text, timestamptz, date) to authenticated;
grant execute on function public.jp_schema_version() to authenticated, anon;
grant execute on function public.jp_sync_sig() to authenticated;
revoke execute on function public.log_study(uuid, uuid, text, timestamptz, date) from public, anon;
revoke execute on function public.jp_sync_sig() from public, anon;

-- ══ PHIÊN BẢN 8: KIỂM TRA DỮ LIỆU Ở SERVER ═══════════════════════════════════════════════════════
-- App đã kiểm tra dữ liệu ở trình duyệt, nhưng ai cũng có thể gọi API trực tiếp → server phải tự kiểm tra lại.
-- Giới hạn ở đây rộng hơn giới hạn của app (để không chặn nhầm dữ liệu hợp lệ), chỉ nhằm chặn dữ liệu phi lý / quá lớn.
-- "not valid" = chỉ áp dụng cho dữ liệu GHI MỚI/SỬA; dữ liệu cũ đang có không bị kiểm tra lại nên không thể làm hỏng việc chạy schema.
do $$
declare r record;
begin
  for r in select * from (values
    ('cards',          'cards_len_chk',    'length(character) between 1 and 200 and length(meaning_vi) <= 800 and coalesce(length(meaning_en),0) <= 800 and coalesce(length(reading_on),0) <= 400 and coalesce(length(reading_kun),0) <= 400 and coalesce(length(reading_kana),0) <= 400 and coalesce(length(reading_hanviet),0) <= 400 and coalesce(length(romaji),0) <= 400 and coalesce(length(example_jp),0) <= 2000 and coalesce(length(example_vi),0) <= 2000 and coalesce(length(source),0) <= 400 and coalesce(length(notes),0) <= 4000'),
    ('cards',          'cards_num_chk',    'srs_interval between 0 and 3650 and srs_ease between 1 and 5 and (stroke_count is null or stroke_count between 1 and 100) and (jlpt_level is null or jlpt_level in (''N5'',''N4'',''N3'',''N2'',''N1''))'),
    ('decks',          'decks_len_chk',    'length(name) between 1 and 200 and coalesce(length(description),0) <= 1000 and coalesce(length(icon),0) <= 16 and coalesce(length(color),0) <= 32'),
    ('deck_categories','cats_len_chk',     'length(name) between 1 and 200 and coalesce(length(icon),0) <= 16'),
    ('radicals',       'radicals_len_chk', 'length(character) between 1 and 16 and coalesce(length(name),0) <= 200 and coalesce(length(color),0) <= 32'),
    ('user_decompositions','decomp_len_chk','length(character) between 1 and 16 and length(parts) <= 400'),
    ('grammar_points', 'grammar_len_chk',  'length(meaning_vi) <= 600 and coalesce(length(structure),0) <= 600 and coalesce(length(explanation),0) <= 6000 and coalesce(length(examples),0) <= 8000')
  ) as t(tbl, cname, expr)
  loop
    execute format('alter table public.%I drop constraint if exists %I', r.tbl, r.cname);
    execute format('alter table public.%I add constraint %I check (%s) not valid', r.tbl, r.cname, r.expr);
  end loop;
end $$;

-- ══ PHIÊN BẢN 9: TRẠNG THÁI THẸ TÍNH THEO SỐ LẦN HỌC ═══════════════════════════════════════════════
-- study_count = điểm học của thẻ: trả lời đúng +1, trả lời sai −1 (không xuống dưới 0).
-- Chưa học = 0 · Đang học = 1–19 · Đã nhớ = từ 20 trở lên.
-- Cột status do server tự tính từ study_count (trigger), nên không thiết bị nào đặt sai được.
alter table public.cards add column if not exists study_count integer not null default 0;

create or replace function public.jp_status_of(n integer) returns text
language sql immutable as $$ select case when coalesce(n, 0) <= 0 then 'new' when n < 20 then 'learning' else 'known' end $$;

create or replace function public.jp_cards_status() returns trigger
language plpgsql set search_path = public as $$
begin
  new.study_count := greatest(coalesce(new.study_count, 0), 0);
  new.status := public.jp_status_of(new.study_count);
  return new;
end $$;
drop trigger if exists cards_status on public.cards;
create trigger cards_status before insert or update on public.cards
  for each row execute function public.jp_cards_status();

-- Tính lại điểm học từ lịch sử ôn đã có (phát lại theo thời gian, đúng +1 / sai −1, không xuống dưới 0). Chạy lại an toàn.
do $$
declare r record; n int; cur uuid := null;
begin
  update public.cards set study_count = 0 where study_count <> 0 and not exists (select 1 from public.study_sessions s where s.card_id = cards.id);
  for r in select card_id, result from public.study_sessions order by card_id, studied_at, id loop
    if cur is distinct from r.card_id then
      if cur is not null then update public.cards set study_count = n where id = cur and study_count <> n; end if;
      cur := r.card_id; n := 0;
    end if;
    n := case when r.result = 'correct' then n + 1 else greatest(0, n - 1) end;
  end loop;
  if cur is not null then update public.cards set study_count = n where id = cur and study_count <> n; end if;
end $$;
update public.cards set study_count = study_count where status is distinct from public.jp_status_of(study_count);

create or replace function public.log_study(
  p_id uuid, p_card uuid, p_result text,
  p_at timestamptz default now(), p_today date default current_date
) returns public.cards
language plpgsql
set search_path = public
as $$
declare
  c public.cards;
  last_at timestamptz;
  iv int; ez double precision; ne double precision; ni int;
begin
  if p_result not in ('correct', 'incorrect') then
    raise exception 'p_result phải là correct hoặc incorrect';
  end if;
  if not public.jp_is_active() then raise exception 'Tài khoản đang bị khóa' using errcode = '42501'; end if;
  if p_at > now() then p_at := now(); end if;
  select * into c from public.cards where id = p_card for update;
  if not found then return null; end if;

  select max(studied_at) into last_at from public.study_sessions where card_id = p_card;

  insert into public.study_sessions (id, card_id, result, studied_at)
  values (p_id, p_card, p_result, p_at)
  on conflict (id) do nothing;
  if not found then return c; end if;                  -- lượt này đã được ghi trước đó (gửi lại)

  if last_at is not null and p_at < last_at then       -- lượt ôn cũ hơn lượt gần nhất: vẫn tính điểm học, giữ lịch mới
    update public.cards set study_count = case when p_result = 'correct' then study_count + 1 else greatest(0, study_count - 1) end where id = p_card returning * into c;
    return c;
  end if;

  iv := coalesce(nullif(c.srs_interval, 0), 1);
  ez := coalesce(nullif(c.srs_ease, 0), 2.5::double precision);
  if p_result = 'correct' then
    ne := least(ez + 0.1::double precision, 2.8::double precision);
    ni := least(greatest(iv + 1, round(iv * ne)::int), 90);
  else
    ne := greatest(ez - 0.2::double precision, 1.3::double precision);
    ni := 1;
  end if;

  update public.cards
     set study_count = case when p_result = 'correct' then study_count + 1 else greatest(0, study_count - 1) end, srs_interval = ni, srs_ease = ne, srs_due_date = p_today + ni
   where id = p_card
  returning * into c;                                  -- trigger tự đặt status theo study_count
  return c;
end $$;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 9 $$;

-- ══ PHIÊN BẢN 10: BẢNG CHIA ĐỘNG TỪ ══════════════════════════════════════════════════════════════
-- conj_forms : các cột của bảng (thể て, thể ない…), có thể thêm / sửa / xóa / ẩn / đổi thứ tự. kind = loại thể chuẩn (để tự điền), null = cột tự đặt
-- conj_verbs : mỗi hàng là 1 động từ ở thể ます (cột đầu), grp = nhóm 1 / 2 / 3
-- conj_cells : nội dung từng ô (động từ × thể)
create table if not exists public.conj_forms (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name        text not null check (length(name) between 1 and 60),
  kind        text,
  hidden      boolean not null default false,
  sort_order  integer not null default 0,
  version     bigint not null default 1,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists conj_forms_user on public.conj_forms (user_id);

create table if not exists public.conj_verbs (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  masu        text not null check (length(masu) between 1 and 100),
  meaning_vi  text,
  grp         smallint check (grp is null or grp in (1, 2, 3)),
  sort_order  integer not null default 0,
  version     bigint not null default 1,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists conj_verbs_user on public.conj_verbs (user_id);

create table if not exists public.conj_cells (
  verb_id     uuid not null references public.conj_verbs(id) on delete cascade,
  form_id     uuid not null references public.conj_forms(id) on delete cascade,
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  value       text not null check (length(value) between 1 and 200),
  updated_at  timestamptz not null default now(),
  primary key (verb_id, form_id)
);
create index if not exists conj_cells_user on public.conj_cells (user_id);

do $$
declare t text;
begin
  foreach t in array array['conj_forms','conj_verbs']
  loop
    execute format('drop trigger if exists trg_touch on public.%I', t);
    execute format('create trigger trg_touch before insert or update on public.%I for each row execute function public.touch_versioned()', t);
  end loop;
  execute 'drop trigger if exists trg_touch on public.conj_cells';
  execute 'create trigger trg_touch before insert or update on public.conj_cells for each row execute function public.touch_updated_at()';
  foreach t in array array['conj_forms','conj_verbs','conj_cells']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "own rows" on public.%I', t);
    execute format('create policy "own rows" on public.%I for all to authenticated
                    using (user_id = auth.uid() and public.jp_is_active())
                    with check (user_id = auth.uid() and public.jp_is_active())', t);
  end loop;
end $$;
grant select, insert, update, delete on public.conj_forms, public.conj_verbs, public.conj_cells to authenticated;

-- Chữ ký đồng bộ: thêm 3 bảng mới
create or replace function public.jp_sync_sig() returns text
language sql stable set search_path = public as $$
  select md5(concat_ws('|',
    (select count(*)::text || coalesce(max(updated_at)::text, '') from cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from decks),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radicals),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from deck_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radical_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from user_decompositions),
    (select count(*)::text || coalesce(max(studied_at)::text, '') from study_sessions),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from grammar_points),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_forms),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_verbs),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_cells),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from deck_categories)
  )) $$;
revoke execute on function public.jp_sync_sig() from public, anon;
grant execute on function public.jp_sync_sig() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 10 $$;

-- ══ PHIÊN BẢN 11: BẢN DỊCH (đoạn văn tiếng Nhật + nghĩa tiếng Việt do bạn ghi) ═══════════════════════
create table if not exists public.translations (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title       text,
  jp          text not null check (length(jp) between 1 and 30000),     -- văn bản tiếng Nhật (1 câu … cả bài dài)
  vi          text check (vi is null or length(vi) <= 40000),           -- bản dịch tiếng Việt
  note        text check (note is null or length(note) <= 3000),
  jlpt_level  text check (jlpt_level is null or jlpt_level in ('N5','N4','N3','N2','N1')),
  version     bigint not null default 1,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists translations_user on public.translations (user_id, created_at desc);
drop trigger if exists trg_touch on public.translations;
create trigger trg_touch before insert or update on public.translations for each row execute function public.touch_versioned();
alter table public.translations enable row level security;
drop policy if exists "own rows" on public.translations;
create policy "own rows" on public.translations for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active()) with check (user_id = auth.uid() and public.jp_is_active());
grant select, insert, update, delete on public.translations to authenticated;

create or replace function public.jp_sync_sig() returns text
language sql stable set search_path = public as $$
  select md5(concat_ws('|',
    (select count(*)::text || coalesce(max(updated_at)::text, '') from cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from decks),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radicals),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from deck_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radical_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from user_decompositions),
    (select count(*)::text || coalesce(max(studied_at)::text, '') from study_sessions),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from grammar_points),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_forms),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_verbs),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_cells),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from translations),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from deck_categories)
  )) $$;
revoke execute on function public.jp_sync_sig() from public, anon;
grant execute on function public.jp_sync_sig() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 11 $$;

-- ══ PHIÊN BẢN 12: CỘT TỪ VỰNG BÊN PHẢI CỦA BẢN DỊCH ═══════════════════════════════════════════════════
-- glossary: mỗi dòng "từ = nghĩa" (như cột từ vựng bên cạnh bài đọc)
alter table public.translations add column if not exists glossary text;
alter table public.translations drop constraint if exists translations_glossary_chk;
alter table public.translations add constraint translations_glossary_chk check (glossary is null or length(glossary) <= 20000) not valid;
create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 12 $$;

-- ══ PHIÊN BẢN 13: KHO THẺ ═══════════════════════════════════════════════════════════════════════════════
-- Kho: nơi cất thẻ tạm thời. Thẻ có vault_id khác rỗng bị ẨN khỏi mọi nơi (danh sách, bộ thẻ, ôn tập, thống kê)
-- nhưng giữ nguyên bộ thẻ + tiến độ SRS; đưa ra khỏi kho (vault_id = null) là về lại như cũ.
create table if not exists public.vaults (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name        text not null check (length(btrim(name)) between 1 and 60),
  icon        text check (icon is null or length(icon) <= 16),
  sort_order  integer not null default 0,
  version     bigint not null default 1,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create unique index if not exists vaults_user_name on public.vaults (user_id, lower(btrim(name)));
drop trigger if exists trg_touch on public.vaults;
create trigger trg_touch before insert or update on public.vaults for each row execute function public.touch_versioned();
alter table public.vaults enable row level security;
drop policy if exists "own rows" on public.vaults;
create policy "own rows" on public.vaults for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active()) with check (user_id = auth.uid() and public.jp_is_active());
grant select, insert, update, delete on public.vaults to authenticated;

-- Xóa kho → thẻ tự ra khỏi kho (app cũng tự đưa ra trước khi xóa)
alter table public.cards add column if not exists vault_id uuid references public.vaults(id) on delete set null;
create index if not exists cards_vault on public.cards (vault_id) where vault_id is not null;

create or replace function public.jp_sync_sig() returns text
language sql stable set search_path = public as $$
  select md5(concat_ws('|',
    (select count(*)::text || coalesce(max(updated_at)::text, '') from cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from decks),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radicals),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from deck_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radical_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from user_decompositions),
    (select count(*)::text || coalesce(max(studied_at)::text, '') from study_sessions),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from grammar_points),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_forms),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_verbs),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_cells),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from translations),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from vaults),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from deck_categories)
  )) $$;
revoke execute on function public.jp_sync_sig() from public, anon;
grant execute on function public.jp_sync_sig() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 13 $$;

-- ============================================================================
-- PHIÊN BẢN 14 — Cất CẢ BỘ THẺ vào kho: bộ thẻ biến khỏi danh mục / tab Bộ thẻ, nằm trong tab Kho
-- (các thẻ của bộ cũng được cất cùng kho). Đưa bộ thẻ ra khỏi kho → bộ thẻ và thẻ quay lại như cũ.
-- ============================================================================
alter table public.decks add column if not exists vault_id uuid references public.vaults(id) on delete set null;
create index if not exists decks_vault on public.decks (vault_id) where vault_id is not null;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 14 $$;

-- ============================================================================
-- PHIÊN BẢN 15 — Thẻ đặc biệt "tên riêng" + một từ có nhiều nghĩa / từ loại
--   name_kind : NULL = thẻ thường; 'surname' họ · 'given' tên · 'place' địa danh · 'org' tổ chức / thương hiệu / khác
--   senses    : chuỗi JSON các nghĩa PHỤ [{"pos":"noun","reading":"がく","meaning":"học vấn"}, …].
--               Nghĩa chính vẫn nằm ở pos / reading_kana / meaning_vi như cũ (mọi chức năng cũ không đổi).
-- ============================================================================
alter table public.cards add column if not exists name_kind text;
alter table public.cards drop constraint if exists cards_name_kind_check;
alter table public.cards add constraint cards_name_kind_check
  check (name_kind is null or name_kind in ('surname', 'given', 'place', 'org'));
alter table public.cards add column if not exists senses text;
create index if not exists cards_name_kind on public.cards (user_id, name_kind) where name_kind is not null;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 15 $$;

-- ============================================================================
-- PHIÊN BẢN 16 — Nhóm "từ riêng" tự tạo (tên + màu + các trường riêng)
--   card_groups : mỗi hàng là 1 nhóm. builtin = 'surname'|'given'|'place'|'org' → hàng ghi đè tên/màu/trường của nhóm có sẵn;
--                 builtin NULL → nhóm tự tạo (cards.name_kind = id của nhóm, dạng chuỗi).
--   fields      : chuỗi JSON [{"k":"f1a2b3","label":"Hán tự"}, …] (tối đa 6) — các trường riêng khi tạo thẻ của nhóm.
--   cards.extra : chuỗi JSON {"f1a2b3":"giá trị"} lưu giá trị các trường riêng.
-- ============================================================================
create table if not exists public.card_groups (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name        text not null check (length(btrim(name)) between 1 and 40),
  color       text not null default '#8E7CC3' check (color ~ '^#[0-9a-fA-F]{6}$'),
  builtin     text check (builtin is null or builtin in ('surname', 'given', 'place', 'org')),
  fields      text not null default '[]',
  sort_order  integer not null default 0,
  version     bigint not null default 1,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create unique index if not exists card_groups_user_name on public.card_groups (user_id, lower(btrim(name)));
create unique index if not exists card_groups_user_builtin on public.card_groups (user_id, builtin) where builtin is not null;
drop trigger if exists trg_touch on public.card_groups;
create trigger trg_touch before insert or update on public.card_groups for each row execute function public.touch_versioned();
alter table public.card_groups enable row level security;
drop policy if exists "own rows" on public.card_groups;
create policy "own rows" on public.card_groups for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active()) with check (user_id = auth.uid() and public.jp_is_active());
grant select, insert, update, delete on public.card_groups to authenticated;

alter table public.cards drop constraint if exists cards_name_kind_check;
alter table public.cards add constraint cards_name_kind_check check (name_kind is null or length(name_kind) <= 40);
alter table public.cards add column if not exists extra text;
-- Nhóm có sẵn đã xóa: hàng ghi đè hidden = true (tên đổi thành ~khoá để không chặn việc đặt trùng tên)
alter table public.card_groups add column if not exists hidden boolean not null default false;

create or replace function public.jp_sync_sig() returns text
language sql stable set search_path = public as $$
  select md5(concat_ws('|',
    (select count(*)::text || coalesce(max(updated_at)::text, '') from cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from decks),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radicals),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from deck_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radical_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from user_decompositions),
    (select count(*)::text || coalesce(max(studied_at)::text, '') from study_sessions),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from grammar_points),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_forms),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_verbs),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_cells),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from translations),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from vaults),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from card_groups),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from deck_categories)
  )) $$;
revoke execute on function public.jp_sync_sig() from public, anon;
grant execute on function public.jp_sync_sig() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 16 $$;

-- ============================================================================
-- PHIÊN BẢN 17 — Chế độ cộng đồng: người dùng tự đăng bộ thẻ của mình cho mọi người dùng đã đăng nhập
--   Dùng lại bảng starter_decks / starter_cards (kind = 'community'). Đăng = CHỤP LẠI nội dung (không lộ thẻ riêng,
--   ghi chú, nguồn, tiến độ ôn, thẻ trong kho). Người khác chỉ xem và "Thêm" thành BẢN SAO độc lập vào tài khoản họ.
--   Người đăng gỡ / đăng lại được; báo cáo: ≥ 3 người báo → tự ẩn chờ quản trị viên xem; admin ẩn / xóa được.
-- ============================================================================
alter table public.starter_decks add column if not exists kind text not null default 'official';
alter table public.starter_decks drop constraint if exists starter_decks_kind_check;
alter table public.starter_decks add constraint starter_decks_kind_check check (kind in ('official', 'community'));
alter table public.starter_decks add column if not exists owner_name text;
alter table public.starter_decks add column if not exists category_name text;
alter table public.starter_decks add column if not exists category_icon text;
alter table public.starter_decks add column if not exists source_deck uuid;
alter table public.starter_decks add column if not exists updated_at timestamptz not null default now();
create unique index if not exists starter_decks_community_src on public.starter_decks (created_by, source_deck)
  where kind = 'community' and source_deck is not null;

-- Người đăng vẫn thấy bộ của mình kể cả khi bị ẩn
drop policy if exists "read starters" on public.starter_decks;
create policy "read starters" on public.starter_decks for select to authenticated
  using (jp_is_active() and (published or jp_is_admin() or created_by = auth.uid()));
drop policy if exists "read starter cards" on public.starter_cards;
create policy "read starter cards" on public.starter_cards for select to authenticated
  using (jp_is_active() and exists (select 1 from starter_decks d where d.id = deck_id
         and (d.published or jp_is_admin() or d.created_by = auth.uid())));

create table if not exists public.starter_reports (
  id         uuid primary key default gen_random_uuid(),
  starter_id uuid not null references public.starter_decks(id) on delete cascade,
  reporter   uuid not null default auth.uid() references auth.users(id) on delete cascade,
  reason     text not null check (length(btrim(reason)) between 1 and 300),
  created_at timestamptz not null default now(),
  unique (starter_id, reporter)
);
alter table public.starter_reports enable row level security;
drop policy if exists "admin read reports" on public.starter_reports;
create policy "admin read reports" on public.starter_reports for select to authenticated using (jp_is_admin());
-- Ghi: chỉ qua report_starter()

-- Xóa tài khoản → xóa luôn các bộ cộng đồng của người đó
create or replace function public.jp_drop_community_decks() returns trigger
language plpgsql security definer set search_path = public as $$
begin delete from starter_decks where kind = 'community' and created_by = old.id; return old; end $$;
drop trigger if exists trg_drop_community on auth.users;
create trigger trg_drop_community before delete on auth.users for each row execute function public.jp_drop_community_decks();

-- Số thẻ của từng bộ mẫu / cộng đồng (tính ở máy chủ, tuân theo RLS)
create or replace function public.starter_counts() returns table (deck_id uuid, n bigint)
language sql stable set search_path = public as $$ select deck_id, count(*) from starter_cards group by deck_id $$;

-- Đăng (hoặc đăng lại = thay nội dung) bộ thẻ CỦA MÌNH lên cộng đồng
create or replace function public.publish_community_deck(p_deck uuid, p_title text default null, p_description text default null,
                                                         p_display_name text default null, p_level text default null) returns uuid
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); d decks; sid uuid; n int; ttl text; dsc text; who text; others int;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  select * into d from decks where id = p_deck and user_id = me and deleted_at is null;
  if not found then raise exception 'Không tìm thấy bộ thẻ của bạn (hãy đồng bộ rồi thử lại)'; end if;
  select count(*) into n from deck_cards dc join cards c on c.id = dc.card_id
   where dc.deck_id = p_deck and dc.deleted_at is null and c.deleted_at is null and c.user_id = me and c.vault_id is null;
  if n < 1 then raise exception 'Bộ thẻ chưa có thẻ nào để đăng (thẻ trong kho riêng không được đăng)'; end if;
  if n > 2000 then raise exception 'Bộ thẻ quá lớn (tối đa 2000 thẻ) — hãy chia nhỏ'; end if;
  ttl := left(coalesce(nullif(btrim(p_title), ''), d.name), 80);
  dsc := left(nullif(btrim(coalesce(p_description, d.description, '')), ''), 300);
  who := left(coalesce(nullif(btrim(p_display_name), ''), (select split_part(email, '@', 1) from auth.users where id = me), 'Ẩn danh'), 40);
  select id into sid from starter_decks where kind = 'community' and created_by = me and source_deck = p_deck;
  select count(*) into others from starter_decks where kind = 'community' and created_by = me and source_deck is distinct from p_deck;
  if sid is null and others >= 30 then raise exception 'Mỗi người đăng tối đa 30 bộ — hãy gỡ bớt bộ cũ'; end if;
  if sid is not null then
    update starter_decks set name = ttl, description = dsc, icon = d.icon, color = d.color, level = nullif(p_level, ''),
           owner_name = who, updated_at = now() where id = sid;
    delete from starter_cards where deck_id = sid;
  else
    insert into starter_decks (name, description, icon, color, level, kind, owner_name, source_deck, created_by, published)
    values (ttl, dsc, d.icon, d.color, nullif(p_level, ''), 'community', who, p_deck, me, true) returning id into sid;
  end if;
  insert into starter_cards (deck_id, type, character, reading_on, reading_kun, reading_kana, reading_hanviet, romaji,
                             meaning_vi, meaning_en, example_jp, example_vi, stroke_count, jlpt_level, pos, sort_order)
  select sid, c.type, c.character, c.reading_on, c.reading_kun, c.reading_kana, c.reading_hanviet, c.romaji,
         c.meaning_vi, c.meaning_en, c.example_jp, c.example_vi, c.stroke_count, c.jlpt_level, c.pos,
         row_number() over (order by dc.added_at, c.created_at)
  from deck_cards dc join cards c on c.id = dc.card_id
  where dc.deck_id = p_deck and dc.deleted_at is null and c.deleted_at is null and c.user_id = me and c.vault_id is null;
  update starter_decks set category_name = (select name from deck_categories where id = d.category_id and user_id = me),
         category_icon = (select icon from deck_categories where id = d.category_id and user_id = me) where id = sid;
  return sid;
end $$;

-- Đăng cả danh mục: mọi bộ thẻ (có thẻ) trong danh mục thành các bộ cộng đồng; người thêm sẽ có lại danh mục đó
create or replace function public.publish_community_category(p_category uuid, p_display_name text default null, p_level text default null) returns integer
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); d record; n int := 0;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not exists (select 1 from deck_categories where id = p_category and user_id = me) then
    raise exception 'Không tìm thấy danh mục của bạn (hãy đồng bộ rồi thử lại)'; end if;
  for d in select dk.id from decks dk where dk.user_id = me and dk.category_id = p_category and dk.deleted_at is null and dk.vault_id is null
           and exists (select 1 from deck_cards dc join cards c on c.id = dc.card_id
                        where dc.deck_id = dk.id and dc.deleted_at is null and c.deleted_at is null and c.vault_id is null)
           order by dk.created_at loop
    perform publish_community_deck(d.id, null, null, p_display_name, p_level);
    n := n + 1;
  end loop;
  if n = 0 then raise exception 'Danh mục chưa có bộ thẻ nào có thẻ để đăng'; end if;
  return n;
end $$;

-- Thêm cả danh mục của một người đăng: nhập mọi bộ cộng đồng đang hiện cùng (người đăng, tên danh mục)
create or replace function public.import_starter_category(p_owner uuid, p_category text) returns json
language plpgsql security definer set search_path = public as $$
declare s record; r json; n int := 0; a int := 0; l int := 0;
begin
  if auth.uid() is null then raise exception 'Chưa đăng nhập'; end if;
  for s in select id from starter_decks where kind = 'community' and published and created_by = p_owner and category_name = p_category order by created_at loop
    r := import_starter_deck(s.id); n := n + 1; a := a + (r->>'added')::int; l := l + (r->>'linked')::int;
  end loop;
  if n = 0 then raise exception 'Không tìm thấy danh mục này'; end if;
  return json_build_object('decks', n, 'added', a, 'linked', l);
end $$;

-- Đăng một nhóm thẻ được chọn (không cần bộ thẻ): tạo bộ cộng đồng mới từ các thẻ đã chọn
create or replace function public.publish_community_cards(p_cards uuid[], p_title text, p_description text default null,
                                                          p_display_name text default null, p_level text default null) returns uuid
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); sid uuid; n int; ttl text; dsc text; who text; others int;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  ttl := left(nullif(btrim(coalesce(p_title, '')), ''), 80);
  if ttl is null then raise exception 'Hãy đặt tiêu đề cho bộ thẻ'; end if;
  select count(*) into n from cards c where c.id = any(p_cards) and c.user_id = me and c.deleted_at is null and c.vault_id is null;
  if n < 1 then raise exception 'Chưa chọn thẻ nào đăng được (hãy đồng bộ; thẻ trong kho riêng không được đăng)'; end if;
  if n > 2000 then raise exception 'Tối đa 2000 thẻ mỗi bộ'; end if;
  select count(*) into others from starter_decks where kind = 'community' and created_by = me;
  if others >= 30 then raise exception 'Mỗi người đăng tối đa 30 bộ — hãy gỡ bớt bộ cũ'; end if;
  dsc := left(nullif(btrim(coalesce(p_description, '')), ''), 300);
  who := left(coalesce(nullif(btrim(p_display_name), ''), (select split_part(email, '@', 1) from auth.users where id = me), 'Ẩn danh'), 40);
  insert into starter_decks (name, description, icon, color, level, kind, owner_name, source_deck, created_by, published)
  values (ttl, dsc, '🗂', '#4A90D9', nullif(p_level, ''), 'community', who, null, me, true) returning id into sid;
  insert into starter_cards (deck_id, type, character, reading_on, reading_kun, reading_kana, reading_hanviet, romaji,
                             meaning_vi, meaning_en, example_jp, example_vi, stroke_count, jlpt_level, pos, sort_order)
  select sid, c.type, c.character, c.reading_on, c.reading_kun, c.reading_kana, c.reading_hanviet, c.romaji,
         c.meaning_vi, c.meaning_en, c.example_jp, c.example_vi, c.stroke_count, c.jlpt_level, c.pos,
         row_number() over (order by c.created_at)
  from cards c where c.id = any(p_cards) and c.user_id = me and c.deleted_at is null and c.vault_id is null;
  return sid;
end $$;

-- Gỡ bộ cộng đồng (người đăng, hoặc admin)
create or replace function public.unpublish_community_deck(p_id uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'Chưa đăng nhập'; end if;
  delete from starter_decks where id = p_id and kind = 'community' and (created_by = auth.uid() or jp_is_admin());
  if not found then raise exception 'Không tìm thấy bộ thẻ hoặc bạn không có quyền gỡ'; end if;
end $$;

-- Báo cáo bộ cộng đồng; đủ 3 người báo → tự ẩn chờ admin xem
create or replace function public.report_starter(p_id uuid, p_reason text) returns void
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); n int;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  if coalesce(btrim(p_reason), '') = '' then raise exception 'Hãy nhập lý do báo cáo'; end if;
  if not exists (select 1 from starter_decks where id = p_id and kind = 'community' and published and created_by is distinct from me) then
    raise exception 'Không báo cáo được bộ thẻ này'; end if;
  insert into starter_reports (starter_id, reason) values (p_id, left(btrim(p_reason), 300))
    on conflict (starter_id, reporter) do update set reason = excluded.reason, created_at = now();
  select count(*) into n from starter_reports where starter_id = p_id;
  if n >= 3 then update starter_decks set published = false where id = p_id; end if;
end $$;

create or replace function public.admin_starter_reports() returns table (starter_id uuid, n bigint, reasons text[])
language plpgsql stable security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  return query select r.starter_id, count(*), array_agg(r.reason order by r.created_at desc) from starter_reports r group by r.starter_id;
end $$;

revoke execute on function public.publish_community_category(uuid, text, text), public.import_starter_category(uuid, text), public.publish_community_cards(uuid[], text, text, text, text), public.publish_community_deck(uuid, text, text, text, text), public.unpublish_community_deck(uuid),
  public.report_starter(uuid, text), public.admin_starter_reports(), public.starter_counts() from public, anon;
grant execute on function public.publish_community_category(uuid, text, text), public.import_starter_category(uuid, text), public.publish_community_cards(uuid[], text, text, text, text), public.publish_community_deck(uuid, text, text, text, text), public.unpublish_community_deck(uuid),
  public.report_starter(uuid, text), public.admin_starter_reports(), public.starter_counts() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 17 $$;

-- ============================================================================
-- PHIÊN BẢN 18 — Đóng góp vào bộ thẻ cộng đồng: người khác ĐỀ XUẤT thêm / sửa thẻ, chủ bộ duyệt
-- Chấp nhận → cập nhật bộ cộng đồng VÀ bộ thẻ gốc của chủ bộ (để lần đăng lại sau không làm mất đóng góp).
-- Không ai sửa trực tiếp bộ của người khác: mọi thay đổi đi qua hàm suggest_starter_card / decide_suggestion.
-- ============================================================================
create table if not exists public.starter_suggestions (
  id               uuid primary key default gen_random_uuid(),
  starter_id       uuid not null references public.starter_decks(id) on delete cascade,
  author           uuid not null references auth.users(id) on delete cascade,
  author_name      text,
  kind             text not null check (kind in ('add','edit')),
  target_type      text,           -- chỉ khi sửa: thẻ gốc xác định bằng (loại + chữ) vì id thẻ đổi mỗi lần đăng lại
  target_character text,
  type             text not null check (type in ('kanji','hiragana','katakana','vocab')),
  character        text not null,
  reading_on text, reading_kun text, reading_kana text, reading_hanviet text, romaji text,
  meaning_vi       text not null,
  meaning_en text, example_jp text, example_vi text,
  stroke_count integer, jlpt_level text, pos text,
  note             text,
  status           text not null default 'pending' check (status in ('pending','accepted','rejected','withdrawn')),
  created_at       timestamptz not null default now(),
  decided_at       timestamptz
);
create index if not exists starter_sug_deck on public.starter_suggestions (starter_id, status);
create index if not exists starter_sug_author on public.starter_suggestions (author, status);
alter table public.starter_suggestions enable row level security;
drop policy if exists "read suggestions" on public.starter_suggestions;
create policy "read suggestions" on public.starter_suggestions for select to authenticated
  using (jp_is_active() and (author = auth.uid()
         or exists (select 1 from starter_decks d where d.id = starter_id and d.created_by = auth.uid())));
-- Ghi: chỉ qua suggest_starter_card / withdraw_suggestion / decide_suggestion

create or replace function public.suggest_starter_card(p_starter uuid, p_card jsonb, p_target_type text default null,
                                                       p_target_character text default null, p_note text default null,
                                                       p_display_name text default null) returns uuid
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); sd starter_decks; k text; ch text; mv text; sid uuid; who text; jl text; sc int; ty text;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  select * into sd from starter_decks where id = p_starter and kind = 'community' and published;
  if not found then raise exception 'Không tìm thấy bộ cộng đồng này'; end if;
  if sd.created_by = me then raise exception 'Đây là bộ của bạn — hãy sửa trực tiếp rồi đăng lại'; end if;
  ty := p_card->>'type'; ch := btrim(coalesce(p_card->>'character', '')); mv := btrim(coalesce(p_card->>'meaning_vi', ''));
  if ty is null or ty not in ('kanji','hiragana','katakana','vocab') then raise exception 'Loại thẻ không hợp lệ'; end if;
  if ch = '' or length(ch) > 200 then raise exception 'Chữ/từ phải từ 1 đến 200 ký tự'; end if;
  if mv = '' or length(mv) > 600 then raise exception 'Nghĩa tiếng Việt bắt buộc (tối đa 600 ký tự)'; end if;
  foreach k in array array['reading_on','reading_kun','reading_kana','reading_hanviet','romaji','meaning_en','pos'] loop
    if length(coalesce(p_card->>k, '')) > 300 then raise exception 'Trường % quá dài (tối đa 300 ký tự)', k; end if;
  end loop;
  if length(coalesce(p_card->>'example_jp', '')) > 600 or length(coalesce(p_card->>'example_vi', '')) > 600 then raise exception 'Ví dụ quá dài (tối đa 600 ký tự)'; end if;
  jl := nullif(btrim(coalesce(p_card->>'jlpt_level', '')), '');
  if jl is not null and jl not in ('N5','N4','N3','N2','N1') then raise exception 'JLPT không hợp lệ'; end if;
  begin sc := nullif(p_card->>'stroke_count', '')::int; exception when others then raise exception 'Số nét không hợp lệ'; end;
  if sc is not null and (sc < 0 or sc > 60) then raise exception 'Số nét không hợp lệ'; end if;
  if p_target_type is null then
    if exists (select 1 from starter_cards where deck_id = p_starter and type = ty and character = ch) then
      raise exception 'Thẻ này đã có trong bộ — hãy đề xuất sửa thẻ đó'; end if;
  else
    if not exists (select 1 from starter_cards where deck_id = p_starter and type = p_target_type and character = p_target_character) then
      raise exception 'Thẻ gốc không còn trong bộ (chủ bộ có thể đã cập nhật) — hãy tải lại'; end if;
  end if;
  if (select count(*) from starter_suggestions where author = me and starter_id = p_starter and status = 'pending') >= 10 then
    raise exception 'Bạn đang có 10 đề xuất chờ duyệt ở bộ này — hãy đợi chủ bộ xử lý'; end if;
  if (select count(*) from starter_suggestions where author = me and status = 'pending') >= 50 then
    raise exception 'Bạn đang có quá nhiều đề xuất chờ duyệt'; end if;
  if (select count(*) from starter_suggestions where starter_id = p_starter and status = 'pending') >= 200 then
    raise exception 'Bộ này đang có quá nhiều đề xuất chờ duyệt'; end if;
  who := left(coalesce(nullif(btrim(p_display_name), ''), (select split_part(email, '@', 1) from auth.users where id = me), 'Ẩn danh'), 40);
  insert into starter_suggestions (starter_id, author, author_name, kind, target_type, target_character, type, character,
      reading_on, reading_kun, reading_kana, reading_hanviet, romaji, meaning_vi, meaning_en, example_jp, example_vi,
      stroke_count, jlpt_level, pos, note)
  values (p_starter, me, who, case when p_target_type is null then 'add' else 'edit' end, p_target_type, p_target_character, ty, ch,
      nullif(btrim(p_card->>'reading_on'), ''), nullif(btrim(p_card->>'reading_kun'), ''), nullif(btrim(p_card->>'reading_kana'), ''),
      nullif(btrim(p_card->>'reading_hanviet'), ''), nullif(btrim(p_card->>'romaji'), ''), mv, nullif(btrim(p_card->>'meaning_en'), ''),
      nullif(btrim(p_card->>'example_jp'), ''), nullif(btrim(p_card->>'example_vi'), ''), sc, jl, nullif(btrim(p_card->>'pos'), ''),
      left(nullif(btrim(coalesce(p_note, '')), ''), 300))
  returning id into sid;
  return sid;
end $$;

create or replace function public.withdraw_suggestion(p_id uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  update starter_suggestions set status = 'withdrawn', decided_at = now() where id = p_id and author = auth.uid() and status = 'pending';
  if not found then raise exception 'Không có đề xuất đang chờ để rút'; end if;
end $$;

-- Chủ bộ chấp nhận / từ chối. Chấp nhận: cập nhật bộ cộng đồng và bộ thẻ gốc (source_deck) của chủ bộ.
create or replace function public.decide_suggestion(p_id uuid, p_accept boolean) returns json
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); sg starter_suggestions; sd starter_decks; oc starter_cards; cid uuid; local_ok boolean := false;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  select * into sg from starter_suggestions where id = p_id for update;
  if not found or sg.status <> 'pending' then raise exception 'Đề xuất không còn chờ duyệt'; end if;
  select * into sd from starter_decks where id = sg.starter_id;
  if not found or sd.created_by <> me then raise exception 'Chỉ chủ bộ mới duyệt được đề xuất'; end if;
  if not p_accept then
    update starter_suggestions set status = 'rejected', decided_at = now() where id = p_id;
    return json_build_object('status', 'rejected', 'local', false);
  end if;
  if sg.kind = 'add' then
    if (select count(*) from starter_cards where deck_id = sd.id) >= 2000 then raise exception 'Bộ đã đủ 2000 thẻ'; end if;
    if exists (select 1 from starter_cards where deck_id = sd.id and type = sg.type and character = sg.character) then
      raise exception 'Thẻ này đã có trong bộ'; end if;
    insert into starter_cards (deck_id, type, character, reading_on, reading_kun, reading_kana, reading_hanviet, romaji,
                               meaning_vi, meaning_en, example_jp, example_vi, stroke_count, jlpt_level, pos, sort_order)
    values (sd.id, sg.type, sg.character, sg.reading_on, sg.reading_kun, sg.reading_kana, sg.reading_hanviet, sg.romaji,
            sg.meaning_vi, sg.meaning_en, sg.example_jp, sg.example_vi, sg.stroke_count, sg.jlpt_level, sg.pos,
            coalesce((select max(sort_order) + 1 from starter_cards where deck_id = sd.id), 0));
    if sd.source_deck is not null and exists (select 1 from decks where id = sd.source_deck and user_id = me and deleted_at is null) then
      select id into cid from cards where user_id = me and type = sg.type and character = sg.character and deleted_at is null limit 1;
      if cid is null then
        insert into cards (user_id, type, character, reading_on, reading_kun, reading_kana, reading_hanviet, romaji,
                           meaning_vi, meaning_en, example_jp, example_vi, stroke_count, jlpt_level, pos)
        values (me, sg.type, sg.character, sg.reading_on, sg.reading_kun, sg.reading_kana, sg.reading_hanviet, sg.romaji,
                sg.meaning_vi, sg.meaning_en, sg.example_jp, sg.example_vi, sg.stroke_count, sg.jlpt_level, sg.pos) returning id into cid;
      end if;
      insert into deck_cards (user_id, deck_id, card_id) values (me, sd.source_deck, cid)
      on conflict (deck_id, card_id) do update set deleted_at = null, updated_at = now();
      local_ok := true;
    end if;
  else
    select * into oc from starter_cards where deck_id = sd.id and type = sg.target_type and character = sg.target_character;
    if not found then raise exception 'Thẻ gốc không còn trong bộ'; end if;
    if (sg.type <> oc.type or sg.character <> oc.character)
       and exists (select 1 from starter_cards where deck_id = sd.id and type = sg.type and character = sg.character and id <> oc.id) then
      raise exception 'Thẻ trùng với một thẻ khác trong bộ'; end if;
    update starter_cards set type = sg.type, character = sg.character, reading_on = sg.reading_on, reading_kun = sg.reading_kun,
           reading_kana = sg.reading_kana, reading_hanviet = sg.reading_hanviet, romaji = sg.romaji, meaning_vi = sg.meaning_vi,
           meaning_en = sg.meaning_en, example_jp = sg.example_jp, example_vi = sg.example_vi, stroke_count = sg.stroke_count,
           jlpt_level = sg.jlpt_level, pos = sg.pos where id = oc.id;
    if sd.source_deck is not null then
      select c.id into cid from cards c join deck_cards dc on dc.card_id = c.id and dc.deleted_at is null and dc.deck_id = sd.source_deck
       where c.user_id = me and c.type = oc.type and c.character = oc.character and c.deleted_at is null limit 1;
      if cid is not null then
        update cards set type = sg.type, character = sg.character, reading_on = sg.reading_on, reading_kun = sg.reading_kun,
               reading_kana = sg.reading_kana, reading_hanviet = sg.reading_hanviet, romaji = sg.romaji, meaning_vi = sg.meaning_vi,
               meaning_en = sg.meaning_en, example_jp = sg.example_jp, example_vi = sg.example_vi, stroke_count = sg.stroke_count,
               jlpt_level = sg.jlpt_level, pos = sg.pos where id = cid;
        local_ok := true;
      end if;
    end if;
  end if;
  update starter_suggestions set status = 'accepted', decided_at = now() where id = p_id;
  update starter_decks set updated_at = now() where id = sd.id;
  return json_build_object('status', 'accepted', 'local', local_ok);
end $$;

revoke execute on function public.suggest_starter_card(uuid, jsonb, text, text, text, text), public.withdraw_suggestion(uuid),
  public.decide_suggestion(uuid, boolean) from public, anon;
grant execute on function public.suggest_starter_card(uuid, jsonb, text, text, text, text), public.withdraw_suggestion(uuid),
  public.decide_suggestion(uuid, boolean) to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 18 $$;

-- ============================================================================
-- PHIÊN BẢN 19 — Danh mục cho ngữ pháp (giống danh mục bộ thẻ): mỗi mẫu câu thuộc tối đa 1 danh mục
-- ============================================================================
create table if not exists public.grammar_categories (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name        text not null,
  icon        text default '📘',
  sort_order  integer not null default 0,
  created_at  timestamptz not null default now(),
  unique (user_id, name)
);
alter table public.grammar_categories drop constraint if exists gcats_len_chk;
alter table public.grammar_categories add constraint gcats_len_chk check (length(name) between 1 and 200 and coalesce(length(icon), 0) <= 16);
alter table public.grammar_categories enable row level security;
drop policy if exists "own rows" on public.grammar_categories;
create policy "own rows" on public.grammar_categories for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active())
  with check (user_id = auth.uid() and public.jp_is_active());
alter table public.grammar_points add column if not exists category_id uuid references public.grammar_categories(id) on delete set null;
create index if not exists grammar_points_cat on public.grammar_points (category_id);

create or replace function public.jp_sync_sig() returns text
language sql stable set search_path = public as $$
  select md5(concat_ws('|',
    (select count(*)::text || coalesce(max(updated_at)::text, '') from cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from decks),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radicals),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from deck_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from radical_cards),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from user_decompositions),
    (select count(*)::text || coalesce(max(studied_at)::text, '') from study_sessions),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from grammar_points),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_forms),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_verbs),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from conj_cells),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from translations),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from vaults),
    (select count(*)::text || coalesce(max(updated_at)::text, '') from card_groups),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from deck_categories),
    (select coalesce(md5(string_agg(id::text || name || coalesce(icon, '') || sort_order::text, ',' order by id)), '') from grammar_categories)
  )) $$;
revoke execute on function public.jp_sync_sig() from public, anon;
grant execute on function public.jp_sync_sig() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 19 $$;

-- ============================================================================
-- PHIÊN BẢN 20 — Phòng thi thử: đề thi trắc nghiệm tự soạn (mỗi câu 2–4 lựa chọn, 1–2 đáp án đúng) + lịch sử thi
--   exams            đề thi (tên, thời gian, tùy chọn: hiện số đáp án cần chọn, trộn câu, trộn lựa chọn)
--   exam_questions   câu hỏi của đề (options: mảng chữ; correct: mảng chỉ số 0-based của đáp án đúng)
--   exam_attempts    mỗi lần nộp bài; detail lưu bản chụp từng câu + lựa chọn của người thi (đề sửa/xóa sau vẫn xem lại được)
--   save_exam(jsonb) lưu đề + toàn bộ câu hỏi trong MỘT giao dịch (kiểm tra hợp lệ ở máy chủ)
-- Giới hạn: 50 đề / tài khoản, 200 câu / đề, 500 bài thi lưu / tài khoản.
-- ============================================================================
create or replace function public.exam_q_ok(o text[], c smallint[]) returns boolean
language sql immutable as $$
  select cardinality(o) between 2 and 4
     and cardinality(c) between 1 and 2 and cardinality(c) < cardinality(o)
     and (select bool_and(btrim(x) <> '' and length(x) <= 300) from unnest(o) x)
     and (select count(distinct btrim(x)) = cardinality(o) from unnest(o) x)
     and (select bool_and(i >= 0 and i < cardinality(o)) from unnest(c) i)
     and (select count(distinct i) = cardinality(c) from unnest(c) i)
$$;

create table if not exists public.exams (
  id                uuid primary key default gen_random_uuid(),
  user_id           uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title             text not null check (length(btrim(title)) between 1 and 120),
  description       text not null default '' check (length(description) <= 1000),
  time_limit_min    integer check (time_limit_min is null or time_limit_min between 1 and 300),   -- null = không giới hạn
  show_count        boolean not null default true,       -- hiện "Chọn 1" / "Chọn 2" khi làm bài
  shuffle_questions boolean not null default false,
  shuffle_options   boolean not null default false,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create index if not exists exams_user on public.exams (user_id, updated_at desc);

create table if not exists public.exam_questions (
  id          uuid primary key default gen_random_uuid(),
  exam_id     uuid not null references public.exams(id) on delete cascade,
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  position    integer not null check (position >= 1),
  question    text not null check (length(btrim(question)) between 1 and 1000),
  options     text[] not null,
  correct     smallint[] not null,
  explanation text not null default '' check (length(explanation) <= 1000),
  created_at  timestamptz not null default now()
);
alter table public.exam_questions drop constraint if exists exam_q_valid;
alter table public.exam_questions add constraint exam_q_valid check (public.exam_q_ok(options, correct));
create index if not exists exam_questions_exam on public.exam_questions (exam_id, position);

create table if not exists public.exam_attempts (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  exam_id      uuid references public.exams(id) on delete set null,
  exam_title   text not null check (length(exam_title) between 1 and 120),
  total        integer not null check (total between 1 and 200),
  score        integer not null check (score >= 0),
  duration_sec integer not null default 0 check (duration_sec between 0 and 86400),
  limit_min    integer check (limit_min is null or limit_min between 1 and 300),
  timed_out    boolean not null default false,
  detail       jsonb not null default '[]'::jsonb,
  created_at   timestamptz not null default now()
);
alter table public.exam_attempts drop constraint if exists exam_attempt_valid;
alter table public.exam_attempts add constraint exam_attempt_valid check (
  score <= total and jsonb_typeof(detail) = 'array' and jsonb_array_length(detail) = total and pg_column_size(detail) < 600000);
create index if not exists exam_attempts_user on public.exam_attempts (user_id, created_at desc);

-- Mỗi bảng một hàm giới hạn riêng (PL/pgSQL không cho đọc new.exam_id khi bảng không có cột đó)
create or replace function public.exam_limit_exams() returns trigger language plpgsql as $$
begin
  if (select count(*) from public.exams where user_id = new.user_id) >= 50 then raise exception 'Mỗi tài khoản tối đa 50 đề thi'; end if;
  return new;
end $$;
create or replace function public.exam_limit_questions() returns trigger language plpgsql as $$
begin
  if (select count(*) from public.exam_questions where exam_id = new.exam_id) >= 200 then raise exception 'Mỗi đề tối đa 200 câu'; end if;
  return new;
end $$;
create or replace function public.exam_limit_attempts() returns trigger language plpgsql as $$
begin
  if (select count(*) from public.exam_attempts where user_id = new.user_id) >= 500 then raise exception 'Lịch sử thi đã đủ 500 bài, hãy xóa bớt'; end if;
  return new;
end $$;
drop function if exists public.exam_limits();
drop trigger if exists trg_limit on public.exams;
create trigger trg_limit before insert on public.exams for each row execute function public.exam_limit_exams();
drop trigger if exists trg_limit on public.exam_questions;
create trigger trg_limit before insert on public.exam_questions for each row execute function public.exam_limit_questions();
drop trigger if exists trg_limit on public.exam_attempts;
create trigger trg_limit before insert on public.exam_attempts for each row execute function public.exam_limit_attempts();
drop trigger if exists trg_touch on public.exams;
create trigger trg_touch before insert or update on public.exams for each row execute function public.touch_updated_at();

alter table public.exams enable row level security;
alter table public.exam_questions enable row level security;
alter table public.exam_attempts enable row level security;
drop policy if exists "own rows" on public.exams;
create policy "own rows" on public.exams for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active()) with check (user_id = auth.uid() and public.jp_is_active());
drop policy if exists "own rows" on public.exam_questions;
create policy "own rows" on public.exam_questions for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active())
  with check (user_id = auth.uid() and public.jp_is_active()
              and exists (select 1 from public.exams e where e.id = exam_id and e.user_id = auth.uid()));
drop policy if exists "own rows" on public.exam_attempts;
create policy "own rows" on public.exam_attempts for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active())
  with check (user_id = auth.uid() and public.jp_is_active()
              and (exam_id is null or exists (select 1 from public.exams e where e.id = exam_id and e.user_id = auth.uid())));
revoke all on public.exams, public.exam_questions, public.exam_attempts from anon;

-- Lưu đề + câu hỏi trong một giao dịch. p = {id?, title, description, time_limit_min, show_count, shuffle_questions, shuffle_options,
--   questions: [{question, options: [..], correct: [chỉ số 0-based], explanation}]}. Trả về id đề.
create or replace function public.save_exam(p jsonb) returns uuid
language plpgsql set search_path = public as $$
declare
  me uuid := auth.uid(); eid uuid; t text; lim int; qs jsonb := coalesce(p->'questions', '[]'::jsonb);
  q jsonb; i int := 0; opts text[]; cor smallint[]; qt text;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  t := btrim(coalesce(p->>'title', ''));
  if t = '' or length(t) > 120 then raise exception 'Tên đề thi phải từ 1 đến 120 ký tự'; end if;
  if jsonb_typeof(qs) <> 'array' or jsonb_array_length(qs) not between 1 and 200 then
    raise exception 'Đề thi phải có từ 1 đến 200 câu'; end if;
  lim := nullif(p->>'time_limit_min', '')::int;
  if lim is not null and (lim < 1 or lim > 300) then raise exception 'Thời gian thi từ 1 đến 300 phút'; end if;
  eid := nullif(p->>'id', '')::uuid;
  if eid is null then
    insert into exams (title, description, time_limit_min, show_count, shuffle_questions, shuffle_options)
    values (t, left(btrim(coalesce(p->>'description', '')), 1000), lim, coalesce((p->>'show_count')::boolean, true),
            coalesce((p->>'shuffle_questions')::boolean, false), coalesce((p->>'shuffle_options')::boolean, false))
    returning id into eid;
  else
    update exams set title = t, description = left(btrim(coalesce(p->>'description', '')), 1000), time_limit_min = lim,
           show_count = coalesce((p->>'show_count')::boolean, true),
           shuffle_questions = coalesce((p->>'shuffle_questions')::boolean, false),
           shuffle_options = coalesce((p->>'shuffle_options')::boolean, false)
     where id = eid and user_id = me;
    if not found then raise exception 'Không tìm thấy đề thi'; end if;
    delete from exam_questions where exam_id = eid;
  end if;
  for q in select * from jsonb_array_elements(qs) loop
    i := i + 1;
    qt := btrim(coalesce(q->>'question', ''));
    select coalesce(array_agg(btrim(x) order by ord), '{}') into opts
      from jsonb_array_elements_text(case when jsonb_typeof(q->'options') = 'array' then q->'options' else '[]'::jsonb end) with ordinality as e(x, ord);
    select coalesce(array_agg(x::smallint order by ord), '{}') into cor
      from jsonb_array_elements_text(case when jsonb_typeof(q->'correct') = 'array' then q->'correct' else '[]'::jsonb end) with ordinality as e(x, ord);
    if qt = '' or length(qt) > 1000 then raise exception 'Câu %: nội dung phải từ 1 đến 1000 ký tự', i; end if;
    if not exam_q_ok(opts, cor) then
      raise exception 'Câu %: cần 2–4 lựa chọn khác nhau (không để trống) và 1–2 đáp án đúng, ít hơn số lựa chọn', i; end if;
    insert into exam_questions (exam_id, position, question, options, correct, explanation)
    values (eid, i, qt, opts, cor, left(btrim(coalesce(q->>'explanation', '')), 1000));
  end loop;
  return eid;
end $$;
revoke execute on function public.save_exam(jsonb) from public, anon;
grant execute on function public.save_exam(jsonb) to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 20 $$;

-- ============================================================================
-- Bản 21 — Phòng thi thử: mức độ + ngân hàng câu hỏi
--   Mức độ: 1 Dễ, 2 Trung bình, 3 Khó, 4 Rất khó; null = chưa gán.
--   exam_questions.difficulty  mức của từng câu trong đề
--   exams.difficulty           mức do người ra đề chọn tay cho cả đề; null = tự tính từ các câu (ứng dụng tự tính)
--   exam_bank                  ngân hàng câu hỏi dùng chung giữa các đề (câu được SAO CHÉP vào đề khi ghép đề, sửa ngân hàng không đổi đề cũ)
--   save_exam                  nhận thêm difficulty (đề + từng câu)
-- Giới hạn: 2000 câu trong ngân hàng / tài khoản.
-- ============================================================================
alter table public.exams          add column if not exists difficulty smallint check (difficulty between 1 and 4);
alter table public.exam_questions add column if not exists difficulty smallint check (difficulty between 1 and 4);

create table if not exists public.exam_bank (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  question    text not null check (length(btrim(question)) between 1 and 1000),
  options     text[] not null,
  correct     smallint[] not null,
  explanation text not null default '' check (length(explanation) <= 1000),
  difficulty  smallint check (difficulty between 1 and 4),
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  constraint exam_bank_valid check (public.exam_q_ok(options, correct))
);
create index if not exists exam_bank_user on public.exam_bank (user_id, created_at desc);

create or replace function public.exam_limit_bank() returns trigger language plpgsql as $$
begin
  if (select count(*) from public.exam_bank where user_id = new.user_id) >= 2000 then
    raise exception 'Ngân hàng câu hỏi tối đa 2000 câu, hãy xóa bớt'; end if;
  return new;
end $$;
drop trigger if exists trg_limit on public.exam_bank;
create trigger trg_limit before insert on public.exam_bank for each row execute function public.exam_limit_bank();
drop trigger if exists trg_touch on public.exam_bank;
create trigger trg_touch before insert or update on public.exam_bank for each row execute function public.touch_updated_at();

alter table public.exam_bank enable row level security;
drop policy if exists "own rows" on public.exam_bank;
create policy "own rows" on public.exam_bank for all to authenticated
  using (user_id = auth.uid() and public.jp_is_active()) with check (user_id = auth.uid() and public.jp_is_active());
revoke all on public.exam_bank from anon;

-- save_exam bản 21: thêm difficulty (đề: tùy chọn, null = tự tính; câu: tùy chọn, null = chưa gán)
create or replace function public.save_exam(p jsonb) returns uuid
language plpgsql set search_path = public as $$
declare
  me uuid := auth.uid(); eid uuid; t text; lim int; qs jsonb := coalesce(p->'questions', '[]'::jsonb);
  q jsonb; i int := 0; opts text[]; cor smallint[]; qt text; ed smallint; qd smallint;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  t := btrim(coalesce(p->>'title', ''));
  if t = '' or length(t) > 120 then raise exception 'Tên đề thi phải từ 1 đến 120 ký tự'; end if;
  if jsonb_typeof(qs) <> 'array' or jsonb_array_length(qs) not between 1 and 200 then
    raise exception 'Đề thi phải có từ 1 đến 200 câu'; end if;
  lim := nullif(p->>'time_limit_min', '')::int;
  if lim is not null and (lim < 1 or lim > 300) then raise exception 'Thời gian thi từ 1 đến 300 phút'; end if;
  ed := nullif(p->>'difficulty', '')::smallint;
  if ed is not null and ed not between 1 and 4 then raise exception 'Mức độ của đề phải từ 1 (dễ) đến 4 (rất khó)'; end if;
  eid := nullif(p->>'id', '')::uuid;
  if eid is null then
    insert into exams (title, description, time_limit_min, show_count, shuffle_questions, shuffle_options, difficulty)
    values (t, left(btrim(coalesce(p->>'description', '')), 1000), lim, coalesce((p->>'show_count')::boolean, true),
            coalesce((p->>'shuffle_questions')::boolean, false), coalesce((p->>'shuffle_options')::boolean, false), ed)
    returning id into eid;
  else
    update exams set title = t, description = left(btrim(coalesce(p->>'description', '')), 1000), time_limit_min = lim,
           show_count = coalesce((p->>'show_count')::boolean, true),
           shuffle_questions = coalesce((p->>'shuffle_questions')::boolean, false),
           shuffle_options = coalesce((p->>'shuffle_options')::boolean, false), difficulty = ed
     where id = eid and user_id = me;
    if not found then raise exception 'Không tìm thấy đề thi'; end if;
    delete from exam_questions where exam_id = eid;
  end if;
  for q in select * from jsonb_array_elements(qs) loop
    i := i + 1;
    qt := btrim(coalesce(q->>'question', ''));
    select coalesce(array_agg(btrim(x) order by ord), '{}') into opts
      from jsonb_array_elements_text(case when jsonb_typeof(q->'options') = 'array' then q->'options' else '[]'::jsonb end) with ordinality as e(x, ord);
    select coalesce(array_agg(x::smallint order by ord), '{}') into cor
      from jsonb_array_elements_text(case when jsonb_typeof(q->'correct') = 'array' then q->'correct' else '[]'::jsonb end) with ordinality as e(x, ord);
    qd := nullif(q->>'difficulty', '')::smallint;
    if qt = '' or length(qt) > 1000 then raise exception 'Câu %: nội dung phải từ 1 đến 1000 ký tự', i; end if;
    if not exam_q_ok(opts, cor) then
      raise exception 'Câu %: cần 2–4 lựa chọn khác nhau (không để trống) và 1–2 đáp án đúng, ít hơn số lựa chọn', i; end if;
    if qd is not null and qd not between 1 and 4 then raise exception 'Câu %: mức độ phải từ 1 (dễ) đến 4 (rất khó)', i; end if;
    insert into exam_questions (exam_id, position, question, options, correct, explanation, difficulty)
    values (eid, i, qt, opts, cor, left(btrim(coalesce(q->>'explanation', '')), 1000), qd);
  end loop;
  return eid;
end $$;
revoke execute on function public.save_exam(jsonb) from public, anon;
grant execute on function public.save_exam(jsonb) to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 21 $$;

-- ============================================================================
-- Bản 22 — Phòng thi thử: nhãn cho ngân hàng câu hỏi + chia sẻ đề bằng link công khai
--   exam_bank.tags      nhãn tự đặt (tối đa 10 nhãn / câu, mỗi nhãn 1–30 ký tự, không trùng không phân biệt hoa thường)
--   exam_shares         mỗi đề có tối đa 1 link chia sẻ (token ngẫu nhiên 24 ký tự hex). Link LUÔN hiển thị nội dung hiện tại của đề;
--                       muốn ngừng chia sẻ thì thu hồi (xóa dòng) — link cũ chết, tạo lại sẽ ra link mới.
--   share_exam(exam)    tạo (hoặc lấy) link của đề của chính mình
--   get_shared_exam(t)  AI CŨNG GỌI ĐƯỢC (anon): trả nội dung đề (không kèm user_id), null nếu link sai/đã thu hồi
--   import_shared_exam  người đã đăng nhập sao chép đề từ link về tài khoản của mình
-- Người lạ không đăng nhập chỉ đọc được đề qua get_shared_exam; không đọc/ghi được bảng nào khác.
-- ============================================================================
alter table public.exam_bank add column if not exists tags text[] not null default '{}';

create or replace function public.exam_tags_ok(t text[]) returns boolean language sql immutable as $$
  select coalesce(array_length(t, 1), 0) <= 10
     and not exists (select 1 from unnest(t) x where x is null or x <> btrim(x) or length(x) not between 1 and 30)
     and (select count(distinct lower(x)) from unnest(t) x) = coalesce(array_length(t, 1), 0)
$$;
alter table public.exam_bank drop constraint if exists exam_bank_tags;
alter table public.exam_bank add constraint exam_bank_tags check (public.exam_tags_ok(tags));

create table if not exists public.exam_shares (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  exam_id    uuid not null unique references public.exams(id) on delete cascade,
  token      text not null unique check (token ~ '^[0-9a-f]{24}$'),
  created_at timestamptz not null default now()
);
alter table public.exam_shares enable row level security;
drop policy if exists "own rows" on public.exam_shares;
drop policy if exists "own read" on public.exam_shares;
drop policy if exists "own delete" on public.exam_shares;
create policy "own read" on public.exam_shares for select to authenticated
  using (user_id = auth.uid() and public.jp_is_active());
create policy "own delete" on public.exam_shares for delete to authenticated
  using (user_id = auth.uid() and public.jp_is_active());
revoke all on public.exam_shares from anon;
revoke insert, update on public.exam_shares from authenticated;

create or replace function public.share_exam(p_exam uuid) returns text
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); tok text;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  if not exists (select 1 from exams where id = p_exam and user_id = me) then raise exception 'Không tìm thấy đề thi'; end if;
  select token into tok from exam_shares where exam_id = p_exam;
  if tok is null then
    insert into exam_shares (user_id, exam_id, token)
    values (me, p_exam, substr(replace(gen_random_uuid()::text, '-', ''), 1, 12) || substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))
    on conflict (exam_id) do nothing;
    select token into tok from exam_shares where exam_id = p_exam;
  end if;
  return tok;
end $$;

create or replace function public.get_shared_exam(p_token text) returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare eid uuid; r jsonb;
begin
  if p_token is null or p_token !~ '^[0-9a-f]{24}$' then return null; end if;
  select exam_id into eid from exam_shares where token = p_token;
  if eid is null then return null; end if;
  select jsonb_build_object('title', e.title, 'description', e.description, 'time_limit_min', e.time_limit_min,
           'show_count', e.show_count, 'shuffle_questions', e.shuffle_questions, 'shuffle_options', e.shuffle_options,
           'difficulty', e.difficulty,
           'questions', coalesce((select jsonb_agg(jsonb_build_object('question', q.question, 'options', to_jsonb(q.options),
                'correct', to_jsonb(q.correct), 'explanation', q.explanation, 'difficulty', q.difficulty) order by q.position)
              from exam_questions q where q.exam_id = e.id), '[]'::jsonb))
    into r from exams e where e.id = eid;
  return r;
end $$;

create or replace function public.import_shared_exam(p_token text) returns uuid
language plpgsql set search_path = public as $$
declare r jsonb;
begin
  if auth.uid() is null then raise exception 'Chưa đăng nhập'; end if;
  r := get_shared_exam(p_token);
  if r is null then raise exception 'Link chia sẻ không tồn tại hoặc đã bị thu hồi'; end if;
  return save_exam(r);
end $$;

revoke execute on function public.share_exam(uuid), public.get_shared_exam(text), public.import_shared_exam(text) from public, anon;
grant execute on function public.share_exam(uuid), public.import_shared_exam(text) to authenticated;
grant execute on function public.get_shared_exam(text) to anon, authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 22 $$;

-- ============================================================================
-- PHIÊN BẢN 23 — Đăng đề thi lên cộng đồng (chỉ XEM và THI, không có nút sao chép)
--   community_exams         bản CHỤP của đề tại lúc đăng (đăng lại = cập nhật bản chụp; sửa/xóa đề gốc không đổi bản đã đăng).
--                           Mọi người dùng đã đăng nhập xem và thi được (kèm đáp án đúng + giải thích sau khi nộp bài). Mỗi người đăng tối đa 30 đề.
--   publish_community_exam  đăng / cập nhật đề CỦA MÌNH      unpublish_community_exam  gỡ (người đăng hoặc admin)
--   report_community_exam   báo cáo; đủ 3 người báo → tự ẩn chờ admin      admin_set_community_exam / admin_community_exam_reports  cho admin
-- Ghi trực tiếp vào bảng bị chặn: mọi thay đổi đi qua các hàm trên.
-- ============================================================================
create table if not exists public.community_exams (
  id                uuid primary key default gen_random_uuid(),
  created_by        uuid not null references auth.users(id) on delete cascade,
  source_exam       uuid,
  title             text not null check (length(btrim(title)) between 1 and 120),
  description       text not null default '' check (length(description) <= 1000),
  time_limit_min    integer check (time_limit_min is null or time_limit_min between 1 and 300),
  show_count        boolean not null default true,
  shuffle_questions boolean not null default false,
  shuffle_options   boolean not null default false,
  difficulty        smallint check (difficulty is null or difficulty between 1 and 4),
  owner_name        text not null check (length(btrim(owner_name)) between 1 and 40),
  n_questions       integer not null check (n_questions between 1 and 200),
  questions         jsonb not null check (jsonb_typeof(questions) = 'array'),
  published         boolean not null default true,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create unique index if not exists community_exams_src on public.community_exams (created_by, source_exam) where source_exam is not null;
create index if not exists community_exams_pub on public.community_exams (published, updated_at desc);
alter table public.community_exams enable row level security;
drop policy if exists "read community exams" on public.community_exams;
create policy "read community exams" on public.community_exams for select to authenticated
  using (public.jp_is_active() and (published or public.jp_is_admin() or created_by = auth.uid()));
revoke all on public.community_exams from anon;
revoke insert, update, delete on public.community_exams from authenticated;

create table if not exists public.community_exam_reports (
  id         uuid primary key default gen_random_uuid(),
  exam_id    uuid not null references public.community_exams(id) on delete cascade,
  reporter   uuid not null default auth.uid() references auth.users(id) on delete cascade,
  reason     text not null check (length(btrim(reason)) between 1 and 300),
  created_at timestamptz not null default now(),
  unique (exam_id, reporter)
);
alter table public.community_exam_reports enable row level security;
drop policy if exists "admin read exam reports" on public.community_exam_reports;
create policy "admin read exam reports" on public.community_exam_reports for select to authenticated using (public.jp_is_admin());
revoke all on public.community_exam_reports from anon;
revoke insert, update, delete on public.community_exam_reports from authenticated;

create or replace function public.publish_community_exam(p_exam uuid, p_display_name text default null) returns uuid
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); e exams; n int; qs jsonb; cid uuid; who text; lv smallint; others int;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  select * into e from exams where id = p_exam and user_id = me;
  if not found then raise exception 'Không tìm thấy đề thi của bạn (hãy tải lại trang rồi thử lại)'; end if;
  select count(*), jsonb_agg(jsonb_build_object('question', q.question, 'options', to_jsonb(q.options), 'correct', to_jsonb(q.correct),
           'explanation', q.explanation, 'difficulty', q.difficulty) order by q.position)
    into n, qs from exam_questions q where q.exam_id = p_exam;
  if n < 1 then raise exception 'Đề chưa có câu hỏi nào để đăng'; end if;
  who := left(coalesce(nullif(btrim(p_display_name), ''), (select split_part(email, '@', 1) from auth.users where id = me), 'Ẩn danh'), 40);
  lv := coalesce(e.difficulty, (select least(4, greatest(1, floor(avg(q.difficulty) + 0.5)))::smallint from exam_questions q where q.exam_id = p_exam and q.difficulty is not null));
  select id into cid from community_exams where created_by = me and source_exam = p_exam;
  select count(*) into others from community_exams where created_by = me and source_exam is distinct from p_exam;
  if cid is null and others >= 30 then raise exception 'Mỗi người đăng tối đa 30 đề — hãy gỡ bớt đề cũ'; end if;
  if cid is not null then
    update community_exams set title = e.title, description = coalesce(e.description, ''), time_limit_min = e.time_limit_min, show_count = e.show_count,
           shuffle_questions = e.shuffle_questions, shuffle_options = e.shuffle_options, difficulty = lv, owner_name = who,
           n_questions = n, questions = qs, updated_at = now() where id = cid;
  else
    insert into community_exams (created_by, source_exam, title, description, time_limit_min, show_count, shuffle_questions, shuffle_options,
                                 difficulty, owner_name, n_questions, questions)
    values (me, p_exam, e.title, coalesce(e.description, ''), e.time_limit_min, e.show_count, e.shuffle_questions, e.shuffle_options, lv, who, n, qs)
    returning id into cid;
  end if;
  return cid;
end $$;

create or replace function public.unpublish_community_exam(p_id uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'Chưa đăng nhập'; end if;
  delete from community_exams where id = p_id and (created_by = auth.uid() or jp_is_admin());
  if not found then raise exception 'Không tìm thấy đề hoặc bạn không có quyền gỡ'; end if;
end $$;

create or replace function public.report_community_exam(p_id uuid, p_reason text) returns void
language plpgsql security definer set search_path = public as $$
declare me uuid := auth.uid(); n int;
begin
  if me is null then raise exception 'Chưa đăng nhập'; end if;
  if not jp_is_active() then raise exception 'Tài khoản đang bị khóa'; end if;
  if coalesce(btrim(p_reason), '') = '' then raise exception 'Hãy nhập lý do báo cáo'; end if;
  if not exists (select 1 from community_exams where id = p_id and published and created_by <> me) then raise exception 'Không báo cáo được đề này'; end if;
  insert into community_exam_reports (exam_id, reason) values (p_id, left(btrim(p_reason), 300))
    on conflict (exam_id, reporter) do update set reason = excluded.reason, created_at = now();
  select count(*) into n from community_exam_reports where exam_id = p_id;
  if n >= 3 then update community_exams set published = false where id = p_id; end if;
end $$;

create or replace function public.admin_set_community_exam(p_id uuid, p_published boolean) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  update community_exams set published = p_published where id = p_id;
  if p_published then delete from community_exam_reports where exam_id = p_id; end if;
end $$;

create or replace function public.admin_community_exam_reports() returns table (exam_id uuid, n bigint, reasons text[])
language plpgsql stable security definer set search_path = public as $$
begin
  if not jp_is_admin() then raise exception 'Không có quyền quản trị'; end if;
  return query select r.exam_id, count(*), array_agg(r.reason order by r.created_at desc) from community_exam_reports r group by r.exam_id;
end $$;

revoke execute on function public.publish_community_exam(uuid, text), public.unpublish_community_exam(uuid), public.report_community_exam(uuid, text),
  public.admin_set_community_exam(uuid, boolean), public.admin_community_exam_reports() from public, anon;
grant execute on function public.publish_community_exam(uuid, text), public.unpublish_community_exam(uuid), public.report_community_exam(uuid, text),
  public.admin_set_community_exam(uuid, boolean), public.admin_community_exam_reports() to authenticated;

create or replace function public.jp_schema_version() returns integer
language sql stable as $$ select 23 $$;

-- Báo cho API nạp lại cấu trúc mới ngay (cột version, hàm log_study)
notify pgrst, 'reload schema';
