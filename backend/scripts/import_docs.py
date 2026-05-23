import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services.chunker import chunk_document  # noqa: E402
from app.services.document_loader import fetch_url, load_seed_jsonl, load_text_file  # noqa: E402
from crawl_honor import crawl_honor_support  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Import support documents into Qdrant.")
    parser.add_argument("--source", choices=["honor", "huawei", "xiaomi", "seed"], default="honor")
    parser.add_argument("--limit", type=int, default=50, help="Crawl/import limit.")
    parser.add_argument("--force", action="store_true", help="Force overwrite existing docs.")
    parser.add_argument(
        "--seed",
        default=str(PROJECT_ROOT / "data" / "seed" / "honor_support_seed.jsonl"),
        help="JSONL seed document path.",
    )
    parser.add_argument("--url", action="append", default=[], help="Public support URL to import.")
    parser.add_argument("--file", action="append", default=[], help="Local UTF-8 text file to import.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and chunk documents without upserting.")
    return parser.parse_args()


async def main() -> None:
    args = parse_args()
    seed_path = Path(args.seed)
    seed_documents = load_seed_jsonl(seed_path) if seed_path.exists() else []
    documents = []
    crawl_count = 0

    if args.source == "honor":
        crawled, stats = crawl_honor_support(limit=args.limit, force=args.force)
        crawl_count = len(crawled)
        documents.extend(crawled)
        if len(documents) < min(args.limit, 50):
            existing = {document.doc_id for document in documents}
            for document in seed_documents:
                if document.doc_id not in existing:
                    document.metadata.update({"source": "honor", "doc_type": document.metadata.get("category", "FAQ")})
                    documents.append(document)
                if len(documents) >= args.limit:
                    break
        print(
            "Crawl stats: "
            f"fetched={stats.fetched_pages}, saved={crawl_count}, "
            f"failed={stats.failed_pages}, robots_skipped={stats.skipped_by_robots}"
        )
    elif args.source == "seed":
        documents.extend(seed_documents[: args.limit])
    else:
        print(f"Source {args.source} is not implemented yet; falling back to seed data.")
        documents.extend(seed_documents[: args.limit])

    documents.extend(fetch_url(url) for url in args.url)
    documents.extend(load_text_file(Path(path)) for path in args.file)

    settings = get_settings()
    chunks = [
        chunk
        for document in documents
        for chunk in chunk_document(document, settings.chunk_size, settings.chunk_overlap)
    ]

    if args.dry_run:
        print(f"Parsed {len(documents)} documents into {len(chunks)} chunks.")
        return

    from app.services.rag import RAGService

    result = await RAGService(settings).ingest_documents(documents, force=args.force)
    print(
        "Imported "
        f"{result.imported_documents} documents and {result.imported_chunks} chunks "
        f"into collection '{result.collection}'."
    )
    print(f"Real crawled documents: {crawl_count}; total imported documents: {len(documents)}.")


if __name__ == "__main__":
    asyncio.run(main())
