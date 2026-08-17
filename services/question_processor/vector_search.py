from typing import List

import chromadb
from chromadb.config import Settings

from shared import RetrievedChunk
from .config import Config


class VectorSearch:
    """Reads top-k chunks from ChromaDB for a question embedding.

    Reads the SAME collection the vectorizer writes to. Both services must use
    the same ChromaDB mode (see the switch-mode note in
    services/vectorizer/vector_store.py) — embedded PersistentClient currently.
    """

    def __init__(
        self,
        path: str = Config.CHROMA_DB_PATH,
        collection_name: str = Config.COLLECTION_NAME,
        top_k: int = Config.TOP_K,
    ) -> None:
        # Matches the vectorizer: PersistentClient on the same on-disk dir.
        self._client = chromadb.PersistentClient(
            path=path,
            settings=Settings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(name=collection_name)
        self._top_k = top_k

    def query(self, embedding: List[float], top_k: int | None = None) -> List[RetrievedChunk]:
        k = top_k or self._top_k
        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )
        documents = results["documents"][0]
        metadatas = results["metadatas"][0]
        distances = results["distances"][0]

        chunks: List[RetrievedChunk] = []
        for doc, metadata, distance in zip(documents, metadatas, distances):
            # ChromaDB may return None metadata for a chunk; treat it as empty.
            metadata = metadata or {}
            chunks.append(
                RetrievedChunk(
                    text=doc,
                    file_name=metadata.get("file_name", ""),
                    original_path=metadata.get("original_path", ""),
                    # Chroma's default metric is squared L2; embeddings are
                    # L2-normalized, so true cosine similarity = 1 - dist/2.
                    score=round(1.0 - distance / 2.0, 4),
                )
            )
        return chunks
