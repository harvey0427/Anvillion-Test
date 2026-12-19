# ---------------------------------------------------------------------------
# auth_store.py — Supabase GoTrue Auth & Per-User Cloud Profile Storage
#
# Zero extra dependencies! Uses Python's standard urllib.request with the
# exact same [supabase] url & anon key from Streamlit Secrets / env vars.
# Supports Nickname-only Sign Up & Login (no email required) by mapping
# nicknames cleanly to deterministic internal identifiers, while remaining
# backwards-compatible with any email accounts.
# ---------------------------------------------------------------------------
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request

import leaderboard_store

SYNTHETIC_DOMAIN = "forguess.app"


def is_auth_enabled() -> bool:
    return leaderboard_store.is_cloud_enabled()


def _creds():
    url, key = leaderboard_store._supabase_creds()
    url = (url or "").strip().rstrip("/")
    if url.endswith("/rest/v1"):
        url = url[:-8].rstrip("/")
    return url, (key or "").strip()


def is_synthetic_email(email: str) -> bool:
    return bool(email) and email.strip().lower().endswith("@" + SYNTHETIC_DOMAIN)


def nickname_to_email(identifier: str) -> tuple:
    """
    Convert a user's Nickname (or legacy email) to a valid Supabase auth email.
    Returns (email_or_none, error_or_none).
    """
    raw = (identifier or "").strip()
    if not raw:
        return None, "Please enter a nickname."
    # Backwards-compatible: allow legacy email login if user typed an '@'
    if "@" in raw:
        low = raw.lower()
        if "." not in low.split("@")[-1]:
            return None, "Please enter a valid nickname or email."
        return low, None
    if len(raw) < 2:
        return None, "Nickname must be at least 2 characters."
    if len(raw) > 20:
        return None, "Nickname must be 20 characters or fewer."
    slug = re.sub(r"[^a-z0-9]", "", raw.lower())
    if len(slug) < 2:
        # Fallback short hash for unicode/symbol-heavy nicknames so they still work!
        slug = "u" + hashlib.sha256(raw.lower().encode("utf-8")).hexdigest()[:10]
    return f"{slug}@{SYNTHETIC_DOMAIN}", None


def _http_json(method: str, endpoint: str, headers: dict, payload=None, timeout: int = 8) -> tuple:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(endpoint, data=data, headers=headers, method=method)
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
        msg = (
            body.get("msg")
            or body.get("error_description")
            or body.get("message")
            or body.get("error")
            or f"Request failed ({e.code})"
        )
        return False, {"error": str(msg), "status": e.code, "raw": body}, e.code
    except Exception as e:
        return False, {"error": f"Connection error: {e}"}, 0


def _auth_headers(key: str, access_token: str = "") -> dict:
    return {
        "apikey": key,
        "Authorization": f"Bearer {access_token or key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def signup(nickname: str, password: str, confirm_password: str = "") -> dict:
    """Register a new account using only Nickname + Password + Confirm Password."""
    url, key = _creds()
    if not url or not key:
        return {"ok": False, "error": "Cloud accounts require Supabase Secrets. Use Guest Mode for offline play."}
    nickname = (nickname or "").strip()[:20]
    email, err = nickname_to_email(nickname)
    if err:
        return {"ok": False, "error": err}
    if len(password or "") < 6:
        return {"ok": False, "error": "Password must be at least 6 characters."}
    if (confirm_password is not None) and (password != confirm_password):
        return {"ok": False, "error": "Passwords do not match. Please re-type and confirm."}

    ok, data, _ = _http_json(
        "POST",
        f"{url}/auth/v1/signup",
        _auth_headers(key),
        {"email": email, "password": password, "data": {"nickname": nickname}},
    )
    if not ok:
        emsg = str(data.get("error", "Sign up failed."))
        low = emsg.lower()
        if "already" in low or "exists" in low or "registered" in low:
            emsg = f"Nickname '{nickname}' is already taken. Try logging in or pick another!"
        elif "rate limit" in low:
            emsg = "Too many sign-ups right now. Please wait a minute or enter as Guest."
        return {"ok": False, "error": emsg}

    user = data.get("user") or (data if data.get("id") else {})
    uid = str(user.get("id", "") or "")
    token = str(data.get("access_token", "") or "")
    refresh = str(data.get("refresh_token", "") or "")
    if not token:
        return {
            "ok": False,
            "error": (
                "Supabase Email Confirmation is ON in your project. "
                "Turn OFF 'Confirm email' in Supabase -> Authentication -> Providers -> Email for instant nickname sign-up!"
            ),
        }
    return {
        "ok": True,
        "needs_confirm": False,
        "user_id": uid,
        "email": "" if is_synthetic_email(email) else email,
        "nickname": nickname,
        "access_token": token,
        "refresh_token": refresh,
    }


def login(identifier: str, password: str) -> dict:
    """Authenticate an existing account with Nickname (or legacy email) + Password."""
    url, key = _creds()
    if not url or not key:
        return {"ok": False, "error": "Cloud accounts require Supabase Secrets. Use Guest Mode for offline play."}
    if not (identifier or "").strip() or not password:
        return {"ok": False, "error": "Enter both your nickname and password."}
    email, err = nickname_to_email(identifier)
    if err:
        return {"ok": False, "error": err}

    ok, data, _ = _http_json(
        "POST",
        f"{url}/auth/v1/token?grant_type=password",
        _auth_headers(key),
        {"email": email, "password": password},
    )
    if not ok:
        err_msg = str(data.get("error", "Invalid login credentials."))
        low = err_msg.lower()
        if "invalid" in low:
            err_msg = "Incorrect nickname or password."
        elif "confirm" in low:
            err_msg = "Account needs confirmation in Supabase (disable 'Confirm email' in Auth settings)."
        return {"ok": False, "error": err_msg}

    user = data.get("user") or {}
    meta = user.get("user_metadata") or {}
    uid = str(user.get("id", "") or "")
    token = str(data.get("access_token", "") or "")
    refresh = str(data.get("refresh_token", "") or "")
    raw_email = str(user.get("email", email) or email)
    fallback_nick = identifier.strip().split("@")[0]
    nick = str(meta.get("nickname", "") or fallback_nick)[:20]
    return {
        "ok": True,
        "user_id": uid,
        "email": "" if is_synthetic_email(raw_email) else raw_email,
        "nickname": nick,
        "access_token": token,
        "refresh_token": refresh,
    }


def refresh_session(refresh_token: str) -> dict:
    """Refresh an expired Supabase access token cleanly."""
    url, key = _creds()
    if not url or not key or not refresh_token:
        return {"ok": False}
    ok, data, _ = _http_json(
        "POST",
        f"{url}/auth/v1/token?grant_type=refresh_token",
        _auth_headers(key),
        {"refresh_token": refresh_token},
    )
    if not ok or not data.get("access_token"):
        return {"ok": False}
    user = data.get("user") or {}
    meta = user.get("user_metadata") or {}
    raw_email = str(user.get("email", "") or "")
    nick = str(meta.get("nickname", "") or (raw_email.split("@")[0] if raw_email else "SMITH"))[:20]
    return {
        "ok": True,
        "user_id": str(user.get("id", "") or ""),
        "email": "" if is_synthetic_email(raw_email) else raw_email,
        "nickname": nick,
        "access_token": str(data.get("access_token", "") or ""),
        "refresh_token": str(data.get("refresh_token", refresh_token) or refresh_token),
    }


def forgot_password(email: str) -> dict:
    """Send a Supabase password-recovery email (for accounts linked to an email address)."""
    url, key = _creds()
    if not url or not key:
        return {"ok": False, "error": "Cloud accounts require Supabase Secrets."}
    email = (email or "").strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        return {"ok": False, "error": "Enter a valid email address. (Nickname-only accounts don't store an email—create a new nickname if forgotten.)"}
    ok, data, _ = _http_json(
        "POST",
        f"{url}/auth/v1/recover",
        _auth_headers(key),
        {"email": email},
    )
    if not ok:
        return {"ok": False, "error": data.get("error", "Could not send reset email.")}
    return {
        "ok": True,
        "message": "Reset link sent! Check your inbox (and spam folder) to set a new password.",
    }


def load_cloud_profile(user_id: str, access_token: str) -> dict:
    """Fetch this authenticated user's saved profile from public.profiles."""
    url, key = _creds()
    if not url or not key or not user_id or not access_token:
        return {}
    uid_q = urllib.parse.quote(user_id, safe="")
    ok, rows, _ = _http_json(
        "GET",
        f"{url}/rest/v1/profiles?user_id=eq.{uid_q}&select=nickname,data&limit=1",
        _auth_headers(key, access_token),
    )
    if ok and isinstance(rows, list) and rows:
        row = rows[0]
        blob = row.get("data") if isinstance(row.get("data"), dict) else {}
        if row.get("nickname"):
            blob["name"] = str(row["nickname"])[:20]
        return blob
    return {}


def save_cloud_profile_detail(user_id: str, access_token: str, nickname: str, blob: dict) -> tuple:
    """Upsert this authenticated user's profile in public.profiles. Returns (ok, err_msg)."""
    url, key = _creds()
    if not url or not key:
        return False, "Missing Supabase URL or anon key"
    if not user_id or not access_token:
        return False, "Missing user_id or access_token"
    headers = _auth_headers(key, access_token)
    headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
    payload = {
        "user_id": user_id,
        "nickname": str(nickname or blob.get("name", "SMITH"))[:20] or "SMITH",
        "data": blob if isinstance(blob, dict) else {},
    }
    ok, data, status = _http_json("POST", f"{url}/rest/v1/profiles?on_conflict=user_id", headers, payload)
    if ok:
        return True, ""
    err = str(data.get("error", f"HTTP {status}")) if isinstance(data, dict) else f"HTTP {status}"
    return False, f"({status}) {err}"


def save_cloud_profile(user_id: str, access_token: str, nickname: str, blob: dict) -> bool:
    ok, _ = save_cloud_profile_detail(user_id, access_token, nickname, blob)
    return ok


def save_cloud_profile_safe(auth: dict, nickname: str, blob: dict) -> tuple:
    """Upsert cloud profile and auto-refresh expired JWT once on failure. Returns (ok, refreshed, err_msg)."""
    if not isinstance(auth, dict) or auth.get("mode") != "account":
        return False, False, "Not signed into a cloud account"
    uid = str(auth.get("user_id", "") or "")
    tok = str(auth.get("access_token", "") or "")
    if not uid or not tok:
        return False, False, "Session missing user_id or token"
    ok1, err1 = save_cloud_profile_detail(uid, tok, nickname, blob)
    if ok1:
        return True, False, ""
    ref_tok = str(auth.get("refresh_token", "") or "")
    if ref_tok:
        ref = refresh_session(ref_tok)
        if ref.get("ok"):
            auth["access_token"] = ref["access_token"]
            auth["refresh_token"] = ref["refresh_token"]
            if ref.get("user_id"):
                auth["user_id"] = ref["user_id"]
            ok2, err2 = save_cloud_profile_detail(auth["user_id"], auth["access_token"], nickname, blob)
            return ok2, True, err2
    return False, False, err1
