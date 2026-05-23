import time

from app.core.config import Settings
from app.db.connection import document_count, init_db, upsert_documents_and_chunks
from app.infra_ai.rerank.client import RerankClient
from app.models.schemas import ChatResponse, DocumentSource, ImportResponse, SourceCitation
from app.services.agent.graph import SupportAgent
from app.services.chunker import chunk_document
from app.services.embeddings import EmbeddingClient
from app.services.llm import LLMClient
from app.services.rag.postprocessor.pipeline import RetrievalPostProcessor
from app.services.rag.retriever.hybrid import HybridRetriever
from app.services.vector_store import QdrantVectorStore


class RAGService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.embeddings = EmbeddingClient(settings)
        self.llm = LLMClient(settings)
        self.vector_store = QdrantVectorStore(settings)
        self.retriever = HybridRetriever(settings, self.embeddings, self.vector_store)
        self.postprocessor = RetrievalPostProcessor(RerankClient(settings))

    async def ingest_documents(self, documents: list[DocumentSource], force: bool = False) -> ImportResponse:
        metadata_store_enabled = self.settings.qdrant_url not in {":memory:", "memory"}
        if metadata_store_enabled:
            init_db(self.settings)
        if force:
            self.vector_store.reset_collection()
        chunks = [
            chunk
            for document in documents
            for chunk in chunk_document(
                document,
                chunk_size=self.settings.chunk_size,
                overlap=self.settings.chunk_overlap,
            )
        ]
        if not chunks:
            return ImportResponse(
                imported_documents=len(documents),
                imported_chunks=0,
                collection=self.settings.qdrant_collection,
            )
        vectors = await self.embeddings.embed_texts([chunk.text for chunk in chunks])
        self.vector_store.upsert_chunks(chunks, vectors)
        if metadata_store_enabled:
            upsert_documents_and_chunks(self.settings, documents, chunks, force=force)
        return ImportResponse(
            imported_documents=len(documents),
            imported_chunks=len(chunks),
            collection=self.settings.qdrant_collection,
        )

    async def chat(self, question: str, top_k: int | None = None, session_id: str | None = None) -> ChatResponse:
        started = time.perf_counter()
        agent = SupportAgent(self.settings, self.embeddings, self.llm, self.vector_store)
        state = await agent.run(question, session_id=session_id)
        retrieved = state.retrieved[: top_k or 5]
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return ChatResponse(
            answer=state.answer,
            sources=[
                SourceCitation(
                    doc_id=item.doc_id,
                    chunk_id=item.chunk_id,
                    title=item.title,
                    snippet=item.text[:180],
                    score=item.score,
                    source_url=item.source_url,
                )
                for item in retrieved
            ],
            trace={
                **state.trace,
                "models": {
                    "embedding": self.settings.embedding_model,
                    "llm": self.settings.llm_model,
                    "fallback_enabled": self.settings.dashscope_api_key is None,
                },
                "latency_ms": elapsed_ms,
            },
            need_followup=state.need_followup,
            followup_question=state.followup_question,
            low_relevance_warning=state.low_relevance_warning,
        )

    async def retrieve_debug(
        self,
        query: str,
        top_k: int = 5,
        strategy: str = "vector",
    ) -> tuple[list, dict]:
        started = time.perf_counter()
        results = await self.retriever.search(query, limit=max(top_k, self.settings.retrieval_top_k), strategy=strategy)
        if strategy == "hybrid":
            results = await self.postprocessor.run(query, results, top_k=top_k)
        else:
            results = results[:top_k]
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        try:
            total_docs = document_count(self.settings)
        except Exception:
            total_docs = 0
        metadata = {
            "total_docs": total_docs,
            "embedding_model": self.settings.embedding_model,
            "latency_ms": elapsed_ms,
        }
        return results, metadata
