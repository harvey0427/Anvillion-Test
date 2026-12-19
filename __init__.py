"""Modular realm word packs auto-loaded by word_expansion._merge_modular_packs().

Each pack module exports:
  - PACK_ID: str (matching one of Anvillion's 10 canonical realms)
  - CLUES: list[dict] (category blocks with {"category", "level", "targets"})
  - RIDDLES: dict[str, str] (handcrafted Stage-1 poetic riddles)
  - SYNTHETIC_VOCAB: dict[str, list[tuple[str, float]]] (weighted GloVe anchors for OOV/multi-word targets)
  - SYNONYM_GROUPS: list[set[str]] (optional bidirectional answer alias groups)
  - PACK_CATEGORIES: dict[str, set[str]] (category-to-realm mappings)
"""

import importlib
import re

PACK_MODULES = (
    "pack_world",
    "pack_history",
    "pack_science",
    "pack_language",
    "pack_nature",
    "pack_craft",
    "pack_pop",
    "pack_sports",
    "pack_cuisine",
    "pack_pinoy",
    "world",
    "history",
    "science",
    "language",
    "nature",
    "craft",
    "pop",
    "sports",
    "cuisine",
    "pinoy",
)

_DESC_STOP_WORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "over", "under",
    "near", "made", "used", "known", "home", "often", "very", "most", "more",
    "also", "such", "many", "each", "both", "than", "then", "when", "where",
    "while", "which", "whose", "their", "there", "these", "those", "about",
    "after", "before", "between", "through", "across", "around", "along",
    "within", "without", "during", "among", "against", "famous", "popular",
    "classic", "common", "large", "small", "great", "iconic", "shaped",
    "famed", "found", "built", "born", "held", "worn", "played", "served",
    "using", "being", "having", "other", "another", "first", "second", "third",
    "one", "two", "three", "four", "five", "six", "its", "are", "was", "were",
    "has", "have", "had", "can", "will", "not", "but", "all", "any", "out",
    "off", "who", "what", "how", "why", "you", "your", "our", "his", "her",
}


def _extract_desc_tokens(clue_text: str, target: str) -> list[str]:
    """Extract clean non-spoiler descriptor words from a prose clue sentence."""
    t_toks = set(re.findall(r"[a-z]{2,}", str(target or "").lower()))
    out: list[str] = []
    seen: set[str] = set()
    for tok in re.findall(r"[a-z]{3,}", str(clue_text or "").lower()):
        if tok in _DESC_STOP_WORDS or tok in seen or tok in t_toks:
            continue
        if any(len(tt) >= 4 and (tok.startswith(tt) or tt.startswith(tok)) for tt in t_toks):
            continue
        seen.add(tok)
        out.append(tok)
        if len(out) >= 10:
            break
    return out


def normalize_target_entry(target: str, info: dict) -> dict:
    """
    Guarantee every pack target matches Anvillion's canonical schema:
      {"clue": str, "desc": list[str], "core": list[str], "loose": list[str], "tier": str}
    Fixes modular packs that stored the clue sentence in `desc` as a plain string.
    """
    if not isinstance(info, dict):
        return {"clue": "", "desc": [], "core": [], "loose": [], "tier": "mainstream"}
    out = dict(info)
    raw_clue = out.get("clue")
    raw_desc = out.get("desc")

    if isinstance(raw_desc, str):
        clue_str = str(raw_clue).strip() if isinstance(raw_clue, str) and raw_clue.strip() else raw_desc.strip()
        out["clue"] = clue_str
        out["desc"] = _extract_desc_tokens(clue_str, target)
    else:
        out["clue"] = str(raw_clue or "").strip()
        out["desc"] = [str(x).strip() for x in (raw_desc or []) if str(x).strip()] if isinstance(raw_desc, (list, tuple)) else []

    for grp in ("core", "loose"):
        raw_g = out.get(grp)
        if isinstance(raw_g, str):
            out[grp] = _extract_desc_tokens(raw_g, target)
        elif isinstance(raw_g, (list, tuple)):
            out[grp] = [str(x).strip() for x in raw_g if str(x).strip()]
        else:
            out[grp] = []

    if not out["desc"] and out["core"]:
        out["desc"] = list(out["core"][:4])
    return out


def load_all_packs() -> dict:
    """Discover and aggregate all available modular realm pack modules."""
    loaded_modules: list[str] = []
    clues: list[dict] = []
    riddles: dict[str, str] = {}
    synthetic_vocab: dict[str, list[tuple[str, float]]] = {}
    synonym_groups: list[set[str]] = []
    pack_categories: dict[str, set[str]] = {}

    for mod_name in PACK_MODULES:
        try:
            mod = importlib.import_module(f"{__name__}.{mod_name}")
        except ModuleNotFoundError:
            continue

        loaded_modules.append(mod_name)
        mod_clues = getattr(mod, "CLUES", None) or []
        for blk in mod_clues:
            if not isinstance(blk, dict) or not blk.get("category"):
                continue
            raw_targets = blk.get("targets") or {}
            norm_targets = {
                t: normalize_target_entry(t, info)
                for t, info in raw_targets.items()
            }
            clues.append({
                "category": blk["category"],
                "level": int(blk.get("level", 1)),
                "targets": norm_targets,
            })

        for k, v in (getattr(mod, "RIDDLES", None) or {}).items():
            if k not in riddles and v:
                riddles[k] = v

        for k, v in (getattr(mod, "SYNTHETIC_VOCAB", None) or {}).items():
            if k not in synthetic_vocab and v:
                synthetic_vocab[k] = v

        mod_syns = getattr(mod, "SYNONYM_GROUPS", None) or []
        if mod_syns:
            synonym_groups.extend(mod_syns)

        mod_pack_cats = getattr(mod, "PACK_CATEGORIES", None) or {}
        for pid, cats in mod_pack_cats.items():
            pack_categories.setdefault(pid, set()).update(cats)

        pack_id = getattr(mod, "PACK_ID", None)
        if pack_id:
            cat_names = {blk["category"] for blk in mod_clues if isinstance(blk, dict) and "category" in blk}
            if cat_names:
                pack_categories.setdefault(pack_id, set()).update(cat_names)

    return {
        "modules": loaded_modules,
        "clues": clues,
        "riddles": riddles,
        "synthetic_vocab": synthetic_vocab,
        "synonym_groups": synonym_groups,
        "pack_categories": pack_categories,
    }
