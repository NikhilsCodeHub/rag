from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    user_id: str = Field(..., min_length=1, description="Identifier of the asking user")
    question: str = Field(..., min_length=1, description="The user's question")


class AskResponse(BaseModel):
    unique_id: str
    status: str
    cached: bool = False
    response: str | None = None


class AnswerResponse(BaseModel):
    unique_id: str
    status: str
    response: str | None = None
