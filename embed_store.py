# ---------------------------------------------------------------------------
# embed_store.py — Hybrid Gemini Embedding 2 (768D) + Supabase Vector Cache
#
# Zero extra dependencies! Uses Python's standard urllib.request + numpy.
# 3-tier lookup:
#   1) Process-wide RAM cache (< 0.05 ms, shared across all sessions)
#   2) Supabase public.word_embeddings table (~40-80 ms, permanent cross-user)
#   3) Live Gemini API gemini-embedding-2 (768D, ~150-250 ms on true cache miss)
#
# Fails gracefully to None if API key is missing, rate-limited, or offline,
# allowing app.py to fall back seamlessly to local GloVe vectors.
# ---------------------------------------------------------------------------
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import streamlit as st

import leaderboard_store

GEMINI_MODEL = "gemini-embedding-2"
EMBED_DIMS = 768
GEMINI_ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:embedContent"
MAX_RAM_ENTRIES = 25000
RATE_LIMIT_COOLDOWN_SEC = 30.0

# 24 semantically diverse baseline anchors used to compute each target's exact
# empirical mean & std cosine similarity in 768D gemini-embedding-2 space.
CALIBRATION_ANCHORS = [
    "hammer", "ocean", "violin", "gravity", "kitten", "algebra",
    "volcano", "compass", "lantern", "pyramid", "library", "thunder",
    "penguin", "glacier", "cactus", "telescope", "anchor", "meadow",
    "harvest", "diamond", "bicycle", "whisper", "eclipse", "kitchen",
]


@st.cache_resource
def _runtime_state() -> dict:
    return {
        "ram": {},              # phrase_key -> np.ndarray(768, float32)
        "anchors_loaded": False,
        "anchor_mat": None,     # np.ndarray(K, 768, float64)
        "last_err": "",
        "last_ok_ts": 0.0,
        "rate_limited_until": 0.0,
        "api_calls": 0,
        "supa_hits": 0,
        "ram_hits": 0,
    }


def _gemini_api_key() -> str:
    # 1. Streamlit secrets [gemini] api_key / key
    try:
        sec = st.secrets
        if "gemini" in sec:
            g = sec["gemini"]
            k = str(g.get("api_key", "") or g.get("key", "") or "").strip()
            if k:
                return k
        for top_k in ("GEMINI_API_KEY", "gemini_api_key"):
            if top_k in sec:
                k = str(sec[top_k] or "").strip()
                if k:
                    return k
    except Exception:
        pass
    # 2. Environment variable fallback
    return str(os.environ.get("GEMINI_API_KEY", "") or "").strip()


def _supabase_creds() -> tuple:
    try:
        url, key = leaderboard_store._supabase_creds()
    except Exception:
        return "", ""
    url = (url or "").strip().rstrip("/")
    if url.endswith("/rest/v1"):
        url = url[:-8].rstrip("/")
    return url, (key or "").strip()


def is_gemini_enabled() -> bool:
    return bool(_gemini_api_key())


def is_cache_enabled() -> bool:
    url, key = _supabase_creds()
    return bool(url and key)


def _norm_vec(values):
    try:
        arr = np.asarray(values, dtype=np.float64)
        if arr.ndim != 1 or arr.shape[0] != EMBED_DIMS:
            return None
        if not np.all(np.isfinite(arr)):
            return None
        nrm = float(np.linalg.norm(arr))
        if nrm <= 1e-12:
            return None
        return arr / nrm
    except Exception:
        return None


def _ram_put(key: str, vec: np.ndarray) -> None:
    st_mem = _runtime_state()
    ram = st_mem["ram"]
    if len(ram) >= MAX_RAM_ENTRIES and key not in ram:
        # Evict oldest ~10% entries (preserve __tgt__ and anchor keys first)
        drop_n = max(1, MAX_RAM_ENTRIES // 10)
        removed = 0
        for k in list(ram.keys()):
            if k.startswith("__tgt__:") or k in CALIBRATION_ANCHORS:
                continue
            ram.pop(k, None)
            removed += 1
            if removed >= drop_n:
                break
    ram[key] = vec.astype(np.float32)


def _http_json(method: str, url: str, headers: dict, payload=None, timeout: float = 6.5) -> tuple:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8").strip()
            return True, (json.loads(raw) if raw else {}), resp.status
    except urllib.error.HTTPError as e:
        try:
            raw = e.read().decode("utf-8").strip()
            body = json.loads(raw) if raw else {}
        except Exception:
            body = {}
        err_obj = body.get("error") if isinstance(body, dict) else None
        if isinstance(err_obj, dict):
            msg = err_obj.get("message") or str(err_obj)
        else:
            msg = (
                (body.get("message") if isinstance(body, dict) else None)
                or (body.get("msg") if isinstance(body, dict) else None)
                or str(err_obj or f"HTTP {e.code}")
            )
        return False, {"error": str(msg), "status": e.code}, e.code
    except Exception as e:
        return False, {"error": str(e), "status": 0}, 0


def _supa_headers(key: str, prefer: str = "") -> dict:
    h = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if prefer:
        h["Prefer"] = prefer
    return h


def _escape_postgrest_val(val: str) -> str:
    return '"' + val.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _fetch_supabase_batch(keys: list) -> dict:
    """Fetch cached 768D vectors from Supabase public.word_embeddings for a batch of keys."""
    url, key = _supabase_creds()
    if not url or not key or not keys:
        return {}
    clean_keys = [k for k in keys if 1 <= len(k) <= 80]
    if not clean_keys:
        return {}
    out = {}
    for i in range(0, len(clean_keys), 30):
        chunk = clean_keys[i : i + 30]
        quoted = ",".join(_escape_postgrest_val(c) for c in chunk)
        q_phrase = urllib.parse.quote(f"in.({quoted})", safe="(),")
        q_model = urllib.parse.quote(GEMINI_MODEL, safe="")
        endpoint = (
            f"{url}/rest/v1/word_embeddings"
            f"?phrase={q_phrase}&model=eq.{q_model}&dims=eq.{EMBED_DIMS}&select=phrase,vec"
        )
        ok, rows, _ = _http_json("GET", endpoint, _supa_headers(key), timeout=5.0)
        if ok and isinstance(rows, list):
            for row in rows:
                ph = str(row.get("phrase", "") or "")
                v = _norm_vec(row.get("vec"))
                if ph and v is not None:
                    out[ph] = v
                    _ram_put(ph, v)
    return out


def _save_supabase_vector(phrase_key: str, vec: np.ndarray) -> bool:
    """Persist a 768D vector to Supabase public.word_embeddings (ignore duplicates safely)."""
    url, key = _supabase_creds()
    if not url or not key or not (1 <= len(phrase_key) <= 80):
        return False
    payload = {
        "phrase": phrase_key,
        "model": GEMINI_MODEL,
        "dims": EMBED_DIMS,
        "vec": [round(float(x), 6) for x in vec.tolist()],
    }
    ok, _, _ = _http_json(
        "POST",
        f"{url}/rest/v1/word_embeddings?on_conflict=phrase",
        _supa_headers(key, prefer="resolution=ignore-duplicates,return=minimal"),
        payload,
        timeout=5.0,
    )
    return ok


def _embed_via_gemini(text: str):
    """Call Gemini API gemini-embedding-2 (768D auto-normalized) for one text input."""
    st_mem = _runtime_state()
    api_key = _gemini_api_key()
    if not api_key:
        return None
    now = time.time()
    if now < st_mem["rate_limited_until"]:
        return None
    clean_text = " ".join(str(text or "").strip().split())
    if not clean_text:
        return None

    payload = {
        "model": f"models/{GEMINI_MODEL}",
        "content": {"parts": [{"text": clean_text}]},
        "outputDimensionality": EMBED_DIMS,
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    ok, data, status = _http_json("POST", GEMINI_ENDPOINT, headers, payload, timeout=7.0)
    st_mem["api_calls"] += 1
    if not ok:
        err = data.get("error", f"HTTP {status}") if isinstance(data, dict) else f"HTTP {status}"
        st_mem["last_err"] = f"({status}) {str(err)[:110]}"
        if status == 429:
            st_mem["rate_limited_until"] = now + RATE_LIMIT_COOLDOWN_SEC
        return None

    emb = data.get("embedding") if isinstance(data, dict) else None
    vals = emb.get("values") if isinstance(emb, dict) else None
    vec = _norm_vec(vals)
    if vec is None:
        st_mem["last_err"] = "Unexpected embedding response shape"
        return None
    st_mem["last_err"] = ""
    st_mem["last_ok_ts"] = now
    return vec


def normalize_cache_phrase(phrase: str) -> str:
    """Normalize a player guess for cache lookup while preserving numbers & spaces."""
    s = (phrase or "").strip().lower()
    s = re.sub(r"['’`]", "", s)
    s = re.sub(r"[^a-z0-9\s-]", " ", s)
    s = s.replace("-", " ")
    s = " ".join(s.split())
    return s[:80]


def is_valid_oov_guess(phrase: str) -> bool:
    """Reject empty strings, pure punctuation/numbers, or huge essays before calling Gemini."""
    clean = normalize_cache_phrase(phrase)
    if not clean or len(clean) < 2 or len(clean) > 48:
        return False
    toks = clean.split()
    if len(toks) > 5:
        return False
    letters = sum(1 for c in clean if c.isalpha())
    return letters >= 2


def get_phrase_vector(phrase: str, embed_text=None, cache_key=None) -> tuple:
    """
    Fetch/embed a 768D unit vector for a phrase or entity card.
    Returns (unit_float64_vec_or_None, source_str) where source_str in ('ram', 'supabase', 'gemini', 'none').
    """
    st_mem = _runtime_state()
    key = (cache_key or normalize_cache_phrase(phrase)).strip()[:80]
    if not key:
        return None, "none"

    # Tier 1: In-process RAM cache (< 0.05 ms)
    cached = st_mem["ram"].get(key)
    if cached is not None:
        st_mem["ram_hits"] += 1
        return cached.astype(np.float64), "ram"

    # Tier 2: Supabase word_embeddings cache
    if is_cache_enabled():
        got = _fetch_supabase_batch([key])
        if key in got:
            st_mem["supa_hits"] += 1
            return got[key].astype(np.float64), "supabase"

    # Tier 3: Live Gemini Embedding 2 API call
    if not is_gemini_enabled():
        return None, "none"
    vec = _embed_via_gemini(embed_text if embed_text is not None else key)
    if vec is None:
        return None, "none"

    _ram_put(key, vec)
    if is_cache_enabled():
        _save_supabase_vector(key, vec)
    return vec, "gemini"


def _ensure_anchor_matrix():
    """Load/embed the 24 calibration anchor words once per server boot (1 batch Supabase query)."""
    st_mem = _runtime_state()
    if st_mem["anchors_loaded"] and st_mem["anchor_mat"] is not None:
        return st_mem["anchor_mat"]
    if not is_gemini_enabled():
        return None

    ram = st_mem["ram"]
    missing = [w for w in CALIBRATION_ANCHORS if w not in ram]
    if missing and is_cache_enabled():
        _fetch_supabase_batch(missing)
        missing = [w for w in CALIBRATION_ANCHORS if w not in ram]

    # Embed any still-missing anchors once and save permanently to Supabase
    for w in missing:
        vec = _embed_via_gemini(w)
        if vec is None:
            break
        _ram_put(w, vec)
        if is_cache_enabled():
            _save_supabase_vector(w, vec)

    vecs = [ram[w].astype(np.float64) for w in CALIBRATION_ANCHORS if w in ram]
    if len(vecs) >= 8:
        mat = np.vstack(vecs).astype(np.float64)
        st_mem["anchor_mat"] = mat
        st_mem["anchors_loaded"] = (len(vecs) == len(CALIBRATION_ANCHORS))
        return mat
    return None


def make_target_cache_key(category: str, target: str) -> str:
    cat_slug = re.sub(r"[^a-z0-9]+", "_", (category or "gen").strip().lower()).strip("_")
    tgt_slug = normalize_cache_phrase(target)
    raw = f"__tgt__:{cat_slug}:{tgt_slug}"
    if len(raw) <= 80:
        return raw
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:14]
    return f"__tgt__:{h}:{tgt_slug[:55]}"


def build_entity_card_text(category: str, target: str, clue: str = "", core=None, desc=None, card_text: str = "") -> str:
    """Construct a rich semantic Entity Card so proper nouns & titles embed with full meaning."""
    if card_text and str(card_text).strip():
        return str(card_text).strip()
    parts = [f"{target} ({category})"]
    if clue:
        parts.append(str(clue).strip())
    extras = []
    for lst, lim in ((core or [], 8), (desc or [], 6)):
        for w in list(lst)[:lim]:
            ws = str(w).strip()
            if ws and ws.lower() != target.lower() and ws not in extras:
                extras.append(ws)
    if extras:
        parts.append("Associated concepts: " + ", ".join(extras))
    return ". ".join(parts)


def get_target_context(category: str, target: str, clue: str = "", core=None, desc=None, card_text: str = ""):
    """
    Build calibrated 768D target vector + empirical baseline mean/std for a round target.
    Returns dict(g_t, g_mean, g_std, g_src) or None if Gemini is unavailable.
    """
    if not is_gemini_enabled():
        return None
    t_key = make_target_cache_key(category, target)
    card = build_entity_card_text(category, target, clue=clue, core=core, desc=desc, card_text=card_text)
    g_t, g_src = get_phrase_vector(target, embed_text=card, cache_key=t_key)
    if g_t is None:
        return None

    # Default empirical baseline for gemini-embedding-2 768D (refined via calibration anchors below)
    g_mean = 0.46
    g_std = 0.055
    anchor_mat = _ensure_anchor_matrix()
    if anchor_mat is not None and len(anchor_mat) >= 8:
        sims = anchor_mat @ g_t
        sims_sorted = np.sort(sims)
        trimmed = sims_sorted[1:-2] if len(sims_sorted) >= 12 else sims_sorted
        g_mean = float(np.mean(trimmed))
        g_std = max(float(np.std(trimmed)), 0.045)

    return {
        "g_t": g_t,
        "g_mean": g_mean,
        "g_std": g_std,
        "g_src": g_src,
    }


def cos_to_heat(cos: float, g_mean: float = 0.46, g_std: float = 0.055) -> float:
    """Map 768D gemini-embedding-2 cosine similarity to calibrated 0..98 Anvillion heat."""
    g_std = max(float(g_std), 0.045)
    z = (float(cos) - float(g_mean)) / g_std
    z_xp = [-1.5, 0.0, 1.0, 2.0, 3.2, 4.5, 6.0, 7.8, 9.5]
    z_fp = [0.0, 14.0, 28.0, 42.0, 58.0, 72.0, 84.0, 93.0, 98.0]
    gz = float(np.interp(z, z_xp, z_fp))

    rel = (float(cos) - float(g_mean)) / max(1.0 - float(g_mean), 0.25)
    r_xp = [-0.15, 0.0, 0.14, 0.28, 0.44, 0.60, 0.76, 0.90]
    r_fp = [0.0, 14.0, 30.0, 48.0, 66.0, 80.0, 91.0, 98.0]
    gr = float(np.interp(rel, r_xp, r_fp))

    return float(np.clip(0.50 * gz + 0.50 * gr, 0.0, 98.0))


def test_connection() -> dict:
    """Run a quick live self-test of Gemini Embedding 2 + Supabase cache."""
    if not is_gemini_enabled():
        return {"ok": False, "msg": "No [gemini] api_key found in Streamlit Secrets."}
    vec, src = get_phrase_vector("forge")
    if vec is None:
        err = _runtime_state().get("last_err") or "Gemini API request failed."
        return {"ok": False, "msg": f"Gemini test failed: {err}"}
    cache_txt = "Supabase cache ON" if is_cache_enabled() else "RAM-only cache"
    return {
        "ok": True,
        "msg": f"Gemini-2 (768D) OK! ('forge' via {src.upper()}, {cache_txt}, {len(_runtime_state()['ram'])} cached)",
    }


def get_status_summary() -> dict:
    st_mem = _runtime_state()
    gem = is_gemini_enabled()
    supa = is_cache_enabled()
    err = str(st_mem.get("last_err", "") or "")
    if gem and not err:
        label = "HYBRID · GEMINI-2 (768D)" + (" + CLOUD CACHE" if supa else " + RAM CACHE")
    elif gem and err:
        label = f"GEMINI-2 ERR: {err[:64]}"
    else:
        label = "LOCAL GLOVE (100D)"
    return {
        "gemini_ready": gem,
        "cache_ready": supa,
        "model": GEMINI_MODEL if gem else "glove-100d",
        "dims": EMBED_DIMS if gem else 100,
        "ram_cached": len(st_mem["ram"]),
        "api_calls": st_mem["api_calls"],
        "last_err": err,
        "label": label,
    }
