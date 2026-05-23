import unittest

from app.models.schemas import DocumentSource
from app.services.chunker import chunk_document, clean_text, split_text


class ChunkerTests(unittest.TestCase):
    def test_clean_text_removes_empty_lines_and_boilerplate(self) -> None:
        text = "首页 > 服务\n\n手机发热  请先关闭后台。\n\n版权所有 2026"
        self.assertEqual(clean_text(text), "手机发热 请先关闭后台。")

    def test_split_text_respects_chunk_size(self) -> None:
        text = "第一段。" * 80
        chunks = split_text(text, chunk_size=60, overlap=10)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 60 for chunk in chunks))

    def test_chunk_document_keeps_metadata(self) -> None:
        document = DocumentSource(
            doc_id="doc-1",
            title="充电慢",
            content="充电慢时，请检查充电器。\n\n建议使用原装充电套装。",
            metadata={"category": "charging"},
        )
        chunks = chunk_document(document, chunk_size=80, overlap=10)
        self.assertEqual(chunks[0].chunk_id, "doc-1-0")
        self.assertEqual(chunks[0].metadata["category"], "charging")


if __name__ == "__main__":
    unittest.main()
