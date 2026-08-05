from typing import List

from pydantic import BaseModel


class NewFileMessage(BaseModel):
    file_path: str
    file_name: str
    created_date: str
    file_size: int


class ChunkMessage(BaseModel):
    chunk_id: str
    chunk_text: str
    file_name: str
    description: str = ""
    original_path: str
    chunk_index: int


class UserQuestionMessage(BaseModel):
    user_id: str
    datetime: str
    question: str
    unique_id: str


class RetrievedChunk(BaseModel):
    text: str
    file_name: str
    original_path: str
    score: float


class ToSummarizeMessage(BaseModel):
    unique_id: str
    question: str
    chunks: List[RetrievedChunk]
    datetime: str


class AIResponseMessage(BaseModel):
    user_id: str
    unique_id: str
    datetime: str
    question: str
    chunks: List[RetrievedChunk]
    response: str
