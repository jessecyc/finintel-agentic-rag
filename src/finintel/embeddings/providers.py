"""Embedding providers.

* ``HashingEmbedder`` – deterministic signed feature hashing of unigrams+bigrams. No model
  download, used by unit tests and CI. It is *lexical*, so it is not a fair "dense" baseline;
  evaluation runs use ``FastEmbedEmbedder``.
* ``FastEmbedEmbedder`` – ``BAAI/bge-small-en-v1.5`` (384-d) via ONNX Runtime on CPU.
  Queries use the BGE retrieval instruction prefix (handled by ``query_embed``).
"""

from __future__ import annotations

import hashlib
import itertools
from collections.abc import Sequence
from typing import Protocol

import numpy as np

from finintel.config import Settings
from finintel.errors import ConfigurationError
from finintel.processing.text import lexical_tokens


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


def _l2(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=-1, keepdims=True)
    norms[norms == 0] = 1.0
    return (mat / norms).astype(np.float32)


class HashingEmbedder:
    def __init__(self, dim: int = 384):
        self.dim = dim
        self.name = f"hashing-{dim}"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = lexical_tokens(text)
        feats = toks + [f"{a}_{b}" for a, b in itertools.pairwise(toks)]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            idx = h % self.dim
            sign = 1.0 if (h >> 63) & 1 else -1.0
            v[idx] += sign
        return v

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return _l2(np.vstack([self._vec(t) for t in texts]))

    def embed_query(self, text: str) -> np.ndarray:
        return _l2(self._vec(text)[None, :])[0]


class FastEmbedEmbedder:
    def __init__(self, model: str, dim: int, batch_size: int = 64, cache_dir: str | None = None):
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:  # pragma: no cover
            raise ConfigurationError("fastembed is not installed: pip install 'finintel[ml]'") from exc
        self._model = TextEmbedding(model_name=model, cache_dir=cache_dir)
        self.name = model
        self.dim = dim
        self.batch_size = batch_size

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vecs = list(self._model.passage_embed(list(texts), batch_size=self.batch_size))
        mat = np.vstack(vecs).astype(np.float32)
        if mat.shape[1] != self.dim:
            raise ConfigurationError(f"Model {self.name} produced {mat.shape[1]}-d vectors; FININTEL_EMBEDDING_DIM={self.dim}")
        return _l2(mat)

    def embed_query(self, text: str) -> np.ndarray:
        vec = next(iter(self._model.query_embed([text])))
        return _l2(np.asarray(vec, dtype=np.float32)[None, :])[0]


_CACHE: dict[tuple, Embedder] = {}


def get_embedder(settings: Settings) -> Embedder:
    key = (settings.embedding_provider, settings.embedding_model, settings.embedding_dim)
    if key not in _CACHE:
        if settings.embedding_provider == "hash":
            _CACHE[key] = HashingEmbedder(settings.embedding_dim)
        else:
            _CACHE[key] = FastEmbedEmbedder(
                settings.embedding_model,
                settings.embedding_dim,
                settings.embedding_batch_size,
                str(settings.model_cache_dir) if settings.model_cache_dir else None,
            )
    return _CACHE[key]
