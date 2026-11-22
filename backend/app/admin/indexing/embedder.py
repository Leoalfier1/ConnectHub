import hashlib
import math
import os
import struct
import sys

from app.admin.indexing.config import (
    embedding_backend,
    embedding_batch_size,
    embedding_device,
    embedding_dim,
    embedding_model,
)


class EmbeddingProblem(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _stub_allowed() -> bool:
    app_env = os.environ.get("APP_ENV", "production").strip().lower()
    if app_env in {"development", "test", "testing"}:
        return True
    return "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST"))


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 0:
        return vector
    return [value / norm for value in vector]


class StubEmbedder:
    name = "stub"
    is_stub = True

    def __init__(self, dim: int | None = None) -> None:
        self.dim = dim or embedding_dim()

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            seed = hashlib.sha256(text.encode("utf-8")).digest()
            values: list[float] = []
            counter = 0
            while len(values) < self.dim:
                digest = hashlib.sha256(seed + struct.pack(">I", counter)).digest()
                for offset in range(0, len(digest), 4):
                    if len(values) >= self.dim:
                        break
                    number = int.from_bytes(digest[offset:offset + 4], "big")
                    values.append((number / 0xFFFFFFFF) * 2.0 - 1.0)
                counter += 1
            vectors.append(_normalize(values))
        return vectors


class SentenceTransformerEmbedder:
    is_stub = False

    def __init__(self) -> None:
        self.name = embedding_model()
        self.dim = embedding_dim()
        self.batch_size = embedding_batch_size()
        self.device = embedding_device()
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except Exception as exc:  # pragma: no cover - dependency failure
                raise EmbeddingProblem(
                    "embedding_unavailable",
                    "The embedding model is not available on this server.",
                ) from exc
            try:
                self._model = SentenceTransformer(self.name, device=self.device)
            except Exception as exc:  # pragma: no cover - model download failure
                raise EmbeddingProblem(
                    "embedding_unavailable",
                    "The embedding model could not be loaded.",
                ) from exc
        return self._model

    def encode(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        try:
            encoded = model.encode(
                texts,
                batch_size=self.batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        except Exception as exc:  # pragma: no cover - runtime failure
            raise EmbeddingProblem(
                "embedding_failed",
                "The passages could not be embedded.",
            ) from exc
        vectors = [list(map(float, row)) for row in encoded]
        for vector in vectors:
            if len(vector) != self.dim:
                raise EmbeddingProblem(
                    "embedding_dimension_mismatch",
                    "The embedding model returned an unexpected vector size.",
                )
        return vectors


def get_embedder():
    backend = embedding_backend()
    if backend == "stub":
        if not _stub_allowed():
            raise EmbeddingProblem(
                "stub_not_allowed",
                "Test embeddings are not allowed in this environment.",
            )
        return StubEmbedder()
    if backend == "sentence-transformers":
        return SentenceTransformerEmbedder()
    raise EmbeddingProblem(
        "invalid_embedding_backend",
        "The configured embedding backend is not supported.",
    )


def embed_texts(texts: list[str], embedder=None) -> list[list[float]]:
    if not texts:
        return []
    active = embedder or get_embedder()
    return active.encode(list(texts))
