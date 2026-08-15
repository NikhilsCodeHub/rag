import os

from dotenv import load_dotenv

load_dotenv()


class Config:
    # Infra connection details plus the embedding model, ChromaDB location and
    # retrieval depth (TOP_K). The embedding model MUST match the vectorizer's,
    # otherwise questions and stored chunks won't be in the same vector space.
    RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
    RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
    RABBITMQ_USER = os.getenv("RABBITMQ_USER", "guest")
    RABBITMQ_PASSWORD = os.getenv("RABBITMQ_PASSWORD", "guest")
    RABBITMQ_VHOST = os.getenv("RABBITMQ_VHOST", "/")

    EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
    CHROMA_DB_PATH = os.getenv("CHROMA_DB_PATH", "./chroma-data")
    COLLECTION_NAME = os.getenv("COLLECTION_NAME", "rag_documents")
    TOP_K = int(os.getenv("TOP_K", "5"))
