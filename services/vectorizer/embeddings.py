from typing import List

from sentence_transformers import SentenceTransformer

from services.vectorizer.config import Config


class EmbeddingModel:
    """Wraps a sentence-transformers model to produce dense embeddings."""

    def __init__(self, model_name: str = Config.EMBEDDING_MODEL_NAME) -> None:
        self._model = SentenceTransformer(model_name)

    def embed(self, texts: List[str]) -> List[List[float]]:
        # Encode with L2-normalization so cosine similarity == dot product,
        # making ChromaDB's default distance ranking meaningful.
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return [list(map(float, vec)) for vec in vectors]