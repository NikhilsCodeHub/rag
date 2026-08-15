import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    # Infra connection details plus the embedding model and on-disk ChromaDB
    # location. Defaults keep a local dev environment working out of the box.
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
    RABBITMQ_VHOST = os.getenv("RABBITMQ_VHOST", "/")

    EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")

    # ChromaDB connection. Embedded mode (current): CHROMA_DB_PATH is the
    # on-disk directory used by PersistentClient. Server mode: uncomment the
    # CHROMA_SERVER_HOST/PORT vars and use chromadb.HttpClient in
    # vector_store.py instead (CHROMA_DB_PATH is then unused). Every service
    # touching the same collection must use the same mode.
    CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", "./chroma-data")
    COLLECTION_NAME = os.getenv("COLLECTION_NAME", "rag_documents")
    # CHROMA_SERVER_HOST = os.getenv("CHROMA_SERVER_HOST", "localhost")
    # CHROMA_SERVER_PORT = int(os.getenv("CHROMA_SERVER_PORT", "8000"))