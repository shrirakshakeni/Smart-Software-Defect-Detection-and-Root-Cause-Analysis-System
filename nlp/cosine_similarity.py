# nlp/cosine_similarity.py
# Historical error-message similarity search using TF-IDF cosine similarity.
# Optionally uses Word2Vec/LSA embeddings when available.
#
# IMPORTANT: Similarity is a retrieval heuristic, not a diagnosis.
# A high similarity score does NOT confirm the same root cause.

import os
import sys
import numpy as np
from typing import Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from nlp.text_preprocessing import normalise
from utils.logger import get_logger

log = get_logger("nlp.cosine")

_DEFAULT_THRESHOLD = 0.30   # minimum similarity to include a match
_DEFAULT_TOP_K     = 5      # maximum results returned


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = np.linalg.norm(a)
    nb = np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def find_similar_errors(
    query_text:        str,
    historical_records: list[dict],
    top_k:             int   = _DEFAULT_TOP_K,
    threshold:         float = _DEFAULT_THRESHOLD,
    exclude_id:        Optional[str] = None,
    use_embeddings:    bool  = False,
) -> dict:
    """
    Find historical analysis records whose error messages are most similar
    to query_text.

    Parameters
    ----------
    query_text          Raw error message / stack trace to match.
    historical_records  List of dicts from get_all_analyses() or similar.
                        Each record is expected to have keys: id, filename,
                        language, error_logs, status, analysis_date, findings.
    top_k               Maximum number of results to return.
    threshold           Minimum cosine similarity to include a result.
    exclude_id          Analysis ID to exclude (the current analysis).
    use_embeddings      If True and an EmbeddingModel is available, use dense
                        vectors instead of TF-IDF sparse vectors.

    Returns
    -------
    dict with:
        available       bool
        query           normalised query text
        method          "tfidf" | "embeddings"
        matches         list of match dicts (sorted by similarity desc)
        note            disclaimer
    """
    if not query_text or not query_text.strip():
        return {
            "available": False,
            "reason":    "No query text provided.",
            "matches":   [],
        }

    # Collect candidate records that have error text
    candidates = []
    for rec in historical_records:
        if rec.get("id") == exclude_id:
            continue
        error_text = " ".join(filter(None, [
            rec.get("error_logs", ""),
            rec.get("stack_trace", ""),
            rec.get("app_logs", ""),
        ])).strip()
        if not error_text:
            continue
        candidates.append((rec, error_text))

    if not candidates:
        return {
            "available": False,
            "reason":    "No historical error records found to compare.",
            "matches":   [],
        }

    method = "tfidf"

    # ── Try embedding-based similarity first ───────────────────────────────────
    if use_embeddings:
        try:
            from nlp.word2vec_model import get_embedding_model
            emb_model = get_embedding_model()
            if emb_model.backend != "untrained":
                query_vec = emb_model.embed_text(query_text)
                if query_vec is not None:
                    scores = []
                    for rec, err_text in candidates:
                        cand_vec = emb_model.embed_text(err_text)
                        if cand_vec is not None:
                            scores.append((rec, err_text, _cosine(query_vec, cand_vec)))
                    if scores:
                        method = "embeddings"
                        return _build_result(query_text, scores, method, top_k, threshold)
        except Exception as e:
            log.debug(f"Embedding similarity failed, falling back to TF-IDF: {e}")

    # ── TF-IDF cosine similarity ───────────────────────────────────────────────
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    all_texts = [normalise(query_text)] + [normalise(err) for _, err in candidates]
    try:
        tfidf = TfidfVectorizer(max_features=3000, sublinear_tf=True)
        mat   = tfidf.fit_transform(all_texts)
    except Exception as e:
        return {"available": False, "reason": f"TF-IDF failed: {e}", "matches": []}

    query_vec = mat[0]
    cand_mats = mat[1:]
    sims      = cosine_similarity(query_vec, cand_mats)[0]

    scores = [(candidates[i][0], candidates[i][1], float(sims[i]))
              for i in range(len(candidates))]

    return _build_result(query_text, scores, method, top_k, threshold)


def _build_result(query: str, scores: list, method: str, top_k: int, threshold: float) -> dict:
    scores.sort(key=lambda x: -x[2])
    matches = []
    for rec, err_text, sim in scores[:top_k]:
        if sim < threshold:
            break
        # Find primary bug type from findings
        findings   = rec.get("findings", [])
        categories = list({f.get("bug_type", "") for f in findings if f.get("bug_type")})

        matches.append({
            "analysis_id":    rec.get("id", ""),
            "filename":       rec.get("filename", ""),
            "language":       rec.get("language", ""),
            "status":         rec.get("status", ""),
            "analysis_date":  rec.get("analysis_date", ""),
            "error_snippet":  err_text[:200],
            "similarity":     round(sim, 4),
            "similarity_pct": f"{sim * 100:.1f}%",
            "bug_categories": categories,
        })

    return {
        "available": True,
        "query":     normalise(query)[:200],
        "method":    method,
        "matches":   matches,
        "note": (
            "Similarity indicates textual resemblance only. "
            "It is NOT confirmation of the same root cause. "
            "Always verify any suggested match against the actual diagnostics."
        ),
    }
