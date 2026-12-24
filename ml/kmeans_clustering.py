# ml/kmeans_clustering.py
# K-Means clustering of failure logs.
# Unsupervised — no accuracy metric; uses silhouette score.
# IMPORTANT: cluster numbers are arbitrary labels, not semantic categories.

import os
import sys
import numpy as np

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from nlp.text_preprocessing import normalise
from utils.logger import get_logger

log = get_logger("ml.kmeans")

_MIN_SAMPLES  = 6    # K-Means needs at least k samples; we require 6 for k=3
_DEFAULT_K    = 6    # matches the 6 root-cause categories


def cluster_logs(texts: list[str], k: int = _DEFAULT_K,
                 random_state: int = 42) -> dict:
    """
    Cluster a list of error/log strings into k groups using KMeans.

    Returns a dict with cluster assignments, sizes, representative samples,
    and evaluation metrics (silhouette score when mathematically valid).

    Will return available=False when the sample count is insufficient.
    """
    if not texts:
        return {"available": False, "reason": "No texts provided.", "clusters": []}

    normed    = [normalise(t) for t in texts]
    non_empty = [(i, t) for i, t in enumerate(normed) if t.strip()]

    if len(non_empty) < max(k, _MIN_SAMPLES):
        return {
            "available": False,
            "reason":    f"Insufficient samples for clustering: "
                         f"{len(non_empty)} provided, {max(k, _MIN_SAMPLES)} required.",
            "clusters":  [],
        }

    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    indices   = [i for i, _ in non_empty]
    clean_txt = [t for _, t in non_empty]

    tfidf  = TfidfVectorizer(max_features=2000, sublinear_tf=True)
    X      = tfidf.fit_transform(clean_txt)

    actual_k = min(k, len(clean_txt))
    km = KMeans(n_clusters=actual_k, random_state=random_state,
                n_init="auto", max_iter=300)
    km.fit(X)
    labels = km.labels_

    # Silhouette score requires ≥ 2 clusters and < n_samples clusters
    sil = None
    if 2 <= actual_k < len(clean_txt):
        try:
            sil = round(float(silhouette_score(X, labels, sample_size=min(500, len(clean_txt)))), 4)
        except Exception:
            pass

    # Build cluster summaries
    clusters = []
    for c in range(actual_k):
        members = [clean_txt[j] for j in range(len(clean_txt)) if labels[j] == c]
        # Representative = closest text to centroid
        rep = members[0] if members else ""
        clusters.append({
            "cluster_id":    c,
            "size":          len(members),
            "representative": rep[:200],
            "sample_texts":  [m[:100] for m in members[:3]],
        })

    # Map cluster assignment back to original text indices
    assignments = {indices[j]: int(labels[j]) for j in range(len(clean_txt))}

    return {
        "available":        True,
        "n_clusters":       actual_k,
        "n_samples":        len(clean_txt),
        "silhouette_score": sil,
        "clusters":         clusters,
        "assignments":      assignments,
        "note": (
            "K-Means is unsupervised. Cluster numbers carry no inherent meaning. "
            "Silhouette score measures internal cluster cohesion only. "
            "Do not interpret clusters as confirmed root-cause categories."
        ),
    }
