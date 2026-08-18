from typing import List

from pydantic import BaseModel

# All messages that flow between services are defined here as Pydantic
# models. They are JSON-serialized onto RabbitMQ by the shared publisher and
# parsed back into these shapes by consumers, giving every service a single
# source of truth for queue payloads.


class NewFileMessage(BaseModel):
    """Published by the File Monitor when a new document lands in the inbox."""
    file_path: str
    file_name: str
    created_date: str
    file_size: int


class ChunkMessage(BaseModel):
    """One extracted, text-split chunk sent by Text Extractor to the Vectorizer."""
    chunk_id: str
    chunk_text: str
    file_name: str
    description: str = ""
    original_path: str
    chunk_index: int
    file_size: int = 0


class UserQuestionMessage(BaseModel):
    """A user's question, published by the API Gateway to the Question Processor."""
    user_id: str
    datetime: str
    question: str
    unique_id: str


class RetrievedChunk(BaseModel):
    """A single vector-search hit: the text plus where it came from and its score."""
    text: str
    file_name: str
    original_path: str
    score: float


class ToSummarizeMessage(BaseModel):
    """Question plus retrieved chunks, sent by Question Processor to the Summarizer."""
    unique_id: str
    user_id: str
    question: str
    chunks: List[RetrievedChunk]
    datetime: str


class AIResponseMessage(BaseModel):
    """Final answer returned by the Summarizer back to the API Gateway."""
    user_id: str
    unique_id: str
    datetime: str
    question: str
    chunks: List[RetrievedChunk]
    response: str
