from typing import List

from sentence_transformers import SentenceTransformer

from services.question_processor.config import Config


class EmbeddingModel:
    """Wraps a sentence-transformers model to produce dense embeddings.

    Identical in behavior to the vectorizer's model so that questions and
    stored chunks live in the same embedding space.
    """

    def __init__(self, model_name: str = Config.EMBEDDING_MODEL_NAME) -> None:
        self._model = SentenceTransformer(model_name)

    def embed(self, texts: List[str]) -> List[List[float]]:
        # L2-normalized, same as the vectorizer, so cosine == dot product.
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return [list(map(float, vec)) for vec in vectors]
