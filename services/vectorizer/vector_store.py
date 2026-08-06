from typing import List

import chromadb
from chromadb.config import Settings

from shared import ChunkMessage
from .config import Config


class VectorStore:
    """ChromaDB persistence layer using PersistentClient for on-disk storage."""

    def __init__(
        self,
        path: str = Config.CHROMA_DB_PATH,
        collection_name: str = Config.COLLECTION_NAME,
    ) -> None:
        # PersistentClient stores data on disk (./chroma-data) instead of
        # requiring a running ChromaDB server. get_or_create makes re-runs safe.
        self._client = chromadb.PersistentClient(
            path=path,
            settings=Settings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(name=collection_name)

    def upsert_chunks(
        self,
        chunks: List[ChunkMessage],
        embeddings: List[List[float]],
    ) -> None:
        # Upsert (insert-or-update by chunk_id) lets re-ingestion overwrite a
        # chunk rather than duplicating it in the collection.
        self._collection.upsert(
            ids=[chunk.chunk_id for chunk in chunks],
            embeddings=embeddings,
            documents=[chunk.chunk_text for chunk in chunks],
            metadatas=[
                {
                    "file_name": chunk.file_name,
                    "description": chunk.description,
                    "original_path": chunk.original_path,
                    "chunk_index": chunk.chunk_index,
                    "chunk_text": chunk.chunk_text,
                }
                for chunk in chunks
            ],
        )