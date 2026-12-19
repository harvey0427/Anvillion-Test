# ---------------------------------------------------------------------------
# leaderboard_store.py — Shared Global Leaderboard (Supabase) + Local Fallback
#
# Vercel FastAPI + Local + Optional Streamlit compatible (v16.19.14).
# - `_supabase_creds()` ALWAYS returns public (url, anon_key) so sibling
#   modules (like trials_store.get_realtime_config) never expose service_role.
# - `save_score()` writes via SUPABASE_SERVICE_ROLE_KEY (supporting both legacy
#   JWT `eyJ...` and opaque `sb_secret_...` keys) so `public.scores` can lock
#   down `anon` to strictly read-only SELECT via RLS.
# - `load_scores()` runs bounded, per-mode parallel queries (Forge Rush,
#   Daily Quickplay, Daily Word, + All-Time Streak record) so high Forge Rush
#   scores can NEVER crowd out Daily Quickplay or Daily Word leaderboards!
# ---------------------------------------------------------------------------
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import requests as _requests
except Exception:
    _requests = None

try:
    import streamlit as st
except Exception:
    st = None

HERE = os.path.dirname(os.path.abspath(__file__))
if os.environ.get("VERCEL"):
    HIGHSCORE_FILE = "/tmp/anvillion_highscores.json"
else:
    HIGHSCORE_FILE = os.path.join(HERE, "highscores.json")

_CACHE_LOCK = threading.Lock()
_REMOTE_CACHE = {"ts": 0.0, "data": None}
_REMOTE_CACHE_TTL = 15.0

_SESSION_LOCK = threading.Lock()
_HTTP_SESSION = None
_FETCH_POOL = ThreadPoolExecutor(max_workers=4)

_SELECT_COLS = (
    "id,name,score,time,rounds,solved,best_streak,best_streak_tier,"
    "date,day,mode,difficulty,settings"
)


def _get_session():
    global _HTTP_SESSION
    if _requests is None:
        return None
    if _HTTP_SESSION is None:
        with _SESSION_LOCK:
            if _HTTP_SESSION is None:
                s = _requests.Session()
                try:
                    adapter = _requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16)
                    s.mount("https://", adapter)
                    s.mount("http://", adapter)
                except Exception:
                    pass
                _HTTP_SESSION = s
    return _HTTP_SESSION


def _supabase_creds():
    """Return PUBLIC (url, anon_key) from env vars or st.secrets, or (None, None) if local-only."""
    url = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    if url.endswith("/rest/v1"):
        url = url[:-8].rstrip("/")
    key = (os.environ.get("SUPABASE_ANON_KEY") or os.environ.get("SUPABASE_KEY") or "").strip()
    if (not url or not key) and st is not None:
        try:
            if "supabase" in st.secrets:
                url = str(st.secrets["supabase"].get("url", "")).strip().rstrip("/")
                if url.endswith("/rest/v1"):
                    url = url[:-8].rstrip("/")
                key = str(st.secrets["supabase"].get("key", "")).strip()
        except Exception:
            pass
    if url and key and url.startswith("http"):
        return url, key
    return None, None


def _service_key() -> str:
    """Return server-only Supabase service_role / secret key if configured (NEVER expose to browsers!)."""
    srv = (
        os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        or os.environ.get("SUPABASE_SERVICE_KEY")
        or os.environ.get("SUPABASE_SECRET_KEY")
        or os.environ.get("SUPABASE_SERVICE_ROLE")
        or ""
    ).strip()
    if not srv and st is not None:
        try:
            if "supabase" in st.secrets:
                srv = str(st.secrets["supabase"].get("service_role_key", "") or "").strip()
        except Exception:
            pass
    return srv


def _write_creds():
    """Return (url, server_write_key) preferring SUPABASE_SERVICE_ROLE_KEY for locked-down `scores` writes."""
    url, anon_key = _supabase_creds()
    if not url:
        return None, None
    srv = _service_key()
    return url, (srv or anon_key)


def _headers(key: str, content_type: bool = False, prefer: str = "") -> dict:
    k = str(key or "").strip()
    h = {
        "apikey": k,
        "Accept": "application/json",
        "User-Agent": "Anvillion-Server/16.19.39",
    }
    # Legacy JWT keys (eyJ...) require Authorization: Bearer;
    # Newer Supabase opaque keys (sb_secret_... / sb_publishable_...) MUST ONLY be passed via `apikey`.
    if k and not k.startswith("sb_"):
        h["Authorization"] = f"Bearer {k}"
    if content_type:
        h["Content-Type"] = "application/json"
    if prefer:
        h["Prefer"] = prefer
    return h


def _http_get_json(endpoint: str, key: str, timeout: float = 4.5):
    hdrs = _headers(key)
    sess = _get_session()
    if sess is not None:
        try:
            resp = sess.get(endpoint, headers=hdrs, timeout=timeout)
            if 200 <= resp.status_code < 300:
                raw = (resp.text or "").strip()
                return True, (json.loads(raw) if raw else [])
            return False, None
        except Exception:
            return False, None
    req = urllib.request.Request(endpoint, headers=hdrs, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8").strip()
            return True, (json.loads(raw) if raw else [])
    except Exception:
        return False, None


def _http_post_json(endpoint: str, key: str, payload: dict, timeout: float = 5.5, prefer: str = "return=minimal") -> bool:
    hdrs = _headers(key, content_type=True, prefer=prefer)
    body = json.dumps(payload).encode("utf-8")
    sess = _get_session()
    if sess is not None:
        try:
            resp = sess.post(endpoint, headers=hdrs, data=body, timeout=timeout)
            return 200 <= resp.status_code < 300
        except Exception:
            return False
    req = urllib.request.Request(endpoint, data=body, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= getattr(resp, "status", 200) < 300
    except Exception:
        return False


def is_cloud_enabled() -> bool:
    url, key = _supabase_creds()
    return bool(url and key)


def backend_mode() -> str:
    return "global" if is_cloud_enabled() else "local"


def _local_load() -> list:
    try:
        with open(HIGHSCORE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict) and {"name", "score", "time"} <= d.keys()]
    except (OSError, ValueError, TypeError):
        pass
    return []


def _local_save(entry: dict) -> None:
    eid = str(entry.get("id", "") or "")
    existing = [d for d in _local_load() if not (eid and str(d.get("id", "") or "") == eid)]
    keep = sorted(existing + [entry], key=lambda d: (-float(d["score"]), float(d["time"])))
    seen, out = {}, []
    for d in keep:
        k = (d.get("mode", "free"), d.get("day", "") if d.get("mode") in ("daily", "daily_word") else "")
        seen[k] = seen.get(k, 0) + 1
        if seen[k] <= 25:
            out.append(d)
    try:
        with open(HIGHSCORE_FILE, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
    except OSError:
        pass


def _remote_fetch(url: str, key: str) -> list:
    now = time.time()
    with _CACHE_LOCK:
        cached = _REMOTE_CACHE.get("data")
        if isinstance(cached, list) and (now - float(_REMOTE_CACHE.get("ts", 0.0)) < _REMOTE_CACHE_TTL):
            return list(cached)

    # Fetch bounded top boards PER MODE in parallel so Forge Rush (high scores) can NEVER
    # push Daily Quickplay (<=875 pts) or Daily Word (<=100 pts) out of the returned window!
    # Using a 2-day cutoff (`day >= yesterday UTC`) covers every client/server timezone cleanly.
    cut_day = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    q_day = urllib.parse.quote(cut_day, safe="")
    base = f"{url}/rest/v1/scores?select={_SELECT_COLS}"
    endpoints = (
        f"{base}&mode=eq.free&order=score.desc,time.asc&limit=60",
        f"{base}&mode=eq.daily&day=gte.{q_day}&order=score.desc,time.asc&limit=60",
        f"{base}&mode=eq.daily_word&day=gte.{q_day}&order=score.desc,time.asc&limit=60",
        f"{base}&order=best_streak.desc&limit=5",
    )

    futs = [_FETCH_POOL.submit(_http_get_json, ep, key, 4.5) for ep in endpoints]
    any_ok = False
    merged = []
    seen_ids = set()
    for fut in futs:
        try:
            ok, rows = fut.result(timeout=5.2)
        except Exception:
            ok, rows = False, None
        if ok and isinstance(rows, list):
            any_ok = True
            for d in rows:
                if not (isinstance(d, dict) and {"name", "score", "time"} <= d.keys()):
                    continue
                rid = str(d.get("id", "") or "")
                dedup_k = rid if rid else (d.get("mode"), d.get("day"), d.get("name"), d.get("score"), d.get("time"))
                if dedup_k in seen_ids:
                    continue
                seen_ids.add(dedup_k)
                merged.append(d)

    if any_ok:
        merged.sort(key=lambda d: (-float(d.get("score", 0.0) or 0.0), float(d.get("time", 0.0) or 0.0)))
        with _CACHE_LOCK:
            _REMOTE_CACHE["data"] = list(merged)
            _REMOTE_CACHE["ts"] = time.time()
        return merged

    # Stale-on-error fallback so a momentary network blip never blanks the leaderboard
    with _CACHE_LOCK:
        stale = _REMOTE_CACHE.get("data")
        if isinstance(stale, list):
            return list(stale)
    return []


def load_scores() -> list:
    url, key = _write_creds()
    if url and key:
        return _remote_fetch(url, key)
    return _local_load()


def refresh_cache() -> None:
    with _CACHE_LOCK:
        _REMOTE_CACHE["ts"] = 0.0
        _REMOTE_CACHE["data"] = None


def save_score(entry: dict) -> bool:
    """Persist a score to Supabase using SUPABASE_SERVICE_ROLE_KEY (or local highscores.json)."""
    url, key = _write_creds()
    if url and key:
        raw_name = str(entry.get("name", "") or "").strip()[:20]
        clean_name = "SMITH" if (not raw_name or raw_name.upper() == "PLAYER") else raw_name
        payload = {
            "id": str(entry.get("id", ""))[:64],
            "name": clean_name,
            "score": round(max(0.0, min(999999.0, float(entry.get("score", 0.0) or 0.0))), 1),
            "time": round(max(0.0, min(86400.0, float(entry.get("time", 0.0) or 0.0))), 1),
            "rounds": max(0, min(9999, int(entry.get("rounds", 0) or 0))),
            "solved": max(0, min(9999, int(entry.get("solved", 0) or 0))),
            "best_streak": max(0, min(9999, int(entry.get("best_streak", 0) or 0))),
            "best_streak_tier": str(entry.get("best_streak_tier", "COLD IRON"))[:24],
            "date": str(entry.get("date", ""))[:16],
            "day": str(entry.get("day", ""))[:16],
            "mode": str(entry.get("mode", "free"))[:16],
            "difficulty": str(entry.get("difficulty", "normal"))[:16],
            "settings": str(entry.get("settings", ""))[:64],
        }
        if _http_post_json(
            f"{url}/rest/v1/scores?on_conflict=id",
            key,
            payload,
            timeout=5.5,
            prefer="resolution=merge-duplicates,return=minimal",
        ):
            refresh_cache()
            return True
        return False
    _local_save(entry)
    return True
