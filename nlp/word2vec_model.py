# nlp/word2vec_model.py
#
# Word2Vec-style dense word embeddings for BugDetector AI.
#
# Implementation note:
#   gensim 4.4.0 fails to build its Cython extensions on Python 3.14.
#   This module therefore implements a pure-scikit-learn fallback that
#   produces dense token-level representations via TF-IDF + TruncatedSVD
#   (Latent Semantic Analysis).  This provides semantically informed
#   dense vectors without requiring gensim.
#
#   If gensim becomes installable in a future environment, replace
#   _EmbeddingModel._train_lsa() with a gensim Word2Vec call and keep
#   the same public interface.
#
# The module clearly documents:
#   - Which backend is in use (gensim Word2Vec or LSA fallback).
#   - Vocabulary size and training corpus size.
#   - Embedding dimensions.
#   - Any known limitations.

import os
import sys
import re
import numpy as np
import joblib
from typing import Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from config import MODELS_DIR
from nlp.text_preprocessing import tokenise, preprocess_batch
from utils.logger import get_logger

log = get_logger("nlp.word2vec")

_W2V_MODEL_FILE   = "word2vec_model.joblib"
_MIN_CORPUS_SIZE  = 10     # refuse to train on tiny corpora
_EMBEDDING_DIM    = 50     # LSA dimension (also used as word2vec vector_size)


# ── Gensim availability check ──────────────────────────────────────────────────

def _gensim_available() -> bool:
    try:
        import gensim  # noqa: F401
        return True
    except ImportError:
        return False


# ── Embedding model ────────────────────────────────────────────────────────────

class EmbeddingModel:
    """
    Wraps either a gensim Word2Vec model or a TF-IDF+LSA fallback.
    Public interface is identical for both backends.
    """

    def __init__(self):
        self.backend:        str   = "untrained"   # "gensim_w2v" | "lsa_fallback" | "untrained"
        self.vector_size:    int   = _EMBEDDING_DIM
        self.vocab_size:     int   = 0
        self.corpus_size:    int   = 0
        self._gensim_model         = None          # gensim KeyedVectors
        self._tfidf                = None          # TfidfVectorizer
        self._svd                  = None          # TruncatedSVD
        self._vocab_index: dict    = {}            # token → row index in _word_matrix
        self._word_matrix: Optional[np.ndarray] = None   # (vocab, dim)

    # ── Training ───────────────────────────────────────────────────────────────

    def train(self, texts: list[str]) -> dict:
        """
        Train embeddings on a list of raw text strings.
        Returns a metadata dict describing what was trained.
        """
        normalised = preprocess_batch(texts)
        non_empty  = [t for t in normalised if t.strip()]

        if len(non_empty) < _MIN_CORPUS_SIZE:
            log.warning(f"Word2Vec training skipped: only {len(non_empty)} non-empty texts "
                        f"(minimum {_MIN_CORPUS_SIZE}).")
            return {
                "available":     False,
                "reason":        f"Insufficient training corpus ({len(non_empty)} samples; "
                                 f"minimum {_MIN_CORPUS_SIZE}).",
                "corpus_size":   len(non_empty),
                "backend":       "untrained",
            }

        if _gensim_available():
            return self._train_gensim(non_empty)
        else:
            return self._train_lsa(non_empty)

    def _train_gensim(self, normalised_texts: list[str]) -> dict:
        from gensim.models import Word2Vec
        tokenised = [t.split() for t in normalised_texts]
        model = Word2Vec(
            sentences=tokenised,
            vector_size=_EMBEDDING_DIM,
            window=5,
            min_count=1,
            workers=1,
            seed=42,
            epochs=20,
        )
        self._gensim_model = model.wv
        self.backend       = "gensim_w2v"
        self.vocab_size    = len(model.wv)
        self.corpus_size   = len(normalised_texts)
        self.vector_size   = _EMBEDDING_DIM
        log.info(f"gensim Word2Vec trained: vocab={self.vocab_size} corpus={self.corpus_size}")
        return self._meta()

    def _train_lsa(self, normalised_texts: list[str]) -> dict:
        """TF-IDF + TruncatedSVD (Latent Semantic Analysis) fallback."""
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.decomposition import TruncatedSVD

        tfidf = TfidfVectorizer(max_features=5000, sublinear_tf=True)
        X     = tfidf.fit_transform(normalised_texts)

        n_components = min(_EMBEDDING_DIM, X.shape[1] - 1, X.shape[0] - 1)
        if n_components < 2:
            self.backend = "untrained"
            return {"available": False, "reason": "TF-IDF matrix too small for SVD.",
                    "corpus_size": len(normalised_texts), "backend": "untrained"}

        svd = TruncatedSVD(n_components=n_components, random_state=42)
        svd.fit(X)

        # Build word-level embedding matrix: each word's embedding is its TF-IDF
        # row in the SVD-reduced space (column of the SVD components matrix).
        vocab      = tfidf.get_feature_names_out()
        word_vecs  = svd.components_.T   # shape (vocab_size, n_components)

        self._tfidf        = tfidf
        self._svd          = svd
        self._vocab_index  = {word: i for i, word in enumerate(vocab)}
        self._word_matrix  = word_vecs.astype(np.float32)
        self.backend       = "lsa_fallback"
        self.vocab_size    = len(vocab)
        self.corpus_size   = len(normalised_texts)
        self.vector_size   = n_components
        log.info(f"LSA fallback trained: vocab={self.vocab_size} dim={self.vector_size}")
        return self._meta()

    # ── Inference ──────────────────────────────────────────────────────────────

    def embed_text(self, text: str) -> Optional[np.ndarray]:
        """
        Return a fixed-length embedding for a text string.
        Uses mean-pooling over token embeddings.
        Returns None when no tokens have known embeddings.
        """
        if self.backend == "untrained":
            return None

        tokens   = tokenise(text)
        vectors  = []

        if self.backend == "gensim_w2v" and self._gensim_model is not None:
            for tok in tokens:
                if tok in self._gensim_model:
                    vectors.append(self._gensim_model[tok])

        elif self.backend == "lsa_fallback" and self._word_matrix is not None:
            for tok in tokens:
                idx = self._vocab_index.get(tok)
                if idx is not None:
                    vectors.append(self._word_matrix[idx])

        if not vectors:
            return None
        return np.mean(vectors, axis=0).astype(np.float32)

    def embed_batch(self, texts: list[str]) -> list[Optional[np.ndarray]]:
        return [self.embed_text(t) for t in texts]

    def _meta(self) -> dict:
        return {
            "available":    self.backend != "untrained",
            "backend":      self.backend,
            "vocab_size":   self.vocab_size,
            "corpus_size":  self.corpus_size,
            "vector_size":  self.vector_size,
            "note": (
                "Embeddings trained on the same 1,800-message synthetic log dataset "
                "used for the log classifier. LSA-based fallback used because gensim "
                "does not build on Python 3.14."
                if self.backend == "lsa_fallback"
                else "gensim Word2Vec embeddings."
            ),
        }

    # ── Persistence ────────────────────────────────────────────────────────────

    def save(self, path: Optional[str] = None):
        dest = path or os.path.join(MODELS_DIR, _W2V_MODEL_FILE)
        joblib.dump(self, dest)
        log.info(f"Embedding model saved: {dest}")

    @classmethod
    def load(cls, path: Optional[str] = None) -> "EmbeddingModel":
        src = path or os.path.join(MODELS_DIR, _W2V_MODEL_FILE)
        if not os.path.exists(src):
            log.warning(f"Embedding model not found at {src}")
            return cls()
        try:
            obj = joblib.load(src)
            if isinstance(obj, cls):
                return obj
        except Exception as e:
            log.error(f"Failed to load embedding model: {e}")
        return cls()


# ── Module-level convenience ───────────────────────────────────────────────────

_cached: Optional[EmbeddingModel] = None


def get_embedding_model() -> EmbeddingModel:
    """Return the cached embedding model (loads from disk if needed)."""
    global _cached
    if _cached is None:
        _cached = EmbeddingModel.load()
    return _cached


def reset_cache():
    global _cached
    _cached = None
