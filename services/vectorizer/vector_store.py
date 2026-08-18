from datetime import datetime, timezone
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
        # ------------------------------------------------------------------
        # CHROMADB MODE: EMBEDDED (PersistentClient) — current.
        # Data is stored on disk (./chroma-data) inside this process. No
        # server needed.
        #
        # TO SWITCH TO SERVER MODE (the `chromadb` docker container, port 8000):
        #   1. docker compose up -d chromadb
        #   2. Replace the PersistentClient below with:
        #        self._client = chromadb.HttpClient(
        #            host=Config.CHROMA_SERVER_HOST, port=Config.CHROMA_SERVER_PORT,
        #            settings=Settings(anonymized_telemetry=False))
        #   3. The Question Processor MUST switch to HttpClient too (it reads
        #      the same collection), so both services use the same mode.
        #      Never mix modes on the same data dir (sqlite lock conflicts).
        # ------------------------------------------------------------------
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
        embedded_at = datetime.now(timezone.utc).isoformat()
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
                    "file_size": chunk.file_size,
                    "embedded_at": embedded_at,
                }
                for chunk in chunks
            ],
        )