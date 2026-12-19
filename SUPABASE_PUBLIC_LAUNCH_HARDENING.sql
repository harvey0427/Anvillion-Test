-- ============================================================================
-- ANVILLION v16.19.14 — COMPLETE PUBLIC LAUNCH SUPABASE HARDENING & INDEXING
-- ============================================================================
-- Run this ONCE in: Supabase Dashboard -> SQL Editor -> New Query -> Run.
--
-- Prerequisites:
--   1. SUPABASE_SERVICE_ROLE_KEY is set in Vercel (Production) and deployed.
--   2. Before running STEP 3 (`scores` write lockdown), verify `leaderboard_store.py`
--      uses `SUPABASE_SERVICE_ROLE_KEY` for server-side score writes (see guide).
-- ============================================================================

-- ----------------------------------------------------------------------------
-- STEP 1: Private Server-Only KV (`public.app_kv`) — ZERO anon/public access
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.app_kv (
  key        text PRIMARY KEY,
  value      jsonb NOT NULL DEFAULT '{}'::jsonb,
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.app_kv ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.app_kv FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE public.app_kv TO service_role;

-- ----------------------------------------------------------------------------
-- STEP 2: MoltenTrials (`trial_rooms` & `trial_players`) — Read-Only anon
-- Browsers only read via Realtime & Public Lobbies; Vercel server writes via service_role.
-- ----------------------------------------------------------------------------
GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
ALTER TABLE public.trial_rooms ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trial_players ENABLE ROW LEVEL SECURITY;

REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.trial_rooms FROM PUBLIC, anon, authenticated;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.trial_players FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE public.trial_rooms TO anon, authenticated;
GRANT SELECT ON TABLE public.trial_players TO anon, authenticated;
GRANT ALL ON TABLE public.trial_rooms TO service_role;
GRANT ALL ON TABLE public.trial_players TO service_role;

DROP POLICY IF EXISTS "trial_rooms_public_read" ON public.trial_rooms;
CREATE POLICY "trial_rooms_public_read"
  ON public.trial_rooms FOR SELECT
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "trial_players_public_read" ON public.trial_players;
CREATE POLICY "trial_players_public_read"
  ON public.trial_players FOR SELECT
  TO anon, authenticated
  USING (true);

-- Fast public-lobby & stale-room cleanup indexes
CREATE INDEX IF NOT EXISTS idx_trial_rooms_public_status_updated
  ON public.trial_rooms (is_public, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_trial_players_room_code
  ON public.trial_players (room_code, seat_idx);

-- ----------------------------------------------------------------------------
-- STEP 3: Leaderboard (`public.scores`) — Anti-Cheat Write Lockdown + Indexes
-- Prevents anyone from POSTing fake 999,999 scores via the browser anon key!
-- IMPORTANT: Update `leaderboard_store.py` to use SUPABASE_SERVICE_ROLE_KEY first!
-- ----------------------------------------------------------------------------
DO $$
BEGIN
  IF to_regclass('public.scores') IS NOT NULL THEN
    EXECUTE 'ALTER TABLE public.scores ENABLE ROW LEVEL SECURITY';
    EXECUTE 'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.scores FROM PUBLIC, anon, authenticated';
    EXECUTE 'GRANT SELECT ON TABLE public.scores TO anon, authenticated';
    EXECUTE 'GRANT ALL ON TABLE public.scores TO service_role';
    EXECUTE 'DROP POLICY IF EXISTS "scores_public_read" ON public.scores';
    EXECUTE 'CREATE POLICY "scores_public_read" ON public.scores FOR SELECT TO anon, authenticated USING (true)';
    -- High-speed leaderboard indexes (keeps queries fast even at 100k+ rows)
    EXECUTE 'CREATE INDEX IF NOT EXISTS idx_scores_mode_score ON public.scores (mode, score DESC, time ASC)';
    EXECUTE 'CREATE INDEX IF NOT EXISTS idx_scores_mode_day_score ON public.scores (mode, day, score DESC, time ASC)';
    EXECUTE 'CREATE INDEX IF NOT EXISTS idx_scores_best_streak ON public.scores (best_streak DESC)';
  END IF;
END $$;

-- ----------------------------------------------------------------------------
-- STEP 4: Verification Check (Review output table after running!)
-- ----------------------------------------------------------------------------
SELECT
  table_name,
  grantee,
  string_agg(privilege_type, ', ' ORDER BY privilege_type) AS privileges
FROM information_schema.role_table_grants
WHERE table_schema = 'public'
  AND table_name IN ('app_kv', 'trial_rooms', 'trial_players', 'scores')
  AND grantee IN ('anon', 'authenticated', 'service_role')
GROUP BY table_name, grantee
ORDER BY table_name, grantee;
