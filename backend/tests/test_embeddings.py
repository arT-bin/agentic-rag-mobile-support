import unittest

from app.core.config import Settings
from app.services.embeddings import EmbeddingClient


class EmbeddingTests(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_embedding_has_expected_dimensions(self) -> None:
        settings = Settings(embedding_dimensions=32, dashscope_api_key=None)
        vector = await EmbeddingClient(settings).embed_query("手机发热怎么办")
        self.assertEqual(len(vector), 32)
        self.assertAlmostEqual(sum(value * value for value in vector), 1.0)


if __name__ == "__main__":
    unittest.main()
