-- Run this in your Supabase SQL Editor (safe to re-run anytime!).
-- 1) Global ANVILLION Leaderboard table
create table if not exists public.scores (
  id text primary key,
  name text not null,
  score double precision not null,
  time double precision not null,
  rounds integer not null default 0,
  solved integer not null default 0,
  attempts integer not null default 0,
  best_streak integer not null default 0,
  best_streak_tier text not null default 'COLD IRON',
  date text not null default '',
  day text not null default '',
  mode text not null default 'free',
  difficulty text not null default 'normal',
  settings text not null default '',
  created_at timestamptz not null default now()
);

create index if not exists idx_scores_mode_day_score
  on public.scores (mode, day, score desc, time asc);

alter table public.scores enable row level security;

drop policy if exists "Public can read leaderboard" on public.scores;
create policy "Public can read leaderboard"
  on public.scores for select
  using (true);

drop policy if exists "Public can submit scores" on public.scores;
create policy "Public can submit scores"
  on public.scores for insert
  with check (
    char_length(name) between 1 and 20
    and score >= 0
    and score <= 500000
    and time >= 0
  );

-- 2) Per-User Cloud Profiles table (for Sign Up / Login / Daily Streak sync)
create table if not exists public.profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  nickname text not null default 'SMITH',
  data jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

alter table public.profiles enable row level security;

drop policy if exists "Users can read own profile" on public.profiles;
create policy "Users can read own profile"
  on public.profiles for select
  using (auth.uid() = user_id);

drop policy if exists "Users can insert own profile" on public.profiles;
create policy "Users can insert own profile"
  on public.profiles for insert
  with check (auth.uid() = user_id);

drop policy if exists "Users can update own profile" on public.profiles;
create policy "Users can update own profile"
  on public.profiles for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- Ensure existing tables have the attempts column & proper API role grants
alter table public.scores add column if not exists attempts integer not null default 0;
grant usage on schema public to anon, authenticated;
grant select, insert on table public.scores to anon, authenticated;
grant select, insert, update on table public.profiles to authenticated;

-- ===========================================================================
-- 3) MOLTENTRIALS MULTIPLAYER TABLES (trial_rooms + trial_players + Realtime)
-- ===========================================================================
create table if not exists public.trial_rooms (
  code text primary key,
  host_id text not null,
  host_name text not null default 'SMITH',
  is_public boolean not null default true,
  status text not null default 'waiting',
  max_seats integer not null default 6,
  settings jsonb not null default '{}'::jsonb,
  game_state jsonb not null default '{}'::jsonb,
  version integer not null default 1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_trial_rooms_public_status
  on public.trial_rooms (is_public, status, updated_at desc);

create table if not exists public.trial_players (
  id text primary key,
  room_code text not null references public.trial_rooms(code) on delete cascade,
  player_id text not null,
  name text not null default 'SMITH',
  sprite text not null default 'ember_red',
  seat_idx integer not null default 0,
  is_host boolean not null default false,
  is_bot boolean not null default false,
  is_ready boolean not null default false,
  alive boolean not null default true,
  lives_left integer not null default 3,
  lives_max integer not null default 3,
  golden_lives integer not null default 0,
  temper double precision not null default 0,
  passes integer not null default 0,
  exacts integer not null default 0,
  explosions integer not null default 0,
  last_guess jsonb not null default '{}'::jsonb,
  last_seen timestamptz not null default now(),
  created_at timestamptz not null default now(),
  unique (room_code, player_id),
  unique (room_code, seat_idx)
);

create index if not exists idx_trial_players_room_seat
  on public.trial_players (room_code, seat_idx asc);

alter table public.trial_rooms enable row level security;
alter table public.trial_players enable row level security;

grant select, insert, update, delete on table public.trial_rooms to anon, authenticated;
grant select, insert, update, delete on table public.trial_players to anon, authenticated;

drop policy if exists "Public can read trial rooms" on public.trial_rooms;
create policy "Public can read trial rooms"
  on public.trial_rooms for select
  to anon, authenticated
  using (true);

drop policy if exists "Public can create trial rooms" on public.trial_rooms;
create policy "Public can create trial rooms"
  on public.trial_rooms for insert
  to anon, authenticated
  with check (
    char_length(code) = 4
    and max_seats between 2 and 8
    and char_length(host_name) between 1 and 20
  );

drop policy if exists "Public can update trial rooms" on public.trial_rooms;
create policy "Public can update trial rooms"
  on public.trial_rooms for update
  to anon, authenticated
  using (true)
  with check (
    char_length(code) = 4
    and max_seats between 2 and 8
  );

drop policy if exists "Public can delete trial rooms" on public.trial_rooms;
create policy "Public can delete trial rooms"
  on public.trial_rooms for delete
  to anon, authenticated
  using (true);

drop policy if exists "Public can read trial players" on public.trial_players;
create policy "Public can read trial players"
  on public.trial_players for select
  to anon, authenticated
  using (true);

drop policy if exists "Public can insert trial players" on public.trial_players;
create policy "Public can insert trial players"
  on public.trial_players for insert
  to anon, authenticated
  with check (
    char_length(room_code) = 4
    and char_length(name) between 1 and 20
    and seat_idx between 0 and 7
  );

drop policy if exists "Public can update trial players" on public.trial_players;
create policy "Public can update trial players"
  on public.trial_players for update
  to anon, authenticated
  using (true)
  with check (
    char_length(room_code) = 4
    and seat_idx between 0 and 7
  );

drop policy if exists "Public can delete trial players" on public.trial_players;
create policy "Public can delete trial players"
  on public.trial_players for delete
  to anon, authenticated
  using (true);

-- Enable full row payloads on DELETE/UPDATE for filtered Realtime subscriptions
alter table public.trial_rooms replica identity full;
alter table public.trial_players replica identity full;

-- Add tables to Supabase Realtime publication safely (idempotent)
do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    if not exists (
      select 1 from pg_publication_tables
      where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'trial_rooms'
    ) then
      execute 'alter publication supabase_realtime add table public.trial_rooms';
    end if;
    if not exists (
      select 1 from pg_publication_tables
      where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'trial_players'
    ) then
      execute 'alter publication supabase_realtime add table public.trial_players';
    end if;
  end if;
end $$;
