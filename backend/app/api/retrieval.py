from fastapi import APIRouter, Depends

from app.api.routes import get_rag_service
from app.models.schemas import (
    RetrievalDebugRequest,
    RetrievalDebugResponse,
    RetrievalDebugResult,
)
from app.services.rag import RAGService

router = APIRouter()


@router.post("/retrieval/debug", response_model=RetrievalDebugResponse)
async def retrieval_debug(
    request: RetrievalDebugRequest,
    rag: RAGService = Depends(get_rag_service),
) -> RetrievalDebugResponse:
    """Debug vector retrieval for RAG evaluation and tuning."""
    results, metadata = await rag.retrieve_debug(
        query=request.query,
        top_k=request.top_k,
        strategy=request.strategy,
    )
    return RetrievalDebugResponse(
        query=request.query,
        strategy=request.strategy,
        results=[
            RetrievalDebugResult(
                doc_id=item.doc_id,
                chunk_id=item.chunk_id,
                title=item.title,
                content=item.text,
                score=item.score if request.include_scores else None,
                source_url=item.source_url,
            )
            for item in results
        ],
        metadata=metadata,
    )
