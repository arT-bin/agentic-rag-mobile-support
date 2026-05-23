import uuid
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.http import models

from app.core.config import Settings
from app.models.schemas import DocumentChunk, SearchResult


def vector_point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class QdrantVectorStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        if settings.qdrant_url in {":memory:", "memory"}:
            self.client = QdrantClient(location=":memory:")
        else:
            self.client = QdrantClient(url=settings.qdrant_url)
        self.collection = settings.qdrant_collection

    def ensure_collection(self) -> None:
        existing = [item.name for item in self.client.get_collections().collections]
        if self.collection in existing:
            return
        self.client.create_collection(
            collection_name=self.collection,
            vectors_config=models.VectorParams(
                size=self.settings.embedding_dimensions,
                distance=models.Distance.COSINE,
            ),
        )

    def reset_collection(self) -> None:
        existing = [item.name for item in self.client.get_collections().collections]
        if self.collection in existing:
            self.client.delete_collection(collection_name=self.collection)
        self.ensure_collection()

    def upsert_chunks(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors length mismatch")
        self.ensure_collection()
        points = [
            models.PointStruct(
                id=vector_point_id(chunk.chunk_id),
                vector=vector,
                payload={
                    "chunk_id": chunk.chunk_id,
                    "doc_id": chunk.doc_id,
                    "title": chunk.title,
                    "text": chunk.text,
                    "chunk_index": chunk.chunk_index,
                    "source_url": chunk.source_url,
                    "metadata": chunk.metadata,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self.client.upsert(collection_name=self.collection, points=points)

    def search(self, query_vector: list[float], limit: int = 20) -> list[SearchResult]:
        self.ensure_collection()
        raw_results: list[Any]
        if hasattr(self.client, "search"):
            raw_results = self.client.search(
                collection_name=self.collection,
                query_vector=query_vector,
                limit=limit,
                with_payload=True,
            )
        else:
            raw_results = self.client.query_points(
                collection_name=self.collection,
                query=query_vector,
                limit=limit,
                with_payload=True,
            ).points

        results: list[SearchResult] = []
        for item in raw_results:
            payload = item.payload or {}
            results.append(
                SearchResult(
                    chunk_id=payload.get("chunk_id", str(item.id)),
                    doc_id=payload.get("doc_id", ""),
                    title=payload.get("title", ""),
                    text=payload.get("text", ""),
                    score=float(item.score),
                    source_url=payload.get("source_url"),
                    metadata=payload.get("metadata") or {},
                )
            )
        return results
