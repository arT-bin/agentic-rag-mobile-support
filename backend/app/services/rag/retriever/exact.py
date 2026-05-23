from app.core.config import Settings
from app.db.connection import load_all_chunks
from app.models.schemas import SearchResult
from app.services.rag.retriever.bm25 import tokenize


class ExactRetriever:
    def __init__(self, settings: Settings):
        self.settings = settings

    def search(self, query: str, limit: int = 20) -> list[SearchResult]:
        query_tokens = [token for token in set(tokenize(query)) if len(token) > 1]
        rows = []
        for row in load_all_chunks(self.settings):
            title = row["title"] or ""
            text = row["text"] or ""
            score = 0.0
            for token in query_tokens:
                if token in title:
                    score += 5.0
                if token in text:
                    score += 1.0
            if score > 0:
                row = dict(row)
                row["score"] = score
                rows.append(row)
        rows.sort(key=lambda item: item["score"], reverse=True)
        return [
            SearchResult(
                chunk_id=row["chunk_id"],
                doc_id=row["doc_id"],
                title=row["title"],
                text=row["text"],
                score=float(row.get("score", 1.0)),
                source_url=row["source_url"],
                metadata={"retriever": "exact", "doc_type": row.get("doc_type")},
            )
            for row in rows[:limit]
        ]
