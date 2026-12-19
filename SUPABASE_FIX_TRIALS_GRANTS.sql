-- ============================================================================
-- Anvillion v16.19.10 — Fix MoltenTrials "permission denied for table trial_rooms"
-- ============================================================================
-- Run this ONCE in Supabase Dashboard -> SQL Editor -> New Query -> Run.
--
-- Why this fixes the error:
--   1. Explicitly grants table permissions on trial_rooms, trial_players,
--      and app_kv to `service_role` (for server-side writes when
--      SUPABASE_SERVICE_ROLE_KEY / SUPABASE_SECRET_KEY is set in Vercel).
--   2. Grants `SELECT` to `anon` & `authenticated` so browser Realtime
--      live updates and the Public Rooms browser work seamlessly.
--   3. If you do NOT have SUPABASE_SERVICE_ROLE_KEY set in Vercel yet,
--      uncomment the Option B block below to also allow anon writes until
--      you add your service_role / sb_secret_ key in Vercel.
-- ============================================================================

-- 1. Schema usage & explicit service_role table privileges
GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
GRANT ALL ON TABLE public.trial_rooms TO service_role;
GRANT ALL ON TABLE public.trial_players TO service_role;

-- 2. Browser Realtime & Public Room list (read-only for anon/authenticated)
GRANT SELECT ON TABLE public.trial_rooms TO anon, authenticated;
GRANT SELECT ON TABLE public.trial_players TO anon, authenticated;

-- 3. Ensure app_kv (if created) is accessible by service_role
DO $$
BEGIN
  IF to_regclass('public.app_kv') IS NOT NULL THEN
    GRANT ALL ON TABLE public.app_kv TO service_role;
  END IF;
END $$;

-- 4. Ensure RLS read policies exist for anon/authenticated on MoltenTrials
ALTER TABLE public.trial_rooms ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.trial_players ENABLE ROW LEVEL SECURITY;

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

-- ============================================================================
-- OPTION B (ONLY if you have NOT added SUPABASE_SERVICE_ROLE_KEY in Vercel yet):
-- Uncomment the 6 lines below and re-run if MoltenTrials still says
-- "permission denied" because Vercel only has SUPABASE_ANON_KEY configured.
-- ============================================================================
-- GRANT INSERT, UPDATE, DELETE ON TABLE public.trial_rooms TO anon, authenticated;
-- GRANT INSERT, UPDATE, DELETE ON TABLE public.trial_players TO anon, authenticated;
-- DROP POLICY IF EXISTS "trial_rooms_anon_write" ON public.trial_rooms;
-- CREATE POLICY "trial_rooms_anon_write" ON public.trial_rooms FOR ALL TO anon, authenticated USING (true) WITH CHECK (true);
-- DROP POLICY IF EXISTS "trial_players_anon_write" ON public.trial_players;
-- CREATE POLICY "trial_players_anon_write" ON public.trial_players FOR ALL TO anon, authenticated USING (true) WITH CHECK (true);
