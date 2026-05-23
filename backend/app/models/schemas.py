from typing import Any

from pydantic import BaseModel, Field, HttpUrl


class DocumentSource(BaseModel):
    doc_id: str
    title: str
    content: str
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentChunk(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    text: str
    chunk_index: int
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchResult(BaseModel):
    chunk_id: str
    doc_id: str
    title: str
    text: str
    score: float
    source_url: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class SourceCitation(BaseModel):
    doc_id: str
    chunk_id: str
    title: str
    snippet: str
    score: float
    source_url: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceCitation]
    trace: dict[str, Any] = Field(default_factory=dict)
    need_followup: bool = False
    followup_question: str | None = None
    low_relevance_warning: bool = False


class ImportRequest(BaseModel):
    urls: list[HttpUrl] = Field(default_factory=list)
    local_paths: list[str] = Field(default_factory=list)


class ImportResponse(BaseModel):
    imported_documents: int
    imported_chunks: int
    collection: str


class ImportTaskResponse(BaseModel):
    task_id: str
    status: str


class ImportTaskStatus(BaseModel):
    task_id: str
    status: str
    progress: int = 0
    message: str = ""
    result: dict[str, Any] | None = None


class RetrievalDebugRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=50)
    strategy: str = Field(default="vector", pattern="^(vector|bm25|hybrid)$")
    include_scores: bool = True


class RetrievalDebugResult(BaseModel):
    doc_id: str
    chunk_id: str
    title: str
    content: str
    score: float | None = None
    source_url: str | None = None


class RetrievalDebugResponse(BaseModel):
    query: str
    strategy: str
    results: list[RetrievalDebugResult]
    metadata: dict[str, Any] = Field(default_factory=dict)
