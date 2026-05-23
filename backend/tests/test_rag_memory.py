import unittest
import uuid

from app.core.config import Settings
from app.models.schemas import DocumentSource
from app.services.rag import RAGService


class RAGMemoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_ingest_and_chat_with_memory_qdrant(self) -> None:
        settings = Settings(
            dashscope_api_key=None,
            embedding_dimensions=64,
            qdrant_url=":memory:",
            qdrant_collection=f"test_{uuid.uuid4().hex}",
            chunk_size=120,
            chunk_overlap=10,
        )
        service = RAGService(settings)
        await service.ingest_documents(
            [
                DocumentSource(
                    doc_id="charging",
                    title="充电慢",
                    content="手机充电慢时，请检查原装充电器、数据线、接口异物，并避免边充电边玩游戏。",
                )
            ]
        )

        response = await service.chat("手机充电很慢怎么办？", top_k=3)
        self.assertIn("充电", response.answer)
        self.assertGreaterEqual(len(response.sources), 1)


if __name__ == "__main__":
    unittest.main()
