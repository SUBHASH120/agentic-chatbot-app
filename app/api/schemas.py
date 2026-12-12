# Pydantic models define and validate JSON sent to and returned from FastAPI.
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """A chat request containing one session ID and one non-empty message."""
    session_id: str = Field(min_length=1, max_length=128)
    message: str = Field(min_length=1)


class ChatResponse(BaseModel):
    """The complete answer plus route metadata and source URLs/filenames."""
    session_id: str
    answer: str
    route: str
    sources: list[str]
    images: list[str] = Field(default_factory=list)


class IngestResponse(BaseModel):
    """Confirmation returned after an uploaded file is split and embedded."""
    filename: str
    chunks: int
