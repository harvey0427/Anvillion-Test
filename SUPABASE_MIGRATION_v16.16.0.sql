-- ============================================================================
-- Anvillion v16.16.0 — Optional Serverless Persistence Migration (Supabase)
-- ============================================================================
-- Run this once in the Supabase SQL Editor to persist Admin Codes, Super Admin
-- Codes, Skin Reset Queues, Skin Gift Queues, and Single-Use Redeemed Gift Codes
-- across Vercel cold starts and concurrent serverless instances.
--
-- Note: Anvillion v16.16.0 works even before you run this migration (it falls
-- back gracefully to local JSON if public.app_kv does not exist yet).
--
-- Recommended Vercel Environment Variables (Project Settings -> Environment Variables):
--   1. ANVILLION_SESSION_SECRET   = <strong 32+ byte random hex string>  (REQUIRED for multi-instance sessions & encrypted MoltenTrials targets)
--   2. SUPABASE_SERVICE_ROLE_KEY = <Supabase service_role key>          (Recommended so app_kv stays locked down via RLS)
--   3. ANVILLION_GIFT_SECRET      = <optional dedicated secret for Master Blacksmith gift codes>
--   4. ANVILLION_OWNER_ADMIN_CODE = <optional custom Tier II owner admin code>
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.app_kv (
  key TEXT PRIMARY KEY,
  value JSONB NOT NULL DEFAULT '{}'::jsonb,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.app_kv ENABLE ROW LEVEL SECURITY;

-- Service role bypasses RLS automatically; deny direct public/anon browser reads and writes.
REVOKE ALL ON public.app_kv FROM anon, authenticated;
GRANT ALL ON public.app_kv TO service_role;

COMMENT ON TABLE public.app_kv IS 'Server-side Anvillion v16.16.0 operational state (admin codes, skin queues, redeemed gift codes).';
