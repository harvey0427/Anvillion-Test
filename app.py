# ---------------------------------------------------------------------------
# app.py — ANVILLION Native Vercel FastAPI Backend Entrypoint
#
# Local dev:
#   pip install -r requirements.txt
#   uvicorn app:app --reload --port 8000
#
# Vercel production:
#   Automatically detected as FastAPI entrypoint exporting `app`.
#   Static frontend & pixel art in `public/` are served directly from Vercel CDN.
# ---------------------------------------------------------------------------
import os
import re
from typing import Any, Dict, Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

import auth_store
import forge_engine
import leaderboard_store
import trials_store

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.join(HERE, "public")
FALLBACK_UI_DIR = os.path.join(HERE, "forge_ui")

app = FastAPI(title="Anvillion API", docs_url=None, redoc_url=None)


class EventBody(BaseModel):
    session_token: Optional[str] = None
    event: Optional[Dict[str, Any]] = None


class LabBody(BaseModel):
    session_token: Optional[str] = None
    params: Optional[Dict[str, Any]] = None


def _run_bg_item(fn, args, kwargs) -> None:
    try:
        fn(*args, **kwargs)
    except Exception:
        pass


@app.get("/api/health")
def api_health():
    eng = forge_engine.engine
    return {
        "ok": True,
        "engine_status": eng.get("status"),
        "vocab": len(eng.get("words", [])),
        "categories": len(eng.get("clues", [])),
        "cloud_leaderboard": leaderboard_store.backend_mode(),
        "cloud_auth": auth_store.is_auth_enabled(),
        "cloud_trials": trials_store.is_cloud_ready(),
        "vercel": bool(os.environ.get("VERCEL")),
    }


@app.post("/api/event")
def api_event(body: EventBody, background_tasks: BackgroundTasks):
    state, new_token, bg_list = forge_engine.run_event_request(body.session_token, body.event)
    for fn, args, kwargs in bg_list:
        background_tasks.add_task(_run_bg_item, fn, args, kwargs)
    return JSONResponse(
        {"state": state, "session_token": new_token},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/lab")
def api_lab(body: LabBody, background_tasks: BackgroundTasks):
    lab, new_token, bg_list = forge_engine.run_lab_request(body.session_token, body.params)
    for fn, args, kwargs in bg_list:
        background_tasks.add_task(_run_bg_item, fn, args, kwargs)
    return JSONResponse(
        {"lab": lab, "session_token": new_token},
        headers={"Cache-Control": "no-store"},
    )


# Local development static file serving ONLY (on Vercel, `public/` is served directly from Edge CDN!)
if not os.environ.get("VERCEL"):
    @app.get("/")
    def local_index():
        for cand in (os.path.join(PUBLIC_DIR, "index.html"), os.path.join(FALLBACK_UI_DIR, "index.html")):
            if os.path.isfile(cand):
                return FileResponse(cand, media_type="text/html; charset=utf-8")
        raise HTTPException(status_code=404, detail="index.html not found")

    @app.get("/assets/{asset_path:path}")
    def local_assets(asset_path: str):
        safe_rel = os.path.normpath(asset_path).lstrip(os.sep)
        if safe_rel.startswith(".."):
            raise HTTPException(status_code=400, detail="Invalid asset path")
        for base in (os.path.join(PUBLIC_DIR, "assets"), os.path.join(FALLBACK_UI_DIR, "assets")):
            full = os.path.abspath(os.path.join(base, safe_rel))
            if full.startswith(os.path.abspath(base)) and os.path.isfile(full):
                return FileResponse(full)
        raise HTTPException(status_code=404, detail="Asset not found")

    @app.get("/manifest.json")
    def local_manifest():
        p = os.path.join(PUBLIC_DIR, "manifest.json")
        if os.path.isfile(p):
            return FileResponse(p, media_type="application/manifest+json")
        raise HTTPException(status_code=404, detail="manifest.json not found")

    @app.get("/sw.js")
    def local_sw():
        p = os.path.join(PUBLIC_DIR, "sw.js")
        if os.path.isfile(p):
            return FileResponse(p, media_type="application/javascript")
        raise HTTPException(status_code=404, detail="sw.js not found")

    @app.get("/favicon.ico")
    def local_favicon():
        p = os.path.join(PUBLIC_DIR, "favicon.ico")
        if os.path.isfile(p):
            return FileResponse(p, media_type="image/x-icon")
        raise HTTPException(status_code=404, detail="favicon.ico not found")

    @app.get("/{room_code}")
    def local_room_index(room_code: str):
        if re.fullmatch(r"[A-Za-z0-9]{4}", room_code or ""):
            for cand in (os.path.join(PUBLIC_DIR, "index.html"), os.path.join(FALLBACK_UI_DIR, "index.html")):
                if os.path.isfile(cand):
                    return FileResponse(cand, media_type="text/html; charset=utf-8")
        raise HTTPException(status_code=404, detail="Not found")
