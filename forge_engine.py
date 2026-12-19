# ---------------------------------------------------------------------------
# ANVILLION — Forge the Word (a Linear Algebra word deduction game)
#
#   pip install -r requirements.txt
#   Run locally:  streamlit run app.py
#   Deploy online: see DEPLOY_GUIDE.md
# ---------------------------------------------------------------------------
import copy
import importlib
import difflib
import json
import math
import os
import random
import re
import threading
import time
import unicodedata
from datetime import datetime, timedelta

import base64
from contextvars import ContextVar
from functools import lru_cache
import hashlib
import hmac
import zlib

import numpy as np

import forge_data
import hint_library
import word_expansion
import uuid

import auth_store
import leaderboard_store
import trials_store
import linalg_lab

HERE = os.path.dirname(os.path.abspath(__file__))
_IS_VERCEL = bool(os.environ.get("VERCEL"))
_RUNTIME_DIR = "/tmp/anvillion_runtime" if _IS_VERCEL else HERE
if _IS_VERCEL:
    try:
        os.makedirs(_RUNTIME_DIR, exist_ok=True)
    except OSError:
        pass

GAME_NAME = "ANVILLION"

# ---- Per-request ContextVar Session & Background Task Scheduler (100% concurrency-safe!) ----
class _SessionDict(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name)

    def __setattr__(self, name, value):
        self[name] = value

    def __delattr__(self, name):
        try:
            del self[name]
        except KeyError:
            raise AttributeError(name)


_CURRENT_SS: ContextVar = ContextVar("_anvillion_ss", default=None)
_CURRENT_BG: ContextVar = ContextVar("_anvillion_bg", default=None)


class _SessionProxy:
    def _s(self):
        cur = _CURRENT_SS.get()
        if cur is None:
            cur = _new_session_dict()
            _CURRENT_SS.set(cur)
        return cur

    def __getattr__(self, name):
        return getattr(self._s(), name)

    def __setattr__(self, name, value):
        setattr(self._s(), name, value)

    def __delattr__(self, name):
        delattr(self._s(), name)

    def __getitem__(self, key):
        return self._s()[key]

    def __setitem__(self, key, value):
        self._s()[key] = value

    def __delitem__(self, key):
        del self._s()[key]

    def __contains__(self, key):
        return key in self._s()

    def get(self, key, default=None):
        return self._s().get(key, default)

    def setdefault(self, key, default=None):
        return self._s().setdefault(key, default)

    def pop(self, key, *args):
        return self._s().pop(key, *args)

    def keys(self):
        return self._s().keys()


ss = _SessionProxy()


def _schedule_bg(fn, *args, **kwargs) -> bool:
    """Queue cloud write on FastAPI BackgroundTasks if inside an HTTP request, else run in daemon thread."""
    bg_list = _CURRENT_BG.get()
    if bg_list is not None:
        bg_list.append((fn, args, kwargs))
        return True
    threading.Thread(target=fn, args=args, kwargs=kwargs, daemon=True).start()
    return True


if hasattr(trials_store, "register_bg_scheduler"):
    trials_store.register_bg_scheduler(_schedule_bg)

# ===========================================================================
# CONFIG - tune everything here
# ===========================================================================
CFG_VERSION = 6
DAILY_ROUNDS = 7
LEVEL_PLAN = [(1, 3), (2, 2), (3, 2)]
REVEAL_SECONDS = 3.0
REVEAL_SECONDS_FAST = 1.15
ATTEMPTS_FIXED = 5
DEFAULT_CFG = {"time": 30, "attempts": ATTEMPTS_FIXED, "lives": 5, "hints": 4}
DAILY_CFG = {"time": 30, "attempts": ATTEMPTS_FIXED, "lives": 0, "hints": 2}
DAILY_WORD_ATTEMPTS = 30
DAILY_WORD_CFG = {"time": 0, "attempts": DAILY_WORD_ATTEMPTS, "lives": 0, "hints": 0}
# Penalizing 3-stage One-Word hint costs: 5 + 9 + 13 = 27 tries spent -> leaves 3 attempts left total out of 30!
ONE_WORD_HINT_COSTS = {1: 5, 2: 9, 3: 13}
ONE_WORD_MIN_TRIES_LEFT = 3


def _one_word_stage_meta(stage: int):
    meta = hint_library.get_stage_meta(stage)
    if not meta:
        return None
    out = dict(meta)
    if int(stage) in ONE_WORD_HINT_COSTS:
        out["cost"] = int(ONE_WORD_HINT_COSTS[int(stage)])
    return out

# Unlimited Mode Difficulty Presets (all game systems adapt dynamically!)
DIFFICULTIES = {
    "easy": {
        "id": "easy",
        "name": "APPRENTICE",
        "short": "EASY",
        "desc": "Forgiving forge — extra time, more hearts, and gentle ramp.",
        "color": "#34D399",
        "time": 45,
        "lives": 7,
        "hints": 6,
        "attempts": 6,
        "diff_mult": 0.90,
    },
    "normal": {
        "id": "normal",
        "name": "BLACKSMITH",
        "short": "NORMAL",
        "desc": "Classic balanced forge with progressive difficulty ramp.",
        "color": "#FFB733",
        "time": 30,
        "lives": 5,
        "hints": 4,
        "attempts": 5,
        "diff_mult": 1.00,
    },
    "hard": {
        "id": "hard",
        "name": "MASTERWORK",
        "short": "HARD",
        "desc": "High stakes! Tight clock, fewer tries, tougher words, 1.35x score.",
        "color": "#FF4D6D",
        "time": 20,
        "lives": 3,
        "hints": 2,
        "attempts": 4,
        "diff_mult": 1.35,
    },
    "custom": {
        "id": "custom",
        "name": "CUSTOM FORGE",
        "short": "CUSTOM",
        "desc": "",
        "color": "#00E8FF",
        "time": None,
        "lives": None,
        "hints": None,
        "attempts": 5,
        "diff_mult": 1.00,
    },
}

MAX_EXTRA_HINTS_DAILY = 2
MAX_EXTRA_HINTS_UNLIMITED = 2
HINT_COST = 0

POWERUP_STREAK_START = 8
POWERUP_STREAK_MIN = 3
POWERUP_STREAK_STEP = POWERUP_STREAK_START
MAX_GOLDEN_LIVES = 3
POWERUP_BONUS_HINTS = 3
POWERUP_BONUS_MULT = 0.25

STRIKE_RUSH_TRIGGER_FORGES = 5
STRIKE_RUSH_DURATION_FORGES = 5
STRIKE_RUSH_MULT_BONUS = 0.50
STRIKE_RUSH_STREAK_GAIN = 2

SOLVED_BASE = 92
UNSOLVED_MAX = 65
UNSOLVED_EXPONENT = 1.5
TIME_BONUS_PER_ROUND = 10

STREAK_TIERS = [
    (0,  "COLD IRON", 1.00, "#8A7C78"),
    (1,  "SPARK",     1.10, "#00E8FF"),
    (3,  "KINDLED",   1.20, "#FFD166"),
    (5,  "BLAZING",   1.35, "#FF8200"),
    (8,  "INFERNO",   1.50, "#FF3B3B"),
    (10, "WHITE HOT", 1.75, "#FFF3B0"),
]

# 10 Curated Themed Packs (base forge_data + modular word_packs/ Mega Library!)
THEMED_PACKS = [
    {
        "id": "world",
        "name": "WORLD & GEOGRAPHY",
        "desc": "Countries, cities, wonders, rivers & landforms",
        "color": "#38BDF8",
        "categories": {
            "A country", "A famous city", "A famous landmark or wonder",
            "A river, sea, or geographic region", "A natural landform",
            "A famous place or city", "A world wonder or landmark",
        },
    },
    {
        "id": "history",
        "name": "HISTORY, MYTH & ARTS",
        "desc": "Legends, historical figures, eras, festivals & phrases",
        "color": "#F59E0B",
        "categories": {
            "A famous historical figure", "A mythological or literary figure",
            "A mythical or legendary being", "A historical era or movement",
            "A holiday, festival, or event", "A literary or artistic form",
            "A historical weapon or defense", "A genre of music or dance",
            "History, culture, or phrase",
        },
    },
    {
        "id": "science",
        "name": "SCIENCE, SPACE & TECH",
        "desc": "Cosmos, sciences, computing, minerals & phenomena",
        "color": "#A78BFA",
        "categories": {
            "Something in space", "Science or measurement gear",
            "A field of study or science", "Modern technology or computing",
            "A rock, mineral, or metal", "A unit of measurement",
            "An abstract concept or phenomenon", "Space, science, or tech",
        },
    },
    {
        "id": "language",
        "name": "VERBS, TRAITS & FEELINGS",
        "desc": "Action verbs, mental verbs, adjectives & emotions",
        "color": "#FB7185",
        "categories": {
            "A physical action (verb)", "A mental or creative action (verb)",
            "A descriptive adjective", "A feeling or human emotion",
        },
    },
    {
        "id": "nature",
        "name": "FOOD, WILDLIFE & NATURE",
        "desc": "Animals, sea life, birds, plants, weather & famous dishes",
        "color": "#34D399",
        "categories": {
            "A fruit", "A vegetable or herb", "A dessert or sweet",
            "A drink or beverage", "A bread, pastry, or dish",
            "A famous food or drink", "A wild creature (multi-word)",
            "An animal on land", "A sea creature", "A bird",
            "A reptile, amphibian, or bug", "A tree or plant",
            "A weather event or climate",
        },
    },
    {
        "id": "craft",
        "name": "WORKSHOP, PLAY & LIFE",
        "desc": "Tools, instruments, sports, rides, vehicles, homes & icons",
        "color": "#FB923C",
        "categories": {
            "A tool or workshop item", "A musical instrument",
            "A piece of clothing", "A land vehicle", "A water or air vehicle",
            "A kitchen or cooking item", "A job or role",
            "A part of the human body", "A building or place",
            "A room or part of a house", "A classic game or pastime",
            "A fabric or material", "A vintage or everyday gadget",
            "A sport", "A winter or outdoor activity",
            "A sport, game, or ride", "An iconic object or creation",
        },
    },
    {
        "id": "pop",
        "name": "POP CULTURE & MEDIA",
        "desc": "Movies, TV, superheroes, games, anime, music & internet",
        "color": "#F472B6",
        "categories": {
            "A movie or TV series",
            "A superhero or fictional character",
            "A video game or franchise",
            "A music icon or band",
            "An anime or animated classic",
            "Fictional worlds, items & internet",
        },
    },
    {
        "id": "sports",
        "name": "SPORTS & COMPETITION",
        "desc": "Basketball, football, combat, Olympics, arenas & legends",
        "color": "#EF4444",
        "categories": set(),
    },
    {
        "id": "cuisine",
        "name": "WORLD CUISINE & STREET FOOD",
        "desc": "Global dishes, street eats, spices, sweets & cafe culture",
        "color": "#F97316",
        "categories": set(),
    },
    {
        "id": "pinoy",
        "name": "PINOY & ASIAN CULTURE",
        "desc": "Philippine icons, folklore, OPM, festivals & Asian heritage",
        "color": "#06B6D4",
        "categories": set(),
    },
]
for _pk in THEMED_PACKS:
    _extra_cats = getattr(word_expansion, "EXTRA_PACK_CATEGORIES", {}).get(_pk["id"])
    if _extra_cats:
        _pk["categories"] = set(_pk["categories"]) | set(_extra_cats)
PACK_BY_ID = {p["id"]: p for p in THEMED_PACKS}

# Filipino / Pinoy library is excluded from all default modes and only accessible
# when explicitly chosen in Categories (normal) or MoltenTrials Categories!
DEFAULT_EXCLUDED_PACK_IDS = ("pinoy",)
DEFAULT_EXCLUDED_CATEGORIES = set()
for _ex_pid in DEFAULT_EXCLUDED_PACK_IDS:
    _ex_pk = PACK_BY_ID.get(_ex_pid)
    if _ex_pk:
        DEFAULT_EXCLUDED_CATEGORIES.update(_ex_pk.get("categories") or ())


def _is_default_clue_allowed(clue_obj: dict) -> bool:
    """Return True if a category is eligible in default (non-explicit-pack) game modes."""
    return str((clue_obj or {}).get("category", "") or "") not in DEFAULT_EXCLUDED_CATEGORIES


def _normalize_pack_ids(pack_ids=None, pack_id: str = "") -> list:
    """Normalize single pack_id or list of pack_ids into deduplicated valid PACK_BY_ID keys."""
    out = []
    seen = set()
    if isinstance(pack_ids, (list, tuple, set)):
        for raw in pack_ids:
            pid = str(raw or "").strip().lower()
            if pid in PACK_BY_ID and pid not in seen:
                seen.add(pid)
                out.append(pid)
    pid_single = str(pack_id or "").strip().lower()
    if pid_single in PACK_BY_ID and pid_single not in seen:
        out.append(pid_single)
    return out


def _categories_for_pack_ids(pack_ids: list) -> set:
    cats = set()
    for pid in (pack_ids or []):
        pk = PACK_BY_ID.get(pid)
        if pk:
            cats.update(pk.get("categories") or ())
    return cats


def _pack_label_for(pack_ids: list) -> str:
    pids = _normalize_pack_ids(pack_ids)
    if not pids:
        return "CATEGORIES"
    if len(pids) == 1:
        return str(PACK_BY_ID[pids[0]].get("name", pids[0].upper()))
    if len(pids) >= len(THEMED_PACKS):
        return "ALL REALMS"
    return f"{len(pids)} REALMS"

# Per-realm subcategory text colors (high-contrast palette synced with THEMED_PACKS)
PACK_TEXT_COLORS = {
    "world": "#38BDF8",
    "history": "#F59E0B",
    "science": "#A78BFA",
    "language": "#FB7185",
    "nature": "#34D399",
    "craft": "#FB923C",
    "pop": "#F472B6",
    "sports": "#F87171",
    "cuisine": "#FF8C42",
    "pinoy": "#22D3EE",
}
CATEGORY_COLOR_MAP = {}
for _pk in THEMED_PACKS:
    _pcol = PACK_TEXT_COLORS.get(_pk["id"], _pk.get("color", "#FFB733"))
    for _cname in _pk.get("categories") or ():
        CATEGORY_COLOR_MAP[str(_cname).strip().lower()] = _pcol


def category_color_for(category: str) -> str:
    """Return the realm theme color for any subcategory name."""
    cl = str(category or "").strip().lower()
    if not cl:
        return "#FFB733"
    hit = CATEGORY_COLOR_MAP.get(cl)
    if hit:
        return hit
    if any(k in cl for k in ("filipino", "philippine", "pinoy", "merienda", "opm", "asian")):
        return PACK_TEXT_COLORS["pinoy"]
    if any(k in cl for k in ("street food", "japanese or korean", "italian, mexican", "spice, sauce", "famous dessert", "coffee, tea", "cheese", "noodle", "dumpling", "baked")):
        return PACK_TEXT_COLORS["cuisine"]
    if any(k in cl for k in ("sport", "basketball", "football", "combat", "martial", "olympic", "tournament", "league", "stadium", "arena", "athlete", "scoring")):
        return PACK_TEXT_COLORS["sports"]
    if any(k in cl for k in ("movie", "tv series", "superhero", "fictional", "video game", "franchise", "music icon", "band", "anime", "animated", "internet", "cartoon")):
        return PACK_TEXT_COLORS["pop"]
    if any(k in cl for k in ("country", "city", "capital", "landmark", "wonder", "river", "sea", "geographic", "landform", "island", "peninsula", "coast", "destination")):
        return PACK_TEXT_COLORS["world"]
    if any(k in cl for k in ("historical", "history", "myth", "legendary", "era", "movement", "holiday", "festival", "tradition", "literary", "artistic", "weapon", "genre", "civilization", "empire", "explorer", "currency")):
        return PACK_TEXT_COLORS["history"]
    if any(k in cl for k in ("space", "science", "technology", "computing", "rock", "mineral", "metal", "element", "compound", "measurement", "abstract", "phenomenon", "biology", "anatomy", "physics")):
        return PACK_TEXT_COLORS["science"]
    if any(k in cl for k in ("verb", "adjective", "feeling", "emotion", "mood", "trait", "virtue", "personality")):
        return PACK_TEXT_COLORS["language"]
    if any(k in cl for k in ("fruit", "vegetable", "herb", "dessert", "sweet", "drink", "beverage", "bread", "pastry", "dish", "food", "animal", "creature", "bird", "reptile", "amphibian", "bug", "insect", "tree", "plant", "flower", "weather", "climate")):
        return PACK_TEXT_COLORS["nature"]
    if any(k in cl for k in ("tool", "workshop", "instrument", "clothing", "garment", "vehicle", "kitchen", "job", "role", "body", "building", "room", "house", "game", "pastime", "fabric", "material", "gadget", "outdoor", "object", "creation", "craft")):
        return PACK_TEXT_COLORS["craft"]
    return "#FFB733"
try:
    trials_store.register_category_packs(THEMED_PACKS)
except Exception:
    pass

RANK_ANCHORS = [(1, 97), (5, 92), (20, 84), (75, 73), (250, 59), (800, 43), (2500, 26), (8000, 14)]
CORE_HEAT = 78
DESC_HEAT = 68
DESC_GENERIC_HEAT = 48
DESC_SYN_HEAT = 62
LOOSE_HEAT = 52
PARTIAL_WORD_HEAT = 80
SIBLING_CAP = 79
DIRECT_UMBRELLA_FLOOR = 64
DIRECT_UMBRELLA_CAP = 69
MACRO_UMBRELLA_FLOOR = 52
MACRO_UMBRELLA_CAP = 59
CATEGORY_HYPERNYM_CAP = 68
HYPERNYM_NO_CLUE_CAP = 68
BROAD_HYPERNYM_CAP = 59
ONTOLOGY_TRUE_BASE = 54
ONTOLOGY_TRUE_CAP = 58
ONTOLOGY_FALSE_CAP = 16
CLOSE_COUNTERPART_CAP = 38
DISTANT_COUNTERPART_CAP = 25
FILLER_CAP = 12
GENERIC_TRAIT_CAP = 60
CONTRAST_CAP = 20
FALLBACK_VEC_HEAT = 15
MIN_TARGETS_PER_CLUE = 4

DATA_DIR = os.path.join(HERE, "data")
PLAYER_FILE = os.path.join(_RUNTIME_DIR, "player.json")
ADMIN_CODES_FILE = os.path.join(_RUNTIME_DIR, "admin_codes.json")
SUPER_ADMIN_CODES_FILE = os.path.join(_RUNTIME_DIR, "super_admin_codes.json")
SKIN_RESET_QUEUE_FILE = os.path.join(_RUNTIME_DIR, "skin_reset_queue.json")
SKIN_GIFT_QUEUE_FILE = os.path.join(_RUNTIME_DIR, "skin_gift_queue.json")
REDEEMED_GIFT_CODES_FILE = os.path.join(_RUNTIME_DIR, "redeemed_gift_codes.json")
NORMAL_SKIN_STREAK_REQ = 30
NORMAL_SKIN_RUSH_REQ = 10000
APP_VERSION = "16.19.39"


def _resolve_default_admin_code() -> str:
    raw = (
        os.environ.get("ANVILLION_ADMIN_CODE")
        or os.environ.get("ANVILLION_OWNER_ADMIN_CODE")
        or os.environ.get("FORGUESS_ADMIN_CODE")
        or os.environ.get("FORGUESS_OWNER_ADMIN_CODE")
        or ""
    ).strip().lower().replace("_", "-").replace(" ", "-")
    raw = "".join(ch for ch in raw if ch.isalnum() or ch == "-")
    while "--" in raw:
        raw = raw.replace("--", "-")
    raw = raw.strip("-")
    if raw:
        suf = raw[6:].strip("-") if raw.startswith("admin-") else raw
        if 2 <= len(suf) <= 24:
            return f"admin-{suf}"
    return "admin-nym"


DEFAULT_ADMIN_CODE = _resolve_default_admin_code()
ALPHA = "abcdefghijklmnopqrstuvwxyz"
STOP_WORDS = forge_data.STOP_WORDS

TIERS = [
    (0, 29, "🧊", "Ice Cold", "No heat at all"),
    (30, 49, "❄️", "Chilly", "A faint glow"),
    (50, 67, "🌤️", "Warm", "Starting to heat up"),
    (68, 82, "🔥", "Piping Hot", "Keep pumping the bellows!"),
    (83, 94, "🌋", "Scorching", "Almost ready to strike!"),
    (95, 99, "⚒️", "Almost Forged", "One hammer blow away!"),
    (100, 100, "🏆", "Forged!", "Perfectly forged!"),
]


# ===========================================================================
# 1. LINEAR ALGEBRA ENGINE (Single & Composite Multi-Word Phrase Vectors)
# ===========================================================================
def dot_product(u, v) -> float:
    return float(np.dot(u, v))


def vector_norm(v) -> float:
    return float(np.sqrt(dot_product(v, v)))


def cosine_similarity(u, v) -> float:
    d = vector_norm(u) * vector_norm(v)
    return 0.0 if d == 0 else dot_product(u, v) / d


def angle_degrees(cos_sim: float) -> float:
    return float(np.degrees(np.arccos(np.clip(cos_sim, -1.0, 1.0))))


def euclidean_distance(u, v) -> float:
    return vector_norm(np.asarray(u) - np.asarray(v))


def normalize_phrase(text: str) -> str:
    """Lowercase, fold Unicode accents to ASCII, collapse apostrophes, convert hyphens to spaces."""
    s = unicodedata.normalize("NFKD", (text or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("’", "'").replace("‘", "'").replace("`", "'")
    s = re.sub(r"([a-z])'([a-z])", r"\1\2", s)
    cleaned = "".join(ch if (ch.isalpha() or ch in " -") else " " for ch in s)
    return " ".join(cleaned.replace("-", " ").split())


def content_tokens(phrase: str) -> list:
    toks = [t for t in normalize_phrase(phrase).split() if t.isalpha()]
    content = [t for t in toks if t not in STOP_WORDS]
    return content if content else toks


def _resolve_vocab_token(tok: str, w2i: dict):
    """Return token itself if in vocab, else its safe base/plural form if in vocab."""
    if tok in w2i:
        return tok
    for form in word_forms(tok):
        if form in w2i:
            return form
    for st in word_stems(tok):
        if st in w2i:
            return st
    return None


def phrase_vector(engine: dict, text: str):
    """
    Compute the L2-normalized 100D vector for a single word or multi-word phrase.
    For multi-word phrases: v_phrase = (sum v_{w_j}) / ||sum v_{w_j}||_2.
    Returns (unit_float64_vec, mean_hub_bias, token_indices) or (None, 0.0, []).
    """
    V, w2i, hb = engine["V"], engine["w2i"], engine["hub_bias"]
    clean = normalize_phrase(text)
    if not clean:
        return None, 0.0, []
    if clean in w2i:
        i = w2i[clean]
        return V[i].astype(np.float64), float(hb[i]), [i]
    toks = clean.split()
    if len(toks) > 4:
        return None, 0.0, []
    ctoks = content_tokens(clean)
    if not ctoks:
        return None, 0.0, []
    resolved_ctoks = []
    for t in ctoks:
        rt = _resolve_vocab_token(t, w2i)
        if not rt:
            return None, 0.0, []
        resolved_ctoks.append(rt)
    # Also ensure any non-content tokens are valid stop words or resolvable in vocab
    if not all((t in STOP_WORDS or _resolve_vocab_token(t, w2i) is not None) for t in toks):
        return None, 0.0, []
    idxs = [w2i[t] for t in resolved_ctoks]
    vec = np.sum([V[i].astype(np.float64) for i in idxs], axis=0)
    nrm = float(np.linalg.norm(vec))
    if nrm == 0:
        return None, 0.0, []
    return vec / nrm, float(np.mean([hb[i] for i in idxs])), idxs


# ===========================================================================
# 2. SAFE LEMMATIZATION, WORDNET-DUMBBELL TRAIT ONTOLOGY & ANTONYM LOGIC
# ===========================================================================
SAFE_INFLECTION_RULES = [
    ("ies", "y"), ("ied", "y"), ("ier", "y"), ("iest", "y"),
    ("ness", ""), ("ment", ""),
    ("es", ""), ("s", ""), ("ed", ""), ("ing", ""), ("er", ""), ("est", ""),
]

# Words that must NEVER be naively stripped (prevents false merges like lively/living/lives, hard/hardly)
STEM_BLOCKLIST = {
    "lively", "living", "lives", "live", "liver", "hardly", "barely", "nearly",
    "rarely", "fairly", "likely", "shortly", "lately", "finally", "partly", "really",
    "only", "early", "daily", "costly", "irony", "ironic", "butter", "butterfly",
    "flower", "shower", "tower", "power", "singer", "finger", "number", "summer",
    "winter", "bitter", "letter", "matter", "better", "water", "paper", "super",
    "silver", "river", "corner", "border", "order", "wonder", "thunder", "tender",
    "slender", "candle", "handle", "bundle", "little", "bottle", "battle", "cattle",
    "rattle", "settle", "kettle", "metal", "petal", "medal", "pedal", "mental",
    "dental", "brutal", "fatal", "vital", "total", "local", "vocal", "moral",
    "coral", "rural", "mural", "plural", "natural", "central", "general", "mineral",
    "spiral", "viral", "trial", "royal", "loyal", "final", "canal", "panel",
    "tunnel", "funnel", "barrel", "travel", "gravel", "marvel", "shovel", "novel",
    "level", "jewel", "towel", "vowel", "cruel", "fuel", "duel", "nothing",
    "something", "morning", "evening", "spring", "string", "ring", "king", "wing",
    "thing", "bring", "sing", "swing", "sting", "cling", "fling", "sling", "wring",
    "boring", "during", "ceiling", "feeling", "meaning", "building", "painting",
    "writing", "reading", "lightning", "frightening", "dazzling", "sparkling",
    "shimmering", "glowing", "burning", "freezing", "boiling", "scorching",
    "blazing", "sweltering", "sizzling", "towering", "piercing", "cutting",
    "flying", "swimming", "floating", "drifting", "spinning", "climbing", "running",
    "melting", "roasting", "baking", "frying", "tasty", "taste", "spicy", "spice",
    "salty", "salt", "icy", "ice", "fiery", "fire", "spiky", "spike", "shiny",
    "shine", "noisy", "noise", "rainy", "rain", "snowy", "snow", "windy", "wind",
    "cloudy", "cloud", "stormy", "storm", "foggy", "fog", "misty", "mist",
    "dusty", "dust", "rusty", "rust", "sandy", "sand", "muddy", "mud", "leafy",
    "leaf", "juicy", "juice", "fruity", "fruit", "sugary", "sugar", "creamy",
    "cream", "smoky", "smoke", "woody", "wooden", "wood", "silky", "silk",
    "woolly", "woolen", "wool", "stony", "stone", "glassy", "glass", "golden",
    "gold", "silvery", "thorny", "thorn", "prickly", "prickle", "flaky", "flake",
    "crispy", "crisp", "crunchy", "crunch", "spotted", "striped", "winged",
    "feathered", "armored", "curved", "pointed", "twisted", "woven", "knitted",
}

IRREGULAR_STEMS = {
    "icy": "ice", "fiery": "fire", "wooden": "wood", "metallic": "metal",
    "silky": "silk", "woolly": "wool", "woolen": "wool", "stony": "stone",
    "glassy": "glass", "golden": "gold", "silvery": "silver",
    "spiky": "spike", "spiny": "spine", "thorny": "thorn", "prickly": "prickle",
    "flaky": "flake", "crispy": "crisp", "crunchy": "crunch", "juicy": "juice",
    "fruity": "fruit", "sugary": "sugar", "salty": "salt", "spicy": "spice",
    "creamy": "cream", "buttery": "butter", "tasty": "tasty", "smoky": "smoke",
    "noisy": "noise", "cloudy": "cloud", "windy": "wind", "snowy": "snow",
    "rainy": "rain", "stormy": "storm", "foggy": "fog", "misty": "mist",
    "dusty": "dust", "rusty": "rust", "sandy": "sand", "muddy": "mud",
    "grassy": "grass", "leafy": "leaf", "watery": "water", "airy": "air",
    "wintry": "winter", "aquatic": "water", "marine": "ocean", "oceanic": "ocean",
    "coastal": "coast", "polar": "arctic", "glacial": "ice",
    "lunar": "moon", "solar": "sun", "stellar": "star", "cosmic": "space",
    "floral": "flower", "herbal": "herb", "culinary": "kitchen", "musical": "music",
    "magical": "magic", "mythical": "myth", "historical": "history",
    "venomous": "venom", "poisonous": "poison", "toxic": "poison",
    "spotted": "spot", "striped": "stripe", "winged": "wing", "feathered": "feather",
    "armored": "armor", "curved": "curve", "pointed": "point", "twisted": "twist",
    "tallest": "tall", "taller": "tall", "smallest": "small", "smaller": "small",
    "largest": "large", "larger": "large", "fastest": "fast", "faster": "fast",
    "heaviest": "heavy", "heavier": "heavy", "sharpest": "sharp", "sharper": "sharp",
    "softest": "soft", "softer": "soft", "hardest": "hard", "harder": "hard",
    "hotter": "hot", "hottest": "hot", "colder": "cold", "coldest": "cold",
    "drier": "dry", "driest": "dry", "wetter": "wet", "wettest": "wet",
    "brighter": "bright", "brightest": "bright", "darker": "dark", "darkest": "dark",
    "louder": "loud", "loudest": "loud", "quieter": "quiet", "quietest": "quiet",
    "thickest": "thick", "thicker": "thick", "thinner": "thin", "thinnest": "thin",
    "reddish": "red", "greenish": "green", "yellowish": "yellow", "whitish": "white",
    "brownish": "brown", "bluish": "blue", "purplish": "purple", "pinkish": "pink",
    "vividly": "vivid", "brightly": "bright", "loudly": "loud", "quietly": "quiet",
    "softly": "soft", "sweetly": "sweet", "sharply": "sharp", "swiftly": "swift",
    "quickly": "quick", "slowly": "slow", "gently": "gentle", "fiercely": "fierce",
    "boldly": "bold", "calmly": "calm", "warmly": "warm", "coldly": "cold",
    "vibrantly": "vibrant", "vibrancy": "vibrant", "liveliness": "lively",
    "brightness": "bright", "darkness": "dark", "sweetness": "sweet",
    "bitterness": "bitter", "sourness": "sour", "saltiness": "salty",
    "spiciness": "spicy", "softness": "soft", "hardness": "hard", "sharpness": "sharp",
    "smoothness": "smooth", "roughness": "rough", "warmth": "warm", "coldness": "cold",
    "dryness": "dry", "wetness": "wet", "loudness": "loud", "quietness": "quiet",
    "sadness": "sad", "happiness": "happy", "kindness": "kind",
    "bravery": "brave", "courageous": "brave", "fearful": "afraid",
    "joyful": "happy", "cheerful": "happy", "colourful": "colorful",
    "leaves": "leaf", "knives": "knife", "wolves": "wolf", "halves": "half",
    "shelves": "shelf", "thieves": "thief", "loaves": "loaf", "geese": "goose",
    "mice": "mouse", "teeth": "tooth", "feet": "foot", "children": "child",
}

# Clean WordNet-Dumbbell Trait Ontology (strictly disambiguated; zero cross-sense leaks!)
TRAIT_GROUPS = {
    "red": {"red", "crimson", "scarlet", "ruby", "reddish", "maroon", "burgundy"},
    "pink": {"pink", "rosy", "magenta", "fuchsia", "blush"},
    "orange": {"orange", "amber", "tangerine", "apricot"},
    "yellow": {"yellow", "golden", "gold", "yellowish", "blond", "blonde"},
    "green": {"green", "emerald", "jade", "greenish", "leafy", "olive", "verdant", "lime"},
    "blue": {"blue", "azure", "indigo", "sapphire", "navy", "turquoise", "teal", "cyan", "cobalt"},
    "purple": {"purple", "violet", "lavender", "plum", "lilac", "amethyst"},
    "white": {"white", "whitish", "ivory", "snowy", "chalky", "alabaster"},
    "black": {"black", "ebony", "charcoal", "jet", "obsidian", "inky"},
    "brown": {"brown", "brownish", "tan", "beige", "chestnut", "mahogany", "umber", "sepia"},
    "gray": {"gray", "grey", "silver", "silvery", "ashy", "slate"},

    # Luminance / Vividness Dumbbell
    "bright_vivid": {
        "bright", "vibrant", "vivid", "brilliant", "radiant", "luminous", "glowing",
        "dazzling", "gleaming", "sparkling", "shimmering", "colorful", "colourful",
        "neon", "lustrous", "incandescent", "resplendent", "chromatic", "vibrancy",
    },
    "dark_dull": {
        "dark", "dim", "dull", "drab", "faded", "muted", "pale", "gloomy", "murky",
        "shadowy", "bleak", "somber", "sombre", "monochrome", "dingy", "wan", "pallid",
        "lackluster", "nocturnal",
    },

    # Energy / Vitality Dumbbell
    "energetic": {
        "energetic", "lively", "spirited", "dynamic", "vigorous", "exuberant",
        "enthusiastic", "peppy", "bustling", "animated", "vivacious", "upbeat",
        "buoyant", "thriving", "boisterous", "effervescent", "active", "liveliness",
    },
    "lethargic": {
        "lethargic", "sluggish", "lazy", "dormant", "stagnant", "lifeless",
        "listless", "passive", "weary", "drowsy", "sleepy", "sedate", "inert",
        "motionless", "stationary", "static", "torpid", "idle",
    },

    # Temperature Dumbbell (clean thermal words — no 'tropical' or 'fresh')
    "hot": {
        "hot", "warm", "fiery", "burning", "boiling", "molten", "scorching",
        "blazing", "steamy", "heated", "sweltering", "sizzling", "thermal", "searing", "torrid",
    },
    "cold": {
        "cold", "icy", "frozen", "chilly", "frigid", "freezing", "frosty",
        "arctic", "polar", "glacial", "wintry", "snowy", "chilled", "subzero",
    },

    # Culinary / Taste Groups (strictly gated on FOOD_CATEGORIES!)
    "sweet": {"sweet", "sugary", "honeyed", "syrupy", "sweetened", "candied"},
    "sour": {"sour", "tart", "acidic", "tangy", "citrus", "zesty"},
    "bitter": {"bitter", "acerbic", "astringent"},
    "salty": {"salty", "salted", "briny", "savory"},
    "spicy": {"spicy", "pungent", "peppery", "spiced", "chili", "spice"},
    "culinary": {
        "edible", "delicious", "tasty", "taste", "flavor", "flavour", "flavorful",
        "nutritious", "yummy", "appetizing", "delectable", "scrumptious", "palatable",
        "baked", "fried", "boiled", "roasted", "grilled", "crunchy", "creamy", "fruity", "juicy",
    },

    # Scale / Dimension Dumbbells
    "tall": {"tall", "towering", "lofty", "lanky", "elongated", "elevated", "soaring"},
    "long": {"long", "lengthy", "stretched", "extended"},
    "huge": {"huge", "giant", "massive", "large", "big", "enormous", "colossal", "gigantic", "immense", "vast", "monumental"},
    "small": {"small", "tiny", "little", "short", "miniature", "petite", "compact", "minuscule", "microscopic", "diminutive"},
    "narrow": {"narrow", "thin", "slim", "slender", "skinny", "lean"},
    "wide": {"wide", "broad", "thick", "bulky", "expansive", "stout", "plump"},
    "heavy": {"heavy", "dense", "hefty", "weighty", "ponderous"},
    "lightweight": {"lightweight", "airy", "feathered", "buoyant", "weightless", "flimsy"},

    # Tactile / Material Dumbbells
    "hard": {"hard", "solid", "rigid", "stiff", "tough", "sturdy", "durable", "armored", "metallic", "crystalline"},
    "soft": {"soft", "fluffy", "plush", "velvet", "velvety", "silky", "cozy", "fuzzy", "cushioned", "supple", "woolly", "woolen", "padded", "tender", "pillowy"},
    "sharp": {"sharp", "spiky", "prickly", "thorny", "spiny", "jagged", "barbed", "pointed", "bladed", "razor", "keen", "serrated"},
    "blunt": {"blunt", "rounded", "stubby"},
    "smooth": {"smooth", "sleek", "polished", "glossy", "shiny", "satin", "silky", "glassy"},
    "rough": {"rough", "coarse", "rugged", "bumpy", "grainy", "gritty", "crusty", "craggy", "textured"},
    "dry": {"dry", "arid", "parched", "dusty", "barren", "desiccated", "crumbly"},
    "wet": {"wet", "damp", "moist", "watery", "liquid", "fluid", "rainy", "humid", "soggy", "soaked", "slippery", "drenched"},

    # Motion / Sound / Clarity Dumbbells
    "fast": {"fast", "quick", "swift", "rapid", "speedy", "nimble", "agile", "supersonic", "brisk"},
    "slow": {"slow", "sluggish", "gradual", "leisurely", "unhurried", "plodding", "languid"},
    "loud": {"loud", "noisy", "booming", "roaring", "thunderous", "blaring", "shrill", "resonant", "deafening", "raucous"},
    "quiet": {"quiet", "silent", "hushed", "whispering", "noiseless", "inaudible", "tranquil", "serene"},
    "clear": {"clear", "transparent", "translucent", "sheer", "glassy", "crystalline", "pellucid"},
    "opaque": {"opaque", "murky", "cloudy", "foggy", "misty", "hazy", "turbid"},

    # Temperament / Emotion Dumbbells
    "gentle": {"gentle", "calm", "peaceful", "mild", "docile", "tame", "friendly", "harmless", "kind", "serene", "placid"},
    "fierce": {"fierce", "ferocious", "predatory", "savage", "violent", "aggressive", "brutal", "deadly", "lethal", "dangerous", "venomous", "poisonous", "toxic", "vicious"},
    "joyful": {"happy", "joyful", "cheerful", "merry", "glad", "delighted", "elated", "jubilant", "gleeful", "blissful", "ecstatic", "euphoric"},
    "sorrowful": {"sad", "sorrowful", "mournful", "melancholy", "grief", "gloomy", "dejected", "heartbroken", "miserable", "despair", "woeful"},
    "brave": {"brave", "courageous", "bold", "fearless", "heroic", "valiant", "daring", "gallant", "intrepid"},
    "timid": {"timid", "cowardly", "fearful", "shy", "anxious", "nervous", "meek", "frightened", "scared"},

    # Era / Habitat / Domain
    "ancient": {"ancient", "antique", "vintage", "medieval", "prehistoric", "archaic", "retro", "ancestral", "aged"},
    "modern": {"modern", "digital", "electric", "electronic", "contemporary", "futuristic", "automated", "wireless"},
    "wild": {"wild", "untamed", "feral", "wilderness"},
    "domestic": {"domestic", "tame", "household", "indoor", "pet"},
    "flying": {"flying", "aerial", "winged", "airborne", "soaring", "gliding", "hovering", "feathered"},
    "aquatic": {"aquatic", "marine", "oceanic", "underwater", "swimming", "tidal", "freshwater", "nautical"},
    "terrestrial": {"terrestrial", "savanna", "prairie", "forest", "mountain", "underground"},
    "space": {"space", "cosmic", "celestial", "planetary", "lunar", "solar", "stellar", "orbital", "galactic", "astronomical", "interstellar"},
    "musical": {"musical", "melodic", "rhythmic", "harmonic", "acoustic", "orchestral", "operatic", "jazzy", "lyrical", "symphonic"},
    "wearable": {"wearable", "worn", "tailored", "knitted", "woven", "fashionable", "stylish", "garment"},
    "patterned": {"spotted", "striped", "checkered", "plaid", "speckled", "patterned", "mottled", "ornate"},
    "curved": {"curved", "round", "circular", "oval", "ringed", "spiral", "twisted", "arched", "crescent", "domed", "coiled", "cylindrical"},
    "flat": {"flat", "straight", "horizontal", "square", "rectangular", "planar"},
    "magical": {"magical", "mythical", "mythic", "legendary", "fantasy", "mystical", "supernatural", "enchanted", "immortal"},
    "scientific": {"scientific", "optical", "chemical", "biological", "medical", "surgical", "magnetic", "analytical"},
    "protective": {"protective", "shielded", "armored", "defensive", "bulletproof", "waterproof"},
}

CONTRAST_AXES = [
    ("bright_vivid", "dark_dull"),
    ("energetic", "lethargic"),
    ("hot", "cold"),
    ("sweet", "sour"), ("sweet", "bitter"), ("sweet", "salty"), ("sweet", "spicy"),
    ("tall", "small"), ("huge", "small"), ("long", "small"),
    ("narrow", "wide"),
    ("heavy", "lightweight"),
    ("hard", "soft"),
    ("gentle", "fierce"),
    ("joyful", "sorrowful"),
    ("brave", "timid"),
    ("sharp", "soft"), ("sharp", "blunt"),
    ("smooth", "rough"),
    ("dry", "wet"), ("dry", "aquatic"),
    ("fast", "slow"),
    ("loud", "quiet"),
    ("clear", "opaque"),
    ("wild", "domestic"),
    ("ancient", "modern"),
    ("terrestrial", "aquatic"), ("terrestrial", "space"), ("aquatic", "space"),
    ("red", "blue"), ("red", "green"), ("red", "yellow"), ("red", "purple"), ("red", "black"), ("red", "white"),
    ("blue", "orange"), ("blue", "yellow"), ("blue", "green"), ("blue", "brown"),
    ("green", "purple"), ("green", "orange"), ("green", "white"), ("green", "black"),
    ("yellow", "purple"), ("yellow", "black"), ("yellow", "brown"),
    ("white", "black"),
]

# Explicit WordNet-style lexical antonym pairs (counteracts GloVe's tendency to put antonyms close together!)
ANTONYM_PAIRS = [
    ("vibrant", "dull"), ("vibrant", "drab"), ("vibrant", "faded"), ("vibrant", "muted"),
    ("vibrant", "pale"), ("vibrant", "lifeless"), ("vibrant", "bleak"), ("vibrant", "gloomy"),
    ("bright", "dark"), ("bright", "dim"), ("bright", "dull"), ("vivid", "faded"), ("vivid", "dull"),
    ("lively", "lifeless"), ("lively", "sluggish"), ("lively", "boring"), ("lively", "dull"),
    ("energetic", "lazy"), ("energetic", "tired"), ("energetic", "sluggish"), ("energetic", "lethargic"),
    ("hot", "cold"), ("warm", "cool"), ("boiling", "freezing"), ("fiery", "icy"),
    ("big", "small"), ("large", "small"), ("huge", "tiny"), ("giant", "tiny"),
    ("tall", "short"), ("long", "short"), ("wide", "narrow"), ("thick", "thin"),
    ("heavy", "light"), ("hard", "soft"), ("rough", "smooth"), ("sharp", "blunt"), ("sharp", "dull"),
    ("wet", "dry"), ("clean", "dirty"), ("pure", "impure"), ("fresh", "stale"), ("fresh", "rotten"),
    ("fast", "slow"), ("quick", "slow"), ("swift", "sluggish"), ("early", "late"),
    ("loud", "quiet"), ("loud", "silent"), ("noisy", "silent"), ("noisy", "quiet"),
    ("happy", "sad"), ("joy", "sorrow"), ("cheerful", "gloomy"), ("glad", "miserable"),
    ("brave", "cowardly"), ("bold", "timid"), ("bold", "shy"), ("calm", "frantic"), ("calm", "anxious"),
    ("gentle", "fierce"), ("kind", "cruel"), ("generous", "selfish"), ("humble", "arrogant"),
    ("honest", "dishonest"), ("loyal", "disloyal"), ("clever", "foolish"), ("wise", "foolish"),
    ("ancient", "modern"), ("old", "new"), ("old", "young"), ("rich", "poor"), ("wealthy", "poor"),
    ("strong", "weak"), ("sturdy", "fragile"), ("tough", "fragile"), ("healthy", "sick"),
    ("safe", "dangerous"), ("peace", "war"), ("love", "hate"), ("friend", "enemy"),
    ("victory", "defeat"), ("win", "lose"), ("success", "failure"), ("alive", "dead"),
    ("open", "close"), ("begin", "end"), ("start", "stop"), ("rise", "fall"), ("ascend", "descend"),
    ("build", "destroy"), ("create", "destroy"), ("expand", "shrink"), ("grow", "shrink"),
    ("push", "pull"), ("give", "take"), ("buy", "sell"), ("enter", "exit"), ("arrive", "depart"),
    ("transparent", "opaque"), ("clear", "murky"), ("visible", "invisible"), ("real", "fake"),
    ("true", "false"), ("right", "wrong"), ("full", "empty"), ("sweet", "sour"), ("sweet", "bitter"),
]

FOOD_CATEGORIES = {
    "A fruit", "A vegetable or herb", "A dessert or sweet",
    "A drink or beverage", "A bread, pastry, or dish", "A famous food or drink",
    "A world street food or snack", "A Japanese or Korean dish",
    "An Italian, Mexican, or European dish", "A spice, sauce, or condiment",
    "A famous dessert, cake, or sweet", "Coffee, tea, or cafe culture",
    "A signature world main dish", "A noodle, dumpling, or rice dish",
    "A world cheese or baked specialty",
    "A classic Filipino dish or delicacy", "A Filipino street food or merienda",
}
TASTE_GROUPS = {"sweet", "sour", "bitter", "salty", "spicy", "culinary"}
GENERIC_GROUPS = {"red", "pink", "orange", "yellow", "green", "blue", "purple", "white", "black", "brown", "gray", "huge", "small", "tall", "long", "wide", "narrow"}
GENERIC_TRAIT_WORDS = {
    "red", "blue", "green", "yellow", "white", "black", "brown", "orange", "purple", "pink", "gray", "grey",
    "big", "small", "tiny", "huge", "large", "tall", "short", "long", "fast", "slow", "hot", "cold", "warm",
    "cool", "sweet", "soft", "hard", "old", "new", "dark", "light", "good", "bad", "round", "flat",
    "high", "low", "wide", "deep", "fresh", "rich", "full", "great", "little", "strong", "heavy",
}
FUNCTION_FILLER_WORDS = {
    "what", "where", "when", "which", "who", "whom", "whose", "why", "how",
    "this", "that", "these", "those", "here", "there", "very", "just", "also",
    "some", "many", "much", "more", "most", "such", "only", "really", "actually",
    "stuff", "word", "words", "something", "anything", "nothing", "everything",
    "someone", "anyone", "everyone", "grammar", "example",
}

# ===========================================================================
# LEARNED ONTOLOGICAL CLUSTERS & COUNTERPART CLASS ENGINE (v16.13.0)
#   - True super-broad clusters (tangible, noun, living, natural, real, etc.)
#     score Warm (~52-58°); counterparts score Ice Cold (~10-16°).
#   - Direct category umbrellas (fruit, animal, emotion) score High (~65-68°).
#   - Wrong sibling-class counterparts (vegetable for fruit, fish for dolphin,
#     bird for sea creature) stay strictly below the true umbrella (Chilly/Ice).
# ===========================================================================
ONTOLOGY_CLUSTERS = {
    # Axis 1: Tangibility
    "tangible": {
        "tangible", "physical", "concrete", "material", "touchable", "corporeal", "palpable",
    },
    "intangible": {
        "intangible", "abstract", "conceptual", "immaterial", "nonphysical",
        "incorporeal", "theoretical", "metaphysical",
    },
    # Axis 2: Part of Speech
    "pos_noun": {"noun", "nouns"},
    "pos_verb": {"verb", "verbs"},
    "pos_adj": {"adjective", "adjectives"},
    "pos_other": {"adverb", "adverbs", "pronoun", "pronouns", "preposition", "conjunction", "interjection"},
    # Axis 3: Animacy / Life
    "living": {
        "living", "alive", "animate", "organic", "organism", "organisms",
        "biological", "lifeform", "mortal", "sentient",
    },
    "nonliving": {
        "inanimate", "nonliving", "lifeless", "inorganic", "nonbiological",
    },
    # Axis 4: Origin
    "natural": {"natural", "wild", "earthly", "unmade"},
    "manmade": {
        "manmade", "artificial", "synthetic", "crafted", "manufactured",
        "handmade", "mechanical", "engineered", "humanmade",
    },
    # Axis 5: Reality
    "real": {"real", "factual", "nonfiction", "actual", "authentic", "existing"},
    "fictional": {
        "fictional", "fiction", "imaginary", "mythical", "mythic",
        "fantasy", "fantastical", "makebelieve", "unreal",
    },
    # Axis 6: Entity Type
    "ent_person": {"person", "people", "human", "humans", "individual", "character", "characters", "figure"},
    "ent_place": {"place", "places", "location", "destination", "region", "area", "site", "territory"},
    "ent_object": {"object", "objects", "item", "items", "thing", "things", "artifact", "device", "equipment"},
    "ent_event": {"event", "events", "activity", "activities", "action", "actions", "pastime", "occasion", "phenomenon"},
    "ent_concept": {"concept", "concepts", "idea", "ideas", "thought", "notion", "state", "quality", "trait", "feeling", "emotion"},
    # Axis 7: Edibility
    "edible": {"edible", "consumable", "eatable", "comestible", "nourishment"},
    "inedible": {"inedible", "nonfood", "uneatable", "unpalatable"},
}

ONTOLOGY_WORD_TO_CLUSTERS = {}
for _ocl, _owords in ONTOLOGY_CLUSTERS.items():
    for _ow in _owords:
        ONTOLOGY_WORD_TO_CLUSTERS.setdefault(_ow, set()).add(_ocl)

ONTOLOGY_ALL_WORDS = set(ONTOLOGY_WORD_TO_CLUSTERS.keys())

# Multi-word natural-language ontological & POS probe aliases (v16.17.0)
ONTOLOGY_PHRASE_TO_CLUSTERS = {
    # Axis 1: Tangibility
    "physical object": {"tangible", "ent_object"},
    "physical thing": {"tangible", "ent_object"},
    "real object": {"tangible", "real", "ent_object"},
    "not tangible": {"intangible"},
    "non physical": {"intangible"},
    "not physical": {"intangible"},
    "abstract concept": {"intangible", "ent_concept"},
    "abstract idea": {"intangible", "ent_concept"},
    # Axis 2: Part of Speech
    "action word": {"pos_verb"},
    "doing word": {"pos_verb"},
    "describing word": {"pos_adj"},
    "descriptive word": {"pos_adj"},
    "naming word": {"pos_noun"},
    "thing word": {"pos_noun"},
    # Axis 3: Animacy / Life
    "living thing": {"living"},
    "living being": {"living"},
    "living creature": {"living"},
    "alive thing": {"living"},
    "life form": {"living"},
    "non living": {"nonliving"},
    "not living": {"nonliving"},
    "not alive": {"nonliving"},
    "inanimate object": {"nonliving", "ent_object"},
    # Axis 4: Origin
    "man made": {"manmade"},
    "human made": {"manmade"},
    "made by humans": {"manmade"},
    "made by people": {"manmade"},
    "hand made": {"manmade"},
    "not natural": {"manmade"},
    "from nature": {"natural"},
    "in nature": {"natural"},
    "naturally occurring": {"natural"},
    # Axis 5: Reality
    "real life": {"real"},
    "real world": {"real"},
    "non fiction": {"real"},
    "not fictional": {"real"},
    "not real": {"fictional"},
    "make believe": {"fictional"},
    "made up": {"fictional"},
    "mythical creature": {"fictional"},
    # Axis 6: Entity Type
    "human being": {"ent_person"},
    "real person": {"ent_person", "real"},
    # Axis 7: Edibility
    "can eat": {"edible"},
    "you eat": {"edible"},
    "safe to eat": {"edible"},
    "non food": {"inedible"},
    "not food": {"inedible"},
    "not edible": {"inedible"},
    "cant eat": {"inedible"},
    "cannot eat": {"inedible"},
}

# Direct immediate umbrella synonyms per category keyword (score HIGH ~65-68°!)
DIRECT_UMBRELLA_SYNONYMS = {
    "fruit": {"fruit", "fruits"},
    "vegetable": {"vegetable", "vegetables", "veggie", "veggies", "herb", "herbs"},
    "herb": {"herb", "herbs", "vegetable", "vegetables", "spice"},
    "dessert": {"dessert", "desserts", "sweet", "sweets", "pastry", "cake", "treat"},
    "sweet": {"sweet", "sweets", "dessert", "desserts", "candy", "treat"},
    "cake": {"cake", "cakes", "dessert", "pastry", "sweet"},
    "drink": {"drink", "drinks", "beverage", "beverages"},
    "beverage": {"beverage", "beverages", "drink", "drinks"},
    "coffee": {"coffee", "drink", "beverage", "cafe", "brew"},
    "tea": {"tea", "drink", "beverage", "cafe", "brew"},
    "dish": {"dish", "dishes", "food", "meal", "cuisine", "delicacy"},
    "food": {"food", "foods", "dish", "meal", "cuisine"},
    "snack": {"snack", "snacks", "food", "streetfood", "treat"},
    "pastry": {"pastry", "pastries", "bread", "baked", "dessert"},
    "bread": {"bread", "breads", "pastry", "bakery"},
    "spice": {"spice", "spices", "seasoning", "condiment", "sauce"},
    "sauce": {"sauce", "sauces", "condiment", "dip", "spice"},
    "condiment": {"condiment", "condiments", "sauce", "spice", "seasoning"},
    "animal": {"animal", "animals", "creature", "creatures", "wildlife", "beast"},
    "creature": {"creature", "creatures", "animal", "animals", "wildlife", "beast"},
    "bird": {"bird", "birds", "avian", "animal", "creature"},
    "reptile": {"reptile", "reptiles", "amphibian", "animal", "creature"},
    "amphibian": {"amphibian", "amphibians", "reptile", "animal", "creature"},
    "bug": {"bug", "bugs", "insect", "insects", "animal", "creature"},
    "insect": {"insect", "insects", "bug", "bugs", "animal", "creature"},
    "tree": {"tree", "trees", "plant", "plants", "flora"},
    "plant": {"plant", "plants", "flora", "tree", "flower"},
    "flower": {"flower", "flowers", "plant", "blossom", "flora"},
    "country": {"country", "countries", "nation", "nations"},
    "city": {"city", "cities", "town", "metropolis", "capital"},
    "capital": {"capital", "city", "cities", "metropolis"},
    "landmark": {"landmark", "landmarks", "monument", "wonder", "site"},
    "wonder": {"wonder", "wonders", "landmark", "monument"},
    "landform": {"landform", "landforms", "geography", "terrain", "landscape"},
    "river": {"river", "rivers", "waterway", "sea", "ocean"},
    "sea": {"sea", "ocean", "marine", "aquatic"},
    "weather": {"weather", "climate", "storm", "phenomenon"},
    "climate": {"climate", "weather"},
    "space": {"space", "cosmos", "celestial", "astronomy", "universe"},
    "science": {"science", "scientific", "field", "study", "discipline"},
    "technology": {"technology", "tech", "computing", "digital"},
    "computing": {"computing", "computer", "technology", "tech", "software"},
    "rock": {"rock", "rocks", "stone", "mineral", "metal"},
    "mineral": {"mineral", "minerals", "rock", "stone", "gem", "crystal"},
    "metal": {"metal", "metals", "alloy", "mineral", "element"},
    "unit": {"unit", "units", "measurement", "measure"},
    "measurement": {"measurement", "unit", "measure"},
    "concept": {"concept", "concepts", "idea", "phenomenon", "abstract"},
    "phenomenon": {"phenomenon", "concept", "event"},
    "emotion": {"emotion", "emotions", "feeling", "feelings", "mood"},
    "feeling": {"feeling", "feelings", "emotion", "emotions", "mood"},
    "action": {"action", "actions", "verb", "activity"},
    "verb": {"verb", "verbs", "action"},
    "adjective": {"adjective", "adjectives", "trait", "descriptor"},
    "movie": {"movie", "movies", "film", "films", "cinema", "show", "series"},
    "series": {"series", "show", "shows", "tv", "television", "movie"},
    "anime": {"anime", "animation", "animated", "cartoon", "manga"},
    "superhero": {"superhero", "hero", "character", "fictional"},
    "character": {"character", "characters"},
    "game": {"game", "games", "videogame", "gaming", "franchise", "pastime"},
    "music": {"music", "musical", "song", "band", "singer", "artist", "genre"},
    "band": {"band", "group", "musician", "music", "artist"},
    "instrument": {"instrument", "instruments", "musical"},
    "sport": {"sport", "sports", "athletics", "game", "competition"},
    "tool": {"tool", "tools", "equipment", "hardware", "implement"},
    "weapon": {"weapon", "weapons", "arms", "armament", "defense"},
    "gadget": {"gadget", "gadgets", "device", "appliance", "tool"},
    "vehicle": {"vehicle", "vehicles", "transport", "transportation", "craft"},
    "clothing": {"clothing", "clothes", "apparel", "garment", "outfit", "attire"},
    "fabric": {"fabric", "fabrics", "material", "textile", "cloth"},
    "material": {"material", "materials", "fabric", "substance"},
    "building": {"building", "buildings", "structure", "architecture"},
    "room": {"room", "rooms", "chamber", "interior"},
    "kitchen": {"kitchen", "cookware", "utensil", "appliance"},
    "job": {"job", "jobs", "profession", "occupation", "career", "role", "worker"},
    "role": {"role", "job", "profession", "occupation"},
    "body": {"body", "organ", "anatomy", "limb"},
    "figure": {"figure", "person", "leader", "icon", "character"},
    "being": {"being", "creature", "monster", "entity", "mythical"},
    "era": {"era", "period", "age", "epoch", "movement", "history"},
    "holiday": {"holiday", "festival", "celebration", "event"},
    "festival": {"festival", "holiday", "celebration", "event"},
    "form": {"form", "genre", "style", "art"},
    "genre": {"genre", "style", "music", "dance"},
    "object": {"object", "item", "artifact", "creation"},
    "activity": {"activity", "pastime", "sport", "hobby"},
    "equipment": {"equipment", "gear", "tool", "apparatus", "item"},
    "gear": {"gear", "equipment", "tool", "apparatus", "item"},
    "tradition": {"tradition", "festival", "holiday", "custom", "celebration", "event"},
    "craft": {"craft", "object", "artifact", "creation", "item", "handmade"},
    "delicacy": {"delicacy", "dish", "food", "meal", "cuisine", "treat"},
    "currency": {"currency", "money", "coin", "banknote", "cash", "tender"},
    "island": {"island", "islands", "isle", "archipelago", "peninsula", "coast", "landform"},
    "peninsula": {"peninsula", "coast", "island", "landform", "cape"},
    "coast": {"coast", "coastline", "shore", "island", "peninsula"},
    "explorer": {"explorer", "navigator", "traveler", "pioneer", "figure", "person"},
    "civilization": {"civilization", "empire", "kingdom", "dynasty", "culture", "ancient"},
    "empire": {"empire", "civilization", "kingdom", "dynasty", "realm"},
    "element": {"element", "chemical", "substance", "compound", "atom", "matter"},
    "compound": {"compound", "chemical", "substance", "element", "molecule"},
    "biology": {"biology", "anatomy", "organ", "cell", "structure", "body"},
    "anatomy": {"anatomy", "biology", "organ", "body", "tissue", "structure"},
    "trait": {"trait", "traits", "virtue", "quality", "character", "personality"},
    "virtue": {"virtue", "virtues", "trait", "quality", "character", "value"},
    "personality": {"personality", "trait", "character", "virtue", "quality"},
    "tournament": {"tournament", "championship", "league", "competition", "cup", "event", "sports"},
    "league": {"league", "tournament", "championship", "association", "sports", "competition"},
    "martial": {"martial", "combat", "sport", "fighting", "discipline", "art"},
    "adventure": {"adventure", "sport", "outdoor", "activity", "recreation"},
    "move": {"move", "play", "scoring", "term", "sport", "athletic"},
    "scoring": {"scoring", "score", "point", "play", "move", "sport"},
    "cheese": {"cheese", "dairy", "food", "baked", "specialty"},
    "baked": {"baked", "bread", "pastry", "food", "bakery"},
    "merienda": {"merienda", "snack", "food", "treat", "street"},
    "destination": {"destination", "island", "place", "landmark", "region", "travel"},
    "garment": {"garment", "clothing", "attire", "apparel", "outfit", "craft"},
    "noodle": {"noodle", "noodles", "pasta", "dish", "food", "meal"},
    "dumpling": {"dumpling", "dumplings", "dish", "food", "snack"},
}

# Marine mammals inside "A sea creature" where "fish" is a close wrong class & "mammal" is a true biological umbrella
MARINE_MAMMAL_TARGETS = {
    "dolphin", "whale", "blue whale", "orca", "killer whale", "beluga", "narwhal",
    "seal", "sea lion", "walrus", "manatee", "dugong", "otter", "sea otter", "porpoise",
}

# Domain counterpart classes: maps category domain -> (close_wrong_stems, distant_wrong_stems)
DOMAIN_COUNTERPARTS = {
    "fruit": (
        {"vegetable", "veggie", "herb", "spice", "meat", "dairy", "grain", "bread", "pastry", "soup", "noodle", "drink", "beverage"},
        {"animal", "bird", "fish", "insect", "reptile", "vehicle", "building", "tool", "weapon", "clothing", "country", "city", "sport", "music"},
    ),
    "vegetable": (
        {"fruit", "dessert", "candy", "pastry", "cake", "meat", "dairy", "drink", "beverage"},
        {"animal", "bird", "fish", "insect", "reptile", "vehicle", "building", "tool", "weapon", "clothing", "country", "city", "sport"},
    ),
    "dessert": (
        {"vegetable", "herb", "meat", "soup", "salad", "spice", "condiment", "drink", "beverage"},
        {"animal", "vehicle", "building", "tool", "weapon", "clothing", "country", "city", "sport"},
    ),
    "drink": (
        {"fruit", "vegetable", "dessert", "cake", "bread", "pastry", "meat", "dish", "meal", "snack"},
        {"animal", "vehicle", "building", "tool", "weapon", "clothing", "country", "city", "sport"},
    ),
    "dish": (
        {"drink", "beverage", "fruit", "dessert", "candy"},
        {"animal", "vehicle", "building", "tool", "weapon", "clothing", "country", "city", "sport"},
    ),
    "spice": (
        {"fruit", "dessert", "drink", "beverage", "meat", "bread", "pastry"},
        {"animal", "vehicle", "building", "tool", "weapon", "clothing", "country", "city", "sport"},
    ),
    "sea_mammal": (
        {"fish", "shark", "crustacean", "shellfish", "mollusk", "amphibian", "reptile"},
        {"bird", "insect", "bug", "plant", "tree", "flower", "fruit", "vegetable", "vehicle", "building", "tool", "food"},
    ),
    "sea_creature": (
        {"mammal", "reptile", "amphibian"},
        {"bird", "insect", "bug", "plant", "tree", "flower", "fruit", "vegetable", "vehicle", "building", "tool"},
    ),
    "land_animal": (
        {"bird", "fish", "insect", "bug", "reptile", "amphibian"},
        {"plant", "tree", "flower", "fruit", "vegetable", "vehicle", "building", "tool", "weapon", "clothing"},
    ),
    "bird": (
        {"mammal", "fish", "reptile", "amphibian", "insect", "bug"},
        {"plant", "tree", "flower", "fruit", "vegetable", "vehicle", "building", "tool", "weapon"},
    ),
    "reptile_bug": (
        {"mammal", "bird", "fish"},
        {"plant", "tree", "flower", "fruit", "vegetable", "vehicle", "building", "tool", "weapon"},
    ),
    "plant": (
        {"animal", "mammal", "bird", "fish", "insect", "reptile", "meat"},
        {"vehicle", "building", "tool", "weapon", "clothing", "sport", "music", "movie"},
    ),
    "country": (
        {"city", "town", "village", "building", "landmark", "river", "mountain"},
        {"animal", "plant", "food", "fruit", "vehicle", "tool", "clothing", "sport", "emotion"},
    ),
    "city": (
        {"country", "continent", "ocean", "mountain", "river", "desert"},
        {"animal", "plant", "food", "fruit", "vehicle", "tool", "clothing", "emotion"},
    ),
    "landmark": (
        {"country", "continent", "river", "ocean", "forest"},
        {"animal", "plant", "food", "fruit", "vehicle", "clothing", "emotion"},
    ),
    "landform": (
        {"city", "country", "building", "landmark"},
        {"animal", "food", "fruit", "vehicle", "tool", "clothing", "emotion"},
    ),
    "vehicle": (
        {"building", "furniture", "clothing", "tool", "weapon"},
        {"animal", "plant", "food", "fruit", "vegetable", "emotion", "country", "city"},
    ),
    "clothing": (
        {"furniture", "tool", "weapon", "vehicle", "gadget"},
        {"animal", "plant", "food", "fruit", "vegetable", "emotion", "country", "city"},
    ),
    "tool_item": (
        {"clothing", "furniture", "vehicle", "food"},
        {"animal", "plant", "fruit", "vegetable", "emotion", "country", "city"},
    ),
    "emotion": (
        {"action", "verb", "event", "hobby", "sport"},
        {"animal", "plant", "food", "fruit", "vehicle", "building", "tool", "weapon", "clothing", "country", "city"},
    ),
    "abstract": (
        {"action", "verb", "object", "item", "tool"},
        {"animal", "plant", "food", "fruit", "vehicle", "building", "clothing", "country", "city"},
    ),
    "media": (
        {"sport", "food", "vehicle", "tool", "clothing"},
        {"animal", "plant", "fruit", "vegetable", "mineral", "rock"},
    ),
}


def _ontology_clusters_for(word: str) -> set:
    """Resolve ontological / POS clusters for either a single word or a multi-word probe phrase."""
    clean = normalize_phrase(word)
    if not clean:
        return set()
    if clean in ONTOLOGY_PHRASE_TO_CLUSTERS:
        return set(ONTOLOGY_PHRASE_TO_CLUSTERS[clean])
    if " " not in clean and clean in ONTOLOGY_WORD_TO_CLUSTERS:
        return set(ONTOLOGY_WORD_TO_CLUSTERS[clean])
    return set()


def is_ontological_probe(word: str) -> bool:
    """True if a word or natural-language phrase belongs to the super-broad ontological / POS deduction clusters."""
    return bool(_ontology_clusters_for(word))


def _infer_category_ontology(category: str, target: str, desc: list, core: list) -> dict:
    """Infer target's ontological truth profile, direct umbrellas, macro umbrellas & counterpart classes."""
    cat_l = (category or "").strip().lower()
    tgt_l = normalize_phrase(target)
    clue_words = set(content_tokens(category))
    meta_tokens = set(word_stems(target))
    _desc_iter = [desc] if isinstance(desc, str) else list(desc or [])
    _core_iter = [core] if isinstance(core, str) else list(core or [])
    for w in _desc_iter + _core_iter:
        meta_tokens |= word_stems(str(w))

    # Defaults for a real, tangible, non-living, manmade noun object
    pos = "pos_noun"
    tangible = True
    living = False       # True for animals/people/plants; None for borderline harvested produce
    natural = False
    fictional = False
    edible = False
    entity_types = {"ent_object"}
    domain_key = None
    extra_direct = set()

    # 1. Part of speech & abstract categories
    if "(verb)" in cat_l or "action (verb)" in cat_l or ("verb" in clue_words) or ("verbs" in clue_words):
        pos = "pos_verb"
        tangible = False
        living = False
        natural = True if "physical" in cat_l else False
        fictional = False
        entity_types = {"ent_event"}
        domain_key = "abstract"
    elif "descriptive adjective" in cat_l or cat_l.endswith("adjective") or ("adjective" in clue_words) or ("adjectives" in clue_words):
        pos = "pos_adj"
        tangible = False
        living = False
        natural = False
        fictional = False
        entity_types = {"ent_concept"}
        domain_key = "abstract"
    elif "feeling" in cat_l or "emotion" in cat_l or "mood" in cat_l:
        pos = "pos_noun"
        tangible = False
        living = False
        natural = True
        fictional = False
        entity_types = {"ent_concept"}
        domain_key = "emotion"
    elif any(k in cat_l for k in ("abstract", "concept", "trait", "virtue", "personality", "field of study", "unit of measurement", "era", "movement", "idiom", "phrase", "literary or artistic form", "genre of music")):
        pos = "pos_noun"
        tangible = False
        living = False
        natural = ("phenomenon" in cat_l and "historical" not in cat_l)
        fictional = False
        entity_types = {"ent_concept"}
        domain_key = "abstract"
    elif any(k in cat_l for k in ("holiday", "festival", "tradition", "event", "sport", "tournament", "league", "martial art", "outdoor adventure", "athletic move", "scoring term", "pastime", "outdoor activity", "activity")) and not any(k in cat_l for k in ("equipment", "gear")):
        pos = "pos_noun"
        tangible = False
        living = False
        natural = False
        fictional = False
        entity_types = {"ent_event"}
        domain_key = "abstract"
    # 2. Food & Drink categories
    elif category in FOOD_CATEGORIES or any(k in cat_l for k in ("fruit", "vegetable", "herb", "dessert", "sweet", "drink", "beverage", "dish", "food", "snack", "merienda", "pastry", "bread", "baked", "cheese", "noodle", "dumpling", "spice", "sauce", "condiment", "coffee", "tea", "delicacy")):
        tangible = True
        edible = True
        entity_types = {"ent_object"}
        if "fruit" in cat_l:
            natural = True
            living = None  # organic botanical produce (neither sentient animal nor inorganic metal)
            domain_key = "fruit"
        elif "vegetable" in cat_l or "herb" in cat_l:
            natural = True
            living = None
            domain_key = "vegetable"
        elif "dessert" in cat_l or "cake" in cat_l or "sweet" in cat_l:
            natural = False
            living = False
            domain_key = "dessert"
        elif "drink" in cat_l or "beverage" in cat_l or "coffee" in cat_l or "tea" in cat_l:
            natural = False
            living = False
            domain_key = "drink"
        elif "spice" in cat_l or "sauce" in cat_l or "condiment" in cat_l:
            natural = ("spice" in cat_l and "sauce" not in cat_l)
            living = False
            domain_key = "spice"
        else:
            natural = False
            living = False
            domain_key = "dish"
    # 3. Animals & Plants
    elif any(k in cat_l for k in ("sea creature", "ocean", "marine")) and ("creature" in cat_l or "animal" in cat_l or "life" in cat_l):
        tangible = True
        living = True
        natural = True
        entity_types = {"ent_object"}
        extra_direct |= {"animal", "creature"}
        if tgt_l in MARINE_MAMMAL_TARGETS or "mammal" in meta_tokens:
            extra_direct.add("mammal")
            domain_key = "sea_mammal"
        else:
            domain_key = "sea_creature"
    elif "bird" in cat_l:
        tangible = True
        living = True
        natural = True
        entity_types = set()
        extra_direct |= {"bird", "animal", "creature"}
        domain_key = "bird"
    elif any(k in cat_l for k in ("reptile", "amphibian", "bug", "insect")):
        tangible = True
        living = True
        natural = True
        entity_types = set()
        extra_direct |= {"animal", "creature"}
        domain_key = "reptile_bug"
    elif any(k in cat_l for k in ("animal", "wild creature", "wildlife", "dinosaur", "dog", "cat", "breed")):
        tangible = True
        living = True
        natural = True
        entity_types = set()
        extra_direct |= {"animal", "creature"}
        if "mammal" in meta_tokens:
            extra_direct.add("mammal")
        domain_key = "land_animal"
    elif "tree" in cat_l or "plant" in cat_l or "flower" in cat_l:
        tangible = True
        living = True
        natural = True
        entity_types = set()
        extra_direct |= {"plant"}
        domain_key = "plant"
    # 4. People, Mythical Beings & Pop Culture
    elif any(k in cat_l for k in ("superhero", "fictional character", "mythological", "mythical", "legendary being")):
        tangible = False if "myth" in cat_l else True
        living = True
        natural = False
        fictional = True
        entity_types = {"ent_person"}
        domain_key = "media"
    elif any(k in cat_l for k in ("historical figure", "music icon", "band", "athlete", "player", "legend", "icon", "job", "role")) and not any(k in cat_l for k in ("craft", "object", "creation")):
        tangible = True
        living = True
        natural = True
        fictional = False
        entity_types = {"ent_person"}
        domain_key = None
    elif any(k in cat_l for k in ("movie", "tv series", "video game", "franchise", "anime", "animated", "fictional worlds")):
        tangible = False
        living = False
        natural = False
        fictional = True
        entity_types = {"ent_concept"}
        domain_key = "media"
    # 5. Geography, Landforms, Weather & Space
    elif "country" in cat_l:
        tangible = True
        living = False
        natural = False
        entity_types = {"ent_place"}
        domain_key = "country"
    elif "city" in cat_l or "capital" in cat_l:
        tangible = True
        living = False
        natural = False
        entity_types = {"ent_place"}
        domain_key = "city"
    elif "landmark" in cat_l or "wonder" in cat_l or "building" in cat_l or "room" in cat_l or "stadium" in cat_l or "arena" in cat_l:
        tangible = True
        living = False
        natural = False
        entity_types = {"ent_place", "ent_object"}
        domain_key = "landmark"
    elif any(k in cat_l for k in ("landform", "river", "sea", "geographic", "mountain", "island", "desert", "forest")):
        tangible = True
        living = False
        natural = True
        entity_types = {"ent_place"}
        domain_key = "landform"
    elif "weather" in cat_l or "climate" in cat_l:
        tangible = True
        living = False
        natural = True
        entity_types = {"ent_event"}
        domain_key = "landform"
    elif "space" in cat_l and "tech" not in cat_l:
        tangible = True
        living = False
        natural = True
        entity_types = {"ent_place", "ent_object"}
        domain_key = "landform"
    elif any(k in cat_l for k in ("civilization", "empire")):
        tangible = False
        living = False
        natural = False
        fictional = False
        entity_types = {"ent_place", "ent_concept"}
        domain_key = "country"
    elif any(k in cat_l for k in ("rock", "mineral", "metal", "element", "compound", "chemical")):
        tangible = True
        living = False
        natural = True
        entity_types = {"ent_object"}
        domain_key = "tool_item"
    elif "human body" in cat_l or "anatomy" in cat_l:
        tangible = True
        living = True
        natural = True
        entity_types = {"ent_object"}
        domain_key = None
    # 6. Vehicles, Clothing, Tools, Weapons, Tech, Objects
    elif "vehicle" in cat_l:
        tangible = True
        living = False
        natural = False
        entity_types = {"ent_object"}
        domain_key = "vehicle"
    elif "clothing" in cat_l or "footwear" in cat_l or "fabric" in cat_l:
        tangible = True
        living = False
        natural = False
        entity_types = {"ent_object"}
        domain_key = "clothing"
    else:
        tangible = True
        living = False
        natural = False
        entity_types = {"ent_object"}
        domain_key = "tool_item"

    # Assemble true vs false ontological cluster sets
    true_clusters = {pos}
    false_clusters = {"pos_noun", "pos_verb", "pos_adj", "pos_other"} - {pos}

    if tangible:
        true_clusters.add("tangible")
        false_clusters.add("intangible")
    else:
        true_clusters.add("intangible")
        false_clusters.add("tangible")

    if living is True:
        true_clusters.add("living")
        false_clusters.add("nonliving")
    elif living is False:
        true_clusters.add("nonliving")
        false_clusters.add("living")

    if natural:
        true_clusters.add("natural")
        false_clusters.add("manmade")
    else:
        true_clusters.add("manmade")
        false_clusters.add("natural")

    if fictional:
        true_clusters.add("fictional")
        false_clusters.add("real")
    else:
        true_clusters.add("real")
        false_clusters.add("fictional")

    if edible:
        true_clusters.add("edible")
        false_clusters.add("inedible")
    else:
        true_clusters.add("inedible")
        false_clusters.add("edible")

    all_ents = {"ent_person", "ent_place", "ent_object", "ent_event", "ent_concept"}
    # Living animals are not "objects" or "people" or "places" or "events" or "concepts"
    if living is True and not entity_types:
        false_clusters |= {"ent_place", "ent_event", "ent_concept"}
    else:
        true_clusters |= entity_types
        false_clusters |= (all_ents - entity_types)

    # Build Direct Umbrella Stems vs Macro Umbrella Stems
    t_stems = set()
    for tt in content_tokens(target):
        t_stems |= word_stems(tt)

    direct_umbrella_stems = set()
    for tok in clue_words:
        if len(tok) < 3:
            continue
        direct_umbrella_stems |= word_stems(tok)
        for st_t in list(word_stems(tok)):
            for syn in DIRECT_UMBRELLA_SYNONYMS.get(st_t, ()):
                direct_umbrella_stems |= word_stems(syn)
    for ew in extra_direct:
        direct_umbrella_stems |= word_stems(ew)
    direct_umbrella_stems -= t_stems

    # Macro umbrella stems = broader CATEGORY_HYPERNYM_EXPANSIONS minus direct umbrellas
    macro_umbrella_stems = _build_category_hypernym_stems(category, target) - direct_umbrella_stems

    # Close & distant counterpart class stems
    close_cp, dist_cp = DOMAIN_COUNTERPARTS.get(domain_key, (set(), set()))
    close_cp_stems = set()
    for cw in close_cp:
        close_cp_stems |= word_stems(cw)
    dist_cp_stems = set()
    for dw in dist_cp:
        dist_cp_stems |= word_stems(dw)
    # Never let a true direct umbrella, target token, or curated core/desc word be marked as a counterpart!
    onto_stems = set()
    for _ow in ONTOLOGY_ALL_WORDS:
        onto_stems |= word_stems(_ow)
    safe_keep = t_stems | direct_umbrella_stems | onto_stems
    close_cp_stems -= safe_keep
    dist_cp_stems -= (safe_keep | close_cp_stems)

    return {
        "pos": pos,
        "true_clusters": true_clusters,
        "false_clusters": false_clusters,
        "direct_umbrella_stems": direct_umbrella_stems,
        "macro_umbrella_stems": macro_umbrella_stems,
        "close_cp_stems": close_cp_stems,
        "dist_cp_stems": dist_cp_stems,
        "domain_key": domain_key,
    }

# Broad umbrella hypernyms & high-frequency general terms that should NEVER spike to
# Piping Hot / Scorching (75-93°) unless they are part of the exact target phrase.
BROAD_HYPERNYMS = {
    # Living things & biology umbrellas
    "animal", "animals", "creature", "creatures", "beast", "beasts", "wildlife",
    "mammal", "mammals", "reptile", "reptiles", "amphibian", "amphibians",
    "insect", "insects", "bug", "bugs", "bird", "birds", "fish", "species",
    "organism", "living", "alive", "life", "nature", "natural", "plant", "plants",
    "tree", "trees", "flower", "flowers", "flora", "fauna", "pet", "pets", "breed",
    # Food & drink umbrellas
    "food", "foods", "dish", "dishes", "meal", "meals", "snack", "snacks",
    "cuisine", "edible", "eat", "eating", "drink", "drinks", "beverage", "beverages",
    "fruit", "fruits", "vegetable", "vegetables", "veggie", "herb", "herbs",
    "dessert", "desserts", "pastry", "pastries", "sweet", "sweets", "treat",
    "spice", "spices", "sauce", "sauces", "condiment", "ingredient", "flavor",
    "taste", "tasty", "delicious", "savory", "yummy", "cooking", "cooked", "delicacy",
    # Places, geography & structures umbrellas
    "place", "places", "location", "area", "region", "country", "countries",
    "nation", "nations", "state", "city", "cities", "town", "capital", "megacity",
    "world", "earth", "globe", "land", "landform", "island", "peninsula", "mountain",
    "landmark", "wonder", "building", "buildings", "structure", "house", "home",
    "room", "stadium", "arena", "street", "bridge", "square", "site", "geography",
    # People, roles & fiction umbrellas
    "person", "people", "human", "humans", "man", "woman", "child", "character",
    "characters", "fictional", "fiction", "hero", "heroes", "superhero", "superheroes",
    "villain", "villains", "sidekick", "icon", "legend", "athlete", "player", "players",
    "artist", "singer", "musician", "band", "group", "team", "job", "role", "career",
    "profession", "occupation", "worker", "figure", "historical", "famous", "celebrity",
    # Media, entertainment & sports umbrellas
    "movie", "movies", "film", "films", "cinema", "show", "shows", "series", "tv",
    "television", "anime", "manga", "cartoon", "animation", "animated", "comic",
    "comics", "game", "games", "gaming", "videogame", "franchise", "console",
    "music", "musical", "song", "songs", "album", "instrument", "instruments", "audio",
    "sound", "art", "artwork", "sculpture", "painting", "book", "books", "novel",
    "story", "stories", "epic", "literature", "literary", "media", "entertainment",
    "sport", "sports", "match", "competition", "event", "olympic", "play", "hobby",
    "craft", "pastime", "festival", "holiday", "tradition", "culture", "cultural",
    # Objects, tools, clothing, vehicles & materials umbrellas
    "tool", "tools", "weapon", "weapons", "defense", "gadget", "device", "machine",
    "equipment", "gear", "artifact", "relic", "invention", "creation", "product",
    "vehicle", "vehicles", "transport", "transportation", "ride", "clothing", "clothes",
    "garment", "apparel", "outfit", "footwear", "eyewear", "accessory", "furniture",
    "decor", "material", "fabric", "metal", "wood", "stone", "rock", "mineral",
    "element", "compound", "liquid", "solid", "gas", "matter", "energy", "force",
    # Abstract, science, weather & generic quality umbrellas
    "science", "scientific", "technology", "tech", "computing", "computer", "digital",
    "internet", "online", "space", "cosmos", "cosmic", "universe", "planet", "sky",
    "weather", "climate", "history", "ancient", "modern", "classic", "traditional",
    "myth", "mythical", "mythology", "folklore", "fantasy", "magic", "magical",
    "emotion", "feeling", "mood", "vibe", "atmosphere", "trait", "personality",
    "action", "activity", "move", "movement", "concept", "phenomenon", "idea",
    "law", "theory", "study", "field", "unit", "measurement", "idiom", "expression",
    "phrase", "color", "colour", "shape", "size", "style", "type", "kind", "form",
    "time", "day", "night", "year", "era", "water", "fire", "air", "power",
    "popular", "common", "special", "normal", "general", "basic", "simple", "main",
    "major", "real", "great", "good", "bad", "nice", "cool", "fun", "best", "top",
}

# Maps category label keywords -> immediate umbrella hypernyms/synonyms so repeating
# the category (or a direct umbrella synonym like "nation" for "A country" or "film"
# for "A movie or TV series") is caught cleanly even if not verbatim in the title.
CATEGORY_HYPERNYM_EXPANSIONS = {
    "country": {"nation", "state", "land", "place", "world", "geography"},
    "city": {"town", "metropolis", "capital", "megacity", "urban", "place", "location"},
    "capital": {"city", "town", "metropolis", "country", "nation", "place"},
    "megacity": {"city", "town", "metropolis", "capital", "urban", "place"},
    "landmark": {"monument", "place", "wonder", "site", "building", "structure", "location", "tourist"},
    "wonder": {"landmark", "monument", "place", "site", "structure"},
    "island": {"land", "landform", "place", "coast", "ocean", "sea", "geography"},
    "peninsula": {"land", "landform", "island", "place", "coast", "geography"},
    "mountain": {"peak", "volcano", "summit", "hill", "landform", "rock", "nature"},
    "peak": {"mountain", "summit", "volcano", "landform", "nature"},
    "volcano": {"mountain", "peak", "landform", "nature"},
    "landform": {"geography", "nature", "land", "place", "terrain", "earth"},
    "desert": {"landform", "biome", "nature", "place", "region", "landscape"},
    "forest": {"landform", "biome", "nature", "trees", "woods", "place"},
    "reef": {"ocean", "sea", "marine", "nature", "underwater", "place"},
    "river": {"water", "waterway", "region", "geography", "nature", "place"},
    "sea": {"ocean", "water", "marine", "aquatic", "nature"},
    "fruit": {"food", "produce", "plant", "edible", "sweet", "eat"},
    "vegetable": {"food", "produce", "plant", "edible", "veggie", "herb", "eat"},
    "herb": {"plant", "spice", "food", "seasoning", "vegetable", "edible"},
    "dessert": {"food", "sweet", "sweets", "cake", "pastry", "treat", "candy", "snack", "eat"},
    "sweet": {"food", "dessert", "candy", "treat", "snack", "sugary", "eat"},
    "cake": {"dessert", "sweet", "pastry", "food", "baked", "treat"},
    "drink": {"beverage", "liquid", "refreshment", "cup", "sip", "thirst"},
    "beverage": {"drink", "liquid", "refreshment"},
    "coffee": {"drink", "beverage", "cafe", "brew", "caffeine"},
    "tea": {"drink", "beverage", "cafe", "brew"},
    "dish": {"food", "meal", "cuisine", "plate", "recipe", "cooking", "eat", "edible", "delicacy"},
    "food": {"dish", "meal", "snack", "cuisine", "edible", "eat", "cooking"},
    "snack": {"food", "dish", "treat", "eat", "street", "bite"},
    "pastry": {"bread", "food", "baked", "bakery", "dessert", "dough"},
    "bread": {"pastry", "food", "baked", "bakery", "dough"},
    "spice": {"seasoning", "sauce", "condiment", "flavor", "herb", "food", "ingredient"},
    "sauce": {"condiment", "spice", "seasoning", "dip", "food", "flavor"},
    "condiment": {"sauce", "spice", "seasoning", "food", "flavor"},
    "animal": {"creature", "mammal", "beast", "wildlife", "pet", "living", "organism", "nature"},
    "creature": {"animal", "beast", "wildlife", "living", "organism", "being", "monster"},
    "bird": {"animal", "creature", "wildlife", "avian", "feathers", "wings", "fly", "flying"},
    "reptile": {"animal", "creature", "amphibian", "wildlife", "scales", "cold"},
    "bug": {"insect", "animal", "creature", "critter", "pest"},
    "dinosaur": {"prehistoric", "reptile", "animal", "creature", "fossil", "extinct", "beast"},
    "dog": {"animal", "pet", "canine", "puppy", "breed", "mammal"},
    "cat": {"animal", "pet", "feline", "kitten", "breed", "mammal"},
    "breed": {"animal", "pet", "dog", "cat", "species", "mammal"},
    "tree": {"plant", "wood", "flora", "nature", "forest", "leaves", "green"},
    "plant": {"tree", "flower", "flora", "herb", "nature", "green", "botany"},
    "flower": {"plant", "bloom", "blossom", "flora", "petal", "garden", "nature"},
    "weather": {"climate", "storm", "sky", "atmosphere", "nature", "rain", "wind", "air"},
    "climate": {"weather", "atmosphere", "nature", "season", "environment"},
    "space": {"cosmos", "cosmic", "universe", "galaxy", "astronomy", "celestial", "sky", "star"},
    "planet": {"space", "cosmos", "world", "astronomy", "orbit", "celestial"},
    "spacecraft": {"space", "rocket", "ship", "astronomy", "orbit", "nasa"},
    "science": {"scientific", "study", "research", "field", "knowledge", "theory", "nature"},
    "physics": {"science", "scientific", "force", "energy", "law", "wave", "matter"},
    "biology": {"science", "anatomy", "body", "human", "organ", "cell", "living", "medical"},
    "anatomy": {"body", "human", "biology", "organ", "medical", "science"},
    "element": {"chemical", "chemistry", "science", "metal", "matter", "atom", "periodic"},
    "technology": {"tech", "digital", "computer", "computing", "modern", "electronic", "device", "machine"},
    "computing": {"computer", "tech", "technology", "digital", "software", "code", "coding", "data"},
    "coding": {"code", "programming", "computer", "software", "tech", "digital"},
    "cybersecurity": {"security", "computer", "tech", "digital", "internet", "network", "cyber"},
    "rock": {"stone", "mineral", "metal", "gem", "earth", "geology", "material"},
    "mineral": {"rock", "stone", "crystal", "gem", "metal", "earth", "material"},
    "metal": {"rock", "mineral", "alloy", "material", "element", "iron", "steel"},
    "movie": {"film", "cinema", "show", "series", "television", "tv", "entertainment", "media", "blockbuster"},
    "film": {"movie", "cinema", "show", "animated", "animation", "entertainment", "media"},
    "series": {"show", "tv", "television", "movie", "film", "drama", "sitcom", "streaming"},
    "anime": {"manga", "cartoon", "animation", "animated", "japan", "japanese", "show", "series"},
    "animated": {"animation", "cartoon", "anime", "movie", "film", "disney", "pixar"},
    "superhero": {"hero", "character", "fictional", "comic", "comics", "marvel", "dc", "powers"},
    "character": {"fictional", "hero", "villain", "person", "figure", "cartoon", "movie", "story"},
    "villain": {"character", "enemy", "evil", "antagonist", "bad", "fictional", "boss"},
    "sidekick": {"character", "partner", "helper", "companion", "fictional", "hero"},
    "game": {"videogame", "gaming", "play", "franchise", "entertainment", "board", "card", "console"},
    "franchise": {"game", "series", "brand", "media", "entertainment"},
    "console": {"game", "gaming", "retro", "video", "arcade", "electronic", "device"},
    "music": {"song", "band", "singer", "artist", "musician", "album", "audio", "sound", "genre"},
    "band": {"music", "group", "singer", "musician", "artist", "song", "concert"},
    "song": {"music", "track", "hit", "album", "singer", "melody", "lyrics", "musical"},
    "album": {"music", "song", "record", "artist", "band", "hit"},
    "instrument": {"music", "musical", "sound", "play", "band", "orchestra", "tool"},
    "sport": {"game", "athletics", "competition", "match", "play", "exercise", "activity", "team"},
    "sports": {"sport", "game", "athletics", "competition", "match", "play", "team"},
    "athlete": {"player", "sports", "sport", "champion", "star", "legend", "person"},
    "stadium": {"arena", "venue", "field", "court", "sports", "sport", "place", "building"},
    "arena": {"stadium", "venue", "sports", "sport", "place", "building"},
    "equipment": {"gear", "tool", "item", "object", "device", "sports"},
    "gear": {"equipment", "tool", "device", "item", "object", "apparatus"},
    "tool": {"workshop", "equipment", "gear", "device", "instrument", "item", "object", "hardware"},
    "weapon": {"defense", "combat", "war", "battle", "medieval", "arms", "tool", "fight"},
    "gadget": {"device", "tool", "machine", "appliance", "item", "object", "vintage", "tech"},
    "vehicle": {"transport", "transportation", "machine", "ride", "travel", "car", "craft"},
    "clothing": {"clothes", "apparel", "garment", "wear", "outfit", "fashion", "fabric", "attire"},
    "footwear": {"shoes", "clothing", "wear", "apparel", "fashion", "accessory"},
    "accessory": {"clothing", "wear", "fashion", "item", "jewelry", "gear"},
    "furniture": {"home", "decor", "house", "room", "interior", "object", "wood"},
    "building": {"structure", "place", "architecture", "house", "site", "location"},
    "room": {"house", "home", "building", "interior", "space", "place"},
    "kitchen": {"cooking", "cook", "food", "utensil", "tool", "home", "appliance"},
    "job": {"role", "career", "profession", "occupation", "worker", "work", "person", "people"},
    "role": {"job", "career", "profession", "occupation", "person", "character"},
    "body": {"human", "anatomy", "organ", "part", "biology", "person"},
    "emotion": {"feeling", "mood", "mind", "mental", "human", "heart", "state"},
    "feeling": {"emotion", "mood", "mind", "mental", "human", "heart", "state"},
    "mood": {"vibe", "atmosphere", "feeling", "emotion", "tone", "style"},
    "action": {"verb", "move", "movement", "activity", "do", "physical", "motion"},
    "verb": {"action", "word", "activity", "move", "do"},
    "adjective": {"word", "trait", "descriptive", "quality", "feeling", "style"},
    "trait": {"personality", "quality", "character", "archetype", "adjective", "person"},
    "idiom": {"phrase", "expression", "saying", "proverb", "figure", "words", "language"},
    "expression": {"idiom", "phrase", "saying", "words", "language"},
    "history": {"historical", "ancient", "past", "era", "empire", "civilization", "culture"},
    "civilization": {"empire", "ancient", "history", "historical", "kingdom", "culture", "people"},
    "myth": {"mythical", "mythology", "legend", "legendary", "folklore", "fantasy", "story", "magic"},
    "mythical": {"myth", "mythology", "legend", "legendary", "folklore", "fantasy", "creature", "monster"},
    "folklore": {"myth", "mythical", "mythology", "legend", "story", "tradition", "culture"},
    "artifact": {"relic", "object", "ancient", "treasure", "item", "legendary", "history"},
    "novel": {"book", "story", "literature", "literary", "classic", "epic", "fiction", "read"},
    "artwork": {"art", "painting", "sculpture", "masterpiece", "museum", "classic", "artist"},
    "festival": {"holiday", "celebration", "event", "tradition", "culture", "parade", "party"},
    "hobby": {"craft", "pastime", "activity", "art", "fun", "leisure"},
    "craft": {"hobby", "art", "skill", "handmade", "tradition", "activity"},
    "philippine": {"philippines", "filipino", "pinoy", "asia", "asian", "culture"},
    "filipino": {"philippines", "philippine", "pinoy", "asia", "asian", "culture"},
    "asian": {"asia", "culture", "tradition", "eastern", "oriental"},
    "internet": {"online", "web", "app", "digital", "social", "media", "website", "platform"},
    "invention": {"breakthrough", "technology", "device", "machine", "science", "history", "discovery"},
}


IRREGULAR_PLURALS = {
    "wolves": "wolf", "wolf": "wolves",
    "knives": "knife", "knife": "knives",
    "leaves": "leaf", "leaf": "leaves",
    "scarves": "scarf", "scarf": "scarves",
    "shelves": "shelf", "shelf": "shelves",
    "loaves": "loaf", "loaf": "loaves",
    "calves": "calf", "calf": "calves",
    "elves": "elf", "elf": "elves",
    "dwarves": "dwarf", "dwarf": "dwarves",
    "thieves": "thief", "thief": "thieves",
    "halves": "half", "half": "halves",
    "wives": "wife", "wife": "wives",
    "lives": "life", "life": "lives",
    "mice": "mouse", "mouse": "mice",
    "teeth": "tooth", "tooth": "teeth",
    "feet": "foot", "foot": "feet",
    "geese": "goose", "goose": "geese",
    "cacti": "cactus", "cactus": "cacti",
    "octopi": "octopus", "octopus": "octopi",
    "fungi": "fungus", "fungus": "fungi",
    "nuclei": "nucleus", "nucleus": "nuclei",
    "dice": "die", "die": "dice",
    "oxen": "ox", "ox": "oxen",
    "children": "child", "child": "children",
    "men": "man", "man": "men",
    "women": "woman", "woman": "women",
    "people": "person", "person": "people",
    "hippopotami": "hippopotamus", "hippopotamus": "hippopotami",
    "platypi": "platypus", "platypus": "platypi",
    "volcanoes": "volcano", "volcano": "volcanoes",
    "potatoes": "potato", "potato": "potatoes",
    "tomatoes": "tomato", "tomato": "tomatoes",
    "heroes": "hero", "hero": "heroes",
    "mosquitoes": "mosquito", "mosquito": "mosquitoes",
    "dominoes": "domino", "domino": "dominoes",
    "mangoes": "mango", "mango": "mangoes",
    "tornadoes": "tornado", "tornado": "tornadoes",
    "torpedoes": "torpedo", "torpedo": "torpedoes",
    "echoes": "echo", "echo": "echoes",
}


def word_forms(w: str) -> set:
    forms = {w, w + "s", w + "es"}
    if w in IRREGULAR_PLURALS:
        forms.add(IRREGULAR_PLURALS[w])
    if w.endswith("y") and len(w) >= 3:
        forms.add(w[:-1] + "ies")
    if w.endswith("ies") and len(w) >= 4:
        forms.add(w[:-3] + "y")
    if w.endswith("f") and len(w) >= 3:
        forms.add(w[:-1] + "ves")
    if w.endswith("fe") and len(w) >= 4:
        forms.add(w[:-2] + "ves")
    if w.endswith("ves") and len(w) >= 4:
        forms.add(w[:-3] + "f")
        forms.add(w[:-3] + "fe")
    if w.endswith("es") and len(w) >= 4:
        forms.add(w[:-2])
    if w.endswith("s") and len(w) >= 3:
        forms.add(w[:-1])
    return forms


def same_word(a: str, b: str) -> bool:
    """True if single- or multi-word phrases represent the same word/phrase (handles plurals, accents & spacing)."""
    na, nb = normalize_phrase(a), normalize_phrase(b)
    if not na or not nb:
        return False
    if na == nb or na.replace(" ", "") == nb.replace(" ", ""):
        return True
    ta, tb = na.split(), nb.split()
    if len(ta) == 1 and len(tb) == 1:
        return tb[0] in word_forms(ta[0]) or ta[0] in word_forms(tb[0])
    if len(ta) == len(tb):
        if all(x == y or y in word_forms(x) or x in word_forms(y) for x, y in zip(ta, tb)):
            return True
    ca, cb = "".join(ta), "".join(tb)
    return cb in word_forms(ca) or ca in word_forms(cb)


def is_correct_answer(guess: str, target: str) -> bool:
    """
    True if `guess` should be accepted as the correct answer for `target`:
      - Exact, spacing/hyphen, plural, or regular inflection match
      - British/American spelling variants & leading articles ("the bicycle")
      - Curated shorthand & synonym equivalents ("bike" <-> "bicycle", "fridge" <-> "refrigerator")
    """
    return word_expansion.is_equivalent_answer(
        guess, target, base_same_fn=same_word, stems_fn=word_stems
    )


def word_stems(w: str) -> set:
    """Meaning-preserving lemmatizer: blocks false-positive merges like lively/living/lives or hard/hardly."""
    stems = set()
    for tok in normalize_phrase(w).split():
        stems.add(tok)
        if tok in IRREGULAR_STEMS:
            stems.add(IRREGULAR_STEMS[tok])
            continue
        if tok in STEM_BLOCKLIST:
            continue
        for suf, rep in SAFE_INFLECTION_RULES:
            if len(tok) > len(suf) + 2 and tok.endswith(suf):
                if suf == "s" and tok.endswith(("ss", "us", "is")):
                    continue
                if suf == "es" and not tok.endswith(("ches", "shes", "xes", "zes", "sses", "oes")):
                    continue
                base = tok[:-len(suf)] + rep
                if len(base) >= 3:
                    stems.add(base)
                    if suf in ("ed", "ing", "er", "est"):
                        if len(base) >= 4 and base[-1] == base[-2] and base[-1] not in "lsz":
                            stems.add(base[:-1])
                break
    return stems


def _edits1(w: str) -> set:
    splits = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    deletes = [L + R[1:] for L, R in splits if R]
    transposes = [L + R[1] + R[0] + R[2:] for L, R in splits if len(R) > 1]
    replaces = [L + c + R[1:] for L, R in splits if R for c in ALPHA]
    inserts = [L + c + R for L, R in splits for c in ALPHA]
    return set(deletes + transposes + replaces + inserts)


def autocorrect_token(word: str, engine: dict):
    w2i = engine["w2i"]
    if len(word) < 3 or not word.isalpha() or word in w2i or word in STOP_WORDS:
        return None
    cands1 = [w for w in _edits1(word) if w in w2i]
    if cands1:
        cands1.sort(key=lambda w: w2i[w])
        if len(word) <= 3 and len(cands1) > 2:
            trans = {word[:i] + word[i + 1] + word[i] + word[i + 2:] for i in range(len(word) - 1)}
            tc = [w for w in cands1 if w in trans]
            return tc[0] if tc else None
        return cands1[0]
    if len(word) >= 5:
        pool = [w for w in engine["by_first"].get(word[0], []) if abs(len(w) - len(word)) <= 2]
        matches = difflib.get_close_matches(word, pool, n=3, cutoff=0.82)
        if matches:
            matches.sort(key=lambda w: (-difflib.SequenceMatcher(None, word, w).ratio(), w2i[w]))
            return matches[0]
    return None


def autocorrect_phrase(phrase: str, engine: dict, target: str = ""):
    """Autocorrect single or multi-word guesses (returns corrected phrase or None)."""
    clean = normalize_phrase(phrase)
    if not clean:
        return None
    target_toks = set()
    if target:
        nt = normalize_phrase(target)
        if is_correct_answer(clean, nt):
            return None
        c_flat = clean.replace(" ", "")
        nt_flat = nt.replace(" ", "")
        # Prioritize genuine 1-edit typos of the target word/phrase (fixes 4-7 letter words that score < 0.86 ratio!)
        if len(c_flat) >= 4 and (
            c_flat in _edits1(nt_flat)
            or difflib.SequenceMatcher(None, c_flat, nt_flat).ratio() >= 0.84
        ):
            return nt
        if len(c_flat) >= 4:
            for al in word_expansion.aliases_for(nt):
                al_flat = normalize_phrase(al).replace(" ", "")
                if len(al_flat) >= 4 and (
                    c_flat in _edits1(al_flat)
                    or difflib.SequenceMatcher(None, c_flat, al_flat).ratio() >= 0.84
                ):
                    return nt
        for tt in nt.split():
            if len(tt) >= 4:
                target_toks.add(tt)
    toks = clean.split()
    if len(toks) > 4:
        return None
    changed = False
    out = []
    for tok in toks:
        if tok in engine["w2i"] or tok in STOP_WORDS or _resolve_vocab_token(tok, engine["w2i"]) is not None:
            out.append(tok)
        else:
            # Prefer a 1-edit match to a token of the current target before falling back to GloVe frequency
            t_hit = None
            if len(tok) >= 4 and target_toks:
                e1 = _edits1(tok)
                for tt in target_toks:
                    if tt in e1:
                        t_hit = tt
                        break
            fix = t_hit or autocorrect_token(tok, engine)
            if not fix:
                return None
            out.append(fix)
            changed = True
    if not changed:
        return None
    cand = " ".join(out)
    if target and is_correct_answer(cand, normalize_phrase(target)):
        return normalize_phrase(target)
    v, _, _ = phrase_vector(engine, cand)
    return cand if v is not None else None


STEM_TO_GROUPS = {}
for _grp, _members in TRAIT_GROUPS.items():
    for _m in _members:
        STEM_TO_GROUPS.setdefault(_m, set()).add(_grp)
        for _st in word_stems(_m):
            STEM_TO_GROUPS.setdefault(_st, set()).add(_grp)

OPPOSITE_GROUPS = {}
for _a, _b in CONTRAST_AXES:
    OPPOSITE_GROUPS.setdefault(_a, set()).add(_b)
    OPPOSITE_GROUPS.setdefault(_b, set()).add(_a)

DIRECT_ANTONYMS = {}
for _a, _b in ANTONYM_PAIRS:
    DIRECT_ANTONYMS.setdefault(_a, set()).add(_b)
    DIRECT_ANTONYMS.setdefault(_b, set()).add(_a)


def groups_of(word: str) -> set:
    out = set()
    for st_w in word_stems(word):
        out |= STEM_TO_GROUPS.get(st_w, set())
    return out


def is_direct_antonym(guess_word: str, target_words: set) -> bool:
    g_stems = word_stems(guess_word)
    for gs in g_stems:
        ants = DIRECT_ANTONYMS.get(gs)
        if ants and (ants & target_words):
            return True
    return False


def rank_of(sorted_ascending: np.ndarray, value: float) -> int:
    return int(1 + len(sorted_ascending) - np.searchsorted(sorted_ascending, value, side="right"))


def clamp_f(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(x)))


def rank_to_heat(rank: int, n_vocab: int) -> float:
    anchors = [(r, h) for r, h in RANK_ANCHORS if r < n_vocab] + [(max(n_vocab, 2), 0)]
    xs = [math.log(r) for r, _ in anchors]
    ys = [h for _, h in anchors]
    return float(np.interp(math.log(max(rank, 1)), xs, ys))


def zscore_to_heat(z: float) -> float:
    return float(np.interp(z, [-1.0, 0.0, 1.0, 2.0, 3.0, 4.2, 5.5, 7.0], [0, 8, 22, 40, 58, 76, 90, 98]))


def tier_index(heat: int) -> int:
    for i, (lo, hi, *_r) in enumerate(TIERS):
        if lo <= heat <= hi:
            return i
    return 0


def attempt_eval_info(attempts_used: int, attempts_max: int) -> tuple:
    """Scale attempt strike bonuses dynamically for 4, 5, or 6 attempts!"""
    if attempts_used <= 1:
        return ("ONE-SHOT FORGE!", 20.0, "high1")
    if attempts_used == 2:
        return ("RAZOR SHARP!", 12.0, "high2")
    if attempts_used >= attempts_max:
        return ("CLOSE CALL!", 0.0, "close")
    return ("SOLID STRIKE", 5.0, "good")


def streak_tier_info(streak: int, bonus_mult: float = 0.0) -> dict:
    if streak <= 0:
        return {
            "idx": 0, "name": STREAK_TIERS[0][1], "base_mult": 1.0, "bonus_mult": 0.0,
            "mult": 1.0, "color": STREAK_TIERS[0][3], "next_at": STREAK_TIERS[1][0], "is_high": False,
        }
    t_idx = 0
    for i, (min_s, *_r) in enumerate(STREAK_TIERS):
        if streak >= min_s:
            t_idx = i
    min_s, name, base_mult, color = STREAK_TIERS[t_idx]
    nxt = STREAK_TIERS[t_idx + 1][0] if t_idx < len(STREAK_TIERS) - 1 else min_s
    eff_mult = round(base_mult + bonus_mult, 2)
    return {
        "idx": t_idx,
        "name": name,
        "base_mult": base_mult,
        "bonus_mult": round(bonus_mult, 2),
        "mult": eff_mult,
        "color": color,
        "next_at": nxt,
        "is_high": t_idx >= 3,
    }


def plain_tip(relation: str, vec_heat: float) -> str:
    if relation == "partial":
        return "Part of the exact phrase!"
    if relation == "core":
        return "Strongly tied to the target"
    if relation == "desc":
        return "Directly describes the target"
    if relation == "desc_generic":
        return "Broad trait of the target"
    if relation == "desc_syn":
        return "Shares a key quality with the target"
    if relation == "loose":
        return "Loosely connected to the target"
    if relation == "umbrella_direct":
        return "Direct umbrella match — narrow down the exact word!"
    if relation == "umbrella_macro":
        return "Right broad domain — get more specific!"
    if relation == "onto_true":
        return "Broad clue fits — narrow it down!"
    if relation == "onto_false":
        return "Opposite broad class — try the other side!"
    if relation == "counterpart_close":
        return "Neighboring class — close domain, wrong group"
    if relation == "counterpart_far":
        return "Wrong class — try a different category"
    if relation == "filler":
        return "Too generic — try a descriptive word or trait"
    if relation == "hypernym_cat":
        return "Direct umbrella match — narrow down the exact word!"
    if relation == "hypernym_domain":
        return "Right broad category — narrow it down!"
    if relation == "hypernym_broad":
        return "Broad umbrella word — be more specific"
    if relation == "contrast":
        return "Opposite or mismatched domain"
    if relation == "sibling":
        return "Same category, different word"
    if vec_heat >= 72:
        return "Very close in meaning"
    if vec_heat >= 50:
        return "Warm semantic neighborhood"
    if vec_heat >= 30:
        return "A faint connection"
    return "No real connection"


# ===========================================================================
# 3. DATA LOADING (cached), CSLS hubness, corpus SVD & 5-layer scoring
# ===========================================================================
_ENGINE_LOCK = threading.Lock()
_ENGINE_CACHE = None


def load_engine() -> dict:
    global _ENGINE_CACHE
    if _ENGINE_CACHE is not None:
        return _ENGINE_CACHE
    with _ENGINE_LOCK:
        if _ENGINE_CACHE is not None:
            return _ENGINE_CACHE
        _ENGINE_CACHE = _load_engine_uncached()
        return _ENGINE_CACHE


def _load_engine_uncached() -> dict:
    vec_p, words_p, meta_p = (os.path.join(DATA_DIR, n) for n in ("vectors.npy", "words.txt", "meta.json"))
    status = "fallback"
    meta_doc = {}
    if all(os.path.exists(p) for p in (vec_p, words_p, meta_p)):
        try:
            with open(meta_p, encoding="utf-8") as f:
                meta_doc = json.load(f)
                status = "glove" if meta_doc.get("signature") == forge_data.data_signature() else "stale"
        except (OSError, ValueError):
            status = "stale"
    if status == "glove":
        V = np.load(vec_p).astype(np.float32)
        with open(words_p, encoding="utf-8") as f:
            words = f.read().split("\n")
        if len(words) != len(V):
            raise ValueError("data/words.txt and data/vectors.npy do not match. Run setup_data.py again.")
    else:
        all_source_clues = list(forge_data.CLUES) + list(word_expansion.EXTRA_CLUES)
        targets = [t for c in all_source_clues for t in c["targets"]]
        req_set = set(forge_data.required_words())
        for ec in word_expansion.EXTRA_CLUES:
            for t_str, info in ec["targets"].items():
                req_set.update(content_tokens(t_str))
                for grp in (info["desc"], info["core"], info["loose"]):
                    for w in grp:
                        req_set.update(content_tokens(w))
        for s_term, s_anchors in getattr(word_expansion, "SYNTHETIC_VOCAB", {}).items():
            req_set.update(content_tokens(s_term))
            for a_item in s_anchors:
                a_w = a_item[0] if isinstance(a_item, (tuple, list)) else a_item
                req_set.update(content_tokens(str(a_w)))
        words = sorted(req_set)
        idx = {w: i for i, w in enumerate(words)}
        V = np.zeros((len(words), len(targets)), dtype=np.float32)
        for j, (c, t) in enumerate([(c, t) for c in all_source_clues for t in c["targets"]]):
            info = c["targets"][t]
            toks = list(content_tokens(t))
            for grp in (info["desc"], info["core"], info["loose"]):
                for w in grp:
                    toks.extend(content_tokens(w))
            for tok in toks:
                if tok in idx:
                    V[idx[tok], j] = 1.0
        nrms = np.linalg.norm(V, axis=1, keepdims=True)
        V = V / np.where(nrms == 0, 1.0, nrms)

    w2i = {w: i for i, w in enumerate(words)}
    synthetic_words = set()
    # Hybrid Synthetic Vector Injection: project OOV modern/pop-culture terms onto the 100D unit sphere
    # from weighted in-vocab anchors without modifying or invalidating data/vectors.npy or data/meta.json!
    synth_spec = getattr(word_expansion, "SYNTHETIC_VOCAB", None)
    if status == "glove":
        base_n = len(words)
        synth_words_new = []
        synth_vecs_new = []

        def _get_vec_by_idx(a_idx: int):
            return V[a_idx] if a_idx < base_n else synth_vecs_new[a_idx - base_n]

        # Pass A: Explicit SYNTHETIC_VOCAB anchor projections (hand-tuned weights)
        if isinstance(synth_spec, dict) and synth_spec:
            for _pass in range(2):
                added_this_pass = 0
                for raw_term, anchors in synth_spec.items():
                    term = normalize_phrase(str(raw_term))
                    if not term or " " in term or term in w2i:
                        continue
                    acc = np.zeros(V.shape[1], dtype=np.float64)
                    used_a = 0
                    for idx_a, item in enumerate(anchors or []):
                        if isinstance(item, (tuple, list)) and len(item) >= 2:
                            aw = normalize_phrase(str(item[0]))
                            wt = float(item[1])
                        else:
                            aw = normalize_phrase(str(item))
                            wt = max(0.7, 1.5 - idx_a * 0.08)
                        if aw in w2i and wt > 0:
                            a_vec = _get_vec_by_idx(w2i[aw])
                            acc += wt * a_vec.astype(np.float64)
                            used_a += 1
                    if used_a >= 2:
                        nrm = float(np.linalg.norm(acc))
                        if nrm > 1e-8:
                            unit_v = (acc / nrm).astype(np.float32)
                            w2i[term] = base_n + len(synth_words_new)
                            synth_words_new.append(term)
                            synth_vecs_new.append(unit_v)
                            synthetic_words.add(term)
                            added_this_pass += 1
                if not added_this_pass:
                    break

        # Pass B (v16.17.0): Auto-synthesize any remaining OOV target tokens in word_expansion.EXTRA_CLUES
        # from their curated core/desc/loose neighbor anchors so 100% of expanded targets stay playable
        # on Vercel even before data/vectors.npy is rebuilt or for modern/regional terms absent from GloVe!
        extra_clues_src = list(getattr(word_expansion, "EXTRA_CLUES", []) or [])
        if extra_clues_src:
            for _pass in range(2):
                added_auto = 0
                for ec in extra_clues_src:
                    cat_anchor_toks = content_tokens(str(ec.get("category", "") or ""))
                    ec_targets = ec.get("targets") or {}
                    for t_str, info in ec_targets.items():
                        ct = content_tokens(t_str)
                        missing_toks = [tok for tok in ct if tok not in w2i]
                        if not missing_toks:
                            continue
                        # Build weighted anchor pool from target's curated core/desc/loose + category tokens
                        weighted_anchors = []
                        for grp_name, wt in (("core", 1.5), ("desc", 1.15), ("loose", 0.85)):
                            raw_g = info.get(grp_name)
                            g_items = [raw_g] if isinstance(raw_g, str) else (raw_g or [])
                            for phrase in g_items:
                                for atok in content_tokens(str(phrase)):
                                    weighted_anchors.append((atok, wt))
                        for atok in cat_anchor_toks:
                            weighted_anchors.append((atok, 0.6))
                        # Also include any already-in-vocab sibling tokens inside the same multi-word target
                        for atok in ct:
                            if atok in w2i:
                                weighted_anchors.append((atok, 0.9))

                        for mtok in missing_toks:
                            if mtok in w2i:
                                continue
                            acc = np.zeros(V.shape[1], dtype=np.float64)
                            used_a = 0
                            seen_a = set()
                            for aw, wt in weighted_anchors:
                                if aw == mtok or aw in seen_a or aw not in w2i:
                                    continue
                                seen_a.add(aw)
                                a_vec = _get_vec_by_idx(w2i[aw])
                                acc += wt * a_vec.astype(np.float64)
                                used_a += 1
                            if used_a >= 1:
                                nrm = float(np.linalg.norm(acc))
                                if nrm > 1e-8:
                                    unit_v = (acc / nrm).astype(np.float32)
                                    w2i[mtok] = base_n + len(synth_words_new)
                                    synth_words_new.append(mtok)
                                    synth_vecs_new.append(unit_v)
                                    synthetic_words.add(mtok)
                                    added_auto += 1
                if not added_auto:
                    break

        if synth_vecs_new:
            words = list(words) + synth_words_new
            V = np.vstack([V, np.vstack(synth_vecs_new).astype(np.float32)])

    by_first = {}
    for w in words:
        if w:
            by_first.setdefault(w[0], []).append(w)

    def _target_ok(t_str: str) -> bool:
        ct = content_tokens(t_str)
        return bool(ct) and all(tok in w2i for tok in ct)

    clues = []
    cat_to_idx = {}
    for c in forge_data.CLUES:
        present = [t for t in c["targets"] if _target_ok(t)]
        if len(present) >= MIN_TARGETS_PER_CLUE:
            cat_to_idx[c["category"]] = len(clues)
            clues.append({
                "category": c["category"],
                "level": c["level"],
                "targets": list(present),
                "rel": {t: c["targets"][t] for t in present},
            })

    # Dynamically merge word_expansion.EXTRA_CLUES (zero meta.json invalidation!)
    for ec in word_expansion.EXTRA_CLUES:
        cat_name = ec["category"]
        ec_targets = ec.get("targets") or {}
        if cat_name in cat_to_idx:
            entry = clues[cat_to_idx[cat_name]]
            existing_norm = {normalize_phrase(x) for x in entry["targets"]}
            for t, info in ec_targets.items():
                if normalize_phrase(t) in existing_norm:
                    continue
                if _target_ok(t):
                    entry["targets"].append(t)
                    entry["rel"][t] = info
                    existing_norm.add(normalize_phrase(t))
        else:
            present = [t for t in ec_targets if _target_ok(t)]
            if len(present) >= MIN_TARGETS_PER_CLUE:
                cat_to_idx[cat_name] = len(clues)
                clues.append({
                    "category": cat_name,
                    "level": int(ec.get("level", 1)),
                    "targets": list(present),
                    "rel": {t: ec_targets[t] for t in present},
                })

    hub_bias = np.zeros(len(words), dtype=np.float64)
    corpus_svd = None
    if status == "glove":
        t_vecs = []
        for c in clues:
            for t in c["targets"]:
                ct = content_tokens(t)
                if len(ct) == 1:
                    t_vecs.append(V[w2i[ct[0]]])
                else:
                    mv = np.sum([V[w2i[tok]] for tok in ct], axis=0)
                    nm = float(np.linalg.norm(mv))
                    if nm > 0:
                        t_vecs.append((mv / nm).astype(np.float32))
        if len(t_vecs) >= 25:
            T_mat_T = np.vstack(t_vecs).astype(np.float32).T
            n_vocab = V.shape[0]
            k = min(20, T_mat_T.shape[1])
            hub_bias = np.zeros(n_vocab, dtype=np.float64)
            chunk_sz = 2048
            for _s in range(0, n_vocab, chunk_sz):
                _e = min(n_vocab, _s + chunk_sz)
                sim_blk = (V[_s:_e] @ T_mat_T).astype(np.float32)
                part = np.partition(sim_blk, -k, axis=1)[:, -k:]
                hub_bias[_s:_e] = part.mean(axis=1).astype(np.float64)
        if meta_doc.get("post_svd_top5") and meta_doc.get("post_var_top5"):
            corpus_svd = {
                "post_svd_top5": meta_doc["post_svd_top5"],
                "post_var_top5": meta_doc["post_var_top5"],
                "pre_svd_top5": meta_doc.get("pre_svd_top5"),
            }
        else:
            V64 = V.astype(np.float64)
            eig = np.maximum(np.linalg.eigvalsh(V64.T @ V64)[::-1], 0.0)
            sv = np.sqrt(eig)
            tot = float(np.sum(eig)) or 1.0
            corpus_svd = {
                "post_svd_top5": [round(float(x), 4) for x in sv[:5]],
                "post_var_top5": [round(float(x / tot * 100.0), 2) for x in eig[:5]],
                "pre_svd_top5": None,
            }

    target_mult = {}
    for c in clues:
        for t in c["targets"]:
            nt = normalize_phrase(t)
            if nt:
                target_mult[nt] = target_mult.get(nt, 0) + 1
    missing = sorted(w for w in forge_data.required_words() if w not in w2i)
    return {
        "words": words, "w2i": w2i, "by_first": by_first, "V": V,
        "hub_bias": hub_bias, "corpus_svd": corpus_svd,
        "synthetic_count": len(synthetic_words), "synthetic_words": synthetic_words,
        "status": status, "clues": clues, "missing": missing,
        "target_mult": target_mult,
    }


def is_challenge_word(target: str, info: dict | None = None) -> bool:
    """True if `target` is a non-mainstream / challenge word from the expanded library."""
    if isinstance(info, dict) and info.get("tier") == "challenge":
        return True
    return word_expansion.is_challenge_target(target)


def _cat_targets_by_tier(cat_entry: dict, want_challenge: bool) -> list:
    rel = cat_entry.get("rel") or {}
    return [
        t for t in cat_entry["targets"]
        if is_challenge_word(t, rel.get(t)) == bool(want_challenge)
    ]


def _target_inv_weight(engine: dict, target: str) -> float:
    """Inverse category-multiplicity weight so multi-category targets never get 2x-3x draw odds."""
    tm = engine.get("target_mult") if isinstance(engine, dict) else None
    if not tm:
        return 1.0
    m = int(tm.get(normalize_phrase(target), 1) or 1)
    return 1.0 / max(1, m)


def _weighted_sample_without_replacement(items: list, weights: list, k: int, rng: random.Random) -> list:
    """Deterministic weighted sampling without replacement."""
    paired = [(it, max(0.0, float(w))) for it, w in zip(items, weights) if float(w) > 0]
    chosen = []
    for _ in range(min(int(k), len(paired))):
        tot = sum(w for _, w in paired)
        if tot <= 0:
            idx = rng.randrange(len(paired))
        else:
            pick_r = rng.random() * tot
            acc = 0.0
            idx = len(paired) - 1
            for j, (_, w) in enumerate(paired):
                acc += w
                if pick_r <= acc:
                    idx = j
                    break
        chosen.append(paired.pop(idx)[0])
    return chosen


def _weighted_choice_target(engine: dict, targets: list, rng: random.Random):
    """Pick 1 target weighted by inverse multiplicity so every unique word has equal odds."""
    if not targets:
        return None
    if len(targets) == 1:
        return targets[0]
    wts = [_target_inv_weight(engine, t) for t in targets]
    tot = sum(wts)
    if tot <= 0:
        return rng.choice(targets)
    r = rng.random() * tot
    acc = 0.0
    for t, w in zip(targets, wts):
        acc += w
        if r <= acc:
            return t
    return targets[-1]


def make_daily_plan(engine: dict, rng: random.Random) -> list:
    """
    Deterministic 7-round Daily Quickplay / Archive plan:
    - Inverse-multiplicity word-weighted category sampling so every unique word has equal odds.
    - Guarantees zero duplicate targets across the 7 rounds even when words appear in multiple categories.
    - 6 mainstream rounds + exactly 1 challenge word (placed on a level 2/3 round when available).
    """
    clues = engine["clues"]
    used, plan_cis = set(), []

    def _cat_weight(ci_i: int, want_ch: bool = False) -> float:
        ts = _cat_targets_by_tier(clues[ci_i], want_ch) or clues[ci_i]["targets"]
        return max(0.25, sum(_target_inv_weight(engine, t) for t in ts))

    for level, count in LEVEL_PLAN:
        pool = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and c["level"] == level and i not in used]
        wts = [_cat_weight(ci, False) for ci in pool]
        for ci in _weighted_sample_without_replacement(pool, wts, count, rng):
            used.add(ci)
            plan_cis.append(ci)
    rest = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and i not in used]
    if len(plan_cis) < DAILY_ROUNDS and rest:
        r_wts = [_cat_weight(ci, False) for ci in rest]
        for ci in _weighted_sample_without_replacement(rest, r_wts, DAILY_ROUNDS - len(plan_cis), rng):
            used.add(ci)
            plan_cis.append(ci)
    plan_cis = plan_cis[:DAILY_ROUNDS]

    # Pick exactly 1 challenge slot across the 7 rounds (preferring a level 2/3 category with challenge words)
    ch_candidates = [idx for idx, ci in enumerate(plan_cis) if _cat_targets_by_tier(clues[ci], True)]
    if not ch_candidates:
        ch_cat_pool = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and i not in used and _cat_targets_by_tier(c, True)]
        if ch_cat_pool and plan_cis:
            swap_slot = len(plan_cis) - 1
            ch_wts = [_cat_weight(ci, True) for ci in ch_cat_pool]
            plan_cis[swap_slot] = _weighted_sample_without_replacement(ch_cat_pool, ch_wts, 1, rng)[0]
            ch_candidates = [swap_slot]

    pref_ch = [idx for idx in ch_candidates if clues[plan_cis[idx]]["level"] >= 2]
    ch_slot = rng.choice(pref_ch or ch_candidates) if ch_candidates else -1

    out = []
    used_targets_norm = set()
    for idx, ci in enumerate(plan_cis):
        c = clues[ci]
        base_ts = _cat_targets_by_tier(c, idx == ch_slot) or c["targets"]
        avail = [t for t in base_ts if normalize_phrase(t) not in used_targets_norm]
        if not avail:
            avail = [t for t in c["targets"] if normalize_phrase(t) not in used_targets_norm] or list(base_ts)
        chosen_t = _weighted_choice_target(engine, avail, rng)
        used_targets_norm.add(normalize_phrase(chosen_t))
        out.append((ci, chosen_t))
    return out


def make_daily_word_plan(engine: dict, day_str: str) -> list:
    """Pick 1 deterministic mainstream single-word Word of the Day, distinct from today's 7 Daily Quickplay targets."""
    clues = engine["clues"]
    dq_targets = {t for _, t in make_daily_plan(engine, random.Random(f"forguess-{day_str}"))}
    rng = random.Random(f"forguess-wotd-{day_str}")
    dq_norm = {normalize_phrase(x) for x in dq_targets}
    raw_pool = [
        (ci, t)
        for ci, c in enumerate(clues)
        if _is_default_clue_allowed(c) and c["level"] in (1, 2)
        for t in _cat_targets_by_tier(c, False)
        if " " not in t and normalize_phrase(t) not in dq_norm
    ]
    seen_dw = set()
    pool = []
    for ci, t in raw_pool:
        nt = normalize_phrase(t)
        if nt and nt not in seen_dw:
            seen_dw.add(nt)
            pool.append((ci, t))
    if not pool:
        pool = [
            (ci, t)
            for ci, c in enumerate(clues)
            if _is_default_clue_allowed(c)
            for t in _cat_targets_by_tier(c, False)
            if " " not in t and t not in dq_targets
        ]
    if not pool:
        pool = [
            (ci, t)
            for ci, c in enumerate(clues)
            if _is_default_clue_allowed(c)
            for t in c["targets"]
            if " " not in t and t not in dq_targets
        ]
    if not pool:
        pool = [(ci, t) for ci, c in enumerate(clues) if _is_default_clue_allowed(c) for t in c["targets"]]
    return [rng.choice(pool)]


RECENT_WORDS_MAX = 480


def _recent_words_history() -> list:
    """Return ordered list of recently played targets across all modes (oldest -> newest)."""
    out = []
    seen = set()
    try:
        p_rec = ss.player.get("recent_words") if isinstance(ss.get("player"), dict) else []
        s_rec = ss.get("session_recent_words", [])
    except Exception:
        p_rec, s_rec = [], []
    for w in list(p_rec or []) + list(s_rec or []):
        nw = normalize_phrase(str(w))
        if nw and nw not in seen:
            seen.add(nw)
            out.append(nw)
    return out[-RECENT_WORDS_MAX:]


def _recent_cats_history() -> list:
    """Return ordered list of recently played category indices across this session."""
    try:
        raw = ss.get("session_recent_cats", []) or []
        return [int(c) for c in raw if isinstance(c, (int, float))][-24:]
    except Exception:
        return []


def record_recent_word(target: str, clue_idx: int = -1) -> None:
    """Append any played target to the rolling 480-word anti-repeat shuffle-bag memory."""
    nw = normalize_phrase(target)
    if not nw:
        return
    try:
        s_rec = [x for x in list(ss.get("session_recent_words", []) or []) if x != nw]
        s_rec.append(nw)
        ss.session_recent_words = s_rec[-RECENT_WORDS_MAX:]

        if isinstance(ss.get("player"), dict):
            p_rec = [x for x in list(ss.player.get("recent_words", []) or []) if x != nw]
            p_rec.append(nw)
            ss.player["recent_words"] = p_rec[-RECENT_WORDS_MAX:]

        if clue_idx >= 0:
            s_cats = [c for c in list(ss.get("session_recent_cats", []) or []) if c != int(clue_idx)]
            s_cats.append(int(clue_idx))
            ss.session_recent_cats = s_cats[-24:]
    except Exception:
        pass


def _pick_least_recent(candidates: list, recent_list: list, rng: random.Random, engine: dict | None = None):
    """Pick fairly among unseen candidates (inverse-multiplicity weighted); fallback to oldest-seen third."""
    if not candidates:
        return None
    recent_set = set(recent_list)
    fresh = [item for item in candidates if normalize_phrase(item[1] if isinstance(item, tuple) else item) not in recent_set]
    pool = fresh
    if not pool:
        pos_map = {w: idx for idx, w in enumerate(recent_list)}
        ranked = sorted(candidates, key=lambda item: pos_map.get(normalize_phrase(item[1] if isinstance(item, tuple) else item), -1))
        pool = ranked[:max(1, min(len(ranked), max(3, len(ranked) // 3)))]
    if engine is not None and len(pool) > 1:
        wts = [_target_inv_weight(engine, item[1] if isinstance(item, tuple) else item) for item in pool]
        tot = sum(wts)
        if tot > 0:
            r = rng.random() * tot
            acc = 0.0
            for item, w in zip(pool, wts):
                acc += w
                if r <= acc:
                    return item
            return pool[-1]
    return rng.choice(pool)


def make_quickplay_plan(engine: dict, rng: random.Random, recent_words: list | None = None) -> list:
    """
    Anti-repeat randomized 7-round Quickplay plan.
    Uses mainstream words by default, sprinkling 1 challenge word only occasionally (~35% of runs).
    """
    clues = engine["clues"]
    recent_list = list(recent_words) if recent_words is not None else _recent_words_history()
    recent_set = set(recent_list)
    used_cats, used_targets, plan = set(), set(), []

    include_one_challenge = rng.random() < 0.35
    challenge_quota = 1 if include_one_challenge else 0

    recent_cats_set = set(_recent_cats_history()[-10:])

    def _pick_from_level_pool(
        pool_cis: list,
        need: int,
        fresh_only: bool = False,
        want_challenge: bool = False,
        allow_any_tier: bool = False,
    ) -> int:
        nonlocal plan
        if not pool_cis or need <= 0:
            return 0
        def _elig(ci_i: int) -> list:
            c = clues[ci_i]
            base = c["targets"] if allow_any_tier else _cat_targets_by_tier(c, want_challenge)
            out_t = [t for t in base if normalize_phrase(t) not in used_targets]
            if fresh_only:
                out_t = [t for t in out_t if normalize_phrase(t) not in recent_set]
            return out_t

        fresh_cis = [ci for ci in pool_cis if _elig(ci)]
        non_recent_cis = [ci for ci in fresh_cis if ci not in recent_cats_set]
        recent_only_cis = [ci for ci in fresh_cis if ci in recent_cats_set]
        order = []
        for sub_cis in (non_recent_cis, recent_only_cis):
            if sub_cis:
                sub_wts = [max(0.25, sum(_target_inv_weight(engine, t) for t in _elig(ci))) for ci in sub_cis]
                order.extend(_weighted_sample_without_replacement(sub_cis, sub_wts, len(sub_cis), rng))
        picked = 0
        for ci in order:
            if picked >= need or len(plan) >= DAILY_ROUNDS:
                break
            cands = _elig(ci)
            if not cands:
                continue
            chosen_t = _pick_least_recent(cands, recent_list, rng, engine=engine)
            used_cats.add(ci)
            used_targets.add(normalize_phrase(chosen_t))
            plan.append((ci, chosen_t))
            picked += 1
        return picked

    # Optional single occasional challenge word (from level 2/3 or any default challenge category)
    if challenge_quota > 0:
        ch_pool = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and c["level"] >= 2 and i not in used_cats]
        got_ch = _pick_from_level_pool(ch_pool, 1, fresh_only=True, want_challenge=True)
        if not got_ch:
            ch_any = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and i not in used_cats]
            got_ch = _pick_from_level_pool(ch_any, 1, fresh_only=False, want_challenge=True)
        challenge_quota = max(0, challenge_quota - got_ch)

    # Pass 1: Pull fresh mainstream words following LEVEL_PLAN balance
    for level, count in LEVEL_PLAN:
        adj_count = max(0, count - (1 if (level == 2 and len(plan) == 1) else 0))
        pool = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and c["level"] == level and i not in used_cats]
        _pick_from_level_pool(pool, adj_count, fresh_only=True, want_challenge=False)

    # Pass 2: Fill remaining slots from any fresh mainstream categories
    if len(plan) < DAILY_ROUNDS:
        rest = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and i not in used_cats]
        _pick_from_level_pool(rest, DAILY_ROUNDS - len(plan), fresh_only=True, want_challenge=False)

    # Pass 3: If mainstream fresh pool was cycled, draw oldest-seen mainstream words
    if len(plan) < DAILY_ROUNDS:
        rest = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and i not in used_cats]
        _pick_from_level_pool(rest, DAILY_ROUNDS - len(plan), fresh_only=False, want_challenge=False)

    # Pass 4: Ultimate fallback across any default tier
    if len(plan) < DAILY_ROUNDS:
        rest = [i for i, c in enumerate(clues) if _is_default_clue_allowed(c) and i not in used_cats]
        _pick_from_level_pool(rest, DAILY_ROUNDS - len(plan), fresh_only=False, allow_any_tier=True)

    rng.shuffle(plan)
    return plan[:DAILY_ROUNDS]


def make_random_word_plan(engine: dict, exclude_target: str = "", recent_words: list | None = None) -> list:
    """Pick 1 random single-word target for Quickplay One-Word (mainstream by default, rare challenge ~12%)."""
    clues = engine["clues"]
    recent_list = list(recent_words) if recent_words is not None else _recent_words_history()
    if exclude_target:
        ne = normalize_phrase(exclude_target)
        if ne and (not recent_list or recent_list[-1] != ne):
            recent_list.append(ne)
    recent_set = set(recent_list)
    rng = random.Random()
    want_challenge = rng.random() < 0.12

    def _pick_for_tier(use_ch: bool | None):
        cat_buckets = []
        for ci, c in enumerate(clues):
            if not _is_default_clue_allowed(c):
                continue
            base_ts = c["targets"] if use_ch is None else _cat_targets_by_tier(c, use_ch)
            single_ts = [t for t in base_ts if " " not in t and normalize_phrase(t) != normalize_phrase(exclude_target)]
            if not single_ts:
                continue
            fresh_ts = [t for t in single_ts if normalize_phrase(t) not in recent_set]
            cat_buckets.append((ci, single_ts, fresh_ts))

        fresh_buckets = [(ci, fts) for ci, _, fts in cat_buckets if fts]
        if fresh_buckets:
            weights = [max(0.25, sum(_target_inv_weight(engine, t) for t in fts)) for _, fts in fresh_buckets]
            ci, fts = rng.choices(fresh_buckets, weights=weights, k=1)[0]
            return (ci, _weighted_choice_target(engine, fts, rng))
        all_cands = [(ci, t) for ci, sts, _ in cat_buckets for t in sts]
        if all_cands:
            return _pick_least_recent(all_cands, recent_list, rng, engine=engine)
        return None

    picked = _pick_for_tier(True if want_challenge else False)
    if not picked:
        picked = _pick_for_tier(False if want_challenge else None)
    if not picked:
        all_cands = [(ci, t) for ci, c in enumerate(clues) if _is_default_clue_allowed(c) for t in c["targets"]]
        picked = _pick_least_recent(all_cands, recent_list, rng)
    return [picked]


def make_pack_plan(engine: dict, pack_id: str, rng: random.Random, recent_words: list | None = None, pack_ids: list | None = None) -> list:
    pids = _normalize_pack_ids(pack_ids, pack_id=pack_id)
    if not pids:
        return make_quickplay_plan(engine, rng, recent_words=recent_words)
    allowed_cats = _categories_for_pack_ids(pids)
    clues = engine["clues"]
    allowed_cis = [i for i, c in enumerate(clues) if c["category"] in allowed_cats]
    if not allowed_cis:
        return make_quickplay_plan(engine, rng, recent_words=recent_words)

    recent_list = list(recent_words) if recent_words is not None else _recent_words_history()
    plan = []
    used_targets = set()

    recent_set = set(recent_list)
    # Occasional (~35%) single challenge word in Category Pack Quickplay runs
    if rng.random() < 0.35:
        ch_cis = [ci for ci in allowed_cis if _cat_targets_by_tier(clues[ci], True)]
        if ch_cis:
            ch_wts = [max(0.25, sum(_target_inv_weight(engine, t) for t in _cat_targets_by_tier(clues[ci], True))) for ci in ch_cis]
            ci_ch = _weighted_sample_without_replacement(ch_cis, ch_wts, 1, rng)[0]
            t_ch = _pick_least_recent(_cat_targets_by_tier(clues[ci_ch], True), recent_list, rng, engine=engine)
            if t_ch:
                used_targets.add(normalize_phrase(t_ch))
                plan.append((ci_ch, t_ch))

    # Fill remaining slots from mainstream words first, weighted by unseen target count & inverse multiplicity
    for allow_any in (False, True):
        while len(plan) < DAILY_ROUNDS:
            progressed = False
            pass_cis, pass_wts = [], []
            for ci in allowed_cis:
                base_ts = clues[ci]["targets"] if allow_any else _cat_targets_by_tier(clues[ci], False)
                t_pool = [t for t in base_ts if normalize_phrase(t) not in used_targets]
                if t_pool:
                    fresh_w = sum(_target_inv_weight(engine, t) for t in t_pool if normalize_phrase(t) not in recent_set)
                    tot_w = sum(_target_inv_weight(engine, t) for t in t_pool)
                    pass_cis.append(ci)
                    pass_wts.append(max(0.25, fresh_w * 3.0 + tot_w))
            order = _weighted_sample_without_replacement(pass_cis, pass_wts, len(pass_cis), rng)
            for ci in order:
                if len(plan) >= DAILY_ROUNDS:
                    break
                base_ts = clues[ci]["targets"] if allow_any else _cat_targets_by_tier(clues[ci], False)
                t_pool = [t for t in base_ts if normalize_phrase(t) not in used_targets]
                if t_pool:
                    t = _pick_least_recent(t_pool, recent_list, rng, engine=engine)
                    used_targets.add(normalize_phrase(t))
                    plan.append((ci, t))
                    progressed = True
            if not progressed:
                break
        if len(plan) >= DAILY_ROUNDS:
            break
    rng.shuffle(plan)
    return plan[:DAILY_ROUNDS]


def _should_roll_challenge(
    mode_context: str = "unlimited",
    difficulty: str = "normal",
    streak: int = 0,
    word_difficulty: str = "normal",
) -> str:
    """
    Decide target tier policy for endless/multiplayer picks:
      - 'mainstream_only': strictly mainstream words (fallback to all only if exhausted)
      - 'challenge_prefer': pick a challenge word for this round (fallback to mainstream if exhausted)
    """
    if mode_context == "trials":
        if str(word_difficulty or "normal").strip().lower() == "hard":
            return "challenge_prefer" if random.random() < 0.45 else "mainstream_only"
        return "mainstream_only"

    # Unlimited Mode: streak-gated challenge spikes while respecting Easy / Normal / Hard / Custom!
    st = max(0, int(streak or 0))
    diff = str(difficulty or "normal").strip().lower()
    if diff == "easy":
        if st >= 15:
            p_ch = 0.40
        elif st >= 8:
            p_ch = 0.25
        else:
            p_ch = 0.0
    elif diff == "hard":
        if st >= 6:
            p_ch = 0.55
        elif st >= 3:
            p_ch = 0.40
        else:
            p_ch = 0.20
    else:  # normal / custom
        if st >= 12:
            p_ch = 0.45
        elif st >= 5:
            p_ch = 0.30
        else:
            p_ch = 0.0

    return "challenge_prefer" if (p_ch > 0.0 and random.random() < p_ch) else "mainstream_only"


def pick_endless_round(
    engine: dict,
    seen_targets: set,
    recent_cats: list,
    round_idx: int,
    difficulty: str = "normal",
    pack_id: str = "",
    global_recent: list | None = None,
    streak: int = 0,
    word_difficulty: str = "normal",
    mode_context: str = "unlimited",
    pack_ids: list | None = None,
) -> tuple:
    """
    Category-balanced, anti-repeat shuffle-bag selector for Unlimited, Category Packs & MoltenTrials.
    Excludes DEFAULT_EXCLUDED_PACK_IDS (pinoy) unless explicitly selected via pack_id / pack_ids.
    """
    clues = engine["clues"]
    pids = _normalize_pack_ids(pack_ids, pack_id=pack_id)
    if pids:
        allowed_cats = _categories_for_pack_ids(pids)
        pool = [(ci, c) for ci, c in enumerate(clues) if c["category"] in allowed_cats]
    else:
        pool = [(ci, c) for ci, c in enumerate(clues) if _is_default_clue_allowed(c)]
    if not pool:
        pool = [(ci, c) for ci, c in enumerate(clues) if _is_default_clue_allowed(c)] or list(enumerate(clues))

    if difficulty == "easy":
        pref_levels = {1, 2} if round_idx < 3 else {1, 2, 3}
    elif difficulty == "hard":
        pref_levels = {2, 3} if round_idx < 2 else {1, 2, 3}
    else:
        pref_levels = {1, 2} if round_idx < 2 else {1, 2, 3}

    seen_norm = {normalize_phrase(x) for x in (seen_targets or set())}
    g_recent_list = list(global_recent) if global_recent is not None else _recent_words_history()
    g_recent_set = set(g_recent_list)

    avoid_n = max(1, min(10, len(pool) - 1)) if len(pool) > 2 else 1
    combined_recent_cats = list(_recent_cats_history()) + list(recent_cats or [])
    recent_cat_set = set(combined_recent_cats[-avoid_n:])

    tier_policy = _should_roll_challenge(
        mode_context=mode_context,
        difficulty=difficulty,
        streak=streak,
        word_difficulty=word_difficulty,
    )
    # Ordered tier passes: preferred tier first, fallback tier second so packs can never starve!
    tier_passes = [True, False, None] if tier_policy == "challenge_prefer" else [False, None]

    def _collect_buckets(use_levels: bool, avoid_cats: bool, avoid_global: bool, want_ch) -> list:
        buckets = []
        for ci, c in pool:
            if use_levels and c["level"] not in pref_levels:
                continue
            if avoid_cats and ci in recent_cat_set:
                continue
            rel = c.get("rel") or {}
            ts = []
            for t in c["targets"]:
                if want_ch is not None and is_challenge_word(t, rel.get(t)) != want_ch:
                    continue
                nt = normalize_phrase(t)
                if nt in seen_norm:
                    continue
                if avoid_global and nt in g_recent_set:
                    continue
                ts.append(t)
            if ts:
                buckets.append((ci, ts))
        return buckets

    tiers = [
        (True, True, True),
        (False, True, True),
        (True, False, True),
        (False, False, True),
        (True, True, False),
        (False, True, False),
        (False, False, False),
    ]
    for want_ch in tier_passes:
        for ul, ac, ag in tiers:
            buckets = _collect_buckets(ul, ac, ag, want_ch)
            if buckets:
                weights = [max(0.25, sum(_target_inv_weight(engine, t) for t in ts)) for _, ts in buckets]
                ci, ts = random.choices(buckets, weights=weights, k=1)[0]
                if not ag and g_recent_list:
                    return (ci, _pick_least_recent(ts, g_recent_list, random, engine=engine))
                return (ci, _weighted_choice_target(engine, ts, random))

    seen_targets.clear()
    ms_all = [(ci, t) for ci, c in pool for t in _cat_targets_by_tier(c, False)]
    all_cands = ms_all if (tier_policy == "mainstream_only" and ms_all) else [(ci, t) for ci, c in pool for t in c["targets"]]
    return _pick_least_recent(all_cands, g_recent_list, random)


def _build_category_hypernym_stems(category: str, target: str) -> set:
    """Build stems for words that merely repeat the category or its immediate umbrella class."""
    cat_toks = [t for t in content_tokens(category) if len(t) >= 3]
    out = set()
    for tok in cat_toks:
        out |= word_stems(tok)
        for st_t in list(word_stems(tok)):
            exp = CATEGORY_HYPERNYM_EXPANSIONS.get(st_t)
            if exp:
                for ew in exp:
                    out |= word_stems(ew)
    # Never penalize tokens that are literally part of the secret target phrase itself!
    t_stems = set()
    for tt in content_tokens(target):
        t_stems |= word_stems(tt)
    return out - t_stems


@lru_cache(maxsize=64)
def _build_ctx_cached(clue_idx: int, target: str, no_clues: bool = False) -> dict:
    return _build_ctx_uncached(load_engine(), int(clue_idx), str(target), bool(no_clues))


def build_ctx(engine: dict, clue_idx: int, target: str, no_clues: bool = False) -> dict:
    if engine is _ENGINE_CACHE:
        return _build_ctx_cached(int(clue_idx), str(target), bool(no_clues))
    return _build_ctx_uncached(engine, clue_idx, target, no_clues=no_clues)


def _build_ctx_uncached(engine: dict, clue_idx: int, target: str, no_clues: bool = False) -> dict:
    V, w2i = engine["V"], engine["w2i"]
    cat_entry = engine["clues"][clue_idx]
    info = cat_entry["rel"][target]
    raw_desc = info.get("desc", [])
    if isinstance(raw_desc, str):
        clue_fallback = raw_desc.strip()
        desc = [t for t in content_tokens(raw_desc) if len(t) >= 3][:10]
    else:
        clue_fallback = ""
        desc = list(raw_desc or [])
    core = list(info.get("core") or []) if not isinstance(info.get("core"), str) else content_tokens(info["core"])
    loose = list(info.get("loose") or []) if not isinstance(info.get("loose"), str) else content_tokens(info["loose"])
    siblings = {t for t in cat_entry["targets"] if t != target}

    v_t, _, t_idxs = phrase_vector(engine, target)
    t_tokens = content_tokens(target)

    # Strictly category-based food check (never let generic adjectives like 'fresh' turn non-foods into foods!)
    is_food = cat_entry["category"] in FOOD_CATEGORIES
    cat_hypernym_stems = _build_category_hypernym_stems(cat_entry["category"], target)

    # Build target's clean WordNet trait profile from the target word itself + curated descriptors
    t_groups = set(groups_of(target))
    for w in desc:
        wg = groups_of(w)
        if not is_food:
            wg = wg - TASTE_GROUPS
        t_groups |= wg

    # Target lexical stems for direct WordNet antonym detection
    t_lex_stems = set(word_stems(target))
    for w in desc:
        t_lex_stems |= word_stems(w)

    opposing = set()
    for tg in t_groups:
        opposing |= OPPOSITE_GROUPS.get(tg, set())
    opposing -= t_groups

    ctx = {
        "category": cat_entry["category"],
        "level": int(cat_entry.get("level", 1) or 1),
        "clue": info.get("clue") or clue_fallback,
        "target": target,
        "ti": t_idxs[0] if len(t_idxs) == 1 else -1,
        "v_t": v_t,
        "t_tokens": t_tokens,
        "word_count": len(target.split()),
        "desc": desc,
        "core": core,
        "loose": loose,
        "siblings": siblings,
        "t_groups": t_groups,
        "t_lex_stems": t_lex_stems,
        "opposing": opposing,
        "is_food": is_food,
        "no_clues": bool(no_clues),
        "cat_hypernym_stems": cat_hypernym_stems,
        "onto": _infer_category_ontology(cat_entry["category"], target, desc, core),
        "is_challenge": is_challenge_word(target, info),
    }
    if engine["status"] == "glove" and v_t is not None:
        # Target-dominant centroid: keep 84% weight on the secret word and skip broad hypernyms/generic tokens
        v_c = 0.84 * v_t.astype(np.float64)
        def _is_sharp(w_str: str) -> bool:
            nw = normalize_phrase(w_str)
            if nw in GENERIC_TRAIT_WORDS or nw in BROAD_HYPERNYMS:
                return False
            if word_stems(nw) & cat_hypernym_stems:
                return False
            return True
        sharp_core = [V[w2i[w]] for w in core if w in w2i and _is_sharp(w)]
        core_vecs = sharp_core if sharp_core else [V[w2i[w]] for w in core if w in w2i]
        sharp_desc = [V[w2i[w]] for w in desc if w in w2i and _is_sharp(w)]
        desc_vecs = sharp_desc if sharp_desc else [V[w2i[w]] for w in desc if w in w2i and w not in GENERIC_TRAIT_WORDS]
        if core_vecs:
            mc = np.mean(core_vecs, axis=0)
            v_c += 0.10 * (mc / (np.linalg.norm(mc) + 1e-9))
        if desc_vecs:
            md = np.mean(desc_vecs, axis=0)
            v_c += 0.06 * (md / (np.linalg.norm(md) + 1e-9))
        v_c = v_c / (np.linalg.norm(v_c) + 1e-9)

        raw_sims = (V @ v_c).astype(np.float64)
        adj_sims = raw_sims - 0.35 * engine["hub_bias"]
        if len(t_idxs) == 1:
            adj_sims[t_idxs[0]] = -np.inf
        finite_raw = raw_sims[np.isfinite(raw_sims)]
        sim_mean = float(np.mean(finite_raw)) if len(finite_raw) else 0.0
        sim_std = max(float(np.std(finite_raw)), 0.04) if len(finite_raw) else 0.12
        ctx.update(
            v_c=v_c,
            raw_sims=raw_sims,
            adj_sims=adj_sims,
            sorted_adj=np.sort(adj_sims),
            sim_mean=sim_mean,
            sim_std=sim_std,
        )
    return ctx


def score_guess(engine: dict, ctx: dict, word: str) -> dict:
    """Calibrated 6-layer semantic heat engine (CSLS rank + empirical Z-score + WordNet traits + Ontological & Umbrella rules)."""
    u, g_hb, _ = phrase_vector(engine, word)
    v = ctx["v_t"]
    if u is not None and v is not None:
        cos = cosine_similarity(u, v)
        out = {
            "word": word, "dot": dot_product(u, v), "nu": vector_norm(u), "nv": vector_norm(v),
            "cos": cos, "angle": angle_degrees(cos), "dist": euclidean_distance(u, v), "rank_t": None,
        }
    else:
        cos = 0.0
        out = {
            "word": word, "dot": 0.0, "nu": 0.0, "nv": vector_norm(v) if v is not None else 0.0,
            "cos": 0.0, "angle": 90.0, "dist": 1.414, "rank_t": None,
        }

    if engine["status"] == "glove" and u is not None and "v_c" in ctx:
        raw_c = float(np.dot(u, ctx["v_c"]))
        adj_c = raw_c - 0.35 * g_hb
        rank_t = rank_of(ctx["sorted_adj"], adj_c)
        out["rank_t"] = rank_t
        r_heat = rank_to_heat(rank_t, len(engine["V"]))
        z_val = (raw_c - ctx.get("sim_mean", 0.0)) / max(ctx.get("sim_std", 0.12), 1e-6)
        z_heat = zscore_to_heat(z_val)
        vec_heat = 0.60 * r_heat + 0.40 * z_heat
    else:
        vec_heat = FALLBACK_VEC_HEAT

    norm_w = normalize_phrase(word)
    g_stems = word_stems(word)
    g_tokens = content_tokens(word)
    t_tokens = ctx.get("t_tokens", content_tokens(ctx["target"]))

    # Reward guessing an exact word inside a multi-word target phrase (scaled by match ratio to prevent padding exploits!)
    partial_hits = (
        sum(1 for gt in g_tokens if any(same_word(gt, tt) for tt in t_tokens))
        if len(t_tokens) >= 2 else 0
    )
    partial_match = partial_hits > 0
    partial_ratio = (partial_hits / max(1, len(g_tokens))) if partial_match else 0.0
    desc_match = any(g_stems & word_stems(d) for d in ctx["desc"])
    core_match = any(g_stems & word_stems(c) for c in ctx["core"])
    loose_match = any(g_stems & word_stems(l) for l in ctx["loose"])

    g_groups = groups_of(word)
    effective_t_groups = ctx["t_groups"]
    shared_groups = g_groups & effective_t_groups
    if not ctx["is_food"]:
        shared_groups = shared_groups - TASTE_GROUPS
    shared_trait = bool(shared_groups)

    direct_ant = is_direct_antonym(word, ctx.get("t_lex_stems", set()))
    axis_contrast = bool(g_groups & ctx["opposing"]) and not shared_trait
    is_contrast = (direct_ant or axis_contrast) and not desc_match and not core_match and not partial_match

    # Non-food targets should cool culinary/taste words (e.g., 'taste', 'spice', 'tasty') cleanly
    if (
        not ctx["is_food"]
        and (g_groups & TASTE_GROUPS)
        and not desc_match and not core_match and not loose_match and not shared_trait and not partial_match
    ):
        is_contrast = True

    is_sibling = any(same_word(word, s) for s in ctx["siblings"])
    is_filler = (norm_w in FUNCTION_FILLER_WORDS) and not desc_match and not core_match and not loose_match and not partial_match

    # Learned Scoring Architecture (v16.13.0):
    #   1. Direct category umbrellas ("fruit" for pineapple, "animal" for dolphin, "emotion" for nostalgia) score HIGH (~65-68°)
    #   2. Wrong sibling-class counterparts ("vegetable" for fruit, "fish" for dolphin, "bird" for sea creature) stay strictly below true umbrellas
    #   3. Super-broad ontological & POS clusters ("tangible"/"intangible", "noun"/"verb"/"adjective", "living"/"nonliving", "natural"/"manmade", "real"/"fictional", "edible"/"inedible", entity types) score Warm (~52-58°) when true, Ice Cold (~10-16°) when false
    #   4. Pure function fillers stay Ice Cold (<=12°)
    onto = ctx.get("onto")
    if onto is None:
        onto = _infer_category_ontology(ctx.get("category", ""), ctx.get("target", ""), ctx.get("desc", []), ctx.get("core", []))

    direct_u_stems = onto["direct_umbrella_stems"]
    macro_u_stems = onto["macro_umbrella_stems"]
    close_cp_stems = onto["close_cp_stems"]
    dist_cp_stems = onto["dist_cp_stems"]
    true_ocl = onto["true_clusters"]
    false_ocl = onto["false_clusters"]

    def _tok_is_direct_u(tok: str) -> bool:
        return bool(word_stems(tok) & direct_u_stems)

    def _tok_is_macro_u(tok: str) -> bool:
        return bool(word_stems(tok) & macro_u_stems)

    def _tok_is_close_cp(tok: str) -> bool:
        return bool(word_stems(tok) & close_cp_stems)

    def _tok_is_dist_cp(tok: str) -> bool:
        return bool(word_stems(tok) & dist_cp_stems)

    def _tok_is_broad(tok: str) -> bool:
        return (tok in BROAD_HYPERNYMS) or (tok in GENERIC_TRAIT_WORDS) or (tok in FUNCTION_FILLER_WORDS)

    non_empty_toks = g_tokens if g_tokens else ([norm_w] if norm_w else [])
    single_tok = non_empty_toks[0] if len(non_empty_toks) == 1 else ""
    is_onto_phrase_alias = bool(norm_w and norm_w in ONTOLOGY_PHRASE_TO_CLUSTERS)

    is_direct_umbrella = (
        (not partial_match)
        and (not is_onto_phrase_alias)
        and bool(non_empty_toks)
        and all(_tok_is_direct_u(tk) or tk in FUNCTION_FILLER_WORDS for tk in non_empty_toks)
        and any(_tok_is_direct_u(tk) for tk in non_empty_toks)
    )
    is_close_counterpart = (
        (not partial_match)
        and (not is_onto_phrase_alias)
        and (not is_direct_umbrella)
        and (not is_sibling)
        and bool(non_empty_toks)
        and all(_tok_is_close_cp(tk) or tk in FUNCTION_FILLER_WORDS for tk in non_empty_toks)
        and any(_tok_is_close_cp(tk) for tk in non_empty_toks)
    )
    is_dist_counterpart = (
        (not partial_match)
        and (not is_onto_phrase_alias)
        and (not is_direct_umbrella)
        and (not is_close_counterpart)
        and (not is_sibling)
        and bool(non_empty_toks)
        and all(_tok_is_dist_cp(tk) or tk in FUNCTION_FILLER_WORDS for tk in non_empty_toks)
        and any(_tok_is_dist_cp(tk) for tk in non_empty_toks)
    )

    # Check single-word & multi-word super-broad ontological / POS cluster probes
    if not partial_match and not is_direct_umbrella and not is_close_counterpart and not is_dist_counterpart:
        g_onto_clusters = _ontology_clusters_for(norm_w)
    else:
        g_onto_clusters = set()
    if is_onto_phrase_alias and len(g_onto_clusters) > 1:
        # Multi-axis phrase (e.g. "physical object", "abstract idea"): false if any axis contradicts the target
        onto_false_hit = bool(g_onto_clusters & false_ocl)
        onto_true_hit = bool(g_onto_clusters & true_ocl) and not onto_false_hit
    else:
        onto_true_hit = bool(g_onto_clusters & true_ocl)
        onto_false_hit = bool(g_onto_clusters & false_ocl) and not onto_true_hit

    is_macro_umbrella = (
        (not partial_match)
        and (not is_direct_umbrella)
        and (not is_close_counterpart)
        and (not is_dist_counterpart)
        and (not onto_true_hit)
        and (not onto_false_hit)
        and bool(non_empty_toks)
        and all(_tok_is_macro_u(tk) or _tok_is_direct_u(tk) or tk in FUNCTION_FILLER_WORDS for tk in non_empty_toks)
        and any(_tok_is_macro_u(tk) for tk in non_empty_toks)
    )
    is_broad_hypernym = (
        (not partial_match)
        and (not is_direct_umbrella)
        and (not is_macro_umbrella)
        and (not is_close_counterpart)
        and (not is_dist_counterpart)
        and (not onto_true_hit)
        and (not onto_false_hit)
        and bool(non_empty_toks)
        and all(_tok_is_broad(tk) for tk in non_empty_toks)
        and any(tk in BROAD_HYPERNYMS for tk in non_empty_toks)
    )
    is_generic_only = (
        (not partial_match)
        and (not is_direct_umbrella)
        and (not is_macro_umbrella)
        and (not is_broad_hypernym)
        and (not is_close_counterpart)
        and (not is_dist_counterpart)
        and (not onto_true_hit)
        and (not onto_false_hit)
        and bool(non_empty_toks)
        and all((tk in GENERIC_TRAIT_WORDS) or (tk in FUNCTION_FILLER_WORDS) for tk in non_empty_toks)
    )
    is_non_semantic_blocked = (
        is_direct_umbrella or is_macro_umbrella or is_broad_hypernym
        or is_close_counterpart or is_dist_counterpart or onto_true_hit or onto_false_hit
    )

    # Smooth vector-anchored blending
    heat = vec_heat
    rel = None

    if partial_match:
        p_scale = 1.0 if partial_ratio >= 0.85 else (0.55 if partial_ratio >= 0.5 else 0.25)
        p_cap = 91.0 if partial_ratio >= 0.85 else (76.0 if partial_ratio >= 0.5 else 60.0)
        p_floor = PARTIAL_WORD_HEAT * p_scale + (0.28 * vec_heat if p_scale < 1.0 else 0.14 * vec_heat)
        heat = max(heat, min(p_cap, max(vec_heat + 18.0 * p_scale, p_floor)))
        rel = "partial"
    if core_match and not is_non_semantic_blocked and not is_generic_only:
        heat = max(heat, min(93.0, max(vec_heat + 18.0, CORE_HEAT + 0.18 * vec_heat)))
        rel = rel or "core"
    if desc_match and not is_non_semantic_blocked:
        if is_generic_only or (norm_w in GENERIC_TRAIT_WORDS):
            heat = max(heat, min(float(GENERIC_TRAIT_CAP), max(vec_heat + 8.0, DESC_GENERIC_HEAT + 0.20 * vec_heat)))
            rel = rel or "desc_generic"
        else:
            heat = max(heat, min(87.0, max(vec_heat + 16.0, DESC_HEAT + 0.22 * vec_heat)))
            rel = rel or "desc"
    elif shared_trait and not is_contrast and not is_non_semantic_blocked:
        if shared_groups <= GENERIC_GROUPS or is_generic_only:
            heat = max(heat, min(58.0, max(vec_heat + 6.0, 44.0 + 0.20 * vec_heat)))
            rel = rel or "desc_generic"
        else:
            heat = max(heat, min(83.0, max(vec_heat + 14.0, DESC_SYN_HEAT + 0.22 * vec_heat)))
            rel = rel or "desc_syn"
    elif loose_match and not is_contrast and not is_non_semantic_blocked:
        heat = max(heat, min(74.0, max(vec_heat + 9.0, LOOSE_HEAT + 0.22 * vec_heat)))
        rel = rel or "loose"

    # Priority resolution of learned semantic bands
    if is_direct_umbrella:
        # Direct umbrella words describing the target (e.g. "fruit" for pineapple, "animal" for dolphin, "emotion" for nostalgia)
        # score HIGH (~65-69°, comparable to close siblings) so user context-clue tracking stays rock solid!
        u_blend = float(DIRECT_UMBRELLA_FLOOR) + clamp_f((vec_heat - 25.0) / 55.0, 0.0, 1.0) * float(DIRECT_UMBRELLA_CAP - DIRECT_UMBRELLA_FLOOR)
        heat = max(float(DIRECT_UMBRELLA_FLOOR), min(float(DIRECT_UMBRELLA_CAP), u_blend))
        rel = "umbrella_direct"
    elif is_close_counterpart and not core_match and not desc_match:
        # Neighboring wrong class (e.g. "vegetable" for fruit, "fish" for dolphin) stays cleanly Chilly (28-38°)
        heat = min(float(CLOSE_COUNTERPART_CAP), max(28.0, 26.0 + max(0.0, vec_heat - 24.0) * 0.26))
        rel = "counterpart_close"
    elif is_dist_counterpart and not core_match and not desc_match:
        # Distant wrong class (e.g. "bird" for sea creature) stays Ice Cold (16-25°)
        heat = min(float(DISTANT_COUNTERPART_CAP), max(15.0, 14.0 + max(0.0, vec_heat - 18.0) * 0.22))
        rel = "counterpart_far"
    elif onto_true_hit:
        # True super-broad ontological / POS match ("tangible", "noun", "living thing", "natural", "real life", "intangible") -> Warm (52-58°)
        if g_onto_clusters & {"pos_noun", "pos_verb", "pos_adj"}:
            heat = 53.0 + clamp_f(vec_heat / 100.0, 0.0, 1.0) * 3.0
        elif g_onto_clusters & {"real", "fictional"}:
            heat = 52.0 + clamp_f(vec_heat / 100.0, 0.0, 1.0) * 4.0
        else:
            heat = float(ONTOLOGY_TRUE_BASE) + clamp_f(vec_heat / 100.0, 0.0, 1.0) * float(ONTOLOGY_TRUE_CAP - ONTOLOGY_TRUE_BASE)
        heat = min(float(ONTOLOGY_TRUE_CAP), max(52.0, heat))
        rel = "onto_true"
    elif onto_false_hit:
        # Counterpart ontological / POS mismatch ("intangible" for pineapple, "tangible" for nostalgia, "verb" for noun) -> Ice Cold (10-16°)
        # Small nuance: "adjective" / "describing word" for an emotion/concept noun (like nostalgia <-> nostalgic) lands slightly warmer (~20°) while staying Ice Cold
        if ("pos_adj" in g_onto_clusters) and onto["pos"] == "pos_noun" and onto["domain_key"] in ("emotion", "abstract"):
            heat = 20.0
        else:
            heat = min(float(ONTOLOGY_FALSE_CAP), max(10.0, 10.0 + clamp_f(vec_heat / 100.0, 0.0, 1.0) * 6.0))
        rel = "onto_false"
    elif is_contrast:
        heat = min(heat * 0.28, float(CONTRAST_CAP))
        rel = "contrast"
    elif is_filler:
        heat = min(max(6.0, heat * 0.30), float(FILLER_CAP))
        rel = "filler"
    elif is_macro_umbrella:
        # Macro umbrellas (e.g. "food", "plant" for pineapple) sit cleanly in Warm (52-59°), below direct umbrella & above wrong classes!
        m_blend = float(MACRO_UMBRELLA_FLOOR) + clamp_f((vec_heat - 20.0) / 60.0, 0.0, 1.0) * float(MACRO_UMBRELLA_CAP - MACRO_UMBRELLA_FLOOR)
        heat = max(float(MACRO_UMBRELLA_FLOOR), min(float(MACRO_UMBRELLA_CAP), m_blend))
        rel = "umbrella_macro"
    elif is_broad_hypernym:
        # General broad words that aren't direct/macro umbrellas cap softly below macro umbrella
        has_curated_link = core_match or desc_match or loose_match or shared_trait
        if has_curated_link:
            base_b = max(vec_heat, 46.0)
            heat = min(float(BROAD_HYPERNYM_CAP), 46.0 + max(0.0, base_b - 46.0) * 0.28)
        else:
            if vec_heat > 38.0:
                heat = min(50.0, 38.0 + (vec_heat - 38.0) * 0.28)
            else:
                heat = vec_heat * 0.85
        rel = "hypernym_broad"
    elif is_generic_only and not is_sibling:
        if heat > float(GENERIC_TRAIT_CAP):
            heat = min(float(GENERIC_TRAIT_CAP), 48.0 + (heat - 48.0) * 0.28)
            rel = rel or "desc_generic"
    elif is_sibling and not core_match and not desc_match and not partial_match:
        if heat > SIBLING_CAP:
            heat = float(SIBLING_CAP)
            rel = "sibling"

    out.update(relation=rel, heat=int(min(99, max(0, round(heat)))), tip=plain_tip(rel, vec_heat))
    out["tier"] = tier_index(out["heat"])
    return out


GENERIC_HINT_WORDS = {
    "red", "blue", "green", "yellow", "white", "black", "brown", "orange", "purple", "pink", "gray", "grey",
    "big", "small", "tiny", "huge", "large", "tall", "short", "long", "fast", "slow", "hot", "cold", "warm",
    "cool", "sweet", "soft", "hard", "old", "new", "dark", "light", "bright", "loud", "quiet", "good", "bad",
    "water", "air", "fire", "earth", "wood", "metal", "stone", "rock", "food", "drink", "animal", "plant",
    "tree", "bird", "fish", "bug", "insect", "fruit", "vegetable", "herb", "sport", "game", "music", "art",
    "place", "city", "country", "world", "time", "day", "night", "year", "sea", "ocean", "sky", "land",
    "house", "room", "hat", "shoe", "tool", "weapon", "item", "thing", "object", "word", "phrase", "history",
    "science", "nature", "life", "man", "woman", "person", "people", "ancient", "modern", "classic", "famous",
    "great", "little", "indoor", "outdoor", "play", "round", "flat", "sharp", "high", "low", "deep", "wide",
    "middle", "part", "body", "leaf", "leaves", "skin", "color", "sound", "shape", "move", "use", "make",
} | ONTOLOGY_ALL_WORDS



def _pick_compass_word(ctx: dict, tried_guesses: list, engine: dict):
    """Compass vector-triangulation hint: picks an unguessed link close to target yet distinct from hottest guess."""
    t = ctx["target"]
    cat = ctx.get("category", "")
    clue = ctx.get("clue", "")
    tried_words = [x["word"] if isinstance(x, dict) else str(x) for x in (tried_guesses or [])]

    shown_text = f"{cat} {clue} {t} " + " ".join(tried_words)
    shown_tokens = set(normalize_phrase(shown_text).split())
    shown_stems = word_stems(shown_text)

    def _is_rep(w: str) -> bool:
        if any(same_word(w, x) for x in tried_words):
            return True
        ws = word_stems(w)
        if ws & shown_stems:
            return True
        for st_w in ws:
            if len(st_w) >= 4:
                for tok in shown_tokens:
                    if len(tok) >= 4 and (st_w in tok or tok in st_w):
                        return True
        return False

    w2i = engine["w2i"]
    core_w = [w for w in ctx.get("core", []) if w in w2i and not _is_rep(w)]
    loose_w = [w for w in ctx.get("loose", []) if w in w2i and not _is_rep(w)]
    desc_w = [w for w in ctx.get("desc", []) if w in w2i and not _is_rep(w)]

    cands = []
    for w in (
        [w for w in core_w if w not in GENERIC_HINT_WORDS]
        + [w for w in loose_w if w not in GENERIC_HINT_WORDS]
        + [w for w in desc_w if w not in GENERIC_HINT_WORDS]
        + [w for w in core_w if w in GENERIC_HINT_WORDS]
        + [w for w in loose_w if w in GENERIC_HINT_WORDS]
    ):
        if w not in cands:
            cands.append(w)

    if not cands:
        return None, 0

    u_hot = None
    if tried_guesses:
        best_g = None
        for item in tried_guesses:
            if isinstance(item, dict):
                if best_g is None or int(item.get("heat", 0)) > int(best_g.get("heat", 0)):
                    best_g = item
        if best_g and best_g.get("word"):
            u_hot, _, _ = phrase_vector(engine, best_g["word"])
        elif tried_words:
            u_hot, _, _ = phrase_vector(engine, tried_words[-1])

    v_c = ctx.get("v_c") if ctx.get("v_c") is not None else ctx.get("v_t")
    best_w = cands[0]
    if v_c is not None and len(cands) > 1:
        best_score = -1e9
        for idx_c, w in enumerate(cands[:12]):
            u_w, _, _ = phrase_vector(engine, w)
            if u_w is None:
                continue
            sim_t = float(np.dot(u_w, v_c))
            tier_bonus = 0.05 if w in core_w else (0.02 if w in loose_w else 0.0)
            nov_pen = 0.55 * float(np.dot(u_w, u_hot)) if u_hot is not None else 0.0
            sc = sim_t - nov_pen + tier_bonus - (idx_c * 0.004)
            if sc > best_score:
                best_score = sc
                best_w = w

    try:
        h_val = int(score_guess(engine, ctx, best_w)["heat"])
    except Exception:
        h_val = 70
    return best_w, h_val


def letter_pattern_hint(target: str) -> str:
    parts = target.split()
    if len(parts) > 1:
        lens = ", ".join(str(len(p)) for p in parts)
        return f"Starts with “{target[0].upper()}” · {len(parts)} words ({lens} letters)"
    return f"Starts with “{target[0].upper()}” · {len(target)} letters"


def closest_words_for_ctx(ctx: dict, engine: dict, k: int = 3) -> list:
    """Return top-k closest semantic words to the target from ctx['adj_sims']."""
    if not ctx or engine.get("status") != "glove" or "adj_sims" not in ctx:
        return []
    adj = ctx["adj_sims"]
    words = engine["words"]
    target = ctx["target"]
    t_stems = word_stems(target)
    t_toks = set(content_tokens(target))
    n_pick = min(40, len(adj) - 1)
    if n_pick <= 0:
        return []
    cand_idxs = np.argpartition(adj, -n_pick)[-n_pick:]
    cand_idxs = cand_idxs[np.argsort(adj[cand_idxs])[::-1]]

    out = []
    seen_stems = set(t_stems)
    for ci in cand_idxs:
        w = words[int(ci)]
        if not w or len(w) < 3 or not w.isalpha():
            continue
        if (
            is_correct_answer(w, target)
            or w in t_toks
            or w in STOP_WORDS
            or w in FUNCTION_FILLER_WORDS
            or w in BROAD_HYPERNYMS
            or (word_stems(w) & (ctx.get("cat_hypernym_stems") or set()))
        ):
            continue
        ws = word_stems(w)
        if ws & seen_stems:
            continue
        try:
            h = int(score_guess(engine, ctx, w)["heat"])
        except Exception:
            continue
        out.append({"word": w, "heat": h})
        seen_stems |= ws
        if len(out) >= k:
            break
    return out

def hint_options(ctx: dict, tried: list, engine: dict) -> list:
    t = ctx["target"]
    parts = t.split()
    cat = ctx.get("category", "")
    clue = ctx.get("clue", "")

    # Never suggest a hint word that repeats the category, clue, target, or already-tried words
    shown_text = f"{cat} {clue} {t} " + " ".join(tried)
    shown_tokens = set(normalize_phrase(shown_text).split())
    shown_stems = word_stems(shown_text)

    def _is_repetitive(w: str) -> bool:
        if any(same_word(w, x) for x in tried):
            return True
        ws = word_stems(w)
        if ws & shown_stems:
            return True
        for st_w in ws:
            if len(st_w) >= 4:
                for tok in shown_tokens:
                    if len(tok) >= 4 and (st_w in tok or tok in st_w):
                        return True
        return False

    w2i = engine["w2i"]
    core_w = [w for w in ctx.get("core", []) if w in w2i and not _is_repetitive(w)]
    loose_w = [w for w in ctx.get("loose", []) if w in w2i and not _is_repetitive(w)]
    desc_w = [w for w in ctx.get("desc", []) if w in w2i and not _is_repetitive(w)]

    best_cands = (
        [w for w in core_w if w not in GENERIC_HINT_WORDS]
        + [w for w in loose_w if w not in GENERIC_HINT_WORDS]
        + [w for w in core_w if w in GENERIC_HINT_WORDS]
        + [w for w in loose_w if w in GENERIC_HINT_WORDS]
        + [w for w in desc_w if w not in GENERIC_HINT_WORDS]
    )

    opts = []
    if best_cands:
        opts.append(f"Linked to: {best_cands[0]}")
    if len(parts) > 1:
        lens = ", ".join(str(len(p)) for p in parts)
        opts.append(f"Starts with “{t[0].upper()}” · {len(parts)} words ({lens} letters)")
        opts.append(f"2nd word starts with “{parts[1][0].upper()}” · ends with “{t[-1].upper()}”")
    else:
        opts.append(f"Starts with “{t[0].upper()}” · {len(t)} letters")
        opts.append(f"Ends with “{t[-1].upper()}”")
    return opts


def next_unused_hint(ctx: dict, r: dict, engine: dict):
    already = {h["text"] for h in r["hints"]}
    opts = hint_options(ctx, [x["word"] for x in r["guesses"]], engine)
    for opt in opts:
        if opt not in already:
            return opt
    return None


# ===========================================================================
# 4. SCORING, BROWSER-ISOLATED PLAYER PROFILE & GLOBAL SHARED LEADERBOARD
# ===========================================================================
def round_points(solved: bool, attempts_max: int, used: int, best_heat: int, paid_hints: int = 0) -> float:
    if solved:
        base = 100.0 if attempts_max <= 1 else SOLVED_BASE + (100 - SOLVED_BASE) * (attempts_max - used) / (attempts_max - 1)
    else:
        base = UNSOLVED_MAX * (min(best_heat, 99) / 99) ** UNSOLVED_EXPONENT
    return max(0.0, base - HINT_COST * paid_hints)


def round_speed_bonus(solved: bool, elapsed: float, round_timer: int) -> float:
    if not solved or round_timer <= 0:
        return 0.0
    return TIME_BONUS_PER_ROUND * max(0.0, 1.0 - elapsed / float(round_timer))


def fmt_time(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def archive_dates(days: int = 14) -> list:
    now = datetime.now()
    out = []
    for offset_d in range(1, days + 1):
        dt = now - timedelta(days=offset_d)
        out.append({
            "date": dt.strftime("%Y-%m-%d"),
            "label": dt.strftime("%b %d").upper(),
            "dow": dt.strftime("%a").upper(),
        })
    return out


def _read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return default


def _write_json(path: str, data) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def sanitize_admin_code(raw: str) -> str:
    """Normalize an admin access word into 'admin-<slug>' format, or '' if invalid."""
    s = (raw or "").strip().lower().replace("_", "-").replace(" ", "-")
    s = "".join(ch for ch in s if ch.isalnum() or ch == "-")
    while "--" in s:
        s = s.replace("--", "-")
    s = s.strip("-")
    if not s:
        return ""
    if s.startswith("admin-"):
        suffix = s[6:].strip("-")
    else:
        suffix = s
    if len(suffix) < 2 or len(suffix) > 24:
        return ""
    return f"admin-{suffix}"


def _matches_code(candidate: str, allowed_codes: list) -> bool:
    """Constant-time check whether candidate matches any active admin code."""
    c = (candidate or "").strip().lower()
    if not c:
        return False
    matched = False
    for code in (allowed_codes or []):
        if hmac.compare_digest(c, str(code or "").strip().lower()):
            matched = True
    return matched


def _kv_load(kv_key: str, disk_path: str, default, cache_only: bool = False):
    """Read shared runtime state from Supabase app_kv (serverless-safe), falling back to local JSON."""
    try:
        found, val = trials_store.kv_get(kv_key, default=None, cache_only=cache_only)
        if found and isinstance(val, type(default)):
            return val
    except Exception:
        pass
    return _read_json(disk_path, default)


def _kv_save(kv_key: str, disk_path: str, data) -> None:
    """Persist shared runtime state to Supabase app_kv and local fallback JSON."""
    _write_json(disk_path, data)
    try:
        trials_store.kv_set(kv_key, data, async_write=False)
    except Exception:
        pass


def load_super_admin_codes(cache_only: bool = False) -> list:
    """Return active Higher Admin (Tier II) trigger words (always includes DEFAULT_ADMIN_CODE)."""
    codes = [DEFAULT_ADMIN_CODE]
    stored = _kv_load("super_admin_codes", SUPER_ADMIN_CODES_FILE, [], cache_only=cache_only)
    if isinstance(stored, list):
        for c in stored:
            sc = sanitize_admin_code(str(c))
            if sc and sc not in codes:
                codes.append(sc)
    sess_codes = ss.get("super_admin_codes", []) if "ss" in globals() else []
    if isinstance(sess_codes, list):
        for c in sess_codes:
            sc = sanitize_admin_code(str(c))
            if sc and sc not in codes:
                codes.append(sc)
    return codes


def save_super_admin_codes(codes: list) -> list:
    clean = [DEFAULT_ADMIN_CODE]
    for c in codes:
        sc = sanitize_admin_code(str(c))
        if sc and sc not in clean:
            clean.append(sc)
    ss.super_admin_codes = list(clean)
    _kv_save("super_admin_codes", SUPER_ADMIN_CODES_FILE, clean)
    return clean


def load_admin_codes(cache_only: bool = False) -> list:
    """Return all active admin trigger words (always includes Higher Admin codes & DEFAULT_ADMIN_CODE)."""
    codes = list(load_super_admin_codes(cache_only=cache_only))
    env_codes = (os.environ.get("ANVILLION_ADMIN_CODES") or os.environ.get("FORGUESS_ADMIN_CODES") or "").strip()
    if env_codes:
        for raw_c in env_codes.split(","):
            sc = sanitize_admin_code(raw_c)
            if sc and sc not in codes:
                codes.append(sc)
    stored = _kv_load("admin_codes", ADMIN_CODES_FILE, [], cache_only=cache_only)
    if isinstance(stored, list):
        for c in stored:
            sc = sanitize_admin_code(str(c))
            if sc and sc not in codes:
                codes.append(sc)
    sess_codes = ss.get("admin_codes", []) if "ss" in globals() else []
    if isinstance(sess_codes, list):
        for c in sess_codes:
            sc = sanitize_admin_code(str(c))
            if sc and sc not in codes:
                codes.append(sc)
    return codes


def save_admin_codes(codes: list) -> list:
    clean = list(load_super_admin_codes())
    for c in codes:
        sc = sanitize_admin_code(str(c))
        if sc and sc not in clean:
            clean.append(sc)
    ss.admin_codes = list(clean)
    _kv_save("admin_codes", ADMIN_CODES_FILE, clean)
    return clean


def load_skin_reset_queue(cache_only: bool = False) -> dict:
    raw = _kv_load("skin_reset_queue", SKIN_RESET_QUEUE_FILE, {}, cache_only=cache_only)
    return dict(raw) if isinstance(raw, dict) else {}


def save_skin_reset_queue(q: dict) -> None:
    _kv_save("skin_reset_queue", SKIN_RESET_QUEUE_FILE, q if isinstance(q, dict) else {})


def load_skin_gift_queue(cache_only: bool = False) -> dict:
    raw = _kv_load("skin_gift_queue", SKIN_GIFT_QUEUE_FILE, {}, cache_only=cache_only)
    return dict(raw) if isinstance(raw, dict) else {}


def save_skin_gift_queue(q: dict) -> None:
    _kv_save("skin_gift_queue", SKIN_GIFT_QUEUE_FILE, q if isinstance(q, dict) else {})


def load_redeemed_gift_codes() -> dict:
    raw = _kv_load("redeemed_gift_codes", REDEEMED_GIFT_CODES_FILE, {})
    return dict(raw) if isinstance(raw, dict) else {}


def save_redeemed_gift_codes(redeemed: dict) -> None:
    clean = dict(redeemed) if isinstance(redeemed, dict) else {}
    if len(clean) > 500:
        # Keep the 500 most recent redemptions
        ordered = sorted(clean.items(), key=lambda kv: int((kv[1] or {}).get("ts", 0) if isinstance(kv[1], dict) else 0))
        clean = dict(ordered[-500:])
    _kv_save("redeemed_gift_codes", REDEEMED_GIFT_CODES_FILE, clean)


def _gift_secret_bytes() -> bytes:
    env_sec = (os.environ.get("ANVILLION_GIFT_SECRET") or os.environ.get("FORGUESS_GIFT_SECRET") or "").strip()
    if env_sec:
        return env_sec.encode("utf-8")
    return hmac.new(_session_secret_bytes(), b"fg-gift-v1", hashlib.sha256).digest()


def _gift_code_sig(skin_id: str, nonce: str) -> str:
    msg = f"{skin_id}:{nonce}".encode("utf-8")
    return hmac.new(_gift_secret_bytes(), msg, hashlib.sha256).hexdigest()[:6].upper()


def generate_skin_gift_code(skin_id: str = "master_blacksmith") -> str:
    nonce = "".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(4))
    sig = _gift_code_sig(skin_id, nonce)
    return f"GIFT-MB-{nonce}-{sig}"


def verify_skin_gift_code(raw_code: str) -> str:
    """Verify a signed Master Blacksmith gift code; returns skin_id if valid else ''."""
    clean = str(raw_code or "").strip().upper()
    m = re.match(r"^GIFT-MB-([A-Z2-9]{4})-([A-F0-9]{6})$", clean)
    if not m:
        return ""
    nonce, sig = m.group(1), m.group(2)
    expected = _gift_code_sig("master_blacksmith", nonce)
    if hmac.compare_digest(sig, expected):
        return "master_blacksmith"
    return ""


def claim_skin_gift_code(raw_code: str, claimant_name: str = "") -> tuple:
    """
    Verify and atomically mark a single-use Master Blacksmith gift code as redeemed.
    Returns (skin_id: str, error_msg: str).
    """
    clean = str(raw_code or "").strip().upper()
    sid = verify_skin_gift_code(clean)
    if not sid:
        return "", "Invalid gift code. Check the code and try again."
    redeemed = load_redeemed_gift_codes()
    if clean in redeemed:
        return "", "This gift code has already been redeemed."
    redeemed[clean] = {
        "by": str(claimant_name or "PLAYER").strip()[:24],
        "skin": sid,
        "ts": int(time.time() * 1000),
    }
    save_redeemed_gift_codes(redeemed)
    return sid, ""


def is_normal_skin_unlocked(player: dict, is_admin: bool = False) -> bool:
    """Unlock selected Main Menu skin in Normal Mode after 30-day streak OR 10,000+ Forge Rush score (or Admin)."""
    if is_admin:
        return True
    if not isinstance(player, dict):
        return False
    if best_daily_streak_val(player) >= NORMAL_SKIN_STREAK_REQ:
        return True
    st = player.get("stats") if isinstance(player.get("stats"), dict) else {}
    best_rush = float(st.get("best_unlimited", 0.0) or 0.0)
    return best_rush >= float(NORMAL_SKIN_RUSH_REQ)


def normal_skin_progress(player: dict, is_admin: bool = False) -> dict:
    st = player.get("stats") if isinstance(player, dict) and isinstance(player.get("stats"), dict) else {}
    best_st = best_daily_streak_val(player) if isinstance(player, dict) else 0
    best_rush = int(round(float(st.get("best_unlimited", 0.0) or 0.0)))
    return {
        "unlocked": is_normal_skin_unlocked(player, is_admin=is_admin),
        "streak": best_st,
        "streak_req": NORMAL_SKIN_STREAK_REQ,
        "rush_best": best_rush,
        "rush_req": NORMAL_SKIN_RUSH_REQ,
        "is_admin": bool(is_admin),
    }


def load_player() -> dict:
    # Strictly per-browser / per-account isolation: never read shared server disk player.json!
    return {}


def daily_streak_info(player: dict) -> dict:
    """Compute active Daily Forge streak + flame growth intensity (boosted by 7/7 perfect forges!)."""
    day = today()
    yest = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    last_d = str(player.get("daily_last_date", "") or "")
    raw_st = int(player.get("daily_streak", 0) or 0)
    active = raw_st if (raw_st > 0 and last_d in (day, yest)) else 0
    forged_last = int(player.get("daily_forged_last", 0) or 0) if active > 0 else 0
    perfect_total = int(player.get("daily_perfect_total", 0) or 0)
    is_perfect_7 = (active > 0 and forged_last >= DAILY_ROUNDS)

    if active <= 0:
        base_lv = 0
    elif active <= 2:
        base_lv = 1
    elif active <= 6:
        base_lv = 2
    elif active <= 13:
        base_lv = 3
    elif active <= 29:
        base_lv = 4
    else:
        base_lv = 5

    # Forging all 7/7 on Daily Forge surges the flame intensity up a tier!
    level = min(5, base_lv + (1 if is_perfect_7 else 0))
    tiers_meta = [
        ("UNLIT",      "#64748b", "#334155"),
        ("SPARK",      "#FF9F1C", "#FFF3B0"),
        ("KINDLED",    "#FF7B00", "#FFE066"),
        ("BLAZING",    "#FF3B3B", "#FFD166"),
        ("INFERNO",    "#FFF3B0", "#FF6B00"),
        ("SOULFLAME",  "#00E8FF", "#FFFFFF"),
    ]
    t_name, t_col, t_core = tiers_meta[level]
    return {
        "count": active,
        "level": level,
        "tier": t_name,
        "color": t_col,
        "core": t_core,
        "forged_last": forged_last,
        "perfect_7": is_perfect_7,
        "perfect_total": perfect_total,
        "done_today": (last_d == day),
        "best_count": best_daily_streak_val(player),
    }


def _update_daily_streak_on_finish(player: dict, g_mode: str, day: str, solved_count: int) -> None:
    """
    Symmetric Daily Forge + Daily Word streak updater (v16.17.0):
    - Solving >=1 word in EITHER daily mode extends/keeps today's flame (never double-counted).
    - Failing one daily mode (0 solves) NEVER wipes a streak already secured today by the other daily mode,
      and preserves yesterday's streak until both daily modes have been attempted today.
    """
    if not isinstance(player, dict):
        return
    try:
        yest = (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
    except Exception:
        yest = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    last_d = str(player.get("daily_last_date", "") or "")
    prev_st = int(player.get("daily_streak", 0) or 0)

    if solved_count >= 1:
        if last_d == yest:
            player["daily_streak"] = prev_st + 1
        elif last_d == day:
            player["daily_streak"] = max(1, prev_st)
        else:
            player["daily_streak"] = 1
        player["daily_last_date"] = day
    else:
        # Check if the player already solved today in either daily mode
        d_rec = player.get("daily") if isinstance(player.get("daily"), dict) else {}
        dw_rec = player.get("daily_word") if isinstance(player.get("daily_word"), dict) else {}
        daily_tried_today = (d_rec.get("date") == day)
        daily_solved_today = daily_tried_today and int(d_rec.get("solved", 0) or 0) >= 1
        dw_tried_today = (dw_rec.get("date") == day)
        dw_solved_today = dw_tried_today and bool(dw_rec.get("solved"))

        if daily_solved_today or dw_solved_today or last_d == day:
            # Today's flame is already secured — keep streak intact!
            pass
        elif daily_tried_today and dw_tried_today:
            # Both daily modes attempted today with 0 solves — streak extinguishes
            player["daily_streak"] = 0
        elif last_d != yest:
            # Already lapsed before today
            player["daily_streak"] = 0
        # Otherwise (only 1 mode failed today and yesterday's streak is still live):
        # keep prev_st & daily_last_date=yest so solving the OTHER daily mode today still saves the flame!

    player["best_daily_streak"] = max(
        int(player.get("best_daily_streak", 0) or 0),
        int(player.get("daily_streak", 0) or 0),
    )



# ===========================================================================
# MASTER BLACKSMITH SKINS (Unlockable via Daily Streak!)
# ===========================================================================
SMITH_SKINS = [
    {
        "id": "classic",
        "name": "Classic Leather",
        "desc": "Weathered brown smithing apron & forged steel.",
        "min_streak": 0,
        "swatch": "#7D4522",
        "accent": "#E6B422",
    },
    {
        "id": "ember_guard",
        "name": "Ember Guard",
        "desc": "Crimson hearth-leather & charred iron plate.",
        "min_streak": 1,
        "swatch": "#B91C1C",
        "accent": "#FF8C24",
    },
    {
        "id": "frostforge",
        "name": "Frostforge Smith",
        "desc": "Cobalt tunic, silver pauldrons & glacial trim.",
        "min_streak": 3,
        "swatch": "#1D4ED8",
        "accent": "#38BDF8",
    },
    {
        "id": "emerald_warden",
        "name": "Emerald Warden",
        "desc": "Deep jade smithing coat & burnished bronze.",
        "min_streak": 5,
        "swatch": "#15803D",
        "accent": "#4ADE80",
    },
    {
        "id": "amethyst_sovereign",
        "name": "Amethyst Sovereign",
        "desc": "Royal violet mantle & obsidian-runed steel.",
        "min_streak": 7,
        "swatch": "#7E22CE",
        "accent": "#D8B4FE",
    },
    {
        "id": "golden_forgemaster",
        "name": "Golden Forgemaster",
        "desc": "Radiant gilded plate & crimson-gem buckle.",
        "min_streak": 14,
        "swatch": "#D97706",
        "accent": "#FFE066",
    },
]
SMITH_SKIN_BY_ID = {s["id"]: s for s in SMITH_SKINS}


def best_daily_streak_val(player: dict) -> int:
    if not isinstance(player, dict):
        return 0
    cur = int(player.get("daily_streak", 0) or 0)
    best = int(player.get("best_daily_streak", 0) or 0)
    return max(cur, best)


def smith_skins_for_player(player: dict, is_admin: bool = False) -> list:
    best_st = best_daily_streak_val(player)
    out = []
    for sk in SMITH_SKINS:
        req = int(sk.get("min_streak", 0) or 0)
        unlocked = bool(is_admin or req <= 0 or best_st >= req)
        out.append({**sk, "unlocked": unlocked})
    return out


def sanitize_smith_skin(skin_id: str, player: dict, is_admin: bool = False) -> str:
    sid = str(skin_id or "classic").strip().lower()
    catalog = {s["id"]: s for s in smith_skins_for_player(player, is_admin=is_admin)}
    if sid in catalog and catalog[sid]["unlocked"]:
        return sid
    return "classic"


_SCORES_MEM_CACHE = {"ts": 0.0, "data": None}
_SCORES_CACHE_TTL = 20.0


def _invalidate_scores_cache() -> None:
    _SCORES_MEM_CACHE["ts"] = 0.0
    _SCORES_MEM_CACHE["data"] = None


def load_scores(force: bool = False) -> list:
    now = time.time()
    cached = _SCORES_MEM_CACHE.get("data")
    if (not force) and isinstance(cached, list) and (now - float(_SCORES_MEM_CACHE.get("ts", 0.0)) < _SCORES_CACHE_TTL):
        return list(cached)
    data = leaderboard_store.load_scores()
    if isinstance(data, list):
        _SCORES_MEM_CACHE["data"] = list(data)
        _SCORES_MEM_CACHE["ts"] = now
        return list(data)
    return []


def sort_scores(scores: list) -> list:
    return sorted(scores, key=lambda d: (-float(d["score"]), float(d["time"])))


def board(mode: str, day: str = "", scores_cache: list | None = None) -> list:
    src = scores_cache if scores_cache is not None else load_scores()
    return [d for d in src
            if d.get("mode", "free") == mode and (mode not in ("daily", "daily_word") or d.get("day") == day)]


def _public_smith_name(raw_name: str | None) -> str:
    clean = str(raw_name or "").strip()[:20]
    if not clean or clean.upper() == "PLAYER":
        return "SMITH"
    return clean


def save_score(entry: dict, async_cloud: bool = False) -> None:
    entry = dict(entry)
    entry["name"] = _public_smith_name(entry.get("name"))
    eid = str(entry.get("id", "") or "")
    if isinstance(_SCORES_MEM_CACHE.get("data"), list):
        if eid:
            _SCORES_MEM_CACHE["data"] = [
                d for d in _SCORES_MEM_CACHE["data"]
                if not (isinstance(d, dict) and str(d.get("id", "") or "") == eid)
            ]
        _SCORES_MEM_CACHE["data"].append(dict(entry))
        _SCORES_MEM_CACHE["ts"] = time.time()
    if async_cloud:
        entry_snap = dict(entry)
        def _bg_score(_e=entry_snap):
            try:
                leaderboard_store.save_score(_e)
            except Exception:
                pass
        _schedule_bg(_bg_score)
        return
    leaderboard_store.save_score(entry)


def rank_for(score: float, total_time: float, mode: str, day: str, scores_cache: list | None = None) -> int:
    better = sum(1 for d in board(mode, day, scores_cache=scores_cache) if (-float(d["score"]), float(d["time"])) < (-score, total_time))
    return better + 1


def record_longest_streak(player: dict, scores_cache: list | None = None) -> dict:
    best = int(player.get("longest_streak", 0) or 0)
    tier = str(player.get("longest_streak_tier", "COLD IRON") or "COLD IRON")
    holder = str(player.get("longest_streak_holder", player.get("name", "")) or "")
    for d in (scores_cache if scores_cache is not None else load_scores()):
        s = int(d.get("best_streak", 0) or 0)
        if s > best:
            best = s
            tier = str(d.get("best_streak_tier", tier) or tier)
            holder = str(d.get("name", holder) or holder)
    return {"streak": best, "tier": tier, "holder": holder}


def ensure_stats(player: dict) -> dict:
    st_d = player.get("stats")
    if not isinstance(st_d, dict):
        st_d = {}
    for k in ("games_played", "rounds_played", "words_forged", "one_shots"):
        st_d.setdefault(k, 0)
    for k in ("best_daily", "best_unlimited"):
        st_d.setdefault(k, 0.0)
    player["stats"] = st_d
    return st_d


# ===========================================================================
# >>> SERVERLESS ENGINE & ENCRYPTED STATELESS SESSION RUNTIME
# ===========================================================================
engine = load_engine()

_SESSION_DEFAULTS = {
    "phase": "home", "settings": None, "game": None, "round": None, "ctx": None,
    "flash": None, "flash_id": 0, "reveal_ts": 0.0, "reveal_dur": REVEAL_SECONDS,
    "show_math": False, "last_event": (0, 0),
    "lab_return": "home", "lab_entered_ts": 0.0, "lab_selected_round": None,
    "sfx_event": None, "sfx_id": 0,
    "fx_event": None, "fx_id": 0,
    "pending_correction": None, "corr_id": 0,
    "last_rejected": None, "rej_id": 0,
    "pending_unl_name": "", "pending_unl_pack_id": "", "pending_unl_pack_ids": [],
    "profile_synced": False, "player_rev": 0,
    "auth": {"ready": False, "mode": "", "user_id": "", "email": "", "access_token": "", "refresh_token": ""},
    "auth_rev": 0, "auth_fb_id": 0, "auth_feedback": None, "auth_force_open": False, "auth_cleared": False, "cloud_sync_err": "",
    "tut_paused_ts": 0.0, "active_tour": "",
    "home_toast": None, "home_toast_id": 0,
    "data_feedback": None, "data_fb_id": 0,
    "admin_code_feedback": None, "admin_code_fb_id": 0,
    "admin_codes": [],
    "super_admin_codes": [],
    "last_gift_code": "",
    "rl_buckets": {},
    "trials_client_id": "",
    "trials_code": "",
    "trials_room": None,
    "trials_players": [],
    "trials_public_rooms": [],
    "trials_feedback": None,
    "gacha_open": False,
    "gacha_reason": "",
    "gacha_last_roll": None,
    "gacha_roll_id": 0,
    "gacha_notify": None,
    "gacha_notify_id": 0,
    "trials_fb_id": 0,
    "trials_sprite": "classic_brown",
    "session_recent_words": [],
    "session_recent_cats": [],
}


def _new_session_dict() -> _SessionDict:
    s = _SessionDict()
    s["player"] = {}
    s["cfg"] = dict(DEFAULT_CFG)
    ensure_stats(s["player"])
    for k, v in _SESSION_DEFAULTS.items():
        s[k] = copy.deepcopy(v)
    return s


_EPHEMERAL_SESSION_SECRET = os.urandom(32)
_WARNED_EPHEMERAL_SECRET = False


def _session_secret_bytes() -> bytes:
    """Return server-only session signing/encryption key (NEVER falls back to public SUPABASE_ANON_KEY!)."""
    global _WARNED_EPHEMERAL_SECRET
    raw = (
        os.environ.get("ANVILLION_SESSION_SECRET") or os.environ.get("FORGUESS_SESSION_SECRET")
        or os.environ.get("SESSION_SECRET")
        or ""
    ).strip()
    if raw:
        return raw.encode("utf-8")
    if _IS_VERCEL and not _WARNED_EPHEMERAL_SECRET:
        _WARNED_EPHEMERAL_SECRET = True
        print("[ANVILLION SECURITY] ANVILLION_SESSION_SECRET is not set; using ephemeral per-instance key.")
    return _EPHEMERAL_SESSION_SECRET


def _encrypt_trials_secret(obj) -> str:
    """Encrypt secret MoltenTrials fields (target, seen_targets) before writing to Supabase trial_rooms."""
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    sec = _session_secret_bytes()
    enc_key = hashlib.sha256(b"fg-trials-enc-v1:" + sec).digest()
    mac_key = hashlib.sha256(b"fg-trials-mac-v1:" + sec).digest()
    nonce = os.urandom(16)
    ct = _xor_keystream(raw, enc_key, nonce)
    tag = hmac.new(mac_key, b"FGTS1" + nonce + ct, hashlib.sha256).digest()
    return "FGTS1:" + base64.urlsafe_b64encode(nonce + tag + ct).decode("ascii")


def _decrypt_trials_secret(token: str, default=None):
    """Decrypt a server-encrypted MoltenTrials secret field; returns default on tamper or mismatch."""
    if not isinstance(token, str) or not token.startswith("FGTS1:"):
        return default
    try:
        blob = base64.urlsafe_b64decode(token[6:].encode("ascii"))
        if len(blob) < 16 + 32 + 1:
            return default
        nonce, tag, ct = blob[:16], blob[16:48], blob[48:]
        sec = _session_secret_bytes()
        mac_key = hashlib.sha256(b"fg-trials-mac-v1:" + sec).digest()
        expected = hmac.new(mac_key, b"FGTS1" + nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, tag):
            return default
        enc_key = hashlib.sha256(b"fg-trials-enc-v1:" + sec).digest()
        raw = _xor_keystream(ct, enc_key, nonce)
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return default


def _gs_get_target(gs: dict) -> str:
    """Read active secret target from encrypted game_state.target_enc (with legacy plaintext fallback)."""
    if not isinstance(gs, dict):
        return ""
    enc = gs.get("target_enc")
    if isinstance(enc, str) and enc.startswith("FGTS1:"):
        dec = _decrypt_trials_secret(enc, default="")
        if isinstance(dec, str) and dec:
            return dec
    return str(gs.get("target", "") or "")


def _gs_set_target(gs: dict, target: str) -> None:
    """Store secret target strictly encrypted in game_state so Realtime WebSockets never leak it."""
    if not isinstance(gs, dict):
        return
    gs.pop("target", None)
    gs["target_enc"] = _encrypt_trials_secret(str(target or ""))


def _gs_get_seen_targets(gs: dict) -> list:
    """Read seen_targets history from encrypted game_state.seen_targets_enc (with legacy fallback)."""
    if not isinstance(gs, dict):
        return []
    enc = gs.get("seen_targets_enc")
    if isinstance(enc, str) and enc.startswith("FGTS1:"):
        dec = _decrypt_trials_secret(enc, default=None)
        if isinstance(dec, list):
            return list(dec)
    raw = gs.get("seen_targets")
    return list(raw) if isinstance(raw, list) else []


def _gs_set_seen_targets(gs: dict, seen_list: list) -> None:
    """Store seen_targets strictly encrypted in game_state."""
    if not isinstance(gs, dict):
        return
    gs.pop("seen_targets", None)
    gs["seen_targets_enc"] = _encrypt_trials_secret(list(seen_list or [])[-60:])


def _xor_keystream(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    blk_idx = 0
    pos = 0
    n = len(data)
    while pos < n:
        ks = hashlib.sha256(enc_key + nonce + blk_idx.to_bytes(4, "big")).digest()
        end = min(n, pos + 32)
        for j in range(end - pos):
            out[pos + j] = data[pos + j] ^ ks[j]
        pos = end
        blk_idx += 1
    return bytes(out)


def pack_session(s: _SessionDict) -> str:
    """Serialize, compress, encrypt (SHA-256 CTR) & HMAC-authenticate session state into an opaque token."""
    payload = {}
    for k, v in s.items():
        if k in ("ctx", "trials_public_rooms", "forge_ev"):
            continue
        if k == "game" and isinstance(v, dict):
            g_copy = dict(v)
            if isinstance(g_copy.get("seen_targets"), set):
                g_copy["seen_targets"] = list(g_copy["seen_targets"])
            payload[k] = g_copy
        elif k == "last_event" and isinstance(v, tuple):
            payload[k] = list(v)
        else:
            payload[k] = v

    raw_json = json.dumps(
        payload,
        separators=(",", ":"),
        default=lambda x: x.item() if hasattr(x, "item") else float(x),
    ).encode("utf-8")
    compressed = zlib.compress(raw_json, level=6)
    sec = _session_secret_bytes()
    enc_key = hashlib.sha256(b"fg-enc-v1:" + sec).digest()
    mac_key = hashlib.sha256(b"fg-mac-v1:" + sec).digest()
    nonce = os.urandom(16)
    ct = _xor_keystream(compressed, enc_key, nonce)
    tag = hmac.new(mac_key, b"FG1" + nonce + ct, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(b"FG1" + nonce + tag + ct).decode("ascii")


def unpack_session(token: str | None) -> _SessionDict:
    """Verify HMAC, decrypt, decompress, and restore a session dict (and rebuild ss.ctx lazily)."""
    s = _new_session_dict()
    if not token or not isinstance(token, str):
        return s
    try:
        blob = base64.urlsafe_b64decode(token.encode("ascii"))
        if len(blob) < 3 + 16 + 32 + 1 or blob[:3] != b"FG1":
            return s
        nonce = blob[3:19]
        tag = blob[19:51]
        ct = blob[51:]
        sec = _session_secret_bytes()
        mac_key = hashlib.sha256(b"fg-mac-v1:" + sec).digest()
        expected = hmac.new(mac_key, b"FG1" + nonce + ct, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, tag):
            return s
        enc_key = hashlib.sha256(b"fg-enc-v1:" + sec).digest()
        compressed = _xor_keystream(ct, enc_key, nonce)
        data = json.loads(zlib.decompress(compressed).decode("utf-8"))
        if not isinstance(data, dict):
            return s
        for k, v in data.items():
            if k == "game" and isinstance(v, dict):
                g_copy = dict(v)
                st_seen = g_copy.get("seen_targets")
                g_copy["seen_targets"] = set(st_seen) if isinstance(st_seen, list) else set()
                s[k] = g_copy
            elif k == "last_event" and isinstance(v, list) and len(v) == 2:
                s[k] = (v[0], v[1])
            else:
                s[k] = v
        ensure_stats(s["player"])
        # Rehydrate ss.ctx cleanly from round metadata (zero NumPy arrays in token!)
        r = s.get("round")
        g = s.get("game")
        if isinstance(r, dict) and r.get("target"):
            c_idx = r.get("clue_idx")
            tgt = str(r["target"])
            if c_idx is None or not (0 <= int(c_idx) < len(engine["clues"])) or tgt not in engine["clues"][int(c_idx)]["rel"]:
                c_idx = next((ci for ci, c in enumerate(engine["clues"]) if tgt in c["rel"]), None)
            if c_idx is not None:
                s["ctx"] = build_ctx(engine, int(c_idx), tgt, no_clues=bool(g and g.get("no_clues", False)))
        return s
    except Exception:
        return _new_session_dict()


def trigger_sfx(kind: str, heat: int = 0, intensity: int = 1) -> None:
    ss.sfx_id += 1
    ss.sfx_event = {"id": ss.sfx_id, "kind": kind, "heat": int(heat), "intensity": int(intensity)}


def trigger_fx(kind: str, heat: int = 0, intensity: int = 1, label: str = "") -> None:
    ss.fx_id += 1
    ss.fx_event = {"id": ss.fx_id, "kind": kind, "heat": int(heat), "intensity": int(intensity), "label": label}


def set_auth_feedback(kind: str, text: str, tab: str = "") -> None:
    ss.auth_fb_id += 1
    ss.auth_feedback = {"id": ss.auth_fb_id, "kind": kind, "text": text, "tab": tab}


def set_home_toast(kind: str, text: str) -> None:
    ss.home_toast_id += 1
    ss.home_toast = {"id": ss.home_toast_id, "kind": kind, "text": text}


def set_data_feedback(kind: str, text: str) -> None:
    ss.data_fb_id += 1
    ss.data_feedback = {"id": ss.data_fb_id, "kind": kind, "text": text}


def set_admin_code_feedback(kind: str, text: str) -> None:
    ss.admin_code_fb_id += 1
    ss.admin_code_feedback = {"id": ss.admin_code_fb_id, "kind": kind, "text": text}


def is_daily_locked() -> bool:
    """True when player is mid-run in today's Daily Word or Daily Quickplay (cannot quit to Main Menu)."""
    return (
        ss.phase in ("reveal", "play", "result", "powerup")
        and bool(ss.game and ss.game.get("is_real_daily"))
    )


def is_admin_unlocked() -> bool:
    return bool(ss.player.get("admin_unlocked", False))


def is_admin_active() -> bool:
    return is_admin_unlocked() and bool(ss.player.get("admin_mode", False))


def is_super_admin_unlocked(cache_only: bool = False) -> bool:
    if not is_admin_unlocked():
        return False
    super_codes = load_super_admin_codes(cache_only=cache_only)
    used = str(ss.player.get("admin_code_used", "") or "").strip().lower()
    if used:
        return used in super_codes
    if bool(ss.player.get("admin_super", False)):
        return True
    # Seamless upgrade for existing admin-nym sessions unlocked prior to v15.49
    if len(load_admin_codes(cache_only=cache_only)) == 1:
        return True
    return False


def is_super_admin_active(cache_only: bool = False) -> bool:
    return is_admin_active() and is_super_admin_unlocked(cache_only=cache_only)


def _wipe_player_skin_progress(scope: str = "all") -> str:
    """Reset skin progress on the current session's player profile (gacha-only or all skins)."""
    sc = "gacha" if str(scope or "all").strip().lower() == "gacha" else "all"
    ss.player["gacha_skins"] = []
    ss.player["gacha_spins"] = 0
    ss.player["gacha_pity"] = 0
    ss.player["gacha_daily_claimed"] = {}
    ss.player["mp_win_streak"] = 0
    ss.player["mp_last_match_key"] = ""
    ss.gacha_last_roll = None
    ss.gacha_open = False
    cur_sp = str(ss.player.get("trials_sprite", ss.trials_sprite) or "classic_brown")
    if sc == "all":
        ss.player["daily_streak"] = 0
        ss.player["best_daily_streak"] = 0
        ss.player["daily_forged_last"] = 0
        ss.player["daily_perfect_total"] = 0
        ss.player["gifted_skins"] = []
        ss.player["trials_sprite"] = "classic_brown"
        ss.player["smith_skin"] = "classic"
        ss.trials_sprite = "classic_brown"
    elif cur_sp in trials_store.GACHA_SPRITE_IDS:
        ss.player["trials_sprite"] = "classic_brown"
        ss.trials_sprite = "classic_brown"
    save_player()
    if ss.trials_code and ss.phase in ("trials_lobby", "trials_play"):
        try:
            trials_store.update_player_game_state(ss.trials_code, get_trials_player_id(), {"sprite": ss.trials_sprite})
        except Exception:
            pass
    return "Gacha skin progress" if sc == "gacha" else "all skin progress (Gacha + Streak + Smithy)"


def _apply_pending_skin_reset_if_any() -> None:
    """If a Higher Admin queued a skin reset for this player's nickname, execute it & sync cloud profile."""
    pname = str(ss.player.get("name", "") or "").strip()
    if not pname:
        return
    key = pname.lower()
    q = load_skin_reset_queue()
    item = q.get(key)
    if not isinstance(item, dict):
        return
    scope = str(item.get("scope", "all") or "all")
    q.pop(key, None)
    save_skin_reset_queue(q)
    lbl = _wipe_player_skin_progress(scope)
    set_home_toast("info", f"An admin reset your {lbl}.")
    set_trials_feedback("info", f"An admin reset your {lbl}.")


def _grant_gifted_skin_to_self(skin_id: str, gifted_by: str = "ADMIN", equip_now: bool = True) -> bool:
    sid = str(skin_id or "").strip().lower()
    if sid not in trials_store.SPRITE_BY_ID:
        return False
    cur = ss.player.get("gifted_skins")
    if not isinstance(cur, list):
        cur = []
    added = False
    if sid not in cur:
        cur.append(sid)
        added = True
    ss.player["gifted_skins"] = cur
    if equip_now:
        ss.trials_sprite = sid
        ss.player["trials_sprite"] = sid
    save_player(async_cloud=True)
    if equip_now and ss.trials_code and ss.phase in ("trials_lobby", "trials_play"):
        try:
            trials_store.update_player_game_state(ss.trials_code, get_trials_player_id(), {"sprite": sid})
        except Exception:
            pass
    return added


def _apply_pending_skin_gift_if_any() -> None:
    """If an admin queued a gifted skin for this player's nickname, grant it & sync cloud profile."""
    pname = str(ss.player.get("name", "") or "").strip()
    if not pname:
        return
    key = pname.lower()
    q = load_skin_gift_queue()
    item = q.get(key)
    if not isinstance(item, dict):
        return
    skin_id = str(item.get("skin", "master_blacksmith") or "master_blacksmith").strip().lower()
    by_name = str(item.get("by", "ADMIN") or "ADMIN")
    q.pop(key, None)
    save_skin_gift_queue(q)
    _grant_gifted_skin_to_self(skin_id, gifted_by=by_name, equip_now=False)
    sp_name = (trials_store.SPRITE_BY_ID.get(skin_id) or {}).get("name", "Master Blacksmith")
    set_home_toast("admin", f"GIFT RECEIVED! {by_name} gifted you the {sp_name} skin!")
    set_trials_feedback("ok", f"GIFT RECEIVED! {by_name} gifted you the {sp_name} skin!")


def save_player(async_cloud: bool = False) -> None:
    ss.cfg["attempts"] = ATTEMPTS_FIXED
    ss.player["cfg_ver"] = CFG_VERSION
    ss.player["cfg"] = dict(ss.cfg)
    ss.player_rev += 1
    auth = ss.auth
    if auth.get("mode") == "account" and auth.get("user_id") and auth.get("access_token"):
        if async_cloud:
            auth_snap = dict(auth)
            pname_snap = str(ss.player.get("name", "SMITH") or "SMITH")
            blob_snap = copy.deepcopy(ss.player)
            def _bg_save(_a=auth_snap, _n=pname_snap, _b=blob_snap):
                try:
                    auth_store.save_cloud_profile_safe(_a, _n, _b)
                except Exception:
                    pass
            _schedule_bg(_bg_save)
            return
        ok_sync, refreshed, sync_err = auth_store.save_cloud_profile_safe(
            auth, ss.player.get("name", "SMITH"), ss.player
        )
        ss.cloud_sync_err = "" if ok_sync else (sync_err or "Cloud save failed")
        if refreshed:
            ss.auth_rev += 1


def is_fast_pace() -> bool:
    return bool(ss.player.get("fast_pace", False))


def is_preview_corrections() -> bool:
    return bool(ss.player.get("preview_corrections", True))


def is_clear_rejected() -> bool:
    return bool(ss.player.get("clear_rejected", False))


def is_low_power() -> bool:
    return bool(ss.player.get("low_power", False))


def is_colorblind() -> bool:
    return bool(ss.player.get("colorblind", False))


def is_blur_bg() -> bool:
    return bool(ss.player.get("blur_bg", True))


def is_simple_buttons() -> bool:
    return bool(ss.player.get("simple_buttons", False))


def is_button_style_chosen() -> bool:
    return bool(ss.player.get("button_style_chosen", False))


def is_compact_home() -> bool:
    return bool(ss.player.get("compact_home", False))


VALID_FONT_SIZES = ("small", "default", "large", "xlarge")
FONT_SIZE_SCALES = {"small": 1.04, "default": 1.20, "large": 1.32, "xlarge": 1.44}


def get_font_size() -> str:
    val = str(ss.player.get("font_size", "default") or "default").strip().lower()
    return val if val in VALID_FONT_SIZES else "default"


def daily_done() -> bool:
    d = ss.player.get("daily")
    return isinstance(d, dict) and d.get("date") == today()


def daily_word_done() -> bool:
    d = ss.player.get("daily_word")
    return isinstance(d, dict) and d.get("date") == today()


def _clear_lingering_trials_for_solo() -> None:
    """Clear any leftover MoltenTrials room state when entering a Solo mode so sessions can never snap back."""
    if ss.get("trials_code"):
        try:
            trials_store.leave_room_async(ss.trials_code, get_trials_player_id())
        except Exception:
            pass
        _apply_trials_snapshot(None, sync_phase=False)


def reset_to_home() -> None:
    if ss.get("trials_code"):
        try:
            trials_store.leave_room(ss.trials_code, get_trials_player_id())
        except Exception:
            pass
        _apply_trials_snapshot(None)
    for k in ("game", "round", "ctx", "flash", "settings", "pending_correction", "last_rejected", "fx_event"):
        ss[k] = None
    ss.reveal_ts = 0.0
    ss.tut_paused_ts = 0.0
    ss.active_tour = ""
    ss.phase = "home"


def set_flash(kind: str, text: str) -> None:
    ss.flash_id += 1
    ss.flash = {"kind": kind, "text": text, "id": ss.flash_id}


def _round_time_limit() -> int:
    """Active round timer (supports shortened Strike Rush rounds without mutating ss.settings['time'])."""
    if ss.round and ss.round.get("round_time") is not None:
        return int(ss.round["round_time"])
    return int(ss.settings.get("time", 30)) if ss.settings else 30


def _strike_rush_round_time(base_time: int) -> int:
    bt = int(base_time or 0)
    if bt <= 0:
        return bt
    return max(10, min(18, int(round(bt * 0.55))))


def _pick_strike_rush_round(engine: dict, seen_targets: set, recent_cats: list, pack_id: str = "", pack_ids: list | None = None) -> tuple:
    """Strike Rush picks an easier Level-1 mainstream single-word target while respecting recent_words."""
    clues = engine["clues"]
    pids = _normalize_pack_ids(pack_ids, pack_id=pack_id)
    allowed_cats = _categories_for_pack_ids(pids) if pids else None
    seen_norm = {normalize_phrase(x) for x in (seen_targets or set())}
    g_recent_list = _recent_words_history()
    g_recent_set = set(g_recent_list)
    rc_set = set((list(_recent_cats_history()) + list(recent_cats or []))[-8:])
    for pref_lv in ({1}, {1, 2}):
        for avoid_global in (True, False):
            for avoid_cat in (True, False):
                cands = []
                for ci, c in enumerate(clues):
                    if allowed_cats is not None:
                        if c["category"] not in allowed_cats:
                            continue
                    elif not _is_default_clue_allowed(c):
                        continue
                    if c["level"] not in pref_lv:
                        continue
                    if avoid_cat and ci in rc_set:
                        continue
                    for t in _cat_targets_by_tier(c, False):
                        nt = normalize_phrase(t)
                        if " " not in t and nt not in seen_norm:
                            if avoid_global and nt in g_recent_set:
                                continue
                            cands.append((ci, t))
                if cands:
                    return _pick_least_recent(cands, g_recent_list, random, engine=engine)
    return pick_endless_round(
        engine,
        seen_targets,
        recent_cats,
        0,
        difficulty="easy",
        pack_id=pack_id,
        pack_ids=pids,
        streak=0,
        mode_context="unlimited",
    )


def _build_strike_rush_hint(ctx: dict, engine: dict) -> str:
    """Build a high-value combined hint for Strike Rush (top semantic link + letter pattern)."""
    opts = hint_options(ctx, [], engine)
    t = ctx.get("target", "")
    parts = t.split()
    link_part = opts[0] if (opts and opts[0].startswith("Linked to:")) else ""
    if len(parts) > 1:
        lens = ", ".join(str(len(p)) for p in parts)
        pat_part = f"Starts “{t[0].upper()}” · ends “{t[-1].upper()}” ({len(parts)} words: {lens})"
    elif t:
        pat_part = f"Starts “{t[0].upper()}” · ends “{t[-1].upper()}” ({len(t)} letters)"
    else:
        pat_part = opts[1] if len(opts) > 1 else ""
    if link_part and pat_part:
        return f"{link_part} · {pat_part}"
    return link_part or pat_part or (opts[0] if opts else "")


def auto_hint_thresholds() -> tuple:
    """Return (auto_hint_seconds, auto_hint_attempts) scaled cleanly to current round settings."""
    t_sec = _round_time_limit()
    a_max = int(ss.settings["attempts"])
    sec_trig = min(10, max(5, t_sec // 3))
    att_trig = max(2, a_max - 2)
    return sec_trig, att_trig


def begin_round(keep_fx: bool = False) -> None:
    g = ss.game
    in_strike_rush = bool((not g["fixed_rounds"]) and g.get("strike_rush_active", False))
    if g["fixed_rounds"]:
        clue_idx, target = g["plan"][g["idx"]]
    elif in_strike_rush:
        clue_idx, target = _pick_strike_rush_round(
            engine,
            g["seen_targets"],
            g["recent_cats"],
            g.get("pack_id", ""),
            pack_ids=g.get("pack_ids") or None,
        )
        g["seen_targets"].add(target)
        g["recent_cats"].append(clue_idx)
    else:
        clue_idx, target = pick_endless_round(
            engine,
            g["seen_targets"],
            g["recent_cats"],
            g["idx"],
            g.get("difficulty", "normal"),
            g.get("pack_id", ""),
            streak=int(g.get("streak", 0) or 0),
            mode_context="unlimited",
            pack_ids=g.get("pack_ids") or None,
        )
        g["seen_targets"].add(target)
        g["recent_cats"].append(clue_idx)
    record_recent_word(target, clue_idx)
    ss.ctx = build_ctx(engine, clue_idx, target, no_clues=bool(g.get("no_clues", False)))
    base_time = int(ss.settings["time"])
    round_time = _strike_rush_round_time(base_time) if in_strike_rush else base_time
    init_hints = []
    init_auto_used = False
    if in_strike_rush and not g.get("no_clues"):
        rush_hint_txt = _build_strike_rush_hint(ss.ctx, engine)
        if rush_hint_txt:
            init_hints.append({"text": rush_hint_txt, "auto": True, "rush": True, "badge": "RUSH HINT"})
            init_auto_used = True
    ss.round = {
        "clue_idx": int(clue_idx),
        "category": ss.ctx["category"],
        "category_color": category_color_for(ss.ctx["category"]),
        "clue": ss.ctx["clue"],
        "target": target,
        "word_count": ss.ctx["word_count"],
        "round_time": round_time,
        "strike_rush": in_strike_rush,
        "guesses": [],
        "attempts_used": 0,
        "start_ts": None,
        "best_heat": 0,
        "hints": init_hints,
        "auto_hint_used": init_auto_used,
        "extra_hints_used": 0,
        "staged_hints_used": 0,
        "hint_attempts_spent": 0,
        "paid_hints": 0,
        "life_lost": False,
        "golden_lost": False,
        "strike_bonus": 0.0,
        "streak_bonus": 0.0,
        "diff_bonus": 0.0,
        "streak_eval": "",
        "streak_grade": "",
        "streak_cue": None,
        "new_record": False,
    }
    ss.pending_correction = None
    ss.last_rejected = None
    ss.reveal_dur = 0.0
    ss.reveal_ts = 0.0
    ss.tut_paused_ts = 0.0
    ss.active_tour = ""
    ss.flash = None
    ss.round["start_ts"] = time.time()
    ss.phase = "play"
    sec_trig, _ = auto_hint_thresholds()
    if round_time > 0 and round_time <= sec_trig and not (g and g.get("no_clues")) and not init_auto_used:
        grant_auto_hint(play_sfx=False)
    if g and g.get("pending_unl_tour"):
        g["pending_unl_tour"] = False
        ss.active_tour = "unlimited"
        pause_round_timer()
    prev_solved = bool(g.get("last_round") and g["last_round"].get("solved"))
    if not keep_fx and g.get("streak", 0) <= 0 and not prev_solved:
        trigger_fx("pull_out", heat=0, intensity=1)


def open_difficulty_select(name: str, pack_id: str = "", pack_ids: list | None = None) -> None:
    _clear_lingering_trials_for_solo()
    prev_name = str(ss.player.get("name", "") or "").strip()[:20]
    raw_n = str(name or "").strip()[:20]
    clean = prev_name or (raw_n if raw_n.upper() not in ("PLAYER", "SMITH") else "") or "SMITH"
    ss.pending_unl_name = clean
    pids = _normalize_pack_ids(pack_ids, pack_id=pack_id)
    ss.pending_unl_pack_ids = pids
    ss.pending_unl_pack_id = pids[0] if pids else ""
    if raw_n and raw_n.upper() not in ("PLAYER", "SMITH") and raw_n != prev_name:
        ss.player["name"] = raw_n
        save_player(async_cloud=True)
    ss.phase = "difficulty"


def start_game(
    mode: str,
    name: str,
    force_skip_intro: bool = False,
    archive_date: str = "",
    pack_id: str = "",
    difficulty: str = "normal",
    pack_ids: list | None = None,
) -> None:
    raw_in_name = str(name or "").strip()[:20]
    saved_name = str(ss.player.get("name", "") or "").strip()[:20]
    if raw_in_name and raw_in_name.upper() not in ("PLAYER", "SMITH") and raw_in_name != saved_name:
        ss.player["name"] = raw_in_name
        if not ss.auth.get("ready"):
            ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
            ss.auth_rev += 1
        save_player(async_cloud=True)
        saved_name = raw_in_name
    name = saved_name or _public_smith_name(raw_in_name)
    if mode == "daily" and daily_done():
        return
    if mode == "daily_word" and daily_word_done():
        return
    _clear_lingering_trials_for_solo()

    is_unlimited = mode in ("unlimited", "pack_unlimited")
    is_one_word = mode in ("daily_word", "quickplay_word")
    fixed_rounds = not is_unlimited

    diff_key = difficulty if difficulty in DIFFICULTIES else "normal"
    diff_info = DIFFICULTIES[diff_key]

    if is_unlimited:
        if diff_key == "custom":
            ss.settings = {
                "time": int(ss.cfg["time"]),
                "attempts": ATTEMPTS_FIXED,
                "lives": int(ss.cfg["lives"]),
                "hints": int(ss.cfg["hints"]),
            }
        else:
            ss.settings = {
                "time": int(diff_info["time"]),
                "attempts": int(diff_info["attempts"]),
                "lives": int(diff_info["lives"]),
                "hints": int(diff_info["hints"]),
            }
        diff_mult = float(diff_info["diff_mult"])
    elif is_one_word:
        ss.settings = dict(DAILY_WORD_CFG)
        diff_key = mode
        diff_mult = 1.0
    else:
        ss.settings = dict(DAILY_CFG)
        ss.settings["attempts"] = ATTEMPTS_FIXED
        diff_key = "daily"
        diff_mult = 1.0

    if mode == "daily":
        rng = random.Random(f"forguess-{today()}")
        plan = make_daily_plan(engine, rng)
        mode_label = "DAILY QUICKPLAY"
    elif mode == "daily_word":
        plan = make_daily_word_plan(engine, today())
        mode_label = "DAILY WORD"
    elif mode == "quickplay_word":
        prev_t = ss.round.get("target", "") if isinstance(ss.round, dict) else ""
        plan = make_random_word_plan(engine, exclude_target=prev_t)
        mode_label = "QUICKPLAY · ONE WORD"
    elif mode == "quickplay":
        rng = random.Random()
        plan = make_quickplay_plan(engine, rng)
        mode_label = "QUICKPLAY"
    elif mode == "archive":
        ad = archive_date or today()
        rng = random.Random(f"forguess-{ad}")
        plan = make_daily_plan(engine, rng)
        mode_label = f"ARCHIVE · {ad}"
    elif mode == "pack":
        rng = random.Random()
        pids_norm = _normalize_pack_ids(pack_ids, pack_id=pack_id)
        pack_id = pids_norm[0] if pids_norm else pack_id
        pack_ids = pids_norm
        plan = make_pack_plan(engine, pack_id, rng, pack_ids=pids_norm)
        mode_label = f"{_pack_label_for(pids_norm)} · QUICKPLAY"
    elif mode == "pack_unlimited":
        plan = []
        pids_norm = _normalize_pack_ids(pack_ids, pack_id=pack_id)
        pack_id = pids_norm[0] if pids_norm else pack_id
        pack_ids = pids_norm
        mode_label = f"{_pack_label_for(pids_norm)} · {diff_info['short']}"
    else:
        plan = []
        mode_label = f"FORGE RUSH · {diff_info['short']}"

    lives_max = int(ss.settings["lives"]) if is_unlimited else 0
    hints_total = int(ss.settings.get("hints", 0))
    rec = record_longest_streak(ss.player)
    ss.game = {
        "mode": mode,
        "mode_label": mode_label,
        "difficulty": diff_key,
        "difficulty_name": diff_info["name"] if is_unlimited else "STANDARD",
        "difficulty_short": diff_info["short"] if is_unlimited else "DAILY",
        "difficulty_color": diff_info["color"] if is_unlimited else "#FF4D6D",
        "diff_mult": diff_mult,
        "archive_date": archive_date,
        "pack_id": pack_id,
        "pack_ids": _normalize_pack_ids(pack_ids, pack_id=pack_id),
        "fixed_rounds": fixed_rounds,
        "total_rounds": len(plan) if fixed_rounds else 0,
        "plan": plan,
        "seen_targets": set(),
        "recent_cats": [],
        "idx": 0,
        "results": [],
        "daily": fixed_rounds,
        "is_real_daily": (mode in ("daily", "daily_word")),
        "no_clues": is_one_word,
        "staged_hints": is_one_word,
        "untimed": is_one_word,
        "name": name,
        "lives_max": lives_max,
        "lives_left": lives_max,
        "golden_lives": 0,
        "hints_total": hints_total,
        "hints_left": hints_total,
        "streak": 0,
        "bonus_mult": 0.0,
        "best_streak": 0,
        "best_streak_tier": 0,
        "record_at_start": rec["streak"],
        "broke_record_in_run": False,
        "streak_event_id": 0,
        "last_streak_cue": None,
        "last_round": None,
        "pending_powerup": False,
        "upgrade_req": POWERUP_STREAK_START,
        "upgrade_prog": 0,
        "upgrade_triggered_req": POWERUP_STREAK_START,
        "strike_rush_active": False,
        "strike_rush_charge": 0,
        "strike_rush_forges": 0,
        "pending_unl_tour": bool(is_unlimited and not force_skip_intro and not bool(ss.player.get("skip_unl_intro", False))),
        "final": None,
    }
    trigger_sfx("start")
    begin_round()


def pause_round_timer() -> None:
    if ss.phase in ("play", "reveal") and not ss.tut_paused_ts:
        ss.tut_paused_ts = time.time()


def resume_round_timer() -> None:
    if ss.tut_paused_ts:
        paused_dur = max(0.0, time.time() - ss.tut_paused_ts)
        if ss.phase == "play" and ss.round and ss.round.get("start_ts"):
            ss.round["start_ts"] += paused_dur
        elif ss.phase == "reveal" and ss.reveal_ts:
            ss.reveal_ts += paused_dur
        ss.tut_paused_ts = 0.0


def time_left() -> float:
    r_time = _round_time_limit()
    if r_time <= 0:
        return 9999.0
    if not ss.round or not ss.round.get("start_ts"):
        return float(r_time)
    now_t = ss.tut_paused_ts if ss.tut_paused_ts else time.time()
    return float(r_time) - (now_t - ss.round["start_ts"])


def grant_auto_hint(play_sfx: bool = True) -> bool:
    r = ss.round
    if ss.phase != "play" or r["auto_hint_used"] or (ss.game and ss.game.get("no_clues")):
        return False
    text = next_unused_hint(ss.ctx, r, engine)
    if not text:
        return False
    r["hints"].append({"text": text, "auto": True})
    r["auto_hint_used"] = True
    if play_sfx:
        trigger_sfx("hint")
    return True



# ---------------------------------------------------------------------------
# Daily 7-Round Global Attempted Answers Tracker (Top 30 Hottest -> Coldest)
# Persisted per day in Supabase `app_kv` under `daily_guesses:YYYY-MM-DD` with
# an in-memory mirror so zero latency is added during active gameplay.
# ---------------------------------------------------------------------------
_DAILY_GUESSES_MEM: dict = {}
_DAILY_GUESSES_MAX_STORED_PER_ROUND = 60
_DAILY_GUESSES_TOP_SHOW = 30


def _daily_guesses_day(g: dict | None) -> str:
    if not isinstance(g, dict):
        return ""
    gm = str(g.get("mode", "") or "")
    if gm == "daily":
        return today()
    if gm == "archive":
        return str(g.get("archive_date", "") or today())
    return ""


def _daily_guesses_kv_key(day_str: str) -> str:
    clean = re.sub(r"[^0-9\-]", "", str(day_str or ""))[:16]
    return f"daily_guesses:{clean}" if clean else ""


def _merge_daily_round_map(base_map: dict, round_idx: int, entries: list) -> dict:
    out = {}
    if isinstance(base_map, dict):
        for rk, rv in base_map.items():
            if isinstance(rv, dict):
                out[str(rk)] = {
                    str(w): [int(v[0]), int(v[1])]
                    for w, v in rv.items()
                    if isinstance(v, (list, tuple)) and len(v) >= 2
                }
    rkey = str(int(round_idx))
    rmap = out.setdefault(rkey, {})
    seen_this_round = set()
    for ent in (entries or []):
        if not isinstance(ent, dict):
            continue
        w = normalize_phrase(str(ent.get("word", "") or ""))[:32]
        if not w or w in seen_this_round:
            continue
        seen_this_round.add(w)
        h = int(max(0, min(100, round(float(ent.get("heat", 0) or 0)))))
        prev = rmap.get(w)
        if prev:
            rmap[w] = [max(int(prev[0]), h), int(prev[1]) + 1]
        else:
            rmap[w] = [h, 1]
    if len(rmap) > _DAILY_GUESSES_MAX_STORED_PER_ROUND:
        ranked = sorted(rmap.items(), key=lambda kv: (-int(kv[1][0]), -int(kv[1][1]), kv[0]))
        out[rkey] = dict(ranked[:_DAILY_GUESSES_MAX_STORED_PER_ROUND])
    return out


def _record_daily_round_guesses(day_str: str, round_idx: int, entries: list) -> None:
    kv_key = _daily_guesses_kv_key(day_str)
    if not kv_key or not entries:
        return
    clean_entries = []
    for x in entries:
        if isinstance(x, dict) and x.get("word"):
            clean_entries.append({
                "word": str(x.get("word", "")),
                "heat": int(max(0, min(100, round(float(x.get("heat", 0) or 0))))),
            })
    if not clean_entries:
        return
    cur_mem = _DAILY_GUESSES_MEM.get(kv_key) or {}
    merged_mem = _merge_daily_round_map(cur_mem, round_idx, clean_entries)
    _DAILY_GUESSES_MEM[kv_key] = merged_mem
    if len(_DAILY_GUESSES_MEM) > 24:
        for old_k in sorted(_DAILY_GUESSES_MEM.keys())[:-24]:
            _DAILY_GUESSES_MEM.pop(old_k, None)

    def _bg_persist(_k=kv_key, _ridx=int(round_idx), _ents=clean_entries):
        try:
            found, remote = trials_store.kv_get(_k, default={}, force=True)
            base = remote if (found and isinstance(remote, dict)) else (_DAILY_GUESSES_MEM.get(_k) or {})
            merged = _merge_daily_round_map(base, _ridx, _ents)
            _DAILY_GUESSES_MEM[_k] = merged
            trials_store.kv_set(_k, merged, async_write=False)
        except Exception:
            pass

    _schedule_bg(_bg_persist)


def _get_daily_round_answers(day_str: str, results_list: list) -> list:
    kv_key = _daily_guesses_kv_key(day_str)
    merged_all = {}
    if kv_key:
        try:
            found, remote = trials_store.kv_get(kv_key, default={}, force=False)
            if found and isinstance(remote, dict):
                for rk, rv in remote.items():
                    if isinstance(rv, dict):
                        merged_all[str(rk)] = {
                            str(w): [int(v[0]), int(v[1])]
                            for w, v in rv.items()
                            if isinstance(v, (list, tuple)) and len(v) >= 2
                        }
        except Exception:
            pass
        mem = _DAILY_GUESSES_MEM.get(kv_key)
        if isinstance(mem, dict):
            for rk, rv in mem.items():
                if not isinstance(rv, dict):
                    continue
                dst = merged_all.setdefault(str(rk), {})
                for w, v in rv.items():
                    if not (isinstance(v, (list, tuple)) and len(v) >= 2):
                        continue
                    prev = dst.get(w)
                    if prev:
                        dst[w] = [max(int(prev[0]), int(v[0])), max(int(prev[1]), int(v[1]))]
                    else:
                        dst[w] = [int(v[0]), int(v[1])]

    out = []
    for idx, res in enumerate(results_list or []):
        rkey = str(idx)
        rmap = dict(merged_all.get(rkey) or {})
        my_words = set()
        for ge in (res.get("guess_entries") or []):
            if not isinstance(ge, dict):
                continue
            nw = normalize_phrase(str(ge.get("word", "") or ""))[:32]
            if not nw:
                continue
            my_words.add(nw)
            gh = int(max(0, min(100, round(float(ge.get("heat", 0) or 0)))))
            if nw not in rmap:
                rmap[nw] = [gh, 1]
            else:
                rmap[nw] = [max(int(rmap[nw][0]), gh), max(1, int(rmap[nw][1]))]
        ranked = sorted(rmap.items(), key=lambda kv: (-int(kv[1][0]), -int(kv[1][1]), kv[0]))
        total_attempts = sum(int(v[1]) for _, v in ranked)
        top_items = [
            {
                "word": w,
                "heat": int(v[0]),
                "count": int(v[1]),
                "mine": (w in my_words),
            }
            for w, v in ranked[:_DAILY_GUESSES_TOP_SHOW]
        ]
        out.append({
            "round_idx": idx,
            "total_attempts": int(total_attempts),
            "top_answers": top_items,
        })
    return out


def finish_round(reason: str) -> None:
    resume_round_timer()
    ss.active_tour = ""
    r, s, g = ss.round, ss.settings, ss.game
    ss.pending_correction = None
    ss.last_rejected = None
    solved = reason == "solved"
    r_time = _round_time_limit()
    is_untimed = r_time <= 0
    if is_untimed:
        elapsed = max(0.0, time.time() - (r["start_ts"] or time.time()))
    else:
        elapsed = float(r_time) if reason == "timeout" else min(time.time() - r["start_ts"], float(r_time))
    d_mult = float(g.get("diff_mult", 1.0))

    if g.get("mode") in ("daily_word", "quickplay_word"):
        if solved:
            raw_pts = max(20.0, 100.0 - (r["attempts_used"] - 1) * (80.0 / max(1, s["attempts"] - 1)))
        else:
            raw_pts = round_points(False, s["attempts"], r["attempts_used"], r["best_heat"], 0)
        pts = round(raw_pts, 1)
        speed_pts = 0.0
    else:
        raw_pts = round_points(solved, s["attempts"], r["attempts_used"], r["best_heat"], r["paid_hints"])
        pts = round(raw_pts * d_mult, 1)
        speed_pts = round(round_speed_bonus(solved, elapsed, r_time) * d_mult, 1)
    best_tier = tier_index(100 if solved else r["best_heat"])

    cos_vals = [float(x["cos"]) for x in r["guesses"] if "cos" in x]
    ang_vals = [float(x["angle"]) for x in r["guesses"] if "angle" in x]
    dist_vals = [float(x["dist"]) for x in r["guesses"] if "dist" in x]
    if solved:
        cos_vals.append(1.0)
        ang_vals.append(0.0)
        dist_vals.append(0.0)
    best_cos = max(cos_vals) if cos_vals else 0.0
    avg_cos = float(np.mean(cos_vals)) if cos_vals else 0.0
    best_angle = min(ang_vals) if ang_vals else 90.0
    avg_angle = float(np.mean(ang_vals)) if ang_vals else 90.0
    avg_dist = float(np.mean(dist_vals)) if dist_vals else math.sqrt(2.0)

    life_lost = False
    golden_lost = False
    strike_bonus = 0.0
    streak_bonus = 0.0
    streak_eval = ""
    streak_grade = ""
    streak_cue = None
    new_record = False
    sfx_kind = "crit_strike" if solved else "quench"
    bf_intensity = 1
    open_powerup = False
    broke_streak = False

    if not g["fixed_rounds"]:
        prev_streak = g["streak"]
        prev_tier_idx = streak_tier_info(g["streak"], g["bonus_mult"])["idx"]
        in_rush_round = bool(r.get("strike_rush", False))
        rush_started = False
        rush_ended = False
        if solved:
            ev_label, flat_bonus, ev_grade = attempt_eval_info(r["attempts_used"], s["attempts"])
            streak_gain = STRIKE_RUSH_STREAK_GAIN if in_rush_round else 1
            g["streak"] += streak_gain
            t_info = streak_tier_info(g["streak"], g["bonus_mult"])
            eff_mult = round(t_info["mult"] + (STRIKE_RUSH_MULT_BONUS if in_rush_round else 0.0), 2)
            g["best_streak"] = max(g["best_streak"], g["streak"])
            g["best_streak_tier"] = max(g["best_streak_tier"], t_info["idx"])
            bf_intensity = 4 if (in_rush_round or t_info["idx"] >= 5) else (3 if t_info["idx"] >= 3 else (2 if t_info["idx"] >= 2 else 1))

            cur_rec = int(ss.player.get("longest_streak", 0) or 0)
            if g["streak"] > cur_rec:
                ss.player["longest_streak"] = g["streak"]
                ss.player["longest_streak_tier"] = t_info["name"]
                ss.player["longest_streak_holder"] = g["name"]
                save_player(async_cloud=True)
                new_record = True
                g["broke_record_in_run"] = True

            # Strike Rush progression: 5 consecutive forges enter Strike Rush; ends after 5 forges!
            if in_rush_round:
                g["strike_rush_forges"] = int(g.get("strike_rush_forges", 0)) + 1
                if g["strike_rush_forges"] >= STRIKE_RUSH_DURATION_FORGES:
                    g["strike_rush_active"] = False
                    g["strike_rush_forges"] = 0
                    g["strike_rush_charge"] = 0
                    rush_ended = True
            else:
                g["strike_rush_charge"] = int(g.get("strike_rush_charge", 0)) + 1
                if g["strike_rush_charge"] >= STRIKE_RUSH_TRIGGER_FORGES:
                    g["strike_rush_active"] = True
                    g["strike_rush_forges"] = 0
                    g["strike_rush_charge"] = 0
                    rush_started = True

            strike_bonus = round(float(flat_bonus) * d_mult, 1)
            streak_bonus = round((pts + strike_bonus) * (eff_mult - 1.0), 1)
            if rush_started:
                streak_eval = "⚡ STRIKE RUSH READY!"
            elif rush_ended:
                streak_eval = "⚡ STRIKE RUSH COMPLETE!"
            elif in_rush_round:
                streak_eval = f"⚡ {ev_label}"
            else:
                streak_eval = ev_label
            streak_grade = ev_grade
            tier_up = t_info["idx"] > prev_tier_idx
            g["streak_event_id"] += 1
            streak_cue = {
                "id": g["streak_event_id"],
                "kind": "tier_up" if (tier_up or rush_started or rush_ended) else "up",
                "eval_label": streak_eval,
                "grade": ev_grade,
                "streak": g["streak"],
                "streak_gain": streak_gain,
                "tier_idx": t_info["idx"],
                "tier_name": t_info["name"],
                "mult": eff_mult,
                "bonus_mult": g["bonus_mult"],
                "color": "#FFD700" if (in_rush_round or rush_started) else t_info["color"],
                "strike_bonus": strike_bonus,
                "bonus": streak_bonus,
                "broken_from": 0,
                "new_record": new_record,
                "strike_rush": in_rush_round,
                "rush_started": rush_started,
                "rush_ended": rush_ended,
            }
            g["last_streak_cue"] = streak_cue

            # Dynamic Forge Upgrade Requirement: starts at 8 forges, -1 after each upgrade (min 3), resets on break!
            u_req = max(POWERUP_STREAK_MIN, int(g.get("upgrade_req", POWERUP_STREAK_START)))
            u_prog = int(g.get("upgrade_prog", 0)) + 1
            if u_prog >= u_req:
                open_powerup = True
                g["pending_powerup"] = True
                g["upgrade_triggered_req"] = u_req
                g["upgrade_prog"] = 0
                g["upgrade_req"] = max(POWERUP_STREAK_MIN, u_req - 1)
                sfx_kind = "powerup_ready"
            else:
                g["upgrade_prog"] = u_prog
                if rush_started:
                    sfx_kind = "powerup_ready"
        else:
            if g["golden_lives"] > 0:
                g["golden_lives"] -= 1
                golden_lost = True
            else:
                g["lives_left"] = max(0, g["lives_left"] - 1)
                life_lost = True
            g["streak"] = 0
            g["bonus_mult"] = 0.0
            g["upgrade_req"] = POWERUP_STREAK_START
            g["upgrade_prog"] = 0
            g["strike_rush_active"] = False
            g["strike_rush_charge"] = 0
            g["strike_rush_forges"] = 0
            if prev_streak > 0:
                broke_streak = True
                streak_eval = "STREAK BROKEN!"
                streak_grade = "broken"
                g["streak_event_id"] += 1
                streak_cue = {
                    "id": g["streak_event_id"],
                    "kind": "broken",
                    "eval_label": "STREAK BROKEN!",
                    "grade": "broken",
                    "streak": 0,
                    "tier_idx": 0,
                    "tier_name": "COLD IRON",
                    "mult": 1.0,
                    "bonus_mult": 0.0,
                    "color": "#FF3B3B",
                    "strike_bonus": 0.0,
                    "bonus": 0.0,
                    "broken_from": prev_streak,
                    "new_record": False,
                }
                g["last_streak_cue"] = streak_cue
                sfx_kind = "streak_broken"
            else:
                g["last_streak_cue"] = None
    else:
        if solved:
            bf_intensity = 3 if r["attempts_used"] == 1 else (2 if r["attempts_used"] == 2 else 1)

    if solved and ((not g["fixed_rounds"] and g["streak"] >= 2) or r["attempts_used"] <= 2):
        sword_tier = "shiny"
    elif solved or r["best_heat"] >= 60:
        sword_tier = "steel"
    else:
        sword_tier = "rusty"

    round_total_pts = round(pts + speed_pts + strike_bonus + streak_bonus, 1)
    r.update(
        reason=reason,
        solved=solved,
        elapsed=elapsed,
        points=pts,
        speed_bonus=speed_pts,
        strike_bonus=strike_bonus,
        streak_bonus=streak_bonus,
        streak_eval=streak_eval,
        streak_grade=streak_grade,
        streak_cue=streak_cue,
        best_tier=best_tier,
        sword_tier=sword_tier,
        life_lost=life_lost,
        golden_lost=golden_lost,
        new_record=new_record,
    )
    round_record = {
        "category": r["category"],
        "clue": r["clue"],
        "target": r["target"],
        "solved": solved,
        "attempts": r["attempts_used"],
        "best_heat": r["best_heat"],
        "best_tier": best_tier,
        "sword_tier": sword_tier,
        "elapsed": elapsed,
        "hints": len(r["hints"]),
        "staged_hints_used": r.get("staged_hints_used", 0),
        "hint_attempts_spent": r.get("hint_attempts_spent", 0),
        "paid_hints": r["paid_hints"],
        "points": pts,
        "speed_bonus": speed_pts,
        "strike_bonus": strike_bonus,
        "streak_bonus": streak_bonus,
        "streak_eval": streak_eval,
        "guess_words": [x["word"] for x in r["guesses"]],
        "guess_entries": [{"word": x["word"], "heat": int(x.get("heat", 0))} for x in r["guesses"]],
        "best_cos": round(best_cos, 4),
        "avg_cos": round(avg_cos, 4),
        "best_angle": round(best_angle, 2),
        "avg_angle": round(avg_angle, 2),
        "avg_dist": round(avg_dist, 4),
        "guess_count": len(r["guesses"]),
    }
    g["results"].append(round_record)
    _dg_day = _daily_guesses_day(g)
    if _dg_day:
        _record_daily_round_guesses(_dg_day, len(g["results"]) - 1, round_record.get("guess_entries") or [])
    g["last_round"] = {
        "round_idx": len(g["results"]) - 1,
        "word": r["target"],
        "solved": solved,
        "reason": reason,
        "points": round_total_pts,
        "best_heat": 100 if solved else r["best_heat"],
        "sword_tier": sword_tier,
        "eval": streak_eval or ("FORGED!" if solved else "QUENCHED"),
        "broke_streak": broke_streak,
        "life_lost": life_lost,
        "golden_lost": golden_lost,
        "lives_left": g.get("lives_left", 0),
        "golden_lives": g.get("golden_lives", 0),
    }

    if solved:
        trigger_fx("crit_strike", heat=100, intensity=bf_intensity, label=streak_eval or "PERFECT FORGE!")
    elif broke_streak:
        trigger_fx("stagger_quench", heat=r["best_heat"], intensity=2, label="STREAK BROKEN!")
    else:
        trigger_fx("quench", heat=r["best_heat"], intensity=1, label="QUENCHED")
    trigger_sfx(sfx_kind, 100 if solved else r["best_heat"], intensity=bf_intensity)

    game_is_over = (g["idx"] >= g["total_rounds"] - 1) if g["fixed_rounds"] else (g["lives_left"] <= 0 and g["golden_lives"] <= 0)

    if open_powerup:
        ss.phase = "powerup"
    elif is_fast_pace() and not game_is_over:
        g["idx"] += 1
        begin_round(keep_fx=True)
    else:
        # Always show Round Over on the final word/round of any mode (even when Fast Pace is ON)
        ss.phase = "result"


def choose_powerup(choice: str) -> None:
    if ss.phase != "powerup":
        return
    g = ss.game
    if choice == "heart":
        if g["lives_left"] < g["lives_max"]:
            g["lives_left"] += 1
        elif g["golden_lives"] < MAX_GOLDEN_LIVES:
            g["golden_lives"] += 1
        else:
            return
    elif choice == "hints":
        g["hints_left"] += POWERUP_BONUS_HINTS
    elif choice == "mult":
        g["bonus_mult"] = round(g["bonus_mult"] + POWERUP_BONUS_MULT, 2)
    else:
        return

    g["pending_powerup"] = False
    trigger_sfx("powerup_pick")
    g["idx"] += 1
    begin_round()


def submit_guess(raw: str, force_accept: bool = False, ignore_timer: bool = False) -> None:
    r, s = ss.round, ss.settings
    # Check secret admin access word (e.g. 'admin-nym') on ANY game mode -> grant admin & return to Main Menu!
    raw_trimmed = (raw or "").strip().lower()
    if raw_trimmed.startswith("admin-") and _matches_code(raw_trimmed, load_admin_codes()):
        is_sup = _matches_code(raw_trimmed, load_super_admin_codes())
        ss.player["admin_unlocked"] = True
        ss.player["admin_mode"] = True
        ss.player["admin_super"] = bool(is_sup)
        ss.player["admin_code_used"] = raw_trimmed
        save_player()
        reset_to_home()
        trigger_sfx("powerup_pick")
        tier_lbl = "HIGHER ADMIN (TIER II)" if is_sup else "ADMIN ACCESS"
        set_home_toast("admin", f"{tier_lbl} UNLOCKED ({raw_trimmed}) · OPEN SETTINGS OR ADM")
        return

    if str(raw or "").strip().upper().startswith("GIFT-MB-"):
        gifted_sid, gift_err = claim_skin_gift_code(raw, claimant_name=str(ss.player.get("name", "") or "PLAYER"))
        if gifted_sid:
            _grant_gifted_skin_to_self(gifted_sid, gifted_by="ADMIN", equip_now=True)
            trigger_sfx("powerup_pick")
            set_flash("info", "GIFT CLAIMED! MASTER BLACKSMITH SKIN UNLOCKED & EQUIPPED!")
            set_home_toast("admin", "GIFT CLAIMED! MASTER BLACKSMITH SKIN UNLOCKED!")
            return
        set_flash("warn", gift_err or "Invalid or already redeemed gift code.")
        trigger_sfx("invalid")
        return

    raw_word = normalize_phrase(raw)
    if not raw_word:
        return
    if not ignore_timer and _round_time_limit() > 0 and time_left() <= -1.2:
        finish_round("timeout")
        return

    ss.pending_correction = None
    word = raw_word
    autocorrected_from = None
    target = r["target"]

    # Always check exact/equivalent target answer FIRST so a correct answer can NEVER trigger autocorrect!
    if is_correct_answer(word, target):
        r["attempts_used"] += 1
        prev_heat = r["guesses"][-1]["heat"] if r["guesses"] else None
        r["best_heat"] = 100
        if not same_word(word, target):
            set_flash("auto", f"Accepted “{word.upper()}” for “{target.upper()}”!")
        r["guesses"].append({
            "word": target, "heat": 100, "delta": (100 - prev_heat) if prev_heat is not None else None,
            "tier": tier_index(100), "tip": "Perfectly forged!",
            "cos": 1.0, "angle": 0.0, "dist": 0.0, "dot": 1.0, "nu": 1.0, "nv": 1.0, "rank_t": 0, "relation": "exact",
        })
        finish_round("solved")
        return

    # Check if raw phrase already has a valid vector (or is a super-broad ontological/POS probe) before autocorrect
    vec_u, _, _ = phrase_vector(engine, word)
    is_onto_word = is_ontological_probe(word)
    if vec_u is None and not is_onto_word:
        fixed = autocorrect_phrase(word, engine, target=target)
        if fixed:
            if is_preview_corrections() and not force_accept:
                ss.corr_id += 1
                ss.pending_correction = {"id": ss.corr_id, "raw": raw_word, "suggested": fixed}
                trigger_sfx("hint")
                return
            autocorrected_from = word
            word = fixed
            vec_u, _, _ = phrase_vector(engine, word)

    if any(same_word(word, g["word"]) for g in r["guesses"]):
        set_flash("info", f"You already tried “{word}”. No attempt used.")
        ss.rej_id += 1
        ss.last_rejected = {"id": ss.rej_id, "word": raw_word}
        trigger_sfx("invalid")
        trigger_fx("invalid")
        return

    if is_correct_answer(word, target):
        if autocorrected_from:
            set_flash("auto", f"Auto-corrected “{autocorrected_from}” → “{target}”")
        elif not same_word(word, target):
            set_flash("auto", f"Accepted “{word.upper()}” for “{target.upper()}”!")
        r["attempts_used"] += 1
        prev_heat = r["guesses"][-1]["heat"] if r["guesses"] else None
        r["best_heat"] = 100
        r["guesses"].append({
            "word": target, "heat": 100, "delta": (100 - prev_heat) if prev_heat is not None else None,
            "tier": tier_index(100), "tip": "Perfectly forged!",
            "cos": 1.0, "angle": 0.0, "dist": 0.0, "dot": 1.0, "nu": 1.0, "nv": 1.0, "rank_t": 0, "relation": "exact",
        })
        finish_round("solved")
        return

    if (vec_u is None and not is_ontological_probe(word)) or len(word.replace(" ", "")) < 2:
        set_flash("warn", f"“{raw_word}” isn't in my word list. Try another word or phrase (no attempt used).")
        ss.rej_id += 1
        ss.last_rejected = {"id": ss.rej_id, "word": raw_word}
        trigger_sfx("invalid")
        trigger_fx("invalid")
        return

    if autocorrected_from:
        set_flash("auto", f"Auto-corrected “{autocorrected_from}” → “{word}”")

    g = score_guess(engine, ss.ctx, word)
    prev_heat = r["guesses"][-1]["heat"] if r["guesses"] else None
    g["delta"] = (g["heat"] - prev_heat) if prev_heat is not None else None
    r["attempts_used"] += 1
    r["best_heat"] = max(r["best_heat"], g["heat"])
    r["guesses"].append(g)

    sec_trig, att_trig = auto_hint_thresholds()
    if r["attempts_used"] >= s["attempts"]:
        finish_round("attempts")
    else:
        if not r["auto_hint_used"] and not ss.game.get("no_clues") and (r["attempts_used"] >= att_trig or time_left() <= sec_trig):
            grant_auto_hint(play_sfx=False)
        trigger_fx("strike", heat=g["heat"], intensity=2 if g["heat"] >= 68 else 1)
        trigger_sfx("guess", g["heat"])


def use_hint() -> None:
    r, g, s = ss.round, ss.game, ss.settings
    if ss.phase != "play" or not g or not r:
        return

    # 3-Stage Escalating Hint System for Daily Word & Quickplay One Word (costs 5 -> 9 -> 13 tries; leaves 3 tries out of 30!)
    if g.get("staged_hints"):
        next_stage = int(r.get("staged_hints_used", 0)) + 1
        meta = _one_word_stage_meta(next_stage)
        if not meta:
            return
        cost = int(meta["cost"])
        attempts_left = int(s["attempts"]) - int(r["attempts_used"])
        if attempts_left < cost + 1:
            set_flash("warn", f"Need at least {cost + 1} tries left to unlock Stage {next_stage} hint (costs {cost}).")
            trigger_sfx("invalid")
            return
        h = hint_library.get_staged_hint(
            next_stage,
            ss.ctx,
            [x["word"] for x in r["guesses"]],
            engine,
            stems_fn=word_stems,
            same_word_fn=same_word,
        )
        if not h:
            return
        r["hints"].append({
            "text": h["text"],
            "auto": False,
            "stage": h["stage"],
            "badge": h["badge"],
            "cost": cost,
        })
        r["staged_hints_used"] = next_stage
        r["attempts_used"] += cost
        r["hint_attempts_spent"] = int(r.get("hint_attempts_spent", 0)) + cost
        rem_after = max(0, int(s["attempts"]) - int(r["attempts_used"]))
        set_flash("auto", f"Unlocked Hint {h['stage']}/3 ({h['badge']}) · -{cost} tries ({rem_after} left)")
        trigger_sfx("hint")
        return

    if g.get("no_clues"):
        return
    max_round = MAX_EXTRA_HINTS_DAILY if g["fixed_rounds"] else MAX_EXTRA_HINTS_UNLIMITED
    if r["extra_hints_used"] >= max_round:
        return
    if g["hints_left"] <= 0:
        return
    text = next_unused_hint(ss.ctx, r, engine)
    if not text:
        return
    r["hints"].append({"text": text, "auto": False})
    r["extra_hints_used"] += 1
    g["hints_left"] = max(0, g["hints_left"] - 1)
    trigger_sfx("hint")


def finalize_game() -> None:
    g, s = ss.game, ss.settings
    res = g["results"]
    accuracy = sum(x["points"] for x in res)
    speed_bonus = sum(x["speed_bonus"] for x in res)
    strike_bonus = sum(x.get("strike_bonus", 0.0) for x in res)
    streak_bonus = sum(x.get("streak_bonus", 0.0) for x in res)
    total_time = sum(x["elapsed"] for x in res)
    solved_count = sum(1 for x in res if x["solved"])
    one_shots = sum(1 for x in res if x["solved"] and x.get("attempts") == 1)
    final = round(accuracy + speed_bonus + strike_bonus + streak_bonus, 1)

    g_mode = g.get("mode", "daily" if g["fixed_rounds"] else "unlimited")
    day = today()
    entry_id = f"{time.time_ns()}"
    best_tier_name = STREAK_TIERS[g["best_streak_tier"]][1]
    diff_id = g.get("difficulty", "normal")
    dw_att_used = int(res[0].get("attempts", 0)) if (g_mode == "daily_word" and res) else 0
    if g_mode == "daily_word":
        settings_str = f"{s['time']}s / {s['attempts']} att · att:{dw_att_used}/{s['attempts']}"
    elif g["fixed_rounds"]:
        settings_str = f"{s['time']}s / {s['attempts']} att"
    else:
        settings_str = f"{diff_id} · {s['time']}s / {g['lives_max']}L / {s['attempts']}A"

    pstats = ensure_stats(ss.player)
    if len(res) > 0:
        pstats["games_played"] += 1
        pstats["rounds_played"] += len(res)
        pstats["words_forged"] += solved_count
        pstats["one_shots"] += one_shots
        if g_mode == "daily":
            pstats["best_daily"] = max(float(pstats.get("best_daily", 0.0)), final)
        elif g_mode == "unlimited":
            pstats["best_unlimited"] = max(float(pstats.get("best_unlimited", 0.0)), final)

    board_mode = "daily" if g_mode == "daily" else ("daily_word" if g_mode == "daily_word" else ("free" if g_mode == "unlimited" else g_mode))
    scores_snap = load_scores()
    has_identity = bool(ss.auth.get("ready") and str(ss.player.get("name", "") or "").strip())
    is_lb_mode = (len(res) > 0 and g_mode in ("daily", "daily_word", "unlimited"))
    lb_submitted = False
    g["pending_lb_entry"] = None
    if is_lb_mode:
        lb_display_name = _public_smith_name(ss.player.get("name", "") or g.get("name", ""))
        new_entry = {
            "id": entry_id,
            "name": lb_display_name,
            "score": final,
            "time": round(total_time, 1),
            "rounds": len(res),
            "solved": solved_count,
            "attempts": int(res[0].get("attempts", 0)) if g_mode == "daily_word" and res else 0,
            "best_streak": g["best_streak"],
            "best_streak_tier": best_tier_name,
            "date": day,
            "day": day,
            "mode": board_mode,
            "difficulty": diff_id if g_mode == "unlimited" else g_mode,
            "settings": settings_str,
        }
        # Always record every smith's entry immediately (appearing as "SMITH" if unnamed)
        save_score(new_entry, async_cloud=True)
        scores_snap = [d for d in scores_snap if str(d.get("id", "") or "") != entry_id] + [new_entry]
        lb_submitted = True
        if not has_identity:
            # Keep reference so if they add a nickname / log in on Run Over, we rename this exact row in-place!
            g["pending_lb_entry"] = new_entry
    rank = rank_for(final, total_time, board_mode, day, scores_cache=scores_snap) if board_mode in ("daily", "daily_word", "free") else 1

    if g_mode == "daily":
        ss.player["daily"] = {"date": day, "score": final, "solved": solved_count}
        ss.player["daily_forged_last"] = solved_count
        if solved_count >= DAILY_ROUNDS:
            ss.player["daily_perfect_total"] = int(ss.player.get("daily_perfect_total", 0) or 0) + 1
        _update_daily_streak_on_finish(ss.player, "daily", day, solved_count)
    elif g_mode == "daily_word":
        att_used = int(res[0].get("attempts", 0)) if res else 0
        ss.player["daily_word"] = {
            "date": day,
            "score": final,
            "solved": bool(solved_count >= 1),
            "attempts": att_used,
            "word": res[0]["target"] if res else "",
        }
        _update_daily_streak_on_finish(ss.player, "daily_word", day, solved_count)
    elif g_mode == "archive" and g.get("archive_date"):
        arch = ss.player.setdefault("archive_done", {})
        ad = g["archive_date"]
        arch[ad] = max(float(arch.get(ad, 0.0)), final)
    elif g_mode == "pack" and g.get("pack_id"):
        pks = ss.player.setdefault("packs_done", {})
        pid = g["pack_id"]
        pks[pid] = max(float(pks.get(pid, 0.0)), final)
    elif g_mode == "pack_unlimited" and g.get("pack_id"):
        pks_u = ss.player.setdefault("packs_unl_done", {})
        pid = g["pack_id"]
        pks_u[pid] = max(float(pks_u.get(pid, 0.0)), final)
    if g_mode in ("daily", "daily_word"):
        claimed_g = ss.player.get("gacha_daily_claimed")
        if not isinstance(claimed_g, dict):
            claimed_g = {}
        if claimed_g.get(g_mode) != day:
            claimed_g[g_mode] = day
            ss.player["gacha_daily_claimed"] = claimed_g
            lbl_d = "DAILY WORD COMPLETE!" if g_mode == "daily_word" else "DAILY FORGE COMPLETE!"
            ss.player["gacha_spins"] = int(ss.player.get("gacha_spins", 0) or 0) + 1
            ss.gacha_reason = lbl_d
            ss.gacha_last_roll = None
            ss.gacha_open = False
            ss.gacha_notify_id = int(ss.get("gacha_notify_id", 0) or 0) + 1
            ss.gacha_notify = {
                "id": ss.gacha_notify_id,
                "reason": lbl_d,
                "spins": int(ss.player.get("gacha_spins", 0) or 0),
            }
    save_player(async_cloud=True)

    rec = record_longest_streak(ss.player, scores_cache=scores_snap)
    total_guesses = sum(int(x.get("guess_count", x.get("attempts", 0))) for x in res)
    avg_cos_run = float(np.mean([x.get("best_cos", 0.0) for x in res])) if res else 0.0
    avg_ang_run = float(np.mean([x.get("avg_angle", 90.0) for x in res])) if res else 90.0
    avg_dist_run = float(np.mean([x.get("avg_dist", math.sqrt(2.0)) for x in res])) if res else math.sqrt(2.0)
    tot_r = g["total_rounds"] if g["fixed_rounds"] else len(res)

    g["final"] = {
        "accuracy": accuracy,
        "bonus": speed_bonus,
        "strike_bonus": strike_bonus,
        "streak_bonus": streak_bonus,
        "final": final,
        "time": total_time,
        "rank": rank,
        "solved_count": solved_count,
        "rounds_played": len(res),
        "best_streak": g["best_streak"],
        "best_streak_tier_name": best_tier_name,
        "all_time_streak": rec["streak"],
        "all_time_streak_tier": rec["tier"],
        "new_record": g["broke_record_in_run"],
        "max_accuracy": tot_r * 100,
        "max_bonus": 0 if g.get("untimed") else tot_r * TIME_BONUS_PER_ROUND,
        "entry_id": entry_id,
        "lb_submitted": lb_submitted,
        "can_claim_lb": bool(is_lb_mode and not has_identity),
        "board_mode": board_mode,
        "total_guesses": total_guesses,
        "avg_cos": round(avg_cos_run, 3),
        "avg_angle": round(avg_ang_run, 1),
        "avg_dist": round(avg_dist_run, 3),
    }


def end_and_restart_unlimited() -> None:
    g = ss.game
    player_name = g["name"] if g else ss.player.get("name", "PLAYER")
    diff = g.get("difficulty", "normal") if g else "normal"
    pid = g.get("pack_id", "") if g else ""
    target_mode = "pack_unlimited" if pid else "unlimited"
    if g and g.get("mode") in ("unlimited", "pack_unlimited") and g.get("results") and ss.phase != "final":
        finalize_game()
    start_game(target_mode, name=player_name, force_skip_intro=True, pack_id=pid, difficulty=diff)


def end_unlimited_to_results() -> None:
    g = ss.game
    if g and g.get("mode") in ("unlimited", "pack_unlimited") and g.get("results"):
        finalize_game()
        ss.phase = "final"
    else:
        reset_to_home()


def next_round() -> None:
    if ss.phase != "result":
        return
    g = ss.game
    if g["fixed_rounds"]:
        if g["idx"] >= g["total_rounds"] - 1:
            finalize_game()
            ss.phase = "final"
        else:
            g["idx"] += 1
            begin_round()
    else:
        if g["lives_left"] <= 0 and g["golden_lives"] <= 0:
            finalize_game()
            ss.phase = "final"
        else:
            g["idx"] += 1
            begin_round()


# ===========================================================================
# Events from the component
# ===========================================================================

# ===========================================================================
# Public Launch Guardrails: Nickname Moderation, Rate Limiting & Guest Signing
# ===========================================================================
_LEET_MAP = str.maketrans({
    "0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
    "7": "t", "8": "b", "@": "a", "$": "s", "!": "i",
})
_BLOCKED_NAME_SUBSTRS = (
    "nigger", "nigga", "n1gg", "faggot", "fag", "kike", "chink", "spic", "wetback",
    "tranny", "retard", "cunt", "whore", "slut", "bitch", "fuck", "fuk", "shit",
    "cock", "dick", "pussy", "penis", "vagina", "boob", "porn", "hentai", "rape",
    "nazi", "hitler", "kkk", "isis", "jihad", "killurself", "kys", "suicide",
    "putangina", "puta", "gago", "tanga", "ulol", "bobo", "tarantado", "kupal",
    "kantot", "iyot", "jakol", "tite", "pepe", "puke", "pakyu",
)
_BLOCKED_NAME_EXACT = {
    "ass", "asshole", "bastard", "damn", "hell", "sex", "sexy", "cum", "jizz",
    "twat", "wank", "prick", "tit", "tits", "milf", "bdsm",
}
_RESERVED_STAFF_NAMES = {
    "admin", "administrator", "mod", "moderator", "dev", "developer",
    "owner", "staff", "system", "official", "anvillion", "anvillionio", "forguess", "forguessio",
    "support", "gm", "gamemaster", "root", "superuser",
}


def _norm_mod_text(text: str) -> str:
    s = str(text or "").lower().translate(_LEET_MAP)
    s = re.sub(r"[^a-z0-9]", "", s)
    # Collapse 3+ repeated letters (e.g. fuuuuck -> fuuck, shiit -> shit)
    return re.sub(r"(.)\1{2,}", r"\1\1", s)


def validate_public_nickname(raw: str, allow_reserved: bool = False) -> tuple:
    """
    Validate & clean a user-supplied nickname for public leaderboards & MoltenTrials.
    Returns (clean_name: str, error_msg: str).
    """
    cleaned = "".join(ch for ch in str(raw or "") if ch.isprintable() and ch not in "\r\n\t<>`")
    cleaned = " ".join(cleaned.strip().split())[:20]
    if not cleaned:
        return "", "Please enter a nickname."
    if len(cleaned) < 2:
        return "", "Nickname must be at least 2 characters."
    folded = _norm_mod_text(cleaned)
    folded_single = re.sub(r"(.)\1+", r"\1", folded)
    if not folded:
        return "", "Nickname must include letters or numbers."
    if not allow_reserved:
        if folded in _RESERVED_STAFF_NAMES or any(
            folded.startswith(r) and len(folded) <= len(r) + 2 for r in ("admin", "moderator", "anvillion", "forguess", "official")
        ):
            return "", "That nickname is reserved. Please choose another."
    if folded in _BLOCKED_NAME_EXACT or folded_single in _BLOCKED_NAME_EXACT:
        return "", "Please choose a family-friendly nickname."
    for bad in _BLOCKED_NAME_SUBSTRS:
        if bad in folded or bad in folded_single:
            return "", "Please choose a family-friendly nickname."
    return cleaned, ""


def sanitize_public_nickname(raw: str, fallback: str = "SMITH", allow_reserved: bool = False) -> str:
    clean, err = validate_public_nickname(raw, allow_reserved=allow_reserved)
    return clean if (clean and not err) else fallback


def _check_rate_limit(bucket: str, max_hits: int, window_sec: float, min_gap_sec: float = 0.0) -> tuple:
    """
    Serverless-safe per-session rate limiter stored inside the HMAC-encrypted session token.
    Returns (allowed: bool, retry_after_sec: int).
    """
    if is_admin_active():
        return True, 0
    now = time.time()
    rl = ss.get("rl_buckets")
    if not isinstance(rl, dict):
        rl = {}
    hits = [float(t) for t in (rl.get(bucket) or []) if (now - float(t)) < window_sec]
    if min_gap_sec > 0.0 and hits and (now - hits[-1]) < min_gap_sec:
        wait_s = max(1, int(math.ceil(min_gap_sec - (now - hits[-1]))))
        rl[bucket] = hits[-max_hits:]
        ss.rl_buckets = rl
        return False, wait_s
    if len(hits) >= max_hits:
        wait_s = max(1, int(math.ceil(window_sec - (now - hits[0]))))
        rl[bucket] = hits[-max_hits:]
        ss.rl_buckets = rl
        return False, wait_s
    hits.append(now)
    rl[bucket] = hits[-max_hits:]
    ss.rl_buckets = rl
    return True, 0


def _guest_blob_sig(blob: dict) -> str:
    """Compute server HMAC tag over integrity-sensitive guest fields so edited localStorage cannot spoof skins/streaks."""
    if not isinstance(blob, dict):
        return ""
    st = blob.get("stats") if isinstance(blob.get("stats"), dict) else {}
    gs = blob.get("gacha_skins") if isinstance(blob.get("gacha_skins"), list) else []
    canon = {
        "ds": int(blob.get("daily_streak", 0) or 0),
        "bds": int(blob.get("best_daily_streak", 0) or 0),
        "dld": str(blob.get("daily_last_date", "") or ""),
        "bu": int(round(float(st.get("best_unlimited", 0.0) or 0.0))),
        "gp": int(st.get("games_played", 0) or 0),
        "wf": int(st.get("words_forged", 0) or 0),
        "sp": int(blob.get("gacha_spins", 0) or 0),
        "sk": sorted(str(x).strip().lower() for x in gs if isinstance(x, str)),
        "mpw": int(blob.get("mp_win_streak", 0) or 0),
    }
    raw = json.dumps(canon, sort_keys=True, separators=(",", ":")).encode("utf-8")
    key = hashlib.sha256(b"fg-guest-sig-v1:" + _session_secret_bytes()).digest()
    return hmac.new(key, raw, hashlib.sha256).hexdigest()[:20]


def _verify_guest_blob_sig(blob: dict) -> bool:
    if not isinstance(blob, dict):
        return False
    given = str(blob.get("_sig", "") or "").strip()
    if not given:
        return False
    expected = _guest_blob_sig(blob)
    return hmac.compare_digest(given, expected)


def _signed_player_blob(player: dict) -> dict:
    """Return a shallow copy of player blob stamped with `_sig` for tamper-evident localStorage persistence."""
    out = dict(player) if isinstance(player, dict) else {}
    out["_sig"] = _guest_blob_sig(out)
    return out

ALLOWED_PROFILE_KEYS = {
    "name", "cfg", "cfg_ver", "daily", "daily_word", "daily_streak", "best_daily_streak", "daily_last_date",
    "daily_forged_last", "daily_perfect_total",
    "archive_done", "packs_done", "packs_unl_done", "stats",
    "longest_streak", "longest_streak_tier", "longest_streak_holder",
    "fast_pace", "low_power", "blur_bg", "colorblind", "simple_buttons", "button_style_chosen", "compact_home", "font_size", "preview_corrections",
    "clear_rejected", "skip_unl_intro", "show_math", "seen_ui_tour", "seen_features", "skip_feature_tips", "lobby_alerts",
    "trials_sprite", "smith_skin", "recent_words",
    "gacha_skins", "gacha_spins", "gacha_pity", "gacha_daily_claimed",
    "gifted_skins",
    "mp_win_streak", "mp_last_match_key",
    "admin_mode", "admin_unlocked", "admin_super", "admin_code_used",
}
IMPORTABLE_PROFILE_KEYS = ALLOWED_PROFILE_KEYS - {"admin_mode", "admin_unlocked", "admin_super", "admin_code_used", "gifted_skins"}


def apply_profile_blob(blob: dict, fallback_name: str = "", trust_privileged: bool = False) -> None:
    """
    Replace current session profile cleanly with a user-owned blob.
    Untrusted browser/guest payloads (`trust_privileged=False`) strictly strip admin & gifted_skins
    and sanitize numeric/skin counters to prevent localStorage privilege escalation.
    """
    ss.player = {}
    allowed_keys = ALLOWED_PROFILE_KEYS if trust_privileged else IMPORTABLE_PROFILE_KEYS
    if isinstance(blob, dict):
        for k in allowed_keys:
            if k in blob:
                ss.player[k] = blob[k]
    if not trust_privileged:
        sig_valid = _verify_guest_blob_sig(blob) if isinstance(blob, dict) else False
        # Clamp untrusted guest counters & validate skin IDs; if localStorage was tampered with (invalid _sig),
        # prevent milestone skin/streak spoofing while preserving legitimate signed returning guests!
        max_spins = 25 if sig_valid else 3
        max_streak = 3650 if sig_valid else (NORMAL_SKIN_STREAK_REQ - 1)
        if "gacha_spins" in ss.player:
            try:
                ss.player["gacha_spins"] = max(0, min(max_spins, int(ss.player["gacha_spins"] or 0)))
            except Exception:
                ss.player["gacha_spins"] = 0
        if "gacha_pity" in ss.player:
            try:
                ss.player["gacha_pity"] = max(0, min(30, int(ss.player["gacha_pity"] or 0)))
            except Exception:
                ss.player["gacha_pity"] = 0
        if "gacha_skins" in ss.player:
            raw_gs = ss.player.get("gacha_skins")
            if isinstance(raw_gs, list) and (sig_valid or not (isinstance(blob, dict) and blob.get("_sig"))):
                ss.player["gacha_skins"] = [
                    str(x).strip().lower()
                    for x in raw_gs
                    if isinstance(x, str) and str(x).strip().lower() in trials_store.GACHA_SPRITE_IDS
                ]
            else:
                ss.player["gacha_skins"] = []
        for sk_int in ("daily_streak", "best_daily_streak", "mp_win_streak"):
            if sk_int in ss.player:
                try:
                    lim = 20 if (sk_int == "mp_win_streak" and not sig_valid) else max_streak
                    ss.player[sk_int] = max(0, min(lim, int(ss.player[sk_int] or 0)))
                except Exception:
                    ss.player[sk_int] = 0
        if not sig_valid and isinstance(ss.player.get("stats"), dict):
            try:
                bu = float(ss.player["stats"].get("best_unlimited", 0.0) or 0.0)
                if bu >= float(NORMAL_SKIN_RUSH_REQ) and bool(isinstance(blob, dict) and blob.get("_sig")):
                    ss.player["stats"]["best_unlimited"] = min(bu, float(NORMAL_SKIN_RUSH_REQ - 1))
            except Exception:
                pass
    if ss.player.get("name"):
        ss.player["name"] = sanitize_public_nickname(ss.player["name"], fallback=(fallback_name or "SMITH"), allow_reserved=trust_privileged)
    elif fallback_name:
        ss.player["name"] = sanitize_public_nickname(fallback_name, fallback="SMITH", allow_reserved=trust_privileged)
    if ss.player.get("trials_sprite"):
        ss.trials_sprite = trials_store.sanitize_sprite(
            ss.player.get("trials_sprite"), ss.player, is_admin=is_admin_active()
        )
    cfg = ss.player.get("cfg", {}) if isinstance(ss.player.get("cfg"), dict) else {}
    ss.cfg = {
        "time": int(min(120, max(10, cfg.get("time", DEFAULT_CFG["time"])))),
        "attempts": ATTEMPTS_FIXED,
        "lives": int(min(10, max(1, cfg.get("lives", DEFAULT_CFG["lives"])))),
        "hints": int(min(20, max(0, cfg.get("hints", DEFAULT_CFG["hints"])))),
    }
    ss.show_math = bool(ss.player.get("show_math", ss.get("show_math", False)))
    ensure_stats(ss.player)


def _submit_pending_lb_entry_if_any() -> bool:
    """If the user just finished a game anonymously and now saved a nickname or logged in, post their score!"""
    g = ss.game
    if not isinstance(g, dict):
        return False
    pending = g.get("pending_lb_entry")
    fin = g.get("final")
    pname = str(ss.player.get("name", "") or "").strip()[:20]
    if not isinstance(pending, dict) or not pname:
        return False
    entry = dict(pending)
    entry["name"] = pname
    save_score(entry, async_cloud=True)
    g["pending_lb_entry"] = None
    g["name"] = pname
    if isinstance(fin, dict):
        fin["lb_submitted"] = True
        fin["can_claim_lb"] = False
        bm = str(entry.get("mode", "") or "")
        if bm in ("daily", "daily_word", "free"):
            fin["rank"] = rank_for(float(entry.get("score", 0.0)), float(entry.get("time", 0.0)), bm, str(entry.get("day", today())))
    return True


def hydrate_browser_session(ev: dict) -> None:
    """Restore ONLY this browser's saved Guest or Account session (zero cross-device leakage!)."""
    if ss.profile_synced:
        return
    ss.profile_synced = True
    auth_sess = ev.get("auth_session")
    guest_blob = ev.get("guest_profile")

    # 1) Try restoring an authenticated Supabase account session via refresh token
    if isinstance(auth_sess, dict) and auth_sess.get("refresh_token") and auth_store.is_auth_enabled():
        ref = auth_store.refresh_session(str(auth_sess.get("refresh_token", "")))
        if ref.get("ok"):
            cloud_blob = auth_store.load_cloud_profile(ref["user_id"], ref["access_token"])
            apply_profile_blob(cloud_blob, fallback_name=ref.get("nickname", "SMITH"), trust_privileged=True)
            if isinstance(ev.get("recent_words"), list) and ev.get("recent_words"):
                _m_rw, _s_rw = [], set()
                for _w in list(ss.player.get("recent_words") or []) + list(ev.get("recent_words") or []):
                    _nw = normalize_phrase(str(_w or ""))
                    if _nw and _nw not in _s_rw:
                        _s_rw.add(_nw)
                        _m_rw.append(_nw)
                ss.player["recent_words"] = _m_rw[-RECENT_WORDS_MAX:]
            ss.auth = {
                "ready": True,
                "mode": "account",
                "user_id": ref["user_id"],
                "email": ref["email"],
                "access_token": ref["access_token"],
                "refresh_token": ref["refresh_token"],
            }
            ss.auth_rev += 1
            ss.player_rev += 1
            return

    # 2) Otherwise restore this browser's Guest session if they already entered a nickname (never trusts admin/gifted flags!)
    if isinstance(guest_blob, dict) and str(guest_blob.get("name", "")).strip():
        apply_profile_blob(guest_blob, trust_privileged=False)
        if isinstance(ev.get("recent_words"), list) and ev.get("recent_words"):
            _m_rw, _s_rw = [], set()
            for _w in list(ss.player.get("recent_words") or []) + list(ev.get("recent_words") or []):
                _nw = normalize_phrase(str(_w or ""))
                if _nw and _nw not in _s_rw:
                    _s_rw.add(_nw)
                    _m_rw.append(_nw)
            ss.player["recent_words"] = _m_rw[-RECENT_WORDS_MAX:]
        ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
        ss.auth_cleared = False
        ss.player_rev += 1
        return

    # 3) Unnamed visitor -> still restore browser anti-repeat recent_words so reloads never reset rotation!
    ss.auth = {"ready": False, "mode": "", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
    raw_rw = ev.get("recent_words") if isinstance(ev.get("recent_words"), list) else (
        guest_blob.get("recent_words") if isinstance(guest_blob, dict) and isinstance(guest_blob.get("recent_words"), list) else []
    )
    if raw_rw:
        _m_rw, _s_rw = [], set()
        for _w in list(raw_rw)[-RECENT_WORDS_MAX:] + list(ss.player.get("recent_words") or []):
            _nw = normalize_phrase(str(_w or ""))
            if _nw and _nw not in _s_rw:
                _s_rw.add(_nw)
                _m_rw.append(_nw)
        ss.player["recent_words"] = _m_rw[-RECENT_WORDS_MAX:]




def get_trials_player_id() -> str:
    """Stable per-user or per-browser player_id for MoltenTrials rooms."""
    uid = str(ss.auth.get("user_id", "") or "").strip()
    if ss.auth.get("mode") == "account" and uid:
        return f"u_{uid[:24]}"
    if not ss.trials_client_id:
        ss.trials_client_id = f"g_{uuid.uuid4().hex[:14]}"
    return ss.trials_client_id


def set_trials_feedback(kind: str, text: str) -> None:
    ss.trials_fb_id += 1
    ss.trials_feedback = {"id": ss.trials_fb_id, "kind": kind, "text": text}


# ===========================================================================
# FORGE VAULT SLOTS GACHA ENGINE (5x MP Win Streak · Daily Finish · Admin)
# ===========================================================================
GACHA_TIER_WEIGHTS = {"S": 70, "SS": 24, "SSS": 6}


def _player_gacha_owned() -> list:
    raw = ss.player.get("gacha_skins")
    if not isinstance(raw, list):
        return []
    out = []
    for x in raw:
        sx = str(x or "").strip().lower()
        if sx in trials_store.GACHA_SPRITE_IDS and sx not in out:
            out.append(sx)
    return out


def award_gacha_spin(reason: str = "FORGE VAULT SPIN!", auto_open: bool = True) -> None:
    ss.player["gacha_spins"] = int(ss.player.get("gacha_spins", 0) or 0) + 1
    ss.gacha_reason = str(reason or "FORGE VAULT SPIN!")[:80]
    ss.gacha_last_roll = None
    if auto_open:
        ss.gacha_open = True
    save_player()


def resolve_gacha_spin() -> dict | None:
    """Authoritative 3-reel classic Slots Gacha spin. Match all 3 of the same skin to unlock it!"""
    spins = int(ss.player.get("gacha_spins", 0) or 0)
    if spins <= 0:
        return None
    ss.player["gacha_spins"] = spins - 1

    pool = list(trials_store.GACHA_SPRITES)
    ids = [s["id"] for s in pool]
    owned = _player_gacha_owned()
    owned_set = set(owned)
    unowned = [s for s in pool if s["id"] not in owned_set]
    pity = int(ss.player.get("gacha_pity", 0) or 0)

    # Rare Mythic Vault odds: 5% base, +1% per miss after 2 misses (cap 25%), hard pity at spin 30
    win_prob = 1.0 if pity >= 29 else min(0.25, 0.05 + max(0, pity - 2) * 0.01)
    is_jackpot = random.random() < win_prob

    if is_jackpot:
        cand_pool = unowned if (unowned and random.random() < 0.85) else pool
        weights = [GACHA_TIER_WEIGHTS.get(str(s.get("tier", "S")), 20) for s in cand_pool]
        chosen = random.choices(cand_pool, weights=weights, k=1)[0]
        win_id = chosen["id"]
        reels = [win_id, win_id, win_id]
        ss.player["gacha_pity"] = 0
        if win_id not in owned_set:
            owned.append(win_id)
            ss.player["gacha_skins"] = owned
            outcome = "unlock"
        else:
            ss.player["gacha_spins"] = int(ss.player.get("gacha_spins", 0) or 0) + 1
            outcome = "duplicate_refund"
    else:
        ss.player["gacha_pity"] = pity + 1
        win_id = ""
        if random.random() < 0.35:
            first = random.choice(ids)
            other = random.choice([x for x in ids if x != first])
            reels = [first, first, other]
            outcome = "near_miss"
        else:
            r0 = random.choice(ids)
            r1 = random.choice([x for x in ids if x != r0])
            r2 = random.choice(ids)
            reels = [r0, r1, r2]
            outcome = "miss"

    ss.gacha_roll_id = int(ss.get("gacha_roll_id", 0) or 0) + 1
    roll = {
        "id": ss.gacha_roll_id,
        "reels": reels,
        "won": bool(is_jackpot),
        "skin_id": win_id,
        "outcome": outcome,
        "ts": int(time.time() * 1000),
    }
    ss.gacha_last_roll = roll
    save_player(async_cloud=True)
    return roll


def _build_gacha_state() -> dict:
    owned = [s["id"] for s in trials_store.GACHA_SPRITES] if is_admin_active() else _player_gacha_owned()
    claimed_map = ss.player.get("gacha_daily_claimed")
    day_now = today()
    claimed_today = [k for k, v in claimed_map.items() if v == day_now] if isinstance(claimed_map, dict) else []
    return {
        "open": bool(ss.get("gacha_open", False)),
        "spins": int(ss.player.get("gacha_spins", 0) or 0),
        "reason": str(ss.get("gacha_reason", "") or ""),
        "owned": owned,
        "pity": int(ss.player.get("gacha_pity", 0) or 0),
        "mp_win_streak": int(ss.player.get("mp_win_streak", 0) or 0),
        "daily_claimed_today": claimed_today,
        "last_roll": ss.get("gacha_last_roll"),
        "notify": ss.get("gacha_notify"),
        "catalog": list(trials_store.GACHA_SPRITES),
    }



_COMBAT_PLAYER_FIELDS_FALLBACK = (
    "alive",
    "lives_left",
    "lives_max",
    "golden_lives",
    "temper",
    "passes",
    "exacts",
    "explosions",
    "last_guess",
)


def _ensure_trials_store_combat_helpers() -> None:
    """Reload trials_store once if Streamlit Cloud cached a pre-v15.54 module in sys.modules."""
    if hasattr(trials_store, "overlay_player_combat_state") and hasattr(trials_store, "build_player_combat_state"):
        return
    try:
        importlib.reload(trials_store)
    except Exception:
        pass


def _safe_build_player_combat_state(players: list) -> dict:
    _ensure_trials_store_combat_helpers()
    fn = getattr(trials_store, "build_player_combat_state", None)
    if callable(fn):
        return fn(players)
    out = {}
    for pl in (players or []):
        if not isinstance(pl, dict):
            continue
        pid = str(pl.get("player_id", "") or "").strip()
        if not pid:
            continue
        out[pid] = {
            "alive": bool(pl.get("alive", True)),
            "lives_left": int(pl.get("lives_left", 0) or 0),
            "lives_max": int(pl.get("lives_max", 3) or 3),
            "golden_lives": int(pl.get("golden_lives", 0) or 0),
            "temper": round(float(pl.get("temper", 0.0) or 0.0), 1),
            "passes": int(pl.get("passes", 0) or 0),
            "exacts": int(pl.get("exacts", 0) or 0),
            "explosions": int(pl.get("explosions", 0) or 0),
            "last_guess": dict(pl.get("last_guess") or {}) if isinstance(pl.get("last_guess"), dict) else {},
        }
    return out


def _safe_overlay_player_combat_state(room: dict | None, players: list | None) -> list:
    _ensure_trials_store_combat_helpers()
    fn = getattr(trials_store, "overlay_player_combat_state", None)
    if callable(fn):
        return fn(room, players)
    plist = [dict(p) for p in (players or []) if isinstance(p, dict)]
    if not isinstance(room, dict) or room.get("status") not in ("playing", "finished"):
        return plist
    gs = room.get("game_state")
    if not isinstance(gs, dict):
        return plist
    p_state = gs.get("p_state")
    if not isinstance(p_state, dict) or not p_state:
        return plist
    for pl in plist:
        pid = str(pl.get("player_id", "") or "").strip()
        st_row = p_state.get(pid)
        if not isinstance(st_row, dict):
            continue
        for k in _COMBAT_PLAYER_FIELDS_FALLBACK:
            if k in st_row:
                pl[k] = dict(st_row[k]) if isinstance(st_row[k], dict) else st_row[k]
    return plist


def _apply_trials_snapshot(snap: dict | None, sync_phase: bool = True) -> None:
    if not snap or not isinstance(snap, dict):
        ss.trials_code = ""
        ss.trials_room = None
        ss.trials_players = []
        return
    room = snap.get("room")
    players = _safe_overlay_player_combat_state(room, snap.get("players") or [])
    ss.trials_code = str(room.get("code", "") or "") if isinstance(room, dict) else ""
    ss.trials_room = room
    ss.trials_players = players
    if sync_phase and isinstance(room, dict) and ss.phase in ("trials_hub", "trials_lobby", "trials_play"):
        st_r = str(room.get("status", "waiting") or "waiting")
        if st_r in ("playing", "finished"):
            ss.phase = "trials_play"
        else:
            ss.phase = "trials_lobby"
        if st_r == "finished":
            gs_f = room.get("game_state") if isinstance(room.get("game_state"), dict) else {}
            m_id = int(gs_f.get("match_id", 0) or 0)
            m_key = f"{ss.trials_code}:{m_id}"
            my_pid = get_trials_player_id()
            in_match = any(p.get("player_id") == my_pid for p in players)
            if m_id > 0 and in_match and str(ss.player.get("mp_last_match_key", "") or "") != m_key:
                ss.player["mp_last_match_key"] = m_key
                if str(gs_f.get("winner_id", "") or "") == my_pid:
                    new_ws = int(ss.player.get("mp_win_streak", 0) or 0) + 1
                    ss.player["mp_win_streak"] = new_ws
                    if new_ws > 0 and (new_ws % 5 == 0):
                        award_gacha_spin(f"5x MULTIPLAYER WIN STREAK! ({new_ws} WINS)", auto_open=True)
                    else:
                        save_player()
                else:
                    ss.player["mp_win_streak"] = 0
                    save_player()


# ===========================================================================
# MOLTENTRIALS CHUNK 4: ACTIVE TRIAL ARENA GAMEPLAY ENGINE
# ===========================================================================
TRIALS_MAX_PASSES_PER_WORD = 3
TRIALS_MAX_PUNISHMENTS_PER_CATEGORY = 2
TRIALS_FREE_HINT_HEAT_GT = 85
TRIALS_FREE_HINT_85_COUNT = 7
TRIALS_SUDDEN_DEATH_EXCHANGES = 5
TRIALS_SIBLING_DECAY = 12
TRIALS_BELLOWS_TEMPER_COST = 25.0
TRIALS_BELLOWS_TIME_COST = 2.0
TRIALS_MAX_BELLOWS = 2
TRIALS_AFK_FORFEIT_STRIKES = 2
TRIALS_OBSERVER_TIMEOUT_GRACE_MS = 2100
TRIALS_BOT_STALL_MS = 5200


def _trials_pass_heat(level: int, difficulty: str = "easy", word_passes: int = 0) -> int:
    lvl = int(level or 1)
    diff = str(difficulty or "normal").lower()
    if diff == "easy":
        base = {1: 46, 2: 42, 3: 38}.get(lvl, 42)
        cap = 64
    elif diff == "hard":
        base = {1: 58, 2: 54, 3: 50}.get(lvl, 54)
        cap = 74
    else:
        base = {1: 52, 2: 48, 3: 44}.get(lvl, 48)
        cap = 68
    return int(min(cap, base + int(word_passes) * 4))


_TRIALS_FILLER_WORDS = {
    "in", "of", "the", "a", "an", "on", "at", "to", "for", "by", "from",
    "with", "and", "or", "is", "are", "was", "were", "near", "into", "over", "under",
}
_TRIALS_DEMONYM_ROOTS = {
    "indian": "india", "indians": "india",
    "asian": "asia", "asians": "asia",
    "african": "africa", "africans": "africa",
    "american": "america", "americans": "america",
    "australian": "australia", "australians": "australia",
    "european": "europe", "europeans": "europe",
    "russian": "russia", "russians": "russia",
    "canadian": "canada", "canadians": "canada",
    "italian": "italy", "italians": "italy",
    "brazilian": "brazil", "brazilians": "brazil",
    "mexican": "mexico", "mexicans": "mexico",
    "egyptian": "egypt", "egyptians": "egypt",
    "peruvian": "peru", "korean": "korea", "koreans": "korea",
    "chinese": "china", "japanese": "japan", "vietnamese": "vietnam", "portuguese": "portugal",
    "french": "france", "greek": "greece", "greeks": "greece",
    "german": "germany", "germans": "germany", "dutch": "netherlands", "swiss": "switzerland",
    "spanish": "spain", "british": "britain", "english": "england",
    "irish": "ireland", "scottish": "scotland", "polish": "poland",
    "swedish": "sweden", "turkish": "turkey", "finnish": "finland",
    "danish": "denmark", "norwegian": "norway", "arabian": "arab", "arabic": "arab",
    "persian": "persia", "roman": "rome", "romans": "rome", "venetian": "venice", "parisian": "paris",
    "oceanic": "ocean", "tropical": "tropic", "tropics": "tropic", "volcanic": "volcano",
    "metallic": "metal", "wooden": "wood", "golden": "gold", "silken": "silk", "woolen": "wool",
    "fiery": "fire", "icy": "ice", "snowy": "snow", "rainy": "rain", "windy": "wind",
    "sunny": "sun", "cloudy": "cloud", "stormy": "storm", "sandy": "sand", "rocky": "rock",
    "muddy": "mud", "salty": "salt", "spicy": "spice", "frozen": "freeze", "molten": "melt",
    "melted": "melt", "burnt": "burn", "burning": "burn", "coastal": "coast", "floral": "flower",
    "lunar": "moon", "solar": "sun", "polar": "pole", "central": "center",
    "northern": "north", "southern": "south", "eastern": "east", "western": "west",
    "historic": "history", "historical": "history", "musical": "music", "magical": "magic",
    "electric": "electricity", "electrical": "electricity", "electronic": "electricity",
}
_TRIALS_DERIV_SUFFIXES = (
    "ical", "ian", "ese", "ish", "ous", "ful", "less", "ness", "ment", "tion",
    "an", "ic", "al", "en", "ly", "er", "ed", "ing", "es", "s", "y", "n",
)


def _trials_content_tokens(phrase: str) -> list:
    toks = [t for t in content_tokens(phrase) if t not in _TRIALS_FILLER_WORDS]
    return toks if toks else content_tokens(phrase)


def _trials_reuse_roots(tok: str) -> set:
    t = normalize_phrase(tok)
    if not t:
        return set()
    roots = set(word_stems(t))
    roots.add(t)
    if t in _TRIALS_DEMONYM_ROOTS:
        roots.add(_TRIALS_DEMONYM_ROOTS[t])
    for suf in ("ical", "ian", "ese", "ish", "ous", "ful", "less", "ness", "an", "ic", "al", "en", "ly"):
        if len(t) > len(suf) + 3 and t.endswith(suf):
            base = t[:-len(suf)]
            roots.add(base)
            if suf == "ian":
                roots.add(base + "a")
                roots.add(base + "y")
    if len(t) >= 5 and t.endswith("an") and t[-3] in "aeiou":
        roots.add(t[:-1])  # indian -> india, asian -> asia, african -> africa, etc.
    if len(t) >= 5 and t.endswith("y") and t[-2] not in "aeiou":
        roots.add(t[:-1])  # rocky -> rock, sandy -> sand, salty -> salt
    return {r for r in roots if len(r) >= 3}


def _trials_tokens_match(tok_a: str, tok_b: str) -> bool:
    if same_word(tok_a, tok_b):
        return True
    ra = _trials_reuse_roots(tok_a)
    rb = _trials_reuse_roots(tok_b)
    if ra & rb:
        return True
    a = normalize_phrase(tok_a)
    b = normalize_phrase(tok_b)
    if len(a) >= 4 and len(b) >= 4:
        short, long_ = (a, b) if len(a) <= len(b) else (b, a)
        if len(short) >= 5 and long_.startswith(short):
            rem = long_[len(short):]
            if rem in _TRIALS_DERIV_SUFFIXES:
                return True
    return False


def _trials_fuse_sec(base_fuse: int, word_passes: int = 0, sudden_death: bool = False) -> float:
    """
    Per-category fuse timer: starts at full base_fuse on every fresh category (word_passes=0)
    and trims gently per pass on the SAME category.
    In 2-Player Sudden Death Mode, drastically shortens the timer (~45% of base fuse, down to 5.0s)!
    """
    base = float(base_fuse or 16)
    if sudden_death:
        sd_start = max(5.5, min(8.0, round(base * 0.45, 1)))
        sd_floor = 5.0
        return max(sd_floor, round(sd_start - max(0, int(word_passes or 0)) * 0.5, 1))
    floor_sec = max(7.5, round(base * 0.55, 1))
    return max(floor_sec, round(base - max(0, int(word_passes or 0)) * 0.65, 1))


def _trials_temper_gain(heat: int, pass_heat: int, solved: bool = False, rising_combo: bool = False) -> tuple:
    h = int(heat)
    if solved or h >= 100:
        base, tag = 65.0, "EXACT"
    elif h >= 90:
        base, tag = 32.0, "BLAZING"
    elif h >= 80:
        base, tag = 22.0, "SCORCHING"
    elif h >= 70:
        base, tag = 13.0, "HOT"
    elif h >= int(pass_heat):
        base, tag = 7.0, "PASS"
    else:
        return 0.0, ""
    gain = round(base * 1.25, 1) if rising_combo else base
    lbl = f"+{int(round(gain))} {tag}" + (" · RISING!" if rising_combo else "")
    return gain, lbl


def _trials_apply_temper(player_row: dict, gain: float, threshold: float, max_extra_hearts: int) -> tuple:
    """Apply accuracy temper charge; return (patch_dict, replenished_msg)."""
    cur = float(player_row.get("temper", 0.0) or 0.0) + float(gain or 0.0)
    lives_left = int(player_row.get("lives_left", 3) or 0)
    lives_max = int(player_row.get("lives_max", 3) or 3)
    golden = int(player_row.get("golden_lives", 0) or 0)
    thr = max(80.0, float(threshold or 150.0))
    max_g = max(0, min(5, int(max_extra_hearts or 0)))

    msgs = []
    while cur >= thr:
        if lives_left < lives_max:
            cur -= thr
            lives_left += 1
            msgs.append("+1 HEART TEMPERED!")
        elif golden < max_g:
            cur -= thr
            golden += 1
            msgs.append("+1 EXTRA PURPLE HEART!")
        else:
            cur = min(cur, thr - 5.0)
            break

    patch = {
        "temper": round(max(0.0, cur), 1),
        "lives_left": lives_left,
        "lives_max": lives_max,
        "golden_lives": golden,
    }
    return patch, (msgs[-1] if msgs else "")


def _trials_next_alive(players: list, cur_pid: str) -> dict | None:
    ordered = sorted(players, key=lambda p: int(p.get("seat_idx", 0)))
    alive = [p for p in ordered if p.get("alive")]
    if not alive:
        return None
    if len(alive) == 1:
        return alive[0]
    ids = [p["player_id"] for p in ordered]
    start_idx = (ids.index(cur_pid) + 1) % len(ordered) if cur_pid in ids else 0
    for off in range(len(ordered)):
        cand = ordered[(start_idx + off) % len(ordered)]
        if cand.get("alive"):
            return cand
    return alive[0]


def _trials_pick_word(seen_targets: list, recent_cats: list, round_idx: int, settings: dict, sudden_death: bool = False) -> tuple:
    cfg = settings if isinstance(settings, dict) else {}
    raw_packs = cfg.get("category_packs")
    explicit_pids = []
    if isinstance(raw_packs, list) and raw_packs and "all" not in raw_packs:
        explicit_pids = _normalize_pack_ids(raw_packs)
    else:
        cp = str(cfg.get("category_pack", "all") or "all")
        if cp != "all" and cp in PACK_BY_ID:
            explicit_pids = [cp]
    pack_id = explicit_pids[0] if len(explicit_pids) == 1 else ""
    diff = "easy"
    word_diff = "normal" if sudden_death else str(cfg.get("word_difficulty", "normal") or "normal").strip().lower()
    if word_diff not in ("normal", "hard"):
        word_diff = "normal"
    seen_set = set(seen_targets or [])

    if sudden_death:
        # Sudden Death picks an easier Level-1 mainstream single-word target while respecting recent_words!
        clues = engine["clues"]
        allowed_cats = _categories_for_pack_ids(explicit_pids) if explicit_pids else None
        seen_norm = {normalize_phrase(x) for x in seen_set}
        g_recent_list = _recent_words_history()
        g_recent_set = set(g_recent_list)
        rc_set = set((list(_recent_cats_history()) + list(recent_cats or []))[-8:])
        sd_cands = []
        for pref_lv in ({1}, {1, 2}):
            for avoid_global in (True, False):
                for avoid_cat in (True, False):
                    for ci, c in enumerate(clues):
                        if allowed_cats is not None:
                            if c["category"] not in allowed_cats:
                                continue
                        elif not _is_default_clue_allowed(c):
                            continue
                        if c["level"] not in pref_lv:
                            continue
                        if avoid_cat and ci in rc_set:
                            continue
                        for t in _cat_targets_by_tier(c, False):
                            nt = normalize_phrase(t)
                            if " " not in t and nt not in seen_norm:
                                if avoid_global and nt in g_recent_set:
                                    continue
                                sd_cands.append((ci, t))
                    if sd_cands:
                        break
                if sd_cands:
                    break
            if sd_cands:
                break
        if sd_cands:
            clue_idx, target = _pick_least_recent(sd_cands, g_recent_list, random, engine=engine)
            record_recent_word(target, clue_idx)
            ctx = build_ctx(engine, clue_idx, target)
            return clue_idx, target, ctx

    clue_idx, target = pick_endless_round(
        engine,
        seen_set,
        list(recent_cats or []),
        int(round_idx),
        diff,
        pack_id,
        word_difficulty=word_diff,
        mode_context="trials",
        pack_ids=explicit_pids or None,
    )
    record_recent_word(target, clue_idx)
    ctx = build_ctx(engine, clue_idx, target)
    return clue_idx, target, ctx


def _trials_push_feed(gs: dict, kind: str, text: str, ts_ms: int) -> None:
    feed = list(gs.get("feed") or [])
    feed.append({"kind": kind, "text": text, "ts": ts_ms})
    gs["feed"] = feed[-14:]



def _trials_word_turn_cap(alive_cnt: int) -> int:
    """
    Balanced lobby-size-aware PASS cap before revealing the word and advancing:
      - 2 alive players:   4 passes (2 full back-and-forth exchanges)
      - 3 alive players:   6 passes (2 full rotations)
      - 4 alive players:   8 passes (2 full rotations)
      - 5-8 alive players: max(7, alive_cnt) (ensures 1 full rotation can always trigger)
    """
    n = int(alive_cnt or 2)
    if n <= 2:
        return 4
    if n == 3:
        return 6
    if n == 4:
        return 8
    return max(7, n)


def _trials_pick_leading_survivor(alive_players: list, fallback: dict) -> dict:
    """Pick the leading surviving apprentice when a match ends with multiple bots remaining."""
    if not alive_players:
        return fallback
    ranked = sorted(
        alive_players,
        key=lambda p: (
            int(p.get("golden_lives", 0) or 0),
            int(p.get("lives_left", 0) or 0),
            int(p.get("exacts", 0) or 0),
            int(p.get("passes", 0) or 0),
            -int(p.get("explosions", 0) or 0),
            -int(p.get("seat_idx", 0) or 0),
        ),
        reverse=True,
    )
    return ranked[0]


def _trials_pick_free_hint(ctx: dict, gs: dict, badge: str) -> dict | None:
    """Pick a fresh non-duplicate free hint for MoltenTrials (Compass -> Riddle -> Pattern)."""
    target = str(ctx.get("target", "") or "")
    already = {str(h.get("text", "") or "") for h in (gs.get("hints") or [])}

    cw, ch = _pick_compass_word(ctx, gs.get("guesses", []), engine)
    if cw:
        cand = f"Compass: “{cw}” · {ch}°"
        if cand not in already:
            return {"text": cand, "badge": badge, "by": "FORGE", "free": True}

    rid = hint_library.CURATED_RIDDLES.get(normalize_phrase(target))
    if rid:
        cand = f"Riddle: {rid}"
        if cand not in already:
            return {"text": cand, "badge": badge, "by": "FORGE", "free": True}

    pat = letter_pattern_hint(target)
    if pat and pat not in already:
        return {"text": pat, "badge": badge, "by": "FORGE", "free": True}

    return None


def _trials_start_match(code: str, actor_id: str, cached_snap: dict | None = None) -> tuple:
    if (
        cached_snap
        and isinstance(cached_snap, dict)
        and isinstance(cached_snap.get("room"), dict)
        and cached_snap["room"].get("code") == code
        and len(cached_snap.get("players") or []) >= 2
    ):
        snap, err = cached_snap, ""
    else:
        snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    players = list(snap.get("players") or [])
    if room.get("status") == "playing":
        return snap, ""
    is_host = room.get("host_id") == actor_id
    if not is_host and not room.get("is_public"):
        return None, "Only the Host can begin a Private Trial."
    if len(players) < 2:
        return None, "Need at least 2 Apprentices to begin!"

    settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
    start_hearts = int(settings.get("start_hearts", 3))

    # Skip the extra player-reset HTTP PATCH when all seated players are already clean!
    already_clean = all(
        bool(pl.get("alive", True))
        and int(pl.get("lives_left", start_hearts) or 0) == start_hearts
        and int(pl.get("lives_max", start_hearts) or 0) == start_hearts
        and int(pl.get("golden_lives", 0) or 0) == 0
        and float(pl.get("temper", 0.0) or 0.0) == 0.0
        and int(pl.get("passes", 0) or 0) == 0
        and int(pl.get("exacts", 0) or 0) == 0
        and int(pl.get("explosions", 0) or 0) == 0
        and not (pl.get("last_guess") or {})
        for pl in players
    )
    if already_clean:
        base_players = players
    else:
        ok_rst, rst_err, fresh_players = trials_store.reset_room_players_for_match(code, start_hearts, mark_ready=True)
        if not ok_rst:
            return None, rst_err
        base_players = fresh_players if fresh_players else players
    for pl in base_players:
        pl["alive"] = True
        pl["lives_left"] = start_hearts
        pl["lives_max"] = start_hearts
        pl["golden_lives"] = 0
        pl["temper"] = 0.0
        pl["passes"] = 0
        pl["exacts"] = 0
        pl["explosions"] = 0
        pl["last_guess"] = {}

    ordered = trials_store.compact_seats_for_match(code, base_players)
    active_seats = max(2, len(ordered))
    starter = random.choice(ordered)
    clue_idx, target, ctx = _trials_pick_word([], [], 0, settings)
    now_ms = int(time.time() * 1000)
    fuse_sec = _trials_fuse_sec(int(settings.get("fuse_sec", 16)), 0)
    pass_h = _trials_pass_heat(int(ctx.get("level", 1)), "easy", 0)
    strikes_limit = TRIALS_MAX_PUNISHMENTS_PER_CATEGORY

    gs = {
        "match_id": now_ms,
        "active_seats": active_seats,
        "round_idx": 1,
        "turn_seq": 1,
        "wave": 0,
        "clue_idx": int(clue_idx),
        "category": ctx["category"],
        "category_color": category_color_for(ctx["category"]),
        "clue": ctx["clue"],
        "target_enc": _encrypt_trials_secret(target),
        "level": int(ctx.get("level", 1)),
        "word_count": int(ctx.get("word_count", 1)),
        "pass_heat": pass_h,
        "word_passes": 0,
        "word_rot_passers": [],
        "high_heat_85_count": 0,
        "free_hint_rot_given": False,
        "free_hint_85_given": False,
        "free_hint_punish_given": False,
        "word_strikes": 0,
        "strikes_to_rotate": strikes_limit,
        "two_p_exchanges": 0,
        "sudden_death": False,
        "max_word_turns": _trials_word_turn_cap(active_seats),
        "siblings_used": 0,
        "bellows_used": 0,
        "bellows_max": TRIALS_MAX_BELLOWS,
        "hints": [],
        "guesses": [],
        "last_word_heat": 0,
        "last_word_tier": 0,
        "last_word_text": "",
        "last_word_by": "",
        "rising_streak": 0,
        "active_player_id": starter["player_id"],
        "active_seat_idx": int(starter.get("seat_idx", 0)),
        "active_name": starter["name"],
        "fuse_sec": fuse_sec,
        "turn_started_ms": now_ms,
        "turn_deadline_ms": now_ms + int(fuse_sec * 1000) + 700,
        "seen_targets_enc": _encrypt_trials_secret([target]),
        "recent_cats": [int(clue_idx)],
        "last_event": {
            "id": 1,
            "kind": "ignite",
            "player_id": starter["player_id"],
            "player_name": starter["name"],
            "seat_idx": int(starter.get("seat_idx", 0)),
            "text": f"{starter['name']} steps to the anvil!",
            "word": "",
            "heat": 0,
            "badges": [],
            "closest_words": [],
            "prev_target": "",
            "ts": now_ms,
        },
        "feed": [],
        "exited_spirits": [],
        "p_state": _safe_build_player_combat_state(ordered),
        "afk_counts": {},
        "prev_round_reveal": None,
        "winner_id": "",
        "winner_name": "",
        "win_reason": "",
    }
    upd_room, u_err, conflict = trials_store.update_room_game_state_atomic(
        code, int(room.get("version", 1)), status="playing", game_state=gs, max_seats=active_seats
    )
    if conflict or u_err or not upd_room:
        return trials_store.get_room_state(code)
    return {"room": upd_room, "players": ordered}, ""


def _trials_resolve_guess(code: str, actor_id: str, raw_word: str, prefetched_snap: dict | None = None, allow_overdue: bool = False) -> tuple:
    """Authoritative MoltenTrials guess scorer (used for both Humans and AI Bots)."""
    if prefetched_snap and isinstance(prefetched_snap, dict):
        snap, err = prefetched_snap, ""
    else:
        snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    players = snap["players"]
    if room.get("status") != "playing":
        return snap, "Trial is not active."

    gs = dict(room.get("game_state") or {})
    if gs.get("active_player_id") != actor_id:
        return snap, "Wait for your turn on the anvil!"

    actor = next((p for p in players if p.get("player_id") == actor_id), None)
    if not actor or not actor.get("alive"):
        return snap, "Your forge is quenched."

    dl_chk = int(gs.get("turn_deadline_ms", 0) or 0)
    if (not allow_overdue) and dl_chk > 0 and int(time.time() * 1000) > dl_chk + 4000:
        return _trials_resolve_timeout(code, int(gs.get("turn_seq", 0) or 0))

    clean = normalize_phrase(raw_word)
    if not clean or len(clean.replace(" ", "")) < 2:
        return snap, "Type a valid word or trait."

    target = _gs_get_target(gs)
    clue_idx = int(gs.get("clue_idx", 0) or 0)
    if clue_idx >= len(engine["clues"]) or target not in engine["clues"][clue_idx]["rel"]:
        return snap, "Round context expired — syncing."
    ctx = build_ctx(engine, clue_idx, target)

    # Always check accepted answer equivalents FIRST so correct answers can NEVER be altered by autocorrect!
    word = clean
    if is_correct_answer(word, target):
        vec_u = None
    else:
        vec_u, _, _ = phrase_vector(engine, word)
        is_onto_word = is_ontological_probe(word)
        if vec_u is None and not is_onto_word:
            fixed = autocorrect_phrase(word, engine, target=target)
            if fixed:
                word = fixed
                vec_u, _, _ = phrase_vector(engine, word)
        if vec_u is None and not is_onto_word and not is_correct_answer(word, target):
            return snap, f"“{clean}” isn't in the forge dictionary!"

    guesses = list(gs.get("guesses") or [])
    is_exact = is_correct_answer(word, target)
    if (not is_exact) and any(same_word(word, g.get("word", "")) for g in guesses):
        return snap, f"“{word}” was already struck on this prompt!"

    # Anti-Multi-Word & Demonym Reuse Guard (blocks "sea in india" after "indian sea", "indian river" after "river in india", etc.)!
    prev_tokens = []
    for prev_g in guesses:
        pw = str(prev_g.get("word", "") or "")
        prev_tokens.extend(_trials_content_tokens(pw))

    score_phrase = word
    recycled_tokens = []
    if not is_exact and prev_tokens:
        g_toks = _trials_content_tokens(word)
        fresh_toks = [t for t in g_toks if not any(_trials_tokens_match(t, pt) for pt in prev_tokens)]
        recycled_tokens = [t for t in g_toks if any(_trials_tokens_match(t, pt) for pt in prev_tokens)]
        if not fresh_toks:
            return snap, f"“{word}” only reuses words already struck on this prompt! Try a new word."
        if recycled_tokens:
            fresh_cand = " ".join(fresh_toks)
            fv, _, _ = phrase_vector(engine, fresh_cand)
            if fv is None:
                return snap, f"Add a valid new word — “{' '.join(recycled_tokens)}” was already struck!"
            score_phrase = fresh_cand

    settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
    now_ms = int(time.time() * 1000)
    pass_h = int(gs.get("pass_heat", 46))
    prev_heat = int(guesses[-1]["heat"]) if guesses else None

    badges = []
    if is_exact:
        heat = 100
        tier = tier_index(100)
        tip = "Perfectly forged!"
        badges.append({"kind": "exact", "text": "EXACT FORGE"})
    else:
        sc = score_guess(engine, ctx, score_phrase)
        if recycled_tokens:
            sc["heat"] = max(0, int(sc["heat"]) - 12)
            sc["tier"] = tier_index(sc["heat"])
            badges.append({"kind": "sibling", "text": f"RECYCLED -12° · “{score_phrase.upper()}”"})
        heat = int(sc["heat"])
        tier = int(sc["tier"])
        tip = str(sc.get("tip", "") or "")
        is_sib = any(same_word(word, sb) for sb in ctx.get("siblings", set()))
        if is_sib:
            sib_n = int(gs.get("siblings_used", 0))
            gs["siblings_used"] = sib_n + 1
            if sib_n >= 1:
                pen = sib_n * TRIALS_SIBLING_DECAY
                heat = max(0, heat - pen)
                tier = tier_index(heat)
                tip = f"Same realm spam (-{pen}°)! Pivot to traits."
                badges.append({"kind": "sibling", "text": f"SAME REALM -{pen}°"})
            else:
                badges.append({"kind": "sibling", "text": "SAME REALM"})
        if sc.get("relation") == "contrast":
            badges.append({"kind": "contrast", "text": "OPPOSITE"})
        elif sc.get("relation") == "hypernym_cat":
            badges.append({"kind": "contrast", "text": "TOO BROAD"})
        elif sc.get("relation") == "hypernym_broad":
            badges.append({"kind": "sibling", "text": "BROAD"})

    if prev_heat is not None and heat > prev_heat:
        gs["rising_streak"] = int(gs.get("rising_streak", 0)) + 1
    else:
        gs["rising_streak"] = 0
    rising_combo = bool(gs["rising_streak"] >= 2)
    if rising_combo:
        badges.append({"kind": "rising", "text": "RISING +25%"})

    passed = is_exact or (heat >= pass_h)
    if passed and not is_exact:
        badges.append({"kind": "passed", "text": f"PASSED {pass_h}°+"})

    # Strictly award Temper ONLY to the active player who actually passed/answered!
    if passed:
        gain, gain_lbl = _trials_temper_gain(heat, pass_h, solved=is_exact, rising_combo=rising_combo)
        t_patch, repl_msg = _trials_apply_temper(
            actor,
            gain,
            threshold=float(settings.get("temper_threshold", 150)),
            max_extra_hearts=int(settings.get("max_extra_hearts", 2)),
        )
    else:
        gain, gain_lbl = 0.0, ""
        t_patch, repl_msg = {}, ""

    guess_rec = {
        "word": word,
        "heat": heat,
        "tier": tier,
        "tip": tip,
        "player_id": actor_id,
        "name": actor["name"],
        "badges": badges,
        "passed": passed,
        "exact": is_exact,
        "temper_gain": gain,
        "temper_lbl": gain_lbl,
        "ts": now_ms,
    }
    guesses.append(guess_rec)
    gs["guesses"] = guesses[-24:]
    gs["last_word_heat"] = heat
    gs["last_word_tier"] = tier
    gs["last_word_text"] = word
    gs["last_word_by"] = actor["name"]
    afk_map_g = dict(gs.get("afk_counts") or {})
    if actor_id in afk_map_g:
        afk_map_g.pop(actor_id, None)
    gs["afk_counts"] = afk_map_g

    # Track >85° guesses & full-rotation passers for automatic Free Hint reveals!
    free_hints_granted = []
    if not is_exact:
        if heat > TRIALS_FREE_HINT_HEAT_GT:
            gs["high_heat_85_count"] = int(gs.get("high_heat_85_count", gs.get("high_heat_90_count", 0)) or 0) + 1
        if passed:
            rot_passers = list(gs.get("word_rot_passers") or [])
            if actor_id not in rot_passers:
                rot_passers.append(actor_id)
            gs["word_rot_passers"] = rot_passers

        # Trigger 1: Full rotation (every alive player has passed on this word)
        alive_ids_now = [p["player_id"] for p in players if p.get("alive")]
        rot_passers_now = [pid for pid in (gs.get("word_rot_passers") or []) if pid in alive_ids_now]
        rot_needed = len(alive_ids_now)
        if (
            passed
            and not gs.get("free_hint_rot_given")
            and not gs.get("free_hint_punish_given")
            and len(alive_ids_now) >= 2
            and len(rot_passers_now) >= rot_needed
        ):
            fh = _trials_pick_free_hint(ctx, gs, "FREE · ROTATION")
            if fh:
                hints_cur = list(gs.get("hints") or [])
                hints_cur.append(fh)
                gs["hints"] = hints_cur
                gs["free_hint_rot_given"] = True
                free_hints_granted.append("FULL ROTATION")

        # Trigger 2: >= 7 guesses scoring >85 pts entered on this word!
        if (
            not gs.get("free_hint_85_given")
            and int(gs.get("high_heat_85_count", 0) or 0) >= TRIALS_FREE_HINT_85_COUNT
        ):
            fh2 = _trials_pick_free_hint(ctx, gs, f"FREE · {TRIALS_FREE_HINT_85_COUNT}x >85°")
            if fh2:
                hints_cur = list(gs.get("hints") or [])
                hints_cur.append(fh2)
                gs["hints"] = hints_cur
                gs["free_hint_85_given"] = True
                free_hints_granted.append(f"{TRIALS_FREE_HINT_85_COUNT}× >85°")

    p_patch = {
        **t_patch,
        "last_guess": {
            "word": word,
            "heat": heat,
            "tier": tier,
            "passed": passed,
            "exact": is_exact,
            "badges": badges,
            "temper_lbl": gain_lbl,
            "repl_msg": repl_msg,
            "ts": now_ms,
        },
    }
    if passed:
        p_patch["passes"] = int(actor.get("passes", 0) or 0) + 1
    if is_exact:
        p_patch["exacts"] = int(actor.get("exacts", 0) or 0) + 1

    ev_id = int((gs.get("last_event") or {}).get("id", 0)) + 1
    win_heart_goal = max(1, min(5, int(settings.get("extra_heart_win_target", 3) or 3)))
    new_golden_val = int(t_patch.get("golden_lives", actor.get("golden_lives", 0)) or 0)
    won_by_hearts = bool(passed and settings.get("extra_heart_win") and new_golden_val >= win_heart_goal)
    new_room_status = "playing"

    if won_by_hearts:
        new_room_status = "finished"
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["wave"] = int(gs.get("wave", 0)) + 1
        gs["winner_id"] = actor_id
        gs["winner_name"] = actor["name"]
        gs["win_reason"] = "hearts"
        gs["win_heart_target"] = win_heart_goal
        gs["prev_round_reveal"] = {
            "word": target,
            "category": str(gs.get("category", "") or ""),
            "clue": str(gs.get("clue", "") or ""),
            "reason": "exact" if is_exact else "hearts",
            "by": actor["name"],
            "round_idx": int(gs.get("round_idx", 1)),
        }
        h_word = "HEART" if win_heart_goal == 1 else "HEARTS"
        ev_txt = f"{actor['name']} FORGED {win_heart_goal} EXTRA PURPLE {h_word} AND WINS THE TRIAL!"
        gs["last_event"] = {
            "id": ev_id,
            "kind": "heart_win",
            "player_id": actor_id,
            "player_name": actor["name"],
            "seat_idx": int(actor.get("seat_idx", 0)),
            "text": ev_txt,
            "word": word,
            "heat": heat,
            "badges": badges,
            "closest_words": [],
            "prev_target": target,
            "free_hint": "",
            "ts": now_ms,
        }
    elif passed:
        nxt = _trials_next_alive(players, actor_id) or actor
        alive_cnt = len([p for p in players if p.get("alive")])
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["wave"] = int(gs.get("wave", 0)) + 1
        gs["word_passes"] = int(gs.get("word_passes", 0)) + 1
        gs["active_player_id"] = nxt["player_id"]
        gs["active_seat_idx"] = int(nxt.get("seat_idx", 0))
        gs["active_name"] = nxt["name"]

        # Rotate category on Exact Forge OR when the word hits its lobby-scaled turn cap (prevents stale categories in large lobbies!)
        raw_cap = gs.get("max_word_turns")
        max_passes = int(raw_cap) if (raw_cap is not None and int(raw_cap) > 0) else _trials_word_turn_cap(alive_cnt)
        hit_turn_cap = (not is_exact) and (int(gs.get("word_passes", 0)) >= max_passes)

        if is_exact or hit_turn_cap:
            prev_target = target
            gs["prev_round_reveal"] = {
                "word": target,
                "category": str(gs.get("category", "") or ""),
                "clue": str(gs.get("clue", "") or ""),
                "reason": "exact" if is_exact else "rotate",
                "by": actor["name"],
                "round_idx": int(gs.get("round_idx", 1)),
            }
            # 2-Player Sudden Death progression: after 5 clean round exchanges with 2 alive players,
            # trigger Sudden Death (easier word + 1 auto-hint + drastically shortened timer until someone is punished)!
            was_sd = bool(gs.get("sudden_death", False))
            if alive_cnt == 2:
                new_exch = int(gs.get("two_p_exchanges", 0) or 0) + 1
                gs["two_p_exchanges"] = new_exch
                sd_active = bool(was_sd or new_exch >= TRIALS_SUDDEN_DEATH_EXCHANGES)
            else:
                gs["two_p_exchanges"] = 0
                sd_active = False
            gs["sudden_death"] = sd_active
            sd_just_triggered = bool(sd_active and not was_sd)

            seen = _gs_get_seen_targets(gs)
            rcats = list(gs.get("recent_cats") or [])
            new_ridx = int(gs.get("round_idx", 1)) + 1
            nci, ntgt, nctx = _trials_pick_word(seen, rcats, new_ridx, settings, sudden_death=sd_active)
            seen.append(ntgt)
            rcats.append(int(nci))
            gs["round_idx"] = new_ridx
            gs["clue_idx"] = int(nci)
            gs["category"] = nctx["category"]
            gs["category_color"] = category_color_for(nctx["category"])
            gs["clue"] = nctx["clue"]
            _gs_set_target(gs, ntgt)
            gs["level"] = int(nctx.get("level", 1))
            gs["word_count"] = int(nctx.get("word_count", 1))
            gs["word_passes"] = 0
            gs["word_rot_passers"] = []
            gs["high_heat_85_count"] = 0
            gs["free_hint_rot_given"] = False
            gs["free_hint_85_given"] = False
            gs["free_hint_punish_given"] = False
            gs["word_strikes"] = 0
            gs["strikes_to_rotate"] = TRIALS_MAX_PUNISHMENTS_PER_CATEGORY
            gs["max_word_turns"] = _trials_word_turn_cap(alive_cnt)
            gs["siblings_used"] = 0
            # Multiplayer 2-Hint Cap — NO refill on category rotation; refill +1 ONLY on Exact Forge!
            prev_b_used = max(0, min(TRIALS_MAX_BELLOWS, int(gs.get("bellows_used", 0))))
            mp_hint_refilled = False
            if is_exact and prev_b_used > 0:
                gs["bellows_used"] = max(0, prev_b_used - 1)
                mp_hint_refilled = True
            else:
                gs["bellows_used"] = prev_b_used
            gs["hints"] = []
            gs["guesses"] = []
            if sd_active:
                sd_hint = _trials_pick_free_hint(nctx, gs, "SUDDEN DEATH")
                if sd_hint:
                    gs["hints"] = [sd_hint]
            gs["last_word_heat"] = 0
            gs["last_word_tier"] = 0
            gs["last_word_text"] = ""
            gs["last_word_by"] = ""
            gs["rising_streak"] = 0
            gs["pass_heat"] = _trials_pass_heat(gs["level"], "easy", 0)
            _gs_set_seen_targets(gs, seen)
            gs["recent_cats"] = rcats[-20:]
            sd_tag = " · ⚡ SUDDEN DEATH!" if sd_just_triggered else (" · ⚡ SUDDEN DEATH CONTINUES!" if sd_active else "")
            if is_exact:
                ev_kind = "exact"
                via_txt = f" (via “{word.upper()}”)" if not same_word(word, prev_target) else ""
                refill_txt = f" · +1 HINT ({TRIALS_MAX_BELLOWS - gs['bellows_used']}/{TRIALS_MAX_BELLOWS})" if mp_hint_refilled else ""
                ev_txt = f"{actor['name']} FORGED “{prev_target.upper()}”{via_txt} ({gain_lbl}){refill_txt}{sd_tag}!"
            else:
                ev_kind = "rotate"
                ev_txt = f"{actor['name']} passed ({heat}°) · Word was “{prev_target.upper()}” · New Category{sd_tag}!"
        else:
            prev_target = ""
            # Same word stays active! Gently climb pass_heat (+3° up to 64°)
            cur_base = _trials_pass_heat(int(gs.get("level", 1)), "easy", 0)
            gs["pass_heat"] = min(64, cur_base + min(18, gs["word_passes"] * 3))
            ev_kind = "pass"
            ev_txt = f"{actor['name']} struck “{word}” ({heat}°) · PASSED!"

        # Reset fuse back to full base_fuse whenever a fresh category starts; Sudden Death drastically shortens timer!
        base_f = int(settings.get("fuse_sec", 16))
        next_fuse = _trials_fuse_sec(
            base_f,
            0 if (is_exact or hit_turn_cap) else int(gs.get("word_passes", 0)),
            sudden_death=bool(gs.get("sudden_death", False)),
        )
        gs["fuse_sec"] = next_fuse
        gs["turn_started_ms"] = now_ms
        gs["turn_deadline_ms"] = now_ms + int(next_fuse * 1000) + (650 if (is_exact or hit_turn_cap) else 450)

        if repl_msg:
            ev_txt += f" · {repl_msg}"
        if free_hints_granted:
            ev_txt += f" · FREE HINT ({', '.join(free_hints_granted)})!"
        gs["last_event"] = {
            "id": ev_id,
            "kind": ev_kind,
            "player_id": actor_id,
            "player_name": actor["name"],
            "seat_idx": int(actor.get("seat_idx", 0)),
            "text": ev_txt,
            "word": word,
            "heat": heat,
            "badges": badges,
            "closest_words": [],
            "prev_target": prev_target,
            "free_hint": (", ".join(free_hints_granted) if free_hints_granted else ""),
            "ts": now_ms,
        }
    else:
        ev_txt = f"{actor['name']} struck “{word}” ({heat}°, need {pass_h}°+)"
        if free_hints_granted:
            ev_txt += f" · FREE HINT ({', '.join(free_hints_granted)})!"
        gs["last_event"] = {
            "id": ev_id,
            "kind": "guess",
            "player_id": actor_id,
            "player_name": actor["name"],
            "seat_idx": int(actor.get("seat_idx", 0)),
            "text": ev_txt,
            "word": word,
            "heat": heat,
            "badges": badges,
            "closest_words": [],
            "prev_target": "",
            "free_hint": (", ".join(free_hints_granted) if free_hints_granted else ""),
            "ts": now_ms,
        }

    players_next = [dict(p) for p in players]
    actor_next = next((p for p in players_next if p.get("player_id") == actor_id), None)
    if actor_next is not None:
        actor_next.update(p_patch)
    gs["p_state"] = _safe_build_player_combat_state(players_next)

    upd_room, u_err, conflict = trials_store.update_room_game_state_atomic(
        code, int(room.get("version", 1)), status=new_room_status, game_state=gs
    )
    if conflict or not upd_room:
        if prefetched_snap is not None:
            return _trials_resolve_guess(code, actor_id, raw_word, prefetched_snap=None, allow_overdue=allow_overdue)
        return trials_store.get_room_state(code)
    trials_store.update_player_game_state_async(code, actor_id, p_patch)
    return {"room": upd_room, "players": players_next}, ""


def _trials_resolve_bellows(code: str, actor_id: str, prefetched_snap: dict | None = None) -> tuple:
    if prefetched_snap and isinstance(prefetched_snap, dict):
        snap, err = prefetched_snap, ""
    else:
        snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    players = snap["players"]
    if room.get("status") != "playing":
        return snap, "Trial is not active."
    gs = dict(room.get("game_state") or {})
    if gs.get("active_player_id") != actor_id:
        return snap, "Only the active Apprentice can pump Bellows."

    settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
    h_mode = str(settings.get("hints_mode", "bellows") or "bellows")
    if h_mode == "off":
        return snap, "Hints are disabled in this room."

    used = max(0, int(gs.get("bellows_used", 0)))
    if used >= TRIALS_MAX_BELLOWS:
        return snap, "No hints left (0/2) — Forge the exact word to refill +1!"

    actor = next((p for p in players if p.get("player_id") == actor_id), None)
    if not actor or not actor.get("alive"):
        return snap, "Your forge is quenched."

    now_ms = int(time.time() * 1000)
    rem_sec = (int(gs.get("turn_deadline_ms", now_ms)) - now_ms) / 1000.0
    cur_t = float(actor.get("temper", 0.0) or 0.0)

    cost_kind = "free"
    if h_mode == "bellows":
        if cur_t >= TRIALS_BELLOWS_TEMPER_COST:
            cost_kind = "temper"
        elif rem_sec > TRIALS_BELLOWS_TIME_COST + 1.0:
            cost_kind = "time"
        else:
            return snap, "Need 25 Temper or >3s fuse left to pump Bellows!"

    target = _gs_get_target(gs)
    clue_idx = int(gs.get("clue_idx", 0) or 0)
    ctx = build_ctx(engine, clue_idx, target)
    cur_word_hints = list(gs.get("hints") or [])
    already = {h.get("text", "") for h in cur_word_hints}
    word_paid_hints = sum(1 for h in cur_word_hints if not h.get("free"))

    hint_text = None
    badge_lbl = "COMPASS"
    if word_paid_hints == 0:
        cw, ch = _pick_compass_word(ctx, gs.get("guesses", []), engine)
        if cw:
            cand = f"Compass: “{cw}” · {ch}°"
            if cand not in already:
                hint_text = cand
        if not hint_text:
            rid = hint_library.CURATED_RIDDLES.get(normalize_phrase(target))
            if rid:
                hint_text = f"Riddle: {rid}"
                badge_lbl = "RIDDLE"
        if not hint_text:
            hint_text = letter_pattern_hint(target)
            badge_lbl = "PATTERN"
    else:
        hint_text = letter_pattern_hint(target)
        badge_lbl = "PATTERN"
        if hint_text in already:
            cw, ch = _pick_compass_word(ctx, gs.get("guesses", []), engine)
            if cw:
                hint_text = f"Compass: “{cw}” · {ch}°"
                badge_lbl = "COMPASS"

    if not hint_text:
        return snap, "No more clues available."

    if cost_kind == "temper":
        cost_str = f"-{int(TRIALS_BELLOWS_TEMPER_COST)} TEMPER"
    elif cost_kind == "time":
        gs["turn_deadline_ms"] = int(gs.get("turn_deadline_ms", now_ms)) - int(TRIALS_BELLOWS_TIME_COST * 1000)
        cost_str = f"-{int(TRIALS_BELLOWS_TIME_COST)}s FUSE"
    else:
        cost_str = "FREE"

    hints = list(gs.get("hints") or [])
    hints.append({"text": hint_text, "badge": badge_lbl, "by": actor["name"]})
    gs["hints"] = hints
    gs["bellows_used"] = used + 1

    ev_id = int((gs.get("last_event") or {}).get("id", 0)) + 1
    ev_txt = f"{actor['name']} pumped {badge_lbl} ({cost_str})!"
    gs["last_event"] = {
        "id": ev_id,
        "kind": "hint",
        "player_id": actor_id,
        "player_name": actor["name"],
        "seat_idx": int(actor.get("seat_idx", 0)),
        "text": ev_txt,
        "word": "",
        "heat": 0,
        "badges": [],
        "closest_words": [],
        "prev_target": "",
        "ts": now_ms,
    }
    players_next = [dict(p) for p in players]
    new_temp = None
    if cost_kind == "temper":
        new_temp = round(max(0.0, cur_t - TRIALS_BELLOWS_TEMPER_COST), 1)
        for p in players_next:
            if p.get("player_id") == actor_id:
                p["temper"] = new_temp
                break
    gs["p_state"] = _safe_build_player_combat_state(players_next)

    upd_room, u_err, conflict = trials_store.update_room_game_state_atomic(
        code, int(room.get("version", 1)), status="playing", game_state=gs
    )
    if conflict or not upd_room:
        if prefetched_snap is not None:
            return _trials_resolve_bellows(code, actor_id, prefetched_snap=None)
        return trials_store.get_room_state(code)
    if cost_kind == "temper" and new_temp is not None:
        trials_store.update_player_game_state_async(code, actor_id, {"temper": new_temp})
    return {"room": upd_room, "players": players_next}, ""


def _trials_resolve_timeout(
    code: str,
    expected_turn_seq: int,
    last_word: str = "",
    prefetched_snap: dict | None = None,
    caller_id: str = "",
) -> tuple:
    """
    Master Blacksmith Punishment Strike when fuse hits 0.
    If the active player had a word in their typebar when time expired (`last_word`),
    evaluate that buzzer-beater word FIRST — passing saves them!
    Non-active observers are held back by TRIALS_OBSERVER_TIMEOUT_GRACE_MS so they
    cannot cut off the active player's typing grace window.
    Two consecutive silent human timeouts trigger an immediate AFK Auto-Forfeit.
    """
    if prefetched_snap and isinstance(prefetched_snap, dict):
        snap, err = prefetched_snap, ""
    else:
        snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    players = snap["players"]
    if room.get("status") != "playing":
        return snap, ""

    gs = dict(room.get("game_state") or {})
    if int(gs.get("turn_seq", 0)) != int(expected_turn_seq or 0):
        if prefetched_snap is not None:
            return _trials_resolve_timeout(
                code, expected_turn_seq, last_word=last_word, prefetched_snap=None, caller_id=caller_id
            )
        return snap, ""

    victim_id = str(gs.get("active_player_id", "") or "")
    victim = next((p for p in players if p.get("player_id") == victim_id), None)
    if not victim:
        return snap, ""

    now_ms = int(time.time() * 1000)
    dl_ms = int(gs.get("turn_deadline_ms", 0) or 0)
    caller_clean = str(caller_id or "").strip()
    is_observer_call = bool(caller_clean and caller_clean != victim_id)
    if is_observer_call:
        if now_ms < dl_ms + TRIALS_OBSERVER_TIMEOUT_GRACE_MS:
            return snap, ""
    else:
        if now_ms < dl_ms - 450:
            return snap, ""

    # Buzzer-beater auto-submit: only the active player (or server enforcer) may submit last_word!
    clean_lw = normalize_phrase(last_word) if (not is_observer_call) else ""
    if clean_lw and len(clean_lw.replace(" ", "")) >= 2:
        g_snap, g_err = _trials_resolve_guess(
            code, victim_id, clean_lw, prefetched_snap=snap, allow_overdue=True
        )
        if g_snap and isinstance(g_snap.get("room"), dict):
            g_room = g_snap["room"]
            g_gs = g_room.get("game_state") or {}
            # If the buzzer-beater word PASSED or ENDED the match, the player is saved!
            if g_room.get("status") != "playing" or int(g_gs.get("turn_seq", 0)) != int(expected_turn_seq or 0):
                return g_snap, ""
            # Otherwise it was cold (recorded in guesses/heat); proceed with punishment on updated snapshot!
            snap = g_snap
            room = g_room
            players = g_snap["players"]
            gs = dict(g_gs)
            victim = next((p for p in players if p.get("player_id") == victim_id), victim)
            now_ms = int(time.time() * 1000)

    target = _gs_get_target(gs)
    clue_idx = int(gs.get("clue_idx", 0) or 0)

    # Track consecutive silent timeouts for human apprentices -> AFK Auto-Forfeit at 2 strikes
    turn_start_ms = int(gs.get("turn_started_ms", 0) or 0)
    had_turn_activity = bool(clean_lw) or any(
        g.get("player_id") == victim_id and int(g.get("ts", 0) or 0) >= turn_start_ms
        for g in (gs.get("guesses") or [])
    )
    afk_counts = dict(gs.get("afk_counts") or {})
    afk_strikes = 0
    afk_forfeit = False
    if not victim.get("is_bot"):
        if had_turn_activity:
            afk_counts.pop(victim_id, None)
        else:
            afk_strikes = int(afk_counts.get(victim_id, 0) or 0) + 1
            afk_counts[victim_id] = afk_strikes
            if afk_strikes >= TRIALS_AFK_FORFEIT_STRIKES:
                afk_forfeit = True
    gs["afk_counts"] = afk_counts

    lives_left = int(victim.get("lives_left", 0) or 0)
    golden = int(victim.get("golden_lives", 0) or 0)
    expl = int(victim.get("explosions", 0) or 0) + 1
    if afk_forfeit:
        lives_left = 0
        golden = 0
        still_alive = False
        dmg_txt = "AFK FORFEIT"
        dmg_short = "AFK KO"
        dmg_purple = False
    else:
        if golden > 0:
            golden -= 1
            dmg_txt = "-1 PURPLE HEART"
            dmg_short = "-1 ♥"
            dmg_purple = True
        else:
            lives_left = max(0, lives_left - 1)
            dmg_txt = "-1 HEART"
            dmg_short = "-1 ♥"
            dmg_purple = False
        still_alive = (lives_left > 0) or (golden > 0)
        if afk_strikes > 0 and still_alive:
            dmg_txt = f"{dmg_txt} · AFK {afk_strikes}/{TRIALS_AFK_FORFEIT_STRIKES}"

    v_patch = {
        "lives_left": lives_left,
        "golden_lives": golden,
        "alive": still_alive,
        "explosions": expl,
        "last_guess": {
            "word": "AFK FORFEIT" if afk_forfeit else "STRUCK!",
            "heat": 0,
            "tier": 0,
            "passed": False,
            "punished": True,
            "afk_forfeit": bool(afk_forfeit),
            "ts": now_ms,
        },
    }
    players_next = [dict(p) for p in players]
    victim_next = next((p for p in players_next if p.get("player_id") == victim_id), None)
    if victim_next is not None:
        victim_next.update(v_patch)
    else:
        victim_next = dict(victim)
        victim_next.update(v_patch)

    alive_after = [p for p in players_next if p.get("alive")]
    settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
    ev_id = int((gs.get("last_event") or {}).get("id", 0)) + 1

    if len(alive_after) <= 1:
        champ = _trials_pick_leading_survivor(alive_after, victim_next)
        new_status = "finished"
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["prev_round_reveal"] = {
            "word": target,
            "category": str(gs.get("category", "") or ""),
            "clue": str(gs.get("clue", "") or ""),
            "reason": "win",
            "by": victim["name"],
            "round_idx": int(gs.get("round_idx", 1)),
        }
        gs["winner_id"] = champ["player_id"]
        gs["winner_name"] = champ["name"]
        gs["win_reason"] = "last_standing"
        ev_txt = f"MASTER STRUCK {victim['name']} ({dmg_txt}, word was “{target.upper()}”) · {champ['name']} WINS!"
        gs["last_event"] = {
            "id": ev_id,
            "kind": "win",
            "player_id": victim_id,
            "player_name": victim["name"],
            "seat_idx": int(victim.get("seat_idx", 0)),
            "text": ev_txt,
            "word": target,
            "heat": 0,
            "badges": [],
            "closest_words": [],
            "prev_target": target,
            "dmg_short": dmg_short,
            "dmg_purple": dmg_purple,
            "quenched": not still_alive,
            "ts": now_ms,
        }
    else:
        nxt = _trials_next_alive(players_next, victim_id) or alive_after[0]
        # Any punishment immediately ends Sudden Death and resets 2-player clean-exchange counter!
        was_sd_before = bool(gs.get("sudden_death", False))
        gs["sudden_death"] = False
        gs["two_p_exchanges"] = 0

        # Max 2 punishments per category across ALL lobby sizes!
        strikes_limit = TRIALS_MAX_PUNISHMENTS_PER_CATEGORY
        new_strikes = int(gs.get("word_strikes", 0)) + 1
        should_rotate = (new_strikes >= strikes_limit)

        # Reset fuse back to normal full base_fuse on rotation (or normal word_passes fuse after Sudden Death ends)
        base_f = int(settings.get("fuse_sec", 16))
        next_fuse = _trials_fuse_sec(base_f, 0 if should_rotate else int(gs.get("word_passes", 0)), sudden_death=False)

        new_status = "playing"
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["active_player_id"] = nxt["player_id"]
        gs["active_seat_idx"] = int(nxt.get("seat_idx", 0))
        gs["active_name"] = nxt["name"]
        gs["fuse_sec"] = next_fuse
        gs["turn_started_ms"] = now_ms
        gs["turn_deadline_ms"] = now_ms + int(next_fuse * 1000) + (650 if should_rotate else 450)
        quench_tag = " · QUENCHED!" if not still_alive else ""
        sd_end_tag = " · SUDDEN DEATH ENDED" if was_sd_before else ""
        punish_free_hint = ""

        if should_rotate:
            gs["prev_round_reveal"] = {
                "word": target,
                "category": str(gs.get("category", "") or ""),
                "clue": str(gs.get("clue", "") or ""),
                "reason": "strikes",
                "by": victim["name"],
                "round_idx": int(gs.get("round_idx", 1)),
            }
            seen = _gs_get_seen_targets(gs)
            rcats = list(gs.get("recent_cats") or [])
            new_ridx = int(gs.get("round_idx", 1)) + 1
            nci, ntgt, nctx = _trials_pick_word(seen, rcats, new_ridx, settings, sudden_death=False)
            seen.append(ntgt)
            rcats.append(int(nci))
            gs["round_idx"] = new_ridx
            gs["clue_idx"] = int(nci)
            gs["category"] = nctx["category"]
            gs["category_color"] = category_color_for(nctx["category"])
            gs["clue"] = nctx["clue"]
            _gs_set_target(gs, ntgt)
            gs["level"] = int(nctx.get("level", 1))
            gs["word_count"] = int(nctx.get("word_count", 1))
            gs["word_passes"] = 0
            gs["word_rot_passers"] = []
            gs["high_heat_85_count"] = 0
            gs["free_hint_rot_given"] = False
            gs["free_hint_85_given"] = False
            gs["free_hint_punish_given"] = False
            gs["word_strikes"] = 0
            gs["strikes_to_rotate"] = TRIALS_MAX_PUNISHMENTS_PER_CATEGORY
            gs["max_word_turns"] = _trials_word_turn_cap(len(alive_after))
            gs["siblings_used"] = 0
            # Multiplayer 2-Hint Cap — NO refill on strike rotation; only Exact Forge restores +1 hint (cap 2)
            gs["bellows_used"] = max(0, min(TRIALS_MAX_BELLOWS, int(gs.get("bellows_used", 0))))
            gs["hints"] = []
            gs["guesses"] = []
            gs["last_word_heat"] = 0
            gs["last_word_tier"] = 0
            gs["last_word_text"] = ""
            gs["last_word_by"] = ""
            gs["rising_streak"] = 0
            gs["pass_heat"] = _trials_pass_heat(gs["level"], "easy", 0)
            _gs_set_seen_targets(gs, seen)
            gs["recent_cats"] = rcats[-20:]
            ev_txt = f"MASTER STRUCK {victim['name']} ({dmg_txt}{quench_tag}{sd_end_tag}) · Word was “{target.upper()}” · New Category!"
            prev_tgt = target
        else:
            # 1st punishment on this category -> automatically reveal 1 Free Hint!
            gs["word_strikes"] = new_strikes
            gs["strikes_to_rotate"] = strikes_limit
            if not gs.get("free_hint_punish_given") and clue_idx < len(engine["clues"]) and target in engine["clues"][clue_idx]["rel"]:
                p_ctx = build_ctx(engine, clue_idx, target)
                fh_p = _trials_pick_free_hint(p_ctx, gs, "FREE · PUNISH")
                if fh_p:
                    hints_cur = list(gs.get("hints") or [])
                    hints_cur.append(fh_p)
                    gs["hints"] = hints_cur
                    gs["free_hint_punish_given"] = True
                    gs["free_hint_rot_given"] = True
                    punish_free_hint = "PUNISHMENT"
            fh_tag = " · FREE HINT REVEALED!" if punish_free_hint else ""
            ev_txt = f"MASTER STRUCK {victim['name']} ({dmg_txt}{quench_tag}{sd_end_tag}){fh_tag} · {nxt['name']}'s turn!"
            prev_tgt = ""

        gs["last_event"] = {
            "id": ev_id,
            "kind": "punish",
            "player_id": victim_id,
            "player_name": victim["name"],
            "seat_idx": int(victim.get("seat_idx", 0)),
            "text": ev_txt,
            "word": prev_tgt,
            "heat": 0,
            "badges": [],
            "closest_words": [],
            "prev_target": prev_tgt,
            "rotated_by_strikes": bool(should_rotate),
            "free_hint": punish_free_hint,
            "dmg_short": dmg_short,
            "dmg_purple": dmg_purple,
            "quenched": not still_alive,
            "ts": now_ms,
        }

    # Embed victim's authoritative heart loss & alive status atomically into trial_rooms.game_state!
    gs["p_state"] = _safe_build_player_combat_state(players_next)

    upd_room, u_err, conflict = trials_store.update_room_game_state_atomic(
        code, int(room.get("version", 1)), status=new_status, game_state=gs
    )
    if conflict or not upd_room:
        fresh_snap, _ = trials_store.get_room_state(code)
        if fresh_snap and isinstance(fresh_snap.get("room"), dict):
            f_room = fresh_snap["room"]
            f_gs = f_room.get("game_state") or {}
            if f_room.get("status") == "playing" and int(f_gs.get("turn_seq", 0)) == int(expected_turn_seq or 0):
                return _trials_resolve_timeout(
                    code, expected_turn_seq, last_word="", prefetched_snap=None, caller_id=caller_id
                )
        return fresh_snap, ""
    if u_err:
        return None, u_err

    # Sync trial_players in background using main-thread credentials (p_state already committed atomically!)
    trials_store.update_player_game_state_async(code, victim_id, v_patch)
    return {"room": upd_room, "players": players_next}, ""


def _trials_enforce_live_state(code: str, snap: dict | None) -> dict | None:
    """
    Safety enforcer called on sync: if a playing match has <=1 alive apprentice
    or 0 alive humans (e.g. after a player leaves or disconnects), finish immediately;
    if the active player left while >=2 remain alive, pass the turn cleanly.
    """
    if not snap or not isinstance(snap.get("room"), dict):
        return snap
    room = snap["room"]
    if room.get("status") != "playing":
        return snap
    players = _safe_overlay_player_combat_state(room, snap.get("players") or [])
    if not players:
        return snap
    gs = dict(room.get("game_state") or {})
    alive_now = [p for p in players if p.get("alive")]

    if len(alive_now) <= 1:
        champ = _trials_pick_leading_survivor(alive_now, players[0])
        target = _gs_get_target(gs)
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["winner_id"] = champ["player_id"]
        gs["winner_name"] = champ["name"]
        gs["win_reason"] = "last_standing"
        gs["prev_round_reveal"] = {
            "word": target,
            "category": str(gs.get("category", "") or ""),
            "clue": str(gs.get("clue", "") or ""),
            "reason": "win",
            "by": champ["name"],
            "round_idx": int(gs.get("round_idx", 1)),
        }
        upd_room, _, conflict = trials_store.update_room_game_state_atomic(
            code, int(room.get("version", 1)), status="finished", game_state=gs
        )
        if conflict or not upd_room:
            fresh, _ = trials_store.get_room_state(code)
            return fresh or snap
        return {"room": upd_room, "players": players}

    # If the active player left the room mid-turn, pass turn cleanly to next alive player
    active_id = str(gs.get("active_player_id", "") or "")
    if active_id and not any(p.get("player_id") == active_id and p.get("alive") for p in players):
        nxt = alive_now[0]
        now_ms = int(time.time() * 1000)
        settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
        next_fuse = _trials_fuse_sec(int(settings.get("fuse_sec", 16)), int(gs.get("word_passes", 0)), sudden_death=bool(gs.get("sudden_death", False)))
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["active_player_id"] = nxt["player_id"]
        gs["active_seat_idx"] = int(nxt.get("seat_idx", 0))
        gs["active_name"] = nxt["name"]
        gs["fuse_sec"] = next_fuse
        gs["turn_started_ms"] = now_ms
        gs["turn_deadline_ms"] = now_ms + int(next_fuse * 1000) + 900
        upd_room, _, conflict = trials_store.update_room_game_state_atomic(
            code, int(room.get("version", 1)), status="playing", game_state=gs
        )
        if not conflict and upd_room:
            return {"room": upd_room, "players": players}

    # Server-side bot watchdog: if host disconnected/backgrounded during a bot's turn, auto-run bot!
    t_seq_cur = int(gs.get("turn_seq", 0) or 0)
    now_ms_enf = int(time.time() * 1000)
    active_pl_enf = next((p for p in players if p.get("player_id") == active_id), None)
    turn_started_enf = int(gs.get("turn_started_ms", 0) or 0)
    if (
        active_pl_enf
        and active_pl_enf.get("is_bot")
        and active_pl_enf.get("alive")
        and t_seq_cur > 0
        and turn_started_enf > 0
        and now_ms_enf > turn_started_enf + TRIALS_BOT_STALL_MS
    ):
        bot_snap, _ = _trials_run_bot_turn(code, t_seq_cur, prefetched_snap=snap)
        if bot_snap:
            return bot_snap

    # Auto-resolve severely overdue turn on sync so a player's timer can NEVER extend indefinitely!
    dl_ms = int(gs.get("turn_deadline_ms", 0) or 0)
    if dl_ms > 0 and t_seq_cur > 0 and now_ms_enf > dl_ms + 3100:
        to_snap, _ = _trials_resolve_timeout(code, t_seq_cur)
        if to_snap:
            return to_snap
    return snap


def _trials_run_bot_turn(code: str, expected_turn_seq: int, prefetched_snap: dict | None = None) -> tuple:
    """Pick a realistic word for an AI Apprentice Bot and run it through the authoritative scorer."""
    if prefetched_snap and isinstance(prefetched_snap, dict):
        snap, err = prefetched_snap, ""
    else:
        snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    players = snap["players"]
    if room.get("status") != "playing":
        return snap, ""
    gs = dict(room.get("game_state") or {})
    if int(gs.get("turn_seq", 0)) != int(expected_turn_seq or 0):
        if prefetched_snap is not None:
            return _trials_run_bot_turn(code, expected_turn_seq, prefetched_snap=None)
        return snap, ""

    alive_now = [p for p in players if p.get("alive")]
    if len(alive_now) <= 1:
        champ = _trials_pick_leading_survivor(alive_now, players[0])
        now_ms = int(time.time() * 1000)
        target = _gs_get_target(gs)
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["winner_id"] = champ["player_id"]
        gs["winner_name"] = champ["name"]
        gs["win_reason"] = "last_standing"
        gs["prev_round_reveal"] = {
            "word": target,
            "category": str(gs.get("category", "") or ""),
            "clue": str(gs.get("clue", "") or ""),
            "reason": "win",
            "by": champ["name"],
            "round_idx": int(gs.get("round_idx", 1)),
        }
        upd_room, _, _ = trials_store.update_room_game_state_atomic(
            code, int(room.get("version", 1)), status="finished", game_state=gs
        )
        return ({"room": upd_room or room, "players": players}, "")

    bot_id = str(gs.get("active_player_id", "") or "")
    bot = next((p for p in players if p.get("player_id") == bot_id and p.get("is_bot") and p.get("alive")), None)
    if not bot:
        return snap, ""

    target = _gs_get_target(gs)
    clue_idx = int(gs.get("clue_idx", 0) or 0)
    if clue_idx >= len(engine["clues"]) or target not in engine["clues"][clue_idx]["rel"]:
        return snap, ""
    ctx = build_ctx(engine, clue_idx, target)
    guesses = list(gs.get("guesses") or [])
    tried = [g.get("word", "") for g in guesses]
    bot_tries_this_word = sum(1 for g in guesses if g.get("player_id") == bot_id and not g.get("passed"))
    pass_h = int(gs.get("pass_heat", 46))

    def _ok(w: str) -> bool:
        if not w or any(same_word(w, x) for x in tried):
            return False
        u, _, _ = phrase_vector(engine, w)
        return u is not None or same_word(w, target)

    raw_pool = []
    for w in list(ctx.get("core", [])) + list(ctx.get("desc", [])) + list(ctx.get("loose", [])):
        if _ok(w) and w not in raw_pool:
            raw_pool.append(w)
    if len(raw_pool) < 4:
        for cw in closest_words_for_ctx(ctx, engine, k=6):
            w = cw.get("word", "")
            if _ok(w) and w not in raw_pool:
                raw_pool.append(w)

    pass_pool = []
    for w in raw_pool[:14]:
        try:
            if int(score_guess(engine, ctx, w)["heat"]) >= pass_h:
                pass_pool.append(w)
        except Exception:
            pass

    roll = random.random()
    chosen = ""
    pass_chance = 0.88 if bot_tries_this_word >= 1 else 0.72
    if roll < 0.12 and int(gs.get("word_passes", 0)) >= 2 and _ok(target):
        chosen = target
    elif roll < pass_chance and pass_pool:
        chosen = random.choice(pass_pool[:8])
    elif roll < pass_chance and raw_pool:
        chosen = random.choice(raw_pool[:8])

    if not chosen:
        sibs = [w for w in list(ctx.get("siblings", set())) if _ok(w)]
        if sibs and random.random() < 0.45:
            chosen = random.choice(sibs)
        else:
            fallback_words = ["stone", "cloud", "river", "glass", "wheel", "lantern", "shadow", "forest", "copper", "bridge", "ember", "silver"]
            cands = [w for w in fallback_words if _ok(w)]
            chosen = random.choice(cands) if cands else (pass_pool[0] if pass_pool else target)

    return _trials_resolve_guess(code, bot_id, chosen, prefetched_snap=snap)



def _trials_admin_eliminate(code: str, target_id: str, prefetched_snap: dict | None = None) -> tuple:
    """Admin-only instant elimination of any alive player (bot or human) in an active MoltenTrials match."""
    if not target_id:
        return None, "No target player selected."
    if prefetched_snap and isinstance(prefetched_snap, dict):
        snap, err = prefetched_snap, ""
    else:
        snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    if room.get("status") != "playing":
        return snap, "Trial is not active."
    players = _safe_overlay_player_combat_state(room, snap.get("players") or [])
    victim = next((p for p in players if p.get("player_id") == target_id and p.get("alive")), None)
    if not victim:
        return snap, "That player is already eliminated."

    gs = dict(room.get("game_state") or {})
    now_ms = int(time.time() * 1000)
    target_word = _gs_get_target(gs)
    v_patch = {
        "lives_left": 0,
        "golden_lives": 0,
        "alive": False,
        "explosions": int(victim.get("explosions", 0) or 0) + 1,
        "last_guess": {
            "word": "ADMIN KO",
            "heat": 0,
            "tier": 0,
            "passed": False,
            "punished": True,
            "ts": now_ms,
        },
    }
    players_next = [dict(p) for p in players]
    victim_next = next((p for p in players_next if p.get("player_id") == target_id), None)
    if victim_next is not None:
        victim_next.update(v_patch)
    else:
        victim_next = dict(victim)
        victim_next.update(v_patch)

    alive_after = [p for p in players_next if p.get("alive")]
    settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
    ev_id = int((gs.get("last_event") or {}).get("id", 0)) + 1

    if len(alive_after) <= 1:
        champ = _trials_pick_leading_survivor(alive_after, victim_next)
        new_status = "finished"
        gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
        gs["prev_round_reveal"] = {
            "word": target_word,
            "category": str(gs.get("category", "") or ""),
            "clue": str(gs.get("clue", "") or ""),
            "reason": "win",
            "by": victim["name"],
            "round_idx": int(gs.get("round_idx", 1)),
        }
        gs["winner_id"] = champ["player_id"]
        gs["winner_name"] = champ["name"]
        gs["win_reason"] = "last_standing"
        ev_txt = f"[ADMIN] Eliminated {victim['name']} · {champ['name']} WINS!"
        gs["last_event"] = {
            "id": ev_id,
            "kind": "win",
            "player_id": target_id,
            "player_name": victim["name"],
            "seat_idx": int(victim.get("seat_idx", 0)),
            "text": ev_txt,
            "word": target_word,
            "heat": 0,
            "badges": [],
            "closest_words": [],
            "prev_target": target_word,
            "dmg_short": "ADMIN KO",
            "dmg_purple": False,
            "quenched": True,
            "ts": now_ms,
        }
    else:
        new_status = "playing"
        was_active = str(gs.get("active_player_id", "") or "") == target_id
        if was_active:
            nxt = _trials_next_alive(players_next, target_id) or alive_after[0]
            base_f = int(settings.get("fuse_sec", 16))
            next_fuse = _trials_fuse_sec(base_f, int(gs.get("word_passes", 0)))
            gs["turn_seq"] = int(gs.get("turn_seq", 1)) + 1
            gs["active_player_id"] = nxt["player_id"]
            gs["active_seat_idx"] = int(nxt.get("seat_idx", 0))
            gs["active_name"] = nxt["name"]
            gs["fuse_sec"] = next_fuse
            gs["turn_started_ms"] = now_ms
            gs["turn_deadline_ms"] = now_ms + int(next_fuse * 1000) + 450
            ev_txt = f"[ADMIN] Eliminated {victim['name']} · {nxt['name']}'s turn!"
        else:
            ev_txt = f"[ADMIN] Eliminated {victim['name']}!"
        gs["last_event"] = {
            "id": ev_id,
            "kind": "punish",
            "player_id": target_id,
            "player_name": victim["name"],
            "seat_idx": int(victim.get("seat_idx", 0)),
            "text": ev_txt,
            "word": "",
            "heat": 0,
            "badges": [],
            "closest_words": [],
            "prev_target": "",
            "rotated_by_strikes": False,
            "dmg_short": "ADMIN KO",
            "dmg_purple": False,
            "quenched": True,
            "ts": now_ms,
        }

    gs["p_state"] = _safe_build_player_combat_state(players_next)
    upd_room, u_err, conflict = trials_store.update_room_game_state_atomic(
        code, int(room.get("version", 1)), status=new_status, game_state=gs
    )
    if conflict or not upd_room:
        if prefetched_snap is not None:
            return _trials_admin_eliminate(code, target_id, prefetched_snap=None)
        return trials_store.get_room_state(code)
    if u_err:
        return None, u_err

    trials_store.update_player_game_state_async(code, target_id, v_patch)
    return {"room": upd_room, "players": players_next}, ""


def _trials_rematch(code: str, actor_id: str) -> tuple:
    snap, err = trials_store.get_room_state(code)
    if err or not snap:
        return None, err or "Room not found."
    room = snap["room"]
    if room.get("host_id") != actor_id:
        return None, "Only the Host can return the party to the Lobby."
    settings = room.get("settings") if isinstance(room.get("settings"), dict) else dict(trials_store.DEFAULT_SETTINGS)
    start_hearts = int(settings.get("start_hearts", 3))
    _, _, fresh_players = trials_store.reset_room_players_for_match(code, start_hearts, mark_ready=True)
    now_ms = int(time.time() * 1000)
    gs = {"round_idx": 0, "feed": [], "exited_spirits": [], "p_state": {}}
    restore_seats = max(2, len(fresh_players or snap.get("players") or []), int(settings.get("max_seats", 6)))
    upd_room, _, _ = trials_store.update_room_game_state_atomic(
        code, int(room.get("version", 1)), status="waiting", game_state=gs, max_seats=restore_seats
    )
    if upd_room and fresh_players:
        return {"room": upd_room, "players": fresh_players}, ""
    return trials_store.get_room_state(code)


def _sanitize_trials_room_for_client(room: dict | None) -> dict | None:
    """Never expose secret target while playing; attach server-computed turn_remaining_ms for zero clock drift!"""
    if not isinstance(room, dict):
        return room
    out = dict(room)
    gs = room.get("game_state")
    if isinstance(gs, dict):
        safe_gs = dict(gs)
        safe_gs.pop("target_enc", None)
        safe_gs.pop("seen_targets_enc", None)
        if room.get("status") == "playing":
            safe_gs.pop("target", None)
            safe_gs.pop("seen_targets", None)
            dl = int(safe_gs.get("turn_deadline_ms", 0) or 0)
            now_ms = int(time.time() * 1000)
            safe_gs["turn_remaining_ms"] = max(0, dl - now_ms) if dl else int(float(safe_gs.get("fuse_sec", 16)) * 1000)
        out["game_state"] = safe_gs
    return out


def handle_admin_cmd(cmd: str) -> None:
    """Admin Mode developer triggers for testing game states, streaks, power-ups, timers, and dailies."""
    if not is_admin_active():
        return
    if cmd == "force_home":
        reset_to_home()
        trigger_sfx("ready")
        set_home_toast("admin", "[ADMIN] Returned to Main Menu.")
        return
    g, r, s = ss.game, ss.round, ss.settings

    if cmd == "reveal_target":
        if r and r.get("target"):
            set_flash("auto", f"[ADMIN] Secret word: “{r['target'].upper()}”")
            trigger_sfx("hint")
    elif cmd == "auto_solve":
        if ss.phase == "play" and r and r.get("target"):
            submit_guess(r["target"], force_accept=True)
        elif ss.phase == "reveal" and r and r.get("target"):
            ss.round["start_ts"] = time.time()
            ss.phase = "play"
            submit_guess(r["target"], force_accept=True)
    elif cmd == "force_fail":
        if ss.phase in ("play", "reveal") and r:
            if not r.get("start_ts"):
                r["start_ts"] = time.time()
            ss.phase = "play"
            finish_round("attempts")
    elif cmd == "trigger_strike_rush":
        if not g or g.get("fixed_rounds"):
            start_game("unlimited", ss.player.get("name", "ADMIN"), force_skip_intro=True, difficulty="normal")
            g, r, s = ss.game, ss.round, ss.settings
        g["strike_rush_active"] = True
        g["strike_rush_forges"] = 0
        g["strike_rush_charge"] = 0
        g["streak"] = max(int(g.get("streak", 0)), STRIKE_RUSH_TRIGGER_FORGES)
        begin_round()
        set_flash("auto", "[ADMIN] ⚡ STRIKE RUSH ACTIVATED (5 FORGES · +0.5x · +2 STREAK)!")
        trigger_sfx("powerup_ready")
    elif cmd == "trigger_powerup":
        if not g or g.get("fixed_rounds"):
            start_game("unlimited", ss.player.get("name", "ADMIN"), force_skip_intro=True, difficulty="normal")
            g, r, s = ss.game, ss.round, ss.settings
        cur_req = max(POWERUP_STREAK_MIN, int(g.get("upgrade_req", POWERUP_STREAK_START)))
        g["upgrade_triggered_req"] = cur_req
        g["upgrade_prog"] = 0
        g["upgrade_req"] = max(POWERUP_STREAK_MIN, cur_req - 1)
        g["streak"] = int(g.get("streak", 0)) + cur_req
        t_info = streak_tier_info(g["streak"], g["bonus_mult"])
        g["best_streak"] = max(g["best_streak"], g["streak"])
        g["best_streak_tier"] = max(g["best_streak_tier"], t_info["idx"])
        g["pending_powerup"] = True
        if r:
            r.setdefault("reason", "solved")
            r.setdefault("solved", True)
            r.setdefault("elapsed", 3.0)
            r.setdefault("points", 100.0)
            r.setdefault("speed_bonus", 9.0)
            r.setdefault("strike_bonus", 20.0)
            r.setdefault("streak_bonus", 40.0)
            r.setdefault("streak_eval", "ADMIN MILESTONE!")
            r.setdefault("streak_grade", "high1")
            r.setdefault("best_tier", 6)
        ss.phase = "powerup"
        trigger_sfx("powerup_ready")
    elif cmd == "add_streak":
        if g and not g.get("fixed_rounds"):
            g["streak"] = int(g.get("streak", 0)) + 5
            t_info = streak_tier_info(g["streak"], g["bonus_mult"])
            g["best_streak"] = max(g["best_streak"], g["streak"])
            g["best_streak_tier"] = max(g["best_streak_tier"], t_info["idx"])
            g["streak_event_id"] += 1
            g["last_streak_cue"] = {
                "id": g["streak_event_id"], "kind": "tier_up",
                "eval_label": "ADMIN +5 STREAK", "grade": "high1",
                "streak": g["streak"], "tier_idx": t_info["idx"],
                "tier_name": t_info["name"], "mult": t_info["mult"],
                "bonus_mult": g["bonus_mult"], "color": t_info["color"],
                "strike_bonus": 0.0, "bonus": 0.0, "broken_from": 0, "new_record": False,
            }
            set_flash("auto", f"[ADMIN] Streak boosted to x{g['streak']} ({t_info['name']})!")
            trigger_sfx("powerup_pick")
            trigger_fx("crit_strike", heat=100, intensity=min(4, max(1, t_info["idx"] - 1)), label=f"STREAK x{g['streak']}!")
    elif cmd == "break_streak":
        if g and not g.get("fixed_rounds"):
            prev = int(g.get("streak", 0))
            g["streak"] = 0
            g["bonus_mult"] = 0.0
            g["upgrade_req"] = POWERUP_STREAK_START
            g["upgrade_prog"] = 0
            g["strike_rush_active"] = False
            g["strike_rush_charge"] = 0
            g["strike_rush_forges"] = 0
            g["streak_event_id"] += 1
            g["last_streak_cue"] = {
                "id": g["streak_event_id"], "kind": "broken",
                "eval_label": "STREAK BROKEN!", "grade": "broken",
                "streak": 0, "tier_idx": 0, "tier_name": "COLD IRON",
                "mult": 1.0, "bonus_mult": 0.0, "color": "#FF3B3B",
                "strike_bonus": 0.0, "bonus": 0.0, "broken_from": max(1, prev), "new_record": False,
            }
            set_flash("warn", "[ADMIN] Streak broken!")
            trigger_fx("stagger_quench", heat=0, intensity=2, label="STREAK BROKEN!")
            trigger_sfx("streak_broken")
    elif cmd == "add_gold_heart":
        if g and not g.get("fixed_rounds"):
            g["golden_lives"] = min(MAX_GOLDEN_LIVES, int(g.get("golden_lives", 0)) + 1)
            set_flash("auto", f"[ADMIN] Golden Hearts: {g['golden_lives']}/{MAX_GOLDEN_LIVES}")
            trigger_sfx("powerup_pick")
    elif cmd == "add_hints":
        if g and g.get("staged_hints") and r:
            r["attempts_used"] = max(0, int(r["attempts_used"]) - 5)
            set_flash("auto", f"[ADMIN] Restored +5 tries ({int(s['attempts']) - int(r['attempts_used'])} left)")
            trigger_sfx("hint")
        elif g:
            g["hints_left"] = int(g.get("hints_left", 0)) + 3
            g["hints_total"] = max(int(g.get("hints_total", 0)), g["hints_left"])
            set_flash("auto", f"[ADMIN] Added +3 free hints ({g['hints_left']} left)")
            trigger_sfx("hint")
    elif cmd == "force_auto_hint":
        if ss.phase == "play" and r and g and not g.get("no_clues"):
            r["auto_hint_used"] = False
            grant_auto_hint(play_sfx=True)
    elif cmd == "force_correction":
        if ss.phase == "play" and r:
            sugg = "forge"
            ss.corr_id += 1
            ss.pending_correction = {"id": ss.corr_id, "raw": "forgg", "suggested": sugg}
            trigger_sfx("hint")
    elif cmd == "low_timer":
        if ss.phase == "play" and r and s and _round_time_limit() > 0:
            resume_round_timer()
            r["start_ts"] = time.time() - max(0.0, float(_round_time_limit()) - 5.2)
            set_flash("warn", "[ADMIN] Timer set to 5s!")
            trigger_sfx("invalid")
    elif cmd == "reset_dailies":
        ss.player.pop("daily", None)
        ss.player.pop("daily_word", None)
        ss.player.pop("gacha_daily_claimed", None)
        save_player()
        set_flash("auto", "[ADMIN] Today's Daily Word & Daily Quickplay unlocked!")
        trigger_sfx("ready")
    elif cmd == "trigger_gacha":
        award_gacha_spin("ADMIN FORGE VAULT SPIN", auto_open=True)
        trigger_sfx("powerup_ready")
    elif cmd == "test_trials":
        res = trials_store.run_diagnostics()
        set_home_toast("admin" if res["ok"] else "info", res["msg"])
        set_trials_feedback("ok" if res["ok"] else "error", res["msg"])
        trigger_sfx("powerup_pick" if res["ok"] else "invalid")
    elif cmd == "reset_tutorials":
        ss.player["seen_ui_tour"] = False
        ss.player["seen_features"] = {}
        ss.player["skip_feature_tips"] = False
        ss.player["skip_unl_intro"] = False
        save_player()
        set_flash("auto", "[ADMIN] All tutorials & feature tips reset!")
        trigger_sfx("ready")



def import_local_record(payload) -> None:
    """Safely validate & import a user's exported Anvillion JSON backup into their local/cloud record."""
    if is_daily_locked():
        set_data_feedback("error", "Finish today's Daily run before importing a backup.")
        trigger_sfx("invalid")
        return
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except Exception:
            set_data_feedback("error", "Invalid JSON format. Please select a valid Anvillion backup file.")
            trigger_sfx("invalid")
            return
    if not isinstance(payload, dict):
        set_data_feedback("error", "Invalid backup file: expected a JSON object.")
        trigger_sfx("invalid")
        return

    prof = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
    if not isinstance(prof, dict):
        set_data_feedback("error", "Backup does not contain a valid Anvillion profile.")
        trigger_sfx("invalid")
        return

    matched = {k: prof[k] for k in IMPORTABLE_PROFILE_KEYS if k in prof}
    if not matched:
        set_data_feedback("error", "No recognized Anvillion record fields found in this file.")
        trigger_sfx("invalid")
        return

    # Preserve current session's admin status (never allow JSON import to escalate or strip admin!)
    prev_adm_u = bool(ss.player.get("admin_unlocked", False))
    prev_adm_m = bool(ss.player.get("admin_mode", False))
    prev_adm_s = bool(ss.player.get("admin_super", False))
    prev_adm_c = str(ss.player.get("admin_code_used", "") or "")
    prev_name = str(ss.player.get("name", "") or "SMITH")

    apply_profile_blob(matched, fallback_name=prev_name, trust_privileged=False)
    if prev_adm_u:
        ss.player["admin_unlocked"] = True
        ss.player["admin_mode"] = prev_adm_m
        ss.player["admin_super"] = prev_adm_s
        if prev_adm_c:
            ss.player["admin_code_used"] = prev_adm_c
    else:
        ss.player.pop("admin_unlocked", None)
        ss.player.pop("admin_mode", None)
        ss.player.pop("admin_super", None)
        ss.player.pop("admin_code_used", None)

    # Ensure guest session becomes ready if not already signed in
    if not ss.auth.get("ready"):
        ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
        ss.auth_rev += 1

    save_player()
    pstats = ensure_stats(ss.player)
    ds = daily_streak_info(ss.player)
    trigger_sfx("powerup_pick")
    set_data_feedback(
        "ok",
        f"Imported {ss.player.get('name', 'SMITH')}'s record! "
        f"({pstats.get('games_played', 0)} games · {pstats.get('words_forged', 0)} forged · {ds.get('count', 0)}-day flame)"
    )


def handle_event(ev: dict) -> None:
    a = ev.get("action")
    if a in ("sync_profile", "sync_session"):
        hydrate_browser_session(ev)
        if ev.get("fresh_home"):
            if ss.trials_code:
                try:
                    trials_store.leave_room_async(ss.trials_code, get_trials_player_id())
                except Exception:
                    pass
                _apply_trials_snapshot(None)
            reset_to_home()
    elif a == "auth_guest":
        nick, n_err = validate_public_nickname(ev.get("nickname", ""), allow_reserved=is_admin_active())
        if n_err:
            set_auth_feedback("error", n_err, "guest")
            return
        # Keep any guest stats if already a guest in this browser; preserve pre-login onboarding prefs (button style & tour)
        if ss.auth.get("mode") != "guest":
            pre_chosen = bool(ss.player.get("button_style_chosen", False))
            pre_simple = bool(ss.player.get("simple_buttons", False))
            pre_tour = bool(ss.player.get("seen_ui_tour", False))
            g_in = ev.get("guest_profile") if isinstance(ev.get("guest_profile"), dict) else {}
            apply_profile_blob(g_in, fallback_name=nick, trust_privileged=False)
            if pre_chosen and not g_in.get("button_style_chosen"):
                ss.player["button_style_chosen"] = True
                ss.player["simple_buttons"] = pre_simple
            if pre_tour and not g_in.get("seen_ui_tour"):
                ss.player["seen_ui_tour"] = True
        ss.player["name"] = nick
        ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
        ss.auth_rev += 1
        ss.auth_force_open = False
        ss.auth_cleared = False
        _submit_pending_lb_entry_if_any()
        save_player(async_cloud=True)
        set_auth_feedback("ok", f"Welcome to the Forge, {nick}!", "guest")
    elif a == "claim_lb_score":
        ok_rl, wait_s = _check_rate_limit("claim_lb", max_hits=4, window_sec=60.0, min_gap_sec=2.0)
        if not ok_rl:
            set_flash("warn", f"Too fast — wait {wait_s}s before posting again.")
            return
        nick, n_err = validate_public_nickname(ev.get("nickname", ""), allow_reserved=is_admin_active())
        if n_err:
            set_flash("warn", n_err)
            trigger_sfx("invalid")
            return
        ss.player["name"] = nick
        if not ss.auth.get("ready"):
            ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
            ss.auth_rev += 1
            ss.auth_cleared = False
        if ss.game:
            ss.game["name"] = nick
        _submit_pending_lb_entry_if_any()
        save_player(async_cloud=True)
        trigger_sfx("powerup_pick")
    elif a == "auth_login":
        ok_rl, wait_s = _check_rate_limit("auth_login", max_hits=8, window_sec=120.0, min_gap_sec=1.5)
        if not ok_rl:
            set_auth_feedback("error", f"Too many login attempts. Try again in {wait_s}s.", "login")
            return
        ident = str(ev.get("nickname") or ev.get("email") or "").strip()
        res = auth_store.login(ident, str(ev.get("password", "")))
        if not res.get("ok"):
            set_auth_feedback("error", res.get("error", "Login failed."), "login")
            return
        cloud_blob = auth_store.load_cloud_profile(res["user_id"], res["access_token"])
        apply_profile_blob(cloud_blob, fallback_name=res.get("nickname", "SMITH"), trust_privileged=True)
        ss.auth = {
            "ready": True,
            "mode": "account",
            "user_id": res["user_id"],
            "email": res["email"],
            "access_token": res["access_token"],
            "refresh_token": res["refresh_token"],
        }
        ss.auth_rev += 1
        ss.auth_force_open = False
        ss.auth_cleared = False
        _submit_pending_lb_entry_if_any()
        save_player(async_cloud=True)
        set_auth_feedback("ok", f"Welcome back, {ss.player.get('name', 'SMITH')}!", "login")
    elif a == "auth_signup":
        ok_rl, wait_s = _check_rate_limit("auth_signup", max_hits=3, window_sec=120.0, min_gap_sec=3.0)
        if not ok_rl:
            set_auth_feedback("error", f"Please wait {wait_s}s before creating another account.", "signup")
            return
        nick, n_err = validate_public_nickname(ev.get("nickname", ""), allow_reserved=is_admin_active())
        if n_err:
            set_auth_feedback("error", n_err, "signup")
            return
        pw = str(ev.get("password", ""))
        cpw = str(ev.get("confirm_password", ""))
        res = auth_store.signup(nick, pw, cpw)
        if not res.get("ok"):
            set_auth_feedback("error", res.get("error", "Sign up failed."), "signup")
            return
        # Carry over current guest progress (and pre-login button style / tour prefs) into their brand-new account!
        pre_chosen = bool(ss.player.get("button_style_chosen", False))
        pre_simple = bool(ss.player.get("simple_buttons", False))
        pre_tour = bool(ss.player.get("seen_ui_tour", False))
        carry = dict(ss.player) if ss.auth.get("mode") == "guest" else {}
        apply_profile_blob(carry, fallback_name=nick, trust_privileged=True)
        if pre_chosen and not carry.get("button_style_chosen"):
            ss.player["button_style_chosen"] = True
            ss.player["simple_buttons"] = pre_simple
        if pre_tour and not carry.get("seen_ui_tour"):
            ss.player["seen_ui_tour"] = True
        ss.player["name"] = nick
        ss.auth = {
            "ready": True,
            "mode": "account",
            "user_id": res["user_id"],
            "email": res["email"],
            "access_token": res["access_token"],
            "refresh_token": res["refresh_token"],
        }
        ss.auth_rev += 1
        ss.auth_force_open = False
        ss.auth_cleared = False
        _submit_pending_lb_entry_if_any()
        save_player(async_cloud=True)
        set_auth_feedback("ok", f"Account forged! Welcome, {nick}!", "signup")
    elif a == "auth_forgot":
        ok_rl, wait_s = _check_rate_limit("auth_forgot", max_hits=3, window_sec=180.0, min_gap_sec=5.0)
        if not ok_rl:
            set_auth_feedback("error", f"Please wait {wait_s}s before requesting another reset email.", "forgot")
            return
        res = auth_store.forgot_password(str(ev.get("email", "")))
        if not res.get("ok"):
            set_auth_feedback("error", res.get("error", "Could not send reset email."), "forgot")
        else:
            set_auth_feedback("info", res.get("message", "Reset email sent!"), "forgot")
    elif a == "auth_logout":
        if is_daily_locked():
            set_flash("warn", "Finish today's Daily run before signing out!")
            trigger_sfx("invalid")
            return
        reset_to_home()
        ss.player = {}
        ss.cfg = dict(DEFAULT_CFG)
        ensure_stats(ss.player)
        ss.auth = {"ready": False, "mode": "", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
        ss.auth_rev += 1
        ss.player_rev += 1
        ss.auth_force_open = False
        ss.auth_cleared = True
        set_auth_feedback("info", "Signed out. Log in or enter as Guest to continue.", "guest")
    elif a == "choose_unl":
        if is_daily_locked():
            set_flash("warn", "Finish today's Daily run before switching modes!")
            trigger_sfx("invalid")
            return
        open_difficulty_select(str(ev.get("name", "")), pack_id=str(ev.get("pack_id", "")), pack_ids=ev.get("pack_ids") if isinstance(ev.get("pack_ids"), list) else None)
    elif a == "pick_diff":
        diff_id = str(ev.get("difficulty", "normal"))
        if diff_id == "cancel":
            if ss.phase == "difficulty":
                ss.pending_unl_pack_id = ""
                ss.pending_unl_pack_ids = []
                ss.phase = "home"
        else:
            if is_daily_locked():
                set_flash("warn", "Finish today's Daily run before switching modes!")
                trigger_sfx("invalid")
                return
            raw_pids = ev.get("pack_ids") if isinstance(ev.get("pack_ids"), list) else None
            raw_pid = str(ev.get("pack_id", "") or "").strip()
            pids = _normalize_pack_ids(ss.get("pending_unl_pack_ids") or raw_pids, pack_id=ss.pending_unl_pack_id or raw_pid)
            pid = pids[0] if pids else ""
            if diff_id == "custom" and any(k in ev for k in ("time", "lives", "hints")):
                ss.cfg = {
                    "time": int(min(120, max(10, ev.get("time", ss.cfg["time"])))),
                    "attempts": ATTEMPTS_FIXED,
                    "lives": int(min(10, max(1, ev.get("lives", ss.cfg["lives"])))),
                    "hints": int(min(20, max(0, ev.get("hints", ss.cfg["hints"])))),
                }
                save_player(async_cloud=True)
            ss.pending_unl_pack_id = ""
            ss.pending_unl_pack_ids = []
            mode_to_run = "pack_unlimited" if pids else "unlimited"
            req_name = str(ev.get("name", "") or "").strip()[:20]
            start_game(
                mode_to_run,
                ss.pending_unl_name or req_name or ss.player.get("name", "PLAYER"),
                pack_id=pid,
                pack_ids=pids,
                difficulty=diff_id,
            )
    elif a == "start":
        if is_daily_locked():
            set_flash("warn", "Finish today's Daily run before starting another mode!")
            trigger_sfx("invalid")
            return
        mode = str(ev.get("mode", "daily" if ev.get("daily") else "unlimited"))
        if mode == "unlimited" and not ev.get("difficulty"):
            open_difficulty_select(str(ev.get("name", "")))
        else:
            start_game(
                mode,
                str(ev.get("name", "")),
                archive_date=str(ev.get("archive_date", "")),
                pack_id=str(ev.get("pack_id", "")),
                pack_ids=ev.get("pack_ids") if isinstance(ev.get("pack_ids"), list) else None,
                difficulty=str(ev.get("difficulty", "normal")),
            )
    elif a == "intro_done" and ss.phase == "intro":
        if bool(ev.get("skip")):
            ss.player["skip_unl_intro"] = True
            save_player(async_cloud=True)
        trigger_sfx("start")
        begin_round()
    elif a == "pref":
        k = str(ev.get("key", ""))
        if k == "font_size":
            fs_val = str(ev.get("value", "default") or "default").strip().lower()
            if fs_val in VALID_FONT_SIZES:
                ss.player["font_size"] = fs_val
                save_player(async_cloud=True)
            return
        v = bool(ev.get("value"))
        if k == "admin_mode":
            if not is_admin_unlocked():
                return
            ss.player["admin_mode"] = v
            save_player(async_cloud=True)
        elif k in ("fast_pace", "low_power", "blur_bg", "colorblind", "simple_buttons", "compact_home", "preview_corrections", "clear_rejected", "skip_unl_intro", "skip_feature_tips", "lobby_alerts"):
            ss.player[k] = v
            if k == "simple_buttons":
                ss.player["button_style_chosen"] = True
            save_player(async_cloud=True)
            if k == "preview_corrections" and not v:
                ss.pending_correction = None
        elif k == "show_math":
            ss.show_math = v
            ss.player["show_math"] = v
            save_player(async_cloud=True)
    elif a == "set_button_style":
        ss.player["simple_buttons"] = bool(ev.get("simple", False))
        ss.player["button_style_chosen"] = True
        save_player(async_cloud=True)
        trigger_sfx("ready")
    elif a == "refresh_lb":
        _invalidate_scores_cache()
        leaderboard_store.refresh_cache()
    elif a == "guess" and ss.phase == "play":
        ok_rl, _ = _check_rate_limit("solo_guess", max_hits=14, window_sec=10.0)
        if not ok_rl:
            set_flash("warn", "Easy on the hammer — slow down slightly!")
            trigger_sfx("invalid")
            return
        submit_guess(str(ev.get("word", "")), force_accept=False)
    elif a == "accept_correction" and ss.phase == "play" and ss.pending_correction:
        sugg = ss.pending_correction["suggested"]
        ss.pending_correction = None
        submit_guess(sugg, force_accept=True)
    elif a == "dismiss_correction":
        ss.pending_correction = None
    elif a == "hint":
        use_hint()
    elif a == "auto_hint" and ss.phase == "play" and not ss.tut_paused_ts:
        r = ss.round
        sec_trig, att_trig = auto_hint_thresholds()
        if not r["auto_hint_used"] and (time_left() <= sec_trig + 0.6 or r["attempts_used"] >= att_trig):
            grant_auto_hint(play_sfx=True)
    elif a == "powerup" and ss.phase == "powerup":
        choose_powerup(str(ev.get("choice", "")))
    elif a == "reveal_done" and ss.phase == "reveal":
        ss.round["start_ts"] = time.time()
        ss.phase = "play"
        sec_trig, _ = auto_hint_thresholds()
        if _round_time_limit() > 0 and _round_time_limit() <= sec_trig and not (ss.game and ss.game.get("no_clues")) and not ss.round.get("auto_hint_used"):
            grant_auto_hint(play_sfx=False)
        if ss.game and ss.game.get("pending_unl_tour"):
            ss.game["pending_unl_tour"] = False
            ss.active_tour = "unlimited"
            pause_round_timer()
        trigger_sfx("ready")
    elif a == "tut_pause":
        pause_round_timer()
    elif a == "tut_done":
        kind = str(ev.get("kind", ""))
        never_again = bool(ev.get("never_again", False))
        if kind == "ui":
            ss.player["seen_ui_tour"] = True
            save_player()
        elif kind == "unlimited":
            if never_again:
                ss.player["skip_unl_intro"] = True
                save_player()
        elif kind == "feature":
            fkey = str(ev.get("feature", ""))
            if fkey:
                sf = ss.player.get("seen_features")
                if not isinstance(sf, dict):
                    sf = {}
                sf[fkey] = True
                ss.player["seen_features"] = sf
            if never_again:
                ss.player["skip_feature_tips"] = True
            save_player()
        ss.active_tour = ""
        resume_round_timer()
    elif a == "timeout" and ss.phase == "play" and not ss.tut_paused_ts and _round_time_limit() > 0 and time_left() <= 2.5:
        buzzer_word = str(ev.get("word", "") or "").strip()
        if buzzer_word and len(buzzer_word.replace(" ", "")) >= 2:
            submit_guess(buzzer_word, force_accept=True, ignore_timer=True)
        if ss.phase == "play":
            finish_round("timeout")
    elif a == "next":
        next_round()
    elif a == "end_restart":
        end_and_restart_unlimited()
    elif a == "end_run":
        end_unlimited_to_results()
    elif a == "replay_quickplay":
        g = ss.game
        start_game("quickplay", g["name"] if g else ss.player.get("name", "PLAYER"))
    elif a == "replay_quickplay_word":
        g = ss.game
        start_game("quickplay_word", g["name"] if g else ss.player.get("name", "PLAYER"))
    elif a == "admin":
        handle_admin_cmd(str(ev.get("cmd", "")))
    elif a == "admin_add_code":
        if not is_admin_active():
            return
        code = sanitize_admin_code(str(ev.get("word", "")))
        if not code:
            set_admin_code_feedback("error", "Enter 2-24 letters/numbers (e.g. 'forge' -> admin-forge).")
            trigger_sfx("invalid")
            return
        codes = load_admin_codes()
        if code in codes:
            set_admin_code_feedback("info", f"“{code}” is already an active admin code.")
            return
        codes.append(code)
        save_admin_codes(codes)
        trigger_sfx("powerup_pick")
        set_admin_code_feedback("ok", f"Added admin access word: “{code}”!")
    elif a == "admin_del_code":
        if not is_admin_active():
            return
        code = sanitize_admin_code(str(ev.get("word", "")))
        if not code or code == DEFAULT_ADMIN_CODE:
            set_admin_code_feedback("error", f"Owner code “{DEFAULT_ADMIN_CODE}” cannot be removed.")
            trigger_sfx("invalid")
            return
        sup_codes = load_super_admin_codes()
        if code in sup_codes:
            if not is_super_admin_active():
                set_admin_code_feedback("error", f"Only a Higher Admin can remove “{code}”.")
                trigger_sfx("invalid")
                return
            save_super_admin_codes([c for c in sup_codes if c != code])
        codes = [c for c in load_admin_codes() if c != code]
        save_admin_codes(codes)
        trigger_sfx("ready")
        set_admin_code_feedback("info", f"Removed admin code “{code}”.")
    elif a == "admin_add_super":
        if not is_super_admin_active():
            set_admin_code_feedback("error", "Higher Admin (Tier II) access required.")
            trigger_sfx("invalid")
            return
        code = sanitize_admin_code(str(ev.get("word", "")))
        if not code:
            set_admin_code_feedback("error", "Enter 2-24 letters/numbers (e.g. 'alex' -> admin-alex).")
            trigger_sfx("invalid")
            return
        sup = load_super_admin_codes()
        if code in sup:
            set_admin_code_feedback("info", f"“{code}” already has Higher Admin power.")
            return
        sup.append(code)
        save_super_admin_codes(sup)
        all_c = load_admin_codes()
        if code not in all_c:
            all_c.append(code)
        save_admin_codes(all_c)
        trigger_sfx("powerup_pick")
        set_admin_code_feedback("ok", f"Granted HIGHER ADMIN power to “{code}”!")
        set_home_toast("admin", f"[HIGHER ADMIN] Granted Tier II access to {code}!")
    elif a == "admin_del_super":
        if not is_super_admin_active():
            set_admin_code_feedback("error", "Higher Admin (Tier II) access required.")
            trigger_sfx("invalid")
            return
        code = sanitize_admin_code(str(ev.get("word", "")))
        if not code or code == DEFAULT_ADMIN_CODE:
            set_admin_code_feedback("error", f"Owner code “{DEFAULT_ADMIN_CODE}” cannot be demoted.")
            trigger_sfx("invalid")
            return
        sup = [c for c in load_super_admin_codes() if c != code]
        save_super_admin_codes(sup)
        trigger_sfx("ready")
        set_admin_code_feedback("info", f"Demoted “{code}” from Higher Admin to standard Admin.")
    elif a == "admin_reset_skins":
        if not is_super_admin_active():
            set_admin_code_feedback("error", "Higher Admin (Tier II) access required to reset skins.")
            trigger_sfx("invalid")
            return
        raw_target = str(ev.get("nickname", "") or "").strip()[:24]
        scope = "gacha" if str(ev.get("scope", "all") or "all").strip().lower() == "gacha" else "all"
        my_nick = str(ss.player.get("name", "") or "").strip()
        is_self = (not raw_target) or (raw_target.lower() in ("self", "me", my_nick.lower()))
        if is_self:
            lbl = _wipe_player_skin_progress(scope)
            msg = f"Reset YOUR {lbl}!"
            set_admin_code_feedback("ok", msg)
            set_home_toast("admin", f"[HIGHER ADMIN] {msg}")
            set_trials_feedback("ok", msg)
            trigger_sfx("quench", 15)
        else:
            q = load_skin_reset_queue()
            q[raw_target.lower()] = {
                "nickname": raw_target,
                "scope": scope,
                "by": my_nick or "ADMIN",
                "ts": int(time.time() * 1000),
            }
            save_skin_reset_queue(q)
            if ss.trials_code and isinstance(ss.trials_players, list):
                for pl in ss.trials_players:
                    if str(pl.get("name", "") or "").strip().lower() == raw_target.lower():
                        try:
                            trials_store.update_player_game_state(ss.trials_code, pl["player_id"], {"sprite": "classic_brown"})
                        except Exception:
                            pass
            lbl = "Gacha skins" if scope == "gacha" else "ALL skin progress"
            msg = f"Queued reset of {lbl} for “{raw_target}” (applies on their next load/sync)!"
            set_admin_code_feedback("ok", msg)
            set_home_toast("admin", f"[HIGHER ADMIN] {msg}")
            set_trials_feedback("ok", msg)
            trigger_sfx("quench", 15)
    elif a == "admin_cancel_reset":
        if not is_super_admin_active():
            return
        raw_target = str(ev.get("nickname", "") or "").strip().lower()
        q = load_skin_reset_queue()
        if raw_target in q:
            q.pop(raw_target, None)
            save_skin_reset_queue(q)
            set_admin_code_feedback("info", f"Cancelled pending skin reset for “{raw_target}”.")
            trigger_sfx("ready")
    elif a == "admin_gift_skin":
        if not is_admin_active():
            set_admin_code_feedback("error", "Admin access required to gift skins.")
            trigger_sfx("invalid")
            return
        raw_target = str(ev.get("nickname", "") or "").strip()[:24]
        skin_id = str(ev.get("skin", "master_blacksmith") or "master_blacksmith").strip().lower()
        if skin_id not in trials_store.SPRITE_BY_ID:
            skin_id = "master_blacksmith"
        my_nick = str(ss.player.get("name", "") or "").strip() or "ADMIN"
        gift_code = generate_skin_gift_code(skin_id)
        ss.last_gift_code = gift_code
        if not raw_target or raw_target.lower() in ("self", "me", my_nick.lower()):
            _grant_gifted_skin_to_self(skin_id, gifted_by=my_nick, equip_now=True)
            msg = f"Master Blacksmith skin unlocked! Shareable code: {gift_code}"
            set_admin_code_feedback("ok", msg)
            set_home_toast("admin", f"[ADMIN GIFT] {msg}")
            set_trials_feedback("ok", msg)
            trigger_sfx("powerup_pick")
        else:
            q = load_skin_gift_queue()
            q[raw_target.lower()] = {
                "nickname": raw_target,
                "skin": skin_id,
                "by": my_nick,
                "code": gift_code,
                "ts": int(time.time() * 1000),
            }
            save_skin_gift_queue(q)
            msg = f"Gifted Master Blacksmith to “{raw_target}”! Backup code: {gift_code}"
            set_admin_code_feedback("ok", msg)
            set_home_toast("admin", f"[ADMIN GIFT] {msg}")
            set_trials_feedback("ok", msg)
            trigger_sfx("powerup_pick")
    elif a == "admin_cancel_gift":
        if not is_admin_active():
            return
        raw_target = str(ev.get("nickname", "") or "").strip().lower()
        q = load_skin_gift_queue()
        if raw_target in q:
            q.pop(raw_target, None)
            save_skin_gift_queue(q)
            set_admin_code_feedback("info", f"Cancelled pending skin gift for “{raw_target}”.")
            trigger_sfx("ready")
    elif a == "claim_gift_code":
        raw_code = str(ev.get("code", "") or "").strip()
        claimant = str(ss.player.get("name", "") or "PLAYER")
        gifted_sid, gift_err = claim_skin_gift_code(raw_code, claimant_name=claimant)
        if not gifted_sid:
            err_msg = gift_err or "Invalid gift code. Check the code and try again."
            set_home_toast("info", err_msg)
            set_trials_feedback("error", err_msg)
            trigger_sfx("invalid")
            return
        _grant_gifted_skin_to_self(gifted_sid, gifted_by="ADMIN", equip_now=True)
        set_home_toast("admin", "GIFT CLAIMED! MASTER BLACKSMITH SKIN UNLOCKED & EQUIPPED!")
        set_trials_feedback("ok", "GIFT CLAIMED! MASTER BLACKSMITH SKIN UNLOCKED!")
        trigger_sfx("powerup_pick")
    elif a == "admin_lock":
        if is_admin_unlocked():
            ss.player["admin_mode"] = False
            ss.player["admin_unlocked"] = False
            ss.player["admin_super"] = False
            ss.player.pop("admin_code_used", None)
            clean_sp = trials_store.sanitize_sprite(ss.trials_sprite, ss.player, is_admin=False)
            ss.trials_sprite = clean_sp
            ss.player["trials_sprite"] = clean_sp
            save_player(async_cloud=True)
            trigger_sfx("ready")
            set_home_toast("info", "Admin access locked. Type an admin code in-game to re-enter.")
    elif a == "import_record":
        import_local_record(ev.get("data"))
    elif a == "replay_pack":
        g = ss.game
        if g and g.get("pack_id"):
            start_game("pack", g["name"], pack_id=g["pack_id"])
    elif a in ("home", "quit"):
        if is_daily_locked():
            set_flash("warn", "Daily challenge in progress — finish your run before returning to Main Menu!")
            trigger_sfx("invalid")
            return
        reset_to_home()
    elif a == "cfg":
        ss.cfg = {
            "time": int(min(120, max(10, ev.get("time", ss.cfg["time"])))),
            "attempts": ATTEMPTS_FIXED,
            "lives": int(min(10, max(1, ev.get("lives", ss.cfg["lives"])))),
            "hints": int(min(20, max(0, ev.get("hints", ss.cfg["hints"])))),
        }
        save_player(async_cloud=True)
    elif a == "name":
        clean_n, n_err = validate_public_nickname(ev.get("name", ""), allow_reserved=is_admin_active())
        if n_err:
            set_home_toast("warn", n_err)
            trigger_sfx("invalid")
            return
        if clean_n:
            ss.player["name"] = clean_n
            if not ss.auth.get("ready"):
                ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
                ss.auth_rev += 1
                ss.auth_cleared = False
            save_player(async_cloud=True)
    elif a == "open_trials":
        ss.fx_event = None
        if is_daily_locked():
            set_flash("warn", "Finish today's Daily run before entering MoltenTrials!")
            trigger_sfx("invalid")
            return
        if ss.player.get("trials_sprite"):
            ss.trials_sprite = trials_store.sanitize_sprite(
                ss.player.get("trials_sprite"), ss.player, is_admin=is_admin_active()
            )
        if ss.trials_code:
            snap, err = trials_store.get_room_state(ss.trials_code)
            if snap and not err:
                _apply_trials_snapshot(snap)
                ss.phase = "trials_lobby"
                return
            _apply_trials_snapshot(None)
        ss.phase = "trials_hub"
        ss.trials_feedback = None
    elif a == "close_trials":
        ss.fx_event = None
        pid = get_trials_player_id()
        if ss.trials_code:
            trials_store.leave_room_async(ss.trials_code, pid)
            _apply_trials_snapshot(None)
        ss.phase = "home"
    elif a == "trials_list":
        rooms, err = trials_store.list_public_rooms()
        ss.trials_public_rooms = rooms
        if err:
            set_trials_feedback("error", err)
    elif a == "trials_create":
        ok_rl, wait_s = _check_rate_limit("trials_create", max_hits=4, window_sec=60.0, min_gap_sec=4.0)
        if not ok_rl:
            set_trials_feedback("error", f"Slow down — wait {wait_s}s before creating another lobby.")
            trigger_sfx("invalid")
            return
        pid = get_trials_player_id()
        raw_in = str(ev.get("name") or ss.player.get("name") or "").strip()
        if raw_in:
            clean_pn, n_err = validate_public_nickname(raw_in, allow_reserved=is_admin_active())
            if n_err:
                set_trials_feedback("error", n_err)
                trigger_sfx("invalid")
                return
            raw_pn = clean_pn
        else:
            raw_pn = ""
        pname = raw_pn or "SMITH"
        if raw_pn:
            ss.player["name"] = raw_pn
            if not ss.auth.get("ready"):
                ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
                ss.auth_rev += 1
                ss.auth_cleared = False
            save_player(async_cloud=True)
        sp = trials_store.sanitize_sprite(ev.get("sprite") or ss.trials_sprite, ss.player, is_admin=is_admin_active())
        ss.trials_sprite = sp
        ss.player["trials_sprite"] = sp
        if ss.trials_code:
            trials_store.leave_room_async(ss.trials_code, pid)
        snap, err = trials_store.create_room(
            host_id=pid,
            host_name=pname,
            sprite=sp,
            is_public=bool(ev.get("is_public", True)),
            settings=ev.get("settings") if isinstance(ev.get("settings"), dict) else None,
            preferred_code=str(ev.get("preferred_code", "") or ""),
        )
        if err:
            set_trials_feedback("error", err)
            trigger_sfx("invalid")
        else:
            _apply_trials_snapshot(snap)
            ss.phase = "trials_lobby"
            ss.trials_feedback = None
            trigger_sfx("powerup_pick")
    elif a == "trials_join":
        pid = get_trials_player_id()
        saved_pn = str(ss.player.get("name") or "").strip()
        raw_ev_name = str(ev.get("name") or "").strip()
        if raw_ev_name.upper() in ("PLAYER", "SMITH") and not saved_pn:
            raw_ev_name = ""
        raw_in = raw_ev_name or saved_pn
        if raw_in and raw_in.upper() not in ("PLAYER", "SMITH"):
            clean_pn, n_err = validate_public_nickname(raw_in, allow_reserved=is_admin_active())
            if n_err:
                if ss.phase not in ("trials_hub", "trials_lobby", "trials_play"):
                    ss.phase = "trials_hub"
                set_trials_feedback("error", n_err)
                trigger_sfx("invalid")
                return
            raw_pn = clean_pn
        else:
            raw_pn = ""
        pname = raw_pn or "SMITH"
        if raw_pn:
            ss.player["name"] = raw_pn
            if not ss.auth.get("ready"):
                ss.auth = {"ready": True, "mode": "guest", "user_id": "", "email": "", "access_token": "", "refresh_token": ""}
                ss.auth_rev += 1
                ss.auth_cleared = False
            save_player(async_cloud=True)
        sp = trials_store.sanitize_sprite(
            ev.get("sprite") or ss.player.get("trials_sprite") or ss.trials_sprite,
            ss.player,
            is_admin=is_admin_active(),
        )
        ss.trials_sprite = sp
        ss.player["trials_sprite"] = sp
        code = trials_store.normalize_code(ev.get("code", ""))
        if ss.trials_code and ss.trials_code != code:
            trials_store.leave_room_async(ss.trials_code, pid)
        snap, err = trials_store.join_room(code, pid, pname, sprite=sp)
        if err:
            if ss.phase not in ("trials_hub", "trials_lobby", "trials_play"):
                ss.phase = "trials_hub"
                try:
                    rooms, _ = trials_store.list_public_rooms()
                    ss.trials_public_rooms = rooms
                except Exception:
                    pass
            set_trials_feedback("error", err)
            trigger_sfx("invalid")
        else:
            _apply_trials_snapshot(snap)
            ss.phase = "trials_lobby"
            ss.trials_feedback = None
            trigger_sfx("ready")
    elif a == "trials_leave":
        ss.fx_event = None
        pid = get_trials_player_id()
        if ss.trials_code:
            trials_store.leave_room_async(ss.trials_code, pid)
        _apply_trials_snapshot(None)
        ss.phase = "trials_hub"
        ss.trials_feedback = None
        trigger_sfx("ready")
    elif a == "trials_keepalive":
        if ss.trials_code:
            trials_store.touch_room(ss.trials_code, get_trials_player_id())
    elif a == "trials_sync":
        if ss.trials_code:
            snap, err = trials_store.get_room_state(ss.trials_code)
            if err or not snap:
                _apply_trials_snapshot(None)
                if ss.phase in ("trials_lobby", "trials_play"):
                    ss.phase = "trials_hub"
                    rooms, _ = trials_store.list_public_rooms()
                    ss.trials_public_rooms = rooms
                set_trials_feedback("error", err or "Room closed.")
            else:
                snap = _trials_enforce_live_state(ss.trials_code, snap)
                _apply_trials_snapshot(snap)
                if ss.phase == "trials_hub":
                    ss.phase = "trials_lobby"
    elif a == "trials_settings":
        if ss.trials_code:
            cached = {"room": ss.trials_room, "players": ss.trials_players} if ss.trials_room else None
            snap, err = trials_store.update_room_settings(
                ss.trials_code,
                get_trials_player_id(),
                is_public=ev.get("is_public"),
                settings=ev.get("settings") if isinstance(ev.get("settings"), dict) else None,
                cached_snap=cached,
            )
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                _apply_trials_snapshot(snap)
    elif a == "trials_sprite":
        sp = trials_store.sanitize_sprite(ev.get("sprite") or "classic_brown", ss.player, is_admin=is_admin_active())
        ss.trials_sprite = sp
        ss.player["trials_sprite"] = sp
        save_player(async_cloud=True)
        if ss.trials_code:
            cached = {"room": ss.trials_room, "players": ss.trials_players} if ss.trials_room else None
            snap, err = trials_store.set_player_sprite(ss.trials_code, get_trials_player_id(), sp, cached_snap=cached)
            if not err:
                _apply_trials_snapshot(snap)
        trigger_sfx("ready")
    elif a == "trials_add_bot":
        if ss.trials_code:
            cached = {"room": ss.trials_room, "players": ss.trials_players} if ss.trials_room else None
            snap, err = trials_store.add_bot(ss.trials_code, get_trials_player_id(), cached_snap=cached)
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                _apply_trials_snapshot(snap)
                trigger_sfx("ready")
    elif a == "trials_del_bot":
        if ss.trials_code:
            cached = {"room": ss.trials_room, "players": ss.trials_players} if ss.trials_room else None
            snap, err = trials_store.remove_bot(
                ss.trials_code,
                get_trials_player_id(),
                str(ev.get("bot_id", "")),
                cached_snap=cached,
                extra_bot_ids=(ev.get("bot_ids") if isinstance(ev.get("bot_ids"), list) else None),
            )
            if err:
                set_trials_feedback("error", err)
            else:
                _apply_trials_snapshot(snap)
    elif a == "trials_start":
        if ss.trials_code:
            cached = {"room": ss.trials_room, "players": ss.trials_players} if ss.trials_room else None
            snap, err = _trials_start_match(ss.trials_code, get_trials_player_id(), cached_snap=cached)
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                _apply_trials_snapshot(snap)
                ss.trials_feedback = None
                trigger_sfx("powerup_pick")
    elif a == "trials_guess":
        if ss.trials_code:
            pid_now = get_trials_player_id()
            cached_g = (
                {"room": copy.deepcopy(ss.trials_room), "players": copy.deepcopy(ss.trials_players)}
                if (
                    isinstance(ss.trials_room, dict)
                    and ss.trials_room.get("code") == ss.trials_code
                    and ss.trials_room.get("status") == "playing"
                    and (ss.trials_room.get("game_state") or {}).get("active_player_id") == pid_now
                )
                else None
            )
            snap, err = _trials_resolve_guess(
                ss.trials_code, pid_now, str(ev.get("word", "") or ""), prefetched_snap=cached_g
            )
            if snap:
                _apply_trials_snapshot(snap)
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                ss.trials_feedback = None
                le = ((ss.trials_room or {}).get("game_state") or {}).get("last_event") or {}
                k = le.get("kind", "")
                if k in ("exact", "heart_win"):
                    trigger_sfx("crit_strike", 100, intensity=3)
                elif k in ("pass", "rotate"):
                    trigger_sfx("hint")
                else:
                    trigger_sfx("guess", int(le.get("heat", 30)))
    elif a == "trials_bellows":
        if ss.trials_code:
            pid_b = get_trials_player_id()
            cached_b = (
                {"room": copy.deepcopy(ss.trials_room), "players": copy.deepcopy(ss.trials_players)}
                if (
                    isinstance(ss.trials_room, dict)
                    and ss.trials_room.get("code") == ss.trials_code
                    and ss.trials_room.get("status") == "playing"
                    and (ss.trials_room.get("game_state") or {}).get("active_player_id") == pid_b
                )
                else None
            )
            snap, err = _trials_resolve_bellows(ss.trials_code, pid_b, prefetched_snap=cached_b)
            if snap:
                _apply_trials_snapshot(snap)
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                ss.trials_feedback = None
                trigger_sfx("hint")
    elif a == "trials_timeout":
        if ss.trials_code:
            t_seq_req = int(ev.get("turn_seq", 0) or 0)
            lw_req = str(ev.get("last_word", "") or "").strip()
            pid_t = get_trials_player_id()
            prev_seq_t = int(((ss.trials_room or {}).get("game_state") or {}).get("turn_seq", 0)) if isinstance(ss.trials_room, dict) else 0
            cached_t = (
                {"room": copy.deepcopy(ss.trials_room), "players": copy.deepcopy(ss.trials_players)}
                if (
                    isinstance(ss.trials_room, dict)
                    and ss.trials_room.get("code") == ss.trials_code
                    and ss.trials_room.get("status") == "playing"
                    and int((ss.trials_room.get("game_state") or {}).get("turn_seq", 0)) == t_seq_req
                )
                else None
            )
            snap, err = _trials_resolve_timeout(
                ss.trials_code, t_seq_req, last_word=lw_req, prefetched_snap=cached_t, caller_id=pid_t
            )
            if snap:
                _apply_trials_snapshot(snap)
            if err:
                set_trials_feedback("error", err)
            elif snap and isinstance(snap.get("room"), dict):
                n_room = snap["room"]
                n_seq_t = int((n_room.get("game_state") or {}).get("turn_seq", 0))
                if n_room.get("status") != "playing" or n_seq_t != prev_seq_t:
                    trigger_sfx("quench", 10)
    elif a == "trials_bot_turn":
        if ss.trials_code:
            b_seq_req = int(ev.get("turn_seq", 0) or 0)
            cached_bot = (
                {"room": copy.deepcopy(ss.trials_room), "players": copy.deepcopy(ss.trials_players)}
                if (
                    isinstance(ss.trials_room, dict)
                    and ss.trials_room.get("code") == ss.trials_code
                    and ss.trials_room.get("status") == "playing"
                    and int((ss.trials_room.get("game_state") or {}).get("turn_seq", 0)) == b_seq_req
                )
                else None
            )
            snap, err = _trials_run_bot_turn(ss.trials_code, b_seq_req, prefetched_snap=cached_bot)
            if snap:
                _apply_trials_snapshot(snap)
            if not err:
                le = ((ss.trials_room or {}).get("game_state") or {}).get("last_event") or {}
                k = le.get("kind", "")
                if k in ("exact", "heart_win"):
                    trigger_sfx("crit_strike", 100, intensity=2)
                elif k in ("pass", "rotate"):
                    trigger_sfx("hint")
                else:
                    trigger_sfx("guess", int(le.get("heat", 30)))
    elif a == "gacha_open":
        ss.gacha_open = True
        ss.gacha_last_roll = None
        if not ss.gacha_reason:
            ss.gacha_reason = "FORGE VAULT SLOTS"
        trigger_sfx("ready")
    elif a == "gacha_close":
        ss.gacha_open = False
    elif a == "gacha_spin":
        roll = resolve_gacha_spin()
        if not roll:
            trigger_sfx("invalid")
    elif a == "gacha_equip":
        sp = trials_store.sanitize_sprite(ev.get("sprite") or "classic_brown", ss.player, is_admin=is_admin_active())
        ss.trials_sprite = sp
        ss.player["trials_sprite"] = sp
        save_player(async_cloud=True)
        if ss.trials_code and ss.phase == "trials_lobby":
            cached = {"room": ss.trials_room, "players": ss.trials_players} if ss.trials_room else None
            snap, err = trials_store.set_player_sprite(ss.trials_code, get_trials_player_id(), sp, cached_snap=cached)
            if snap:
                _apply_trials_snapshot(snap)
        trigger_sfx("powerup_pick")
    elif a == "trials_admin_elim":
        if not is_admin_active():
            return
        if ss.trials_code:
            tgt_id = str(ev.get("target_id", "") or "").strip()
            cached_el = (
                {"room": copy.deepcopy(ss.trials_room), "players": copy.deepcopy(ss.trials_players)}
                if (
                    isinstance(ss.trials_room, dict)
                    and ss.trials_room.get("code") == ss.trials_code
                    and ss.trials_room.get("status") == "playing"
                )
                else None
            )
            snap, err = _trials_admin_eliminate(ss.trials_code, tgt_id, prefetched_snap=cached_el)
            if snap:
                _apply_trials_snapshot(snap)
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                trigger_sfx("quench", 10)
    elif a == "trials_rematch":
        if ss.trials_code:
            snap, err = _trials_rematch(ss.trials_code, get_trials_player_id())
            if err:
                set_trials_feedback("error", err)
                trigger_sfx("invalid")
            else:
                _apply_trials_snapshot(snap)
                ss.trials_feedback = None
                trigger_sfx("ready")
    elif a == "lab":
        if ss.phase != "lab":
            ss.lab_return = ss.phase
            ss.lab_entered_ts = time.time()
        r_idx = ev.get("round_idx")
        ss.lab_selected_round = int(r_idx) if isinstance(r_idx, (int, float)) else None
        ss.phase = "lab"
    elif a == "lab_close":
        elapsed_pause = max(0.0, time.time() - float(ss.get("lab_entered_ts", 0.0) or 0.0)) if ss.get("lab_entered_ts") else 0.0
        ret = str(ss.get("lab_return", "home") or "home")
        if ret == "play" and ss.get("round") and ss.round.get("start_ts"):
            ss.round["start_ts"] += elapsed_pause
        elif ret == "reveal" and ss.get("reveal_ts"):
            ss.reveal_ts += elapsed_pause
        ss.lab_entered_ts = 0.0
        ss.lab_selected_round = None
        ss.phase = ret if ret != "lab" else "home"


def process_event() -> None:
    ev = ss.get("forge_ev")
    if not isinstance(ev, dict):
        return
    eid = (ev.get("t", 0), ev.get("n", 0))
    if eid <= tuple(ss.last_event):
        return
    ss.last_event = eid
    handle_event(ev)


# ===========================================================================
# State sent to the component
# ===========================================================================
def guess_json(g: dict) -> dict:
    d = {
        "word": g["word"], "heat": int(g["heat"]), "tier": int(g["tier"]),
        "tip": g.get("tip", ""), "delta": g.get("delta"), "relation": g.get("relation"),
    }
    if ss.show_math and "dot" in g:
        d.update({k: g[k] for k in ("dot", "nu", "nv", "cos", "angle", "dist", "rank_t")})
    return d


def _extract_attempts(d: dict) -> int:
    att = int(d.get("attempts", 0) or 0)
    if att > 0:
        return att
    st = str(d.get("settings", "") or "")
    m = re.search(r"att:(\d+)/", st)
    if m:
        return int(m.group(1))
    if str(d.get("mode", "") or "") == "daily_word":
        if int(d.get("solved", 0) or 0) >= 1:
            sc = float(d.get("score", 0) or 0)
            if 20.0 <= sc <= 100.0:
                return max(1, min(DAILY_WORD_ATTEMPTS, int(round(1.0 + (100.0 - sc) * float(DAILY_WORD_ATTEMPTS - 1) / 80.0))))
        else:
            return DAILY_WORD_ATTEMPTS
    return 0


def slim(scores: list) -> list:
    return [
        {
            "id": d.get("id", ""),
            "name": str(d["name"]),
            "score": float(d["score"]),
            "time": float(d["time"]),
            "solved": int(d.get("solved", 0)),
            "attempts": _extract_attempts(d),
            "rounds": int(d.get("rounds", 0)),
            "best_streak": int(d.get("best_streak", 0)),
            "difficulty": str(d.get("difficulty", "normal") or "normal"),
        }
        for d in sort_scores(scores)[:15]
    ]


def packs_summary() -> list:
    done_qp = ss.player.get("packs_done", {}) if isinstance(ss.player.get("packs_done"), dict) else {}
    done_unl = ss.player.get("packs_unl_done", {}) if isinstance(ss.player.get("packs_unl_done"), dict) else {}
    out = []
    for p in THEMED_PACKS:
        cats = [c for c in engine["clues"] if c["category"] in p["categories"]]
        n_words = sum(len(c["targets"]) for c in cats)
        if n_words <= 0:
            continue
        b_qp = float(done_qp.get(p["id"], 0.0))
        b_unl = float(done_unl.get(p["id"], 0.0))
        out.append({
            "id": p["id"],
            "name": p["name"],
            "desc": p["desc"],
            "color": p["color"],
            "bg": f"assets/bg_cat_{p['id']}.png?v=16193",
            "cat_count": len(cats),
            "word_count": n_words,
            "best": max(b_qp, b_unl),
            "best_qp": b_qp,
            "best_unl": b_unl,
        })
    return out


def archive_summary() -> list:
    done_map = ss.player.get("archive_done", {}) if isinstance(ss.player.get("archive_done"), dict) else {}
    out = []
    for item in archive_dates(14):
        d = item["date"]
        out.append({**item, "best": float(done_map.get(d, 0.0))})
    return out


def difficulties_summary() -> list:
    out = []
    for key in ("easy", "normal", "hard", "custom"):
        d = dict(DIFFICULTIES[key])
        if key == "custom":
            d["time"] = int(ss.cfg["time"])
            d["lives"] = int(ss.cfg["lives"])
            d["hints"] = int(ss.cfg["hints"])
        out.append(d)
    return out


def build_state() -> dict:
    p = ss.phase
    in_active_play = p in ("reveal", "play", "result", "powerup", "trials_play")
    if not in_active_play:
        # Single batched 120s-cached app_kv fetch on Home/Hub/Lobby/Final -> ZERO blocking KV calls during active play!
        if ss.profile_synced or is_admin_active():
            try:
                trials_store.kv_prefetch_all()
            except Exception:
                pass
        if ss.profile_synced:
            _apply_pending_skin_reset_if_any()
            _apply_pending_skin_gift_if_any()
    _adm_on = is_admin_active()
    _sup_on = is_super_admin_active(cache_only=in_active_play) if _adm_on else False
    # ULTRA-FAST SLIM PAYLOAD FOR MOLTENTRIALS (skips 4x load_scores, packs, archive & large player_blob!)
    if p in ("trials_hub", "trials_lobby", "trials_play"):
        slim_state = {
            "app_version": APP_VERSION,
            "phase": p,
            "now_ms": int(time.time() * 1000),
            "name": ss.player.get("name", ""),
            "low_power": is_low_power(),
            "blur_bg": is_blur_bg(),
            "colorblind": is_colorblind(),
            "simple_buttons": is_simple_buttons(),
            "button_style_chosen": is_button_style_chosen(),
            "compact_home": is_compact_home(),
            "font_size": get_font_size(),
            "seen_features": ss.player.get("seen_features", {}) if isinstance(ss.player.get("seen_features"), dict) else {},
            "skip_feature_tips": bool(ss.player.get("skip_feature_tips", False)),
            "admin_unlocked": is_admin_unlocked(),
            "admin_mode": _adm_on,
            "admin_super": _sup_on,
            "admin_codes": load_admin_codes(cache_only=in_active_play) if _adm_on else [],
            "super_admin_codes": load_super_admin_codes(cache_only=in_active_play) if _sup_on else [],
            "pending_skin_resets": list(load_skin_reset_queue(cache_only=in_active_play).values()) if _sup_on else [],
            "pending_skin_gifts": list(load_skin_gift_queue(cache_only=in_active_play).values()) if _adm_on else [],
            "last_gift_code": str(ss.get("last_gift_code", "") or "") if is_admin_active() else "",
            "normal_skin_unlocked": is_normal_skin_unlocked(ss.player, is_admin=is_admin_active()),
            "normal_skin_progress": normal_skin_progress(ss.player, is_admin=is_admin_active()),
            "default_admin_code": DEFAULT_ADMIN_CODE if is_admin_active() else "",
            "admin_code_feedback": ss.admin_code_feedback,
            "auth_ready": bool(ss.auth.get("ready")),
            "auth_mode": str(ss.auth.get("mode", "")),
            "auth_rev": ss.auth_rev,
            "profile_synced": bool(ss.profile_synced),
            "recent_words": _recent_words_history(),
            "player_rev": ss.player_rev,
            "tiers": [{"emoji": t[2], "name": t[3], "tagline": t[4]} for t in TIERS],
            "sfx": ss.sfx_event,
            "fx": ss.fx_event,
            "gacha": _build_gacha_state(),
            "trials_rt": trials_store.get_realtime_config(),
            "trials": {
                "cloud_ready": trials_store.is_cloud_ready(),
                "player_id": get_trials_player_id(),
                "sprite": trials_store.sanitize_sprite(ss.trials_sprite, ss.player, is_admin=is_admin_active()),
                "sprites": trials_store.unlocked_sprites_for_player(ss.player, is_admin=is_admin_active()),
                "presets": trials_store.TRIAL_PRESETS,
                "packs": [
                    {
                        "id": "all",
                        "name": "ALL REALMS",
                        "desc": "Every Forge category combined",
                        "color": "#FF9452",
                        "cat_count": len(engine["clues"]),
                        "word_count": sum(len(c["targets"]) for c in engine["clues"]),
                    },
                ] + [
                    {
                        "id": pk["id"],
                        "name": pk["name"],
                        "desc": pk.get("desc", ""),
                        "color": pk.get("color", "#FFB733"),
                        "cat_count": sum(1 for c in engine["clues"] if c["category"] in pk["categories"]),
                        "word_count": sum(len(c["targets"]) for c in engine["clues"] if c["category"] in pk["categories"]),
                    }
                    for pk in THEMED_PACKS
                    if any(c["category"] in pk["categories"] for c in engine["clues"])
                ],
                "code": ss.trials_code,
                "room": _sanitize_trials_room_for_client(ss.trials_room),
                "players": ss.trials_players,
                "public_rooms": ss.trials_public_rooms,
                "feedback": ss.trials_feedback,
            },
        }
        return json.loads(json.dumps(slim_state, default=lambda x: x.item() if hasattr(x, "item") else float(x)))

    note = ""
    if engine["status"] == "fallback":
        note = "FALLBACK MODE: word vectors not found. Run python setup_data.py."
    elif engine["status"] == "stale":
        note = "Word data is out of date. Run python setup_data.py again."
    elif engine["missing"]:
        note = f"{len(engine['missing'])} curated words are not in the vocabulary."
    daily = ss.player.get("daily") if daily_done() else None
    dword = ss.player.get("daily_word") if daily_word_done() else None
    in_active_solo = p in ("reveal", "play", "result", "powerup")
    all_scores_snap = None if in_active_solo else load_scores()
    if in_active_solo:
        rec = {
            "streak": int(ss.player.get("longest_streak", 0) or 0),
            "tier": str(ss.player.get("longest_streak_tier", "COLD IRON") or "COLD IRON"),
            "holder": str(ss.player.get("longest_streak_holder", ss.player.get("name", "")) or ""),
        }
    else:
        rec = record_longest_streak(ss.player, scores_cache=all_scores_snap)
    pstats = ensure_stats(ss.player)
    arch_done = ss.player.get("archive_done", {}) if isinstance(ss.player.get("archive_done"), dict) else {}
    packs_done = ss.player.get("packs_done", {}) if isinstance(ss.player.get("packs_done"), dict) else {}
    packs_unl_done = ss.player.get("packs_unl_done", {}) if isinstance(ss.player.get("packs_unl_done"), dict) else {}
    all_packs_done = set(packs_done.keys()) | set(packs_unl_done.keys())
    pending_pids = _normalize_pack_ids(ss.get("pending_unl_pack_ids"), pack_id=ss.pending_unl_pack_id)
    pending_pk_obj = (
        {
            "id": pending_pids[0],
            "ids": pending_pids,
            "name": _pack_label_for(pending_pids),
            "color": PACK_BY_ID[pending_pids[0]]["color"] if len(pending_pids) == 1 else "#C084FC",
        }
        if pending_pids
        else None
    )
    packs_list = None if in_active_solo else packs_summary()
    archive_list = None if in_active_solo else archive_summary()
    boards_obj = None if in_active_solo else {
        "daily": slim(board("daily", today(), scores_cache=all_scores_snap)),
        "daily_word": slim(board("daily_word", today(), scores_cache=all_scores_snap)),
        "free": slim(board("free", scores_cache=all_scores_snap)),
    }

    state = {
        "app_version": APP_VERSION,
        "phase": p,
        "now_ms": int(time.time() * 1000),
        "rounds": DAILY_ROUNDS,
        "name": ss.player.get("name", ""),
        "cfg": ss.cfg,
        "daily_cfg": DAILY_CFG,
        "difficulties": difficulties_summary(),
        "pending_pack": pending_pk_obj,
        "lobby_alerts": bool(ss.player.get("lobby_alerts", True)),
        "daily_done": daily_done(),
        "daily_score": float(daily["score"]) if daily else 0.0,
        "daily_word_done": daily_word_done(),
        "daily_word_score": float(dword["score"]) if dword else 0.0,
        "daily_word_attempts": int(dword.get("attempts", 0)) if dword else 0,
        "daily_word_solved": bool(dword.get("solved", False)) if dword else False,
        "skip_unl_intro": bool(ss.player.get("skip_unl_intro", False)),
        "fast_pace": is_fast_pace(),
        "low_power": is_low_power(),
        "blur_bg": is_blur_bg(),
        "admin_unlocked": is_admin_unlocked(),
        "admin_mode": _adm_on,
        "admin_super": _sup_on,
        "admin_codes": load_admin_codes(cache_only=in_active_play) if _adm_on else [],
        "super_admin_codes": load_super_admin_codes(cache_only=in_active_play) if _sup_on else [],
        "pending_skin_resets": list(load_skin_reset_queue(cache_only=in_active_play).values()) if _sup_on else [],
        "default_admin_code": DEFAULT_ADMIN_CODE if _adm_on else "",
        "daily_locked": is_daily_locked(),
        "home_toast": ss.home_toast,
        "data_feedback": ss.data_feedback,
        "admin_code_feedback": ss.admin_code_feedback,
        "colorblind": is_colorblind(),
        "simple_buttons": is_simple_buttons(),
        "button_style_chosen": is_button_style_chosen(),
        "compact_home": is_compact_home(),
        "font_size": get_font_size(),
        "seen_ui_tour": bool(ss.player.get("seen_ui_tour", False)),
        "seen_features": ss.player.get("seen_features", {}) if isinstance(ss.player.get("seen_features"), dict) else {},
        "skip_feature_tips": bool(ss.player.get("skip_feature_tips", False)),
        "timer_paused": bool(ss.tut_paused_ts > 0),
        "paused_left_sec": round(max(0.0, time_left()), 2) if (ss.phase == "play" and ss.round and ss.round.get("start_ts")) else 0.0,
        "active_tour": ss.active_tour,
        "preview_corrections": is_preview_corrections(),
        "clear_rejected": is_clear_rejected(),
        "longest_streak": rec["streak"],
        "longest_streak_tier": rec["tier"],
        "longest_streak_holder": rec["holder"],
        "lb_backend": leaderboard_store.backend_mode(),
        "auth_enabled": auth_store.is_auth_enabled(),
        "auth_ready": bool(ss.auth.get("ready")),
        "auth_mode": str(ss.auth.get("mode", "")),
        "auth_email": str(ss.auth.get("email", "")),
        "auth_rev": ss.auth_rev,
        "auth_cleared": bool(ss.get("auth_cleared", False)),
        "cloud_sync_err": str(ss.get("cloud_sync_err", "") or ""),
        "auth_persist": (
            {
                "mode": "account",
                "user_id": ss.auth.get("user_id", ""),
                "email": ss.auth.get("email", ""),
                "refresh_token": ss.auth.get("refresh_token", ""),
            }
            if ss.auth.get("mode") == "account" and ss.auth.get("refresh_token")
            else None
        ),
        "auth_feedback": ss.auth_feedback,
        "profile_synced": bool(ss.profile_synced),
            "recent_words": _recent_words_history(),
        "daily_streak": daily_streak_info(ss.player),
        "smith_skin": sanitize_smith_skin(str(ss.player.get("smith_skin", "classic") or "classic"), ss.player, is_admin=is_admin_active()),
        "smith_skins": smith_skins_for_player(ss.player, is_admin=is_admin_active()),
        "normal_skin_unlocked": is_normal_skin_unlocked(ss.player, is_admin=is_admin_active()),
        "normal_skin_progress": normal_skin_progress(ss.player, is_admin=is_admin_active()),
        "pending_skin_gifts": list(load_skin_gift_queue(cache_only=in_active_play).values()) if _adm_on else [],
        "last_gift_code": str(ss.get("last_gift_code", "") or "") if is_admin_active() else "",
        "player_rev": ss.player_rev,
        "player_blob": _signed_player_blob(ss.player),
        "stats": {
            **pstats,
            "archive_completed": len(arch_done),
            "packs_completed": len(all_packs_done),
            "total_packs": len(packs_list) if packs_list is not None else len(THEMED_PACKS),
            "total_categories": len(engine["clues"]),
            "total_targets": sum(len(c["targets"]) for c in engine["clues"]),
        },
        "packs": packs_list,
        "archive": archive_list,
        "boards": boards_obj,
        "tiers": [{"emoji": t[2], "name": t[3], "tagline": t[4]} for t in TIERS],
        "show_math": bool(ss.show_math or ss.player.get("show_math", False)),
        "engine_status": engine["status"],
        "engine_note": note,
        "sfx": ss.sfx_event,
        "fx": ss.fx_event,
        "pending_correction": ss.pending_correction,
        "last_rejected": ss.last_rejected,
        "gacha": _build_gacha_state(),
        "trials_rt": trials_store.get_realtime_config(),
        "trials": {
            "cloud_ready": trials_store.is_cloud_ready(),
            "player_id": get_trials_player_id(),
            "sprite": trials_store.sanitize_sprite(ss.trials_sprite, ss.player, is_admin=is_admin_active()),
            "sprites": trials_store.unlocked_sprites_for_player(ss.player, is_admin=is_admin_active()),
            "presets": trials_store.TRIAL_PRESETS,
            "packs": [
                {
                    "id": "all",
                    "name": "ALL REALMS",
                    "desc": "Every Forge category combined",
                    "color": "#FF9452",
                    "cat_count": len(engine["clues"]),
                    "word_count": sum(len(c["targets"]) for c in engine["clues"]),
                },
            ] + [
                {
                    "id": pk["id"],
                    "name": pk["name"],
                    "desc": pk.get("desc", ""),
                    "color": pk.get("color", "#FFB733"),
                    "cat_count": sum(1 for c in engine["clues"] if c["category"] in pk["categories"]),
                    "word_count": sum(len(c["targets"]) for c in engine["clues"] if c["category"] in pk["categories"]),
                }
                for pk in THEMED_PACKS
                if any(c["category"] in pk["categories"] for c in engine["clues"])
            ],
            "code": ss.trials_code,
            "room": _sanitize_trials_room_for_client(ss.trials_room),
            "players": ss.trials_players,
            "public_rooms": ss.trials_public_rooms,
            "feedback": ss.trials_feedback,
        },
    }
    g, r, s = ss.game, ss.round, ss.settings
    if g and p in ("intro", "reveal", "play", "result", "powerup", "final"):
        results = [
            {
                "category": x["category"],
                "clue": x["clue"],
                "target": x["target"],
                "points": x["points"],
                "speed_bonus": x["speed_bonus"],
                "strike_bonus": x.get("strike_bonus", 0.0),
                "streak_bonus": x.get("streak_bonus", 0.0),
                "streak_eval": x.get("streak_eval", ""),
                "best_heat": x["best_heat"],
                "sword_tier": x.get("sword_tier", "steel" if x["solved"] else "rusty"),
                "solved": x["solved"],
                "elapsed": x["elapsed"],
                "attempts": x.get("attempts", 0),
                "staged_hints_used": x.get("staged_hints_used", 0),
                "hint_attempts_spent": x.get("hint_attempts_spent", 0),
                "best_cos": x.get("best_cos", 0.0),
                "avg_angle": x.get("avg_angle", 90.0),
                "avg_dist": x.get("avg_dist", 1.414),
            }
            for x in g["results"]
        ]
        st_info = streak_tier_info(g["streak"], g["bonus_mult"])
        state.update(
            results=results,
            last_round=g.get("last_round"),
            idx=g["idx"],
            game_mode=g.get("mode", "daily" if g["fixed_rounds"] else "unlimited"),
            pack_id=g.get("pack_id", ""),
            pack_ids=g.get("pack_ids") or ([g["pack_id"]] if g.get("pack_id") else []),
            mode_label=g.get("mode_label", "DAILY FORGE"),
            difficulty=g.get("difficulty", "normal"),
            difficulty_name=g.get("difficulty_name", "BLACKSMITH"),
            difficulty_short=g.get("difficulty_short", "NORMAL"),
            difficulty_color=g.get("difficulty_color", "#FFB733"),
            diff_mult=float(g.get("diff_mult", 1.0)),
            total_rounds=g.get("total_rounds", DAILY_ROUNDS),
            is_daily=g["fixed_rounds"],
            is_real_daily=g.get("is_real_daily", False),
            no_clues=bool(g.get("no_clues", False)),
            staged_hints=bool(g.get("staged_hints", False)),
            untimed=bool(g.get("untimed", False)),
            name=g["name"],
            time_total=s["time"],
            attempts_total=s["attempts"],
            lives_max=g["lives_max"],
            lives_left=g["lives_left"],
            golden_lives=g["golden_lives"],
            max_golden_lives=MAX_GOLDEN_LIVES,
            game_hints_total=g["hints_total"],
            game_hints_left=g["hints_left"],
            streak=g["streak"],
            bonus_mult=g["bonus_mult"],
            best_streak=g["best_streak"],
            streak_tier=st_info,
            streak_cue=g["last_streak_cue"],
            upgrade_req=max(POWERUP_STREAK_MIN, int(g.get("upgrade_req", POWERUP_STREAK_START))),
            upgrade_prog=int(g.get("upgrade_prog", 0)),
            upgrade_next_in=max(1, max(POWERUP_STREAK_MIN, int(g.get("upgrade_req", POWERUP_STREAK_START))) - int(g.get("upgrade_prog", 0))),
            strike_rush_active=bool(g.get("strike_rush_active", False)),
            strike_rush_charge=int(g.get("strike_rush_charge", 0)),
            strike_rush_trigger=STRIKE_RUSH_TRIGGER_FORGES,
            strike_rush_forges=int(g.get("strike_rush_forges", 0)),
            strike_rush_duration=STRIKE_RUSH_DURATION_FORGES,
            strike_rush_mult_bonus=STRIKE_RUSH_MULT_BONUS,
            strike_rush_streak_gain=STRIKE_RUSH_STREAK_GAIN,
        )
    if g and r and p in ("reveal", "play", "result", "powerup"):
        score_total = sum(x["points"] + x["speed_bonus"] + x.get("strike_bonus", 0.0) + x.get("streak_bonus", 0.0) for x in g["results"])
        if p in ("reveal", "play"):
            score_total += round_points(False, s["attempts"], r["attempts_used"], r["best_heat"], r["paid_hints"]) * float(g.get("diff_mult", 1.0))
        max_round = MAX_EXTRA_HINTS_DAILY if g["fixed_rounds"] else MAX_EXTRA_HINTS_UNLIMITED
        extra_left_round = max_round - r["extra_hints_used"]
        staged_used = int(r.get("staged_hints_used", 0))
        staged_max = len(hint_library.ONE_WORD_HINT_STAGES)
        next_staged_hint = None
        if g.get("staged_hints"):
            nm = _one_word_stage_meta(staged_used + 1)
            if nm:
                att_left = max(0, int(s["attempts"]) - int(r["attempts_used"]))
                cost = int(nm["cost"])
                next_staged_hint = {
                    **nm,
                    "attempts_left": att_left,
                    "after_left": max(0, att_left - cost),
                    "min_needed": cost + 1,
                    "can_afford": att_left >= (cost + 1),
                }
            can_use_hint = bool(next_staged_hint and next_staged_hint["can_afford"])
        else:
            has_unused = next_unused_hint(ss.ctx, r, engine) is not None if ss.ctx else False
            can_use_hint = (not g.get("no_clues")) and has_unused and (extra_left_round > 0) and (g["hints_left"] > 0)
        sec_trig, att_trig = auto_hint_thresholds()
        state.update(
            category=r["category"],
            category_color=r.get("category_color") or category_color_for(r["category"]),
            clue=r["clue"],
            word_count=r.get("word_count", 1),
            guesses=[guess_json(x) for x in r["guesses"]],
            attempts_total=s["attempts"],
            attempts_used=r["attempts_used"],
            hints=r["hints"],
            staged_hints_used=staged_used,
            staged_hints_max=staged_max,
            hint_attempts_spent=int(r.get("hint_attempts_spent", 0)),
            next_staged_hint=next_staged_hint,
            auto_hint_used=r["auto_hint_used"],
            auto_hint_sec=sec_trig,
            auto_hint_att=att_trig,
            extra_hints_left=extra_left_round,
            can_use_hint=can_use_hint,
            paid_hints=r["paid_hints"],
            hint_cost=HINT_COST,
            flash=ss.flash,
            time_total=_round_time_limit(),
            base_time_total=s["time"],
            round_strike_rush=bool(r.get("strike_rush", False)),
            play_at_ms=int((ss.reveal_ts + ss.reveal_dur) * 1000),
            start_ms=int(r["start_ts"] * 1000) if r["start_ts"] else 0,
            deadline_ms=int((r["start_ts"] + _round_time_limit()) * 1000) if (r["start_ts"] and _round_time_limit() > 0) else 0,
            best_heat=r["best_heat"],
            best_tier=tier_index(100 if (p in ("result", "powerup") and r["solved"]) else r["best_heat"]),
            score_total=score_total,
        )
        if p in ("result", "powerup"):
            state.update(
                reason=r["reason"],
                solved=r["solved"],
                target=r["target"],
                round_points=r["points"],
                speed_bonus=r["speed_bonus"],
                strike_bonus=r["strike_bonus"],
                streak_bonus=r["streak_bonus"],
                streak_eval=r["streak_eval"],
                streak_grade=r["streak_grade"],
                round_streak_cue=r["streak_cue"],
                elapsed=r["elapsed"],
                life_lost=r["life_lost"],
                golden_lost=r["golden_lost"],
                new_record=r["new_record"],
            )
        if p == "powerup":
            heart_can = (g["lives_left"] < g["lives_max"]) or (g["golden_lives"] < MAX_GOLDEN_LIVES)
            heart_is_gold = (g["lives_left"] >= g["lives_max"])
            state["powerup"] = {
                "streak": g["streak"],
                "req_met": int(g.get("upgrade_triggered_req", POWERUP_STREAK_START)),
                "next_req": max(POWERUP_STREAK_MIN, int(g.get("upgrade_req", POWERUP_STREAK_START))),
                "heart_can": heart_can,
                "heart_is_gold": heart_is_gold,
                "bonus_hints": POWERUP_BONUS_HINTS,
                "bonus_mult_add": POWERUP_BONUS_MULT,
            }
    if g and p == "final":
        state["final"] = g["final"]
        _dg_day_fin = _daily_guesses_day(g)
        if _dg_day_fin and g.get("results"):
            state["daily_round_answers"] = _get_daily_round_answers(_dg_day_fin, g.get("results") or [])
    return json.loads(json.dumps(state, default=lambda x: x.item() if hasattr(x, "item") else float(x)))


# ===========================================================================
# FastAPI Request Runners (Per-Request Isolated Session + Background Tasks)
# ===========================================================================
def run_event_request(session_token: str | None, event: dict | None) -> tuple:
    """
    Execute one Anvillion frontend event in an isolated ContextVar session.
    Returns (state_dict, new_session_token, bg_tasks_list).
    """
    s_obj = unpack_session(session_token)
    bg_tasks = []
    t_ss = _CURRENT_SS.set(s_obj)
    t_bg = _CURRENT_BG.set(bg_tasks)
    try:
        if isinstance(event, dict) and event.get("action"):
            eid = (event.get("t", 0), event.get("n", 0))
            cur_last = tuple(s_obj.get("last_event", (0, 0)))
            if eid == (0, 0) or eid != cur_last:
                if eid != (0, 0):
                    s_obj["last_event"] = eid
                handle_event(event)
        state = build_state()
        new_tok = pack_session(s_obj)
        return state, new_tok, bg_tasks
    finally:
        _CURRENT_SS.reset(t_ss)
        _CURRENT_BG.reset(t_bg)


def run_lab_request(session_token: str | None, params: dict | None = None) -> tuple:
    """Build JSON payload for the native Linear Algebra Lab overlay."""
    s_obj = unpack_session(session_token)
    bg_tasks = []
    t_ss = _CURRENT_SS.set(s_obj)
    t_bg = _CURRENT_BG.set(bg_tasks)
    try:
        payload = linalg_lab.build_lab_payload(engine, build_ctx, score_guess, TIERS, s_obj, params=params)
        new_tok = pack_session(s_obj)
        return payload, new_tok, bg_tasks
    finally:
        _CURRENT_SS.reset(t_ss)
        _CURRENT_BG.reset(t_bg)
