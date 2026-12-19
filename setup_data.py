# ---------------------------------------------------------------------------
# One-time setup for ANVILLION (v16.17.0 — synced with word_expansion & word_packs).
#   pip install -r requirements.txt
#   python setup_data.py
#
# What it does:
#   1. Downloads GloVe (glove-wiki-gigaword-100, about 130 MB) through gensim.
#   2. Builds a clean vocabulary (frequent, purely alphabetic, real words) and
#      always keeps every target / descriptor / related word from forge_data.py
#      AND word_expansion.py (including modular word_packs/ & SYNTHETIC_VOCAB anchors).
#   3. Applies "all-but-the-top" preprocessing with linear algebra:
#      subtract the mean vector, remove the top principal components (SVD),
#      then L2-normalize every row.
#   4. Saves data/vectors.npy, data/words.txt and data/meta.json (including
#      real corpus SVD singular values) for app.py and linalg_lab.py.
#
# Re-run this script whenever you edit forge_data.py or word_packs/.
# ---------------------------------------------------------------------------
import json
import os
import re
import sys

import numpy as np

import forge_data
try:
    import word_expansion
except Exception:
    word_expansion = None

# ---- constants you can tune ------------------------------------------------
REMOVE_COMPONENTS = 2   # number of top principal components removed
VOCAB_SIZE = 50000      # take this many of the most frequent GloVe words
MIN_ZIPF = 2.0          # wordfreq frequency floor (only used if wordfreq is installed)
GLOVE_MODEL = "glove-wiki-gigaword-100"
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _extract_alpha_tokens(phrase: str) -> list:
    cleaned = re.sub(r"[^a-z]+", " ", str(phrase or "").lower()).strip()
    return [tok for tok in cleaned.split() if len(tok) >= 2]


def collect_expansion_words() -> tuple:
    """Collect all alphabetic tokens from word_expansion.EXTRA_CLUES & SYNTHETIC_VOCAB anchors."""
    words = set()
    target_count = 0
    if word_expansion is None:
        return words, target_count

    for ec in getattr(word_expansion, "EXTRA_CLUES", []) or []:
        words.update(_extract_alpha_tokens(ec.get("category", "")))
        for t_str, info in (ec.get("targets") or {}).items():
            target_count += 1
            words.update(_extract_alpha_tokens(t_str))
            if isinstance(info, dict):
                for grp in ("core", "desc", "loose"):
                    raw_val = info.get(grp)
                    if isinstance(raw_val, str):
                        words.update(_extract_alpha_tokens(raw_val))
                    elif isinstance(raw_val, (list, tuple)):
                        for w in raw_val:
                            words.update(_extract_alpha_tokens(w))

    for s_term, anchors in (getattr(word_expansion, "SYNTHETIC_VOCAB", {}) or {}).items():
        words.update(_extract_alpha_tokens(s_term))
        for item in (anchors or []):
            aw = item[0] if isinstance(item, (tuple, list)) and item else item
            words.update(_extract_alpha_tokens(aw))

    stop = set(getattr(forge_data, "STOP_WORDS", set()) or set())
    words -= stop
    return words, target_count


def preprocess(vectors: np.ndarray, k: int = REMOVE_COMPONENTS, return_stats: bool = False):
    """Center, remove the top-k principal components via SVD, L2-normalize rows."""
    X = np.asarray(vectors, dtype=np.float64)
    X = X - X.mean(axis=0)                      # 1) subtract the mean vector
    _, S_pre, Vt = np.linalg.svd(X, full_matrices=False)
    top = Vt[:k]                                # 2) top-k principal directions
    X = X - (X @ top.T) @ top                   #    orthogonal projection P = I - W_k^T W_k
    norms = np.linalg.norm(X, axis=1, keepdims=True)
    X = X / np.where(norms == 0, 1, norms)      # 3) unit-length rows
    out = X.astype(np.float32)
    if not return_stats:
        return out
    eig_pre = S_pre ** 2
    eig_post = np.maximum(np.linalg.eigvalsh(out.astype(np.float64).T @ out.astype(np.float64))[::-1], 0.0)
    S_post = np.sqrt(eig_post)
    stats = {
        "vocab_size": int(out.shape[0]),
        "dim": int(out.shape[1]),
        "pre_svd_top5": [round(float(x), 4) for x in S_pre[:5]],
        "pre_var_top5": [round(float(x / np.sum(eig_pre) * 100.0), 2) for x in eig_pre[:5]],
        "removed_var_pct": round(float(np.sum(eig_pre[:k]) / np.sum(eig_pre) * 100.0), 2),
        "post_svd_top5": [round(float(x), 4) for x in S_post[:5]],
        "post_var_top5": [round(float(x / np.sum(eig_post) * 100.0), 2) for x in eig_post[:5]],
    }
    return out, stats


def main() -> None:
    try:
        import gensim.downloader as api
    except ImportError:
        sys.exit("gensim is missing. Run: pip install gensim")

    try:
        from wordfreq import zipf_frequency
    except ImportError:
        zipf_frequency = None
        print("wordfreq not installed, skipping the extra real-word filter "
              "(pip install wordfreq to enable it).")

    print(f"Downloading {GLOVE_MODEL} (one time, about 130 MB)...")
    kv = api.load(GLOVE_MODEL)

    base_required = set(forge_data.required_words())
    exp_words, exp_target_count = collect_expansion_words()
    required = base_required | exp_words
    missing = sorted(w for w in required if w not in kv.key_to_index)
    if missing:
        print(
            f"Note: {len(missing)} modern/regional tokens are not in 2014 GloVe "
            f"(forge_engine.py auto-synthesizes these onto the 100D unit sphere at runtime)."
        )
    required -= set(missing)
    exp_kept = len(exp_words & required)

    chosen, seen = [], set()
    for w in kv.index_to_key[:VOCAB_SIZE]:
        ok = w.isalpha() and w.isascii() and w.islower() and len(w) >= 2
        if ok and zipf_frequency is not None and w not in required:
            ok = zipf_frequency(w, "en") >= MIN_ZIPF
        if ok and w not in seen:
            chosen.append(w)
            seen.add(w)
    for w in sorted(required):                  # always keep curated + expansion words
        if w not in seen:
            chosen.append(w)
            seen.add(w)

    print(
        f"Vocabulary size: {len(chosen)} words "
        f"(+{exp_kept} expansion tokens across {exp_target_count} expanded targets). "
        f"Preprocessing vectors with SVD..."
    )
    vecs, stats = preprocess(np.array([kv[w] for w in chosen]), REMOVE_COMPONENTS, return_stats=True)

    os.makedirs(DATA_DIR, exist_ok=True)
    np.save(os.path.join(DATA_DIR, "vectors.npy"), vecs)
    with open(os.path.join(DATA_DIR, "words.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(chosen))
    meta = {
        "signature": forge_data.data_signature(),
        "model": GLOVE_MODEL,
        "remove_components": REMOVE_COMPONENTS,
        "expansion_targets": int(exp_target_count),
        "expansion_words_kept": int(exp_kept),
        **stats,
    }
    with open(os.path.join(DATA_DIR, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"Done! Saved {len(chosen)} words to {DATA_DIR}")
    print(f"Removed top-{REMOVE_COMPONENTS} principal directions ({stats['removed_var_pct']}% isotropic bias).")
    print("Now run:  uvicorn app:app --reload --port 3000")


if __name__ == "__main__":
    main()
