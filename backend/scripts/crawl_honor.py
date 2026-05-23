import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from app.models.schemas import DocumentSource  # noqa: E402
from app.services.chunker import clean_text  # noqa: E402


HONOR_SUPPORT_URL = "https://www.hihonor.com/cn/support/"
USER_AGENT = "phone-support-agent-crawler/0.1 (+https://localhost)"


@dataclass
class CrawlStats:
    fetched_pages: int = 0
    saved_documents: int = 0
    skipped_by_robots: int = 0
    failed_pages: int = 0


def safe_id(url: str, title: str) -> str:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    slug = "".join(ch if ch.isalnum() else "-" for ch in title.lower()).strip("-")
    return f"honor-{slug[:60] or 'support'}-{digest}"


def doc_type_from_url(url: str, title: str) -> str:
    text = f"{url} {title}".lower()
    if any(token in text for token in ["warranty", "保修", "policy", "政策"]):
        return "保修政策"
    if any(token in text for token in ["repair", "寄修", "维修", "service"]):
        return "维修流程"
    if any(token in text for token in ["service-center", "服务中心"]):
        return "服务中心"
    return "FAQ"


def robots_parser(start_url: str) -> RobotFileParser:
    parsed = urlparse(start_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = RobotFileParser()
    parser.set_url(robots_url)
    try:
        parser.read()
    except Exception:
        parser.parse(["User-agent: *", "Allow: /"])
    return parser


def extract_links(base_url: str, html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for anchor in soup.find_all("a", href=True):
        url = urljoin(base_url, anchor["href"]).split("#", 1)[0]
        parsed = urlparse(url)
        if parsed.netloc not in {"www.hihonor.com", "www.honor.com"}:
            continue
        if "/cn/support" not in parsed.path:
            continue
        if url not in links:
            links.append(url)
    return links


def extract_document(url: str, html: str) -> DocumentSource | None:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "svg"]):
        tag.decompose()
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
    heading = soup.find(["h1", "h2"])
    if heading and heading.get_text(strip=True):
        title = heading.get_text(" ", strip=True)
    title = title or urlparse(url).path.rstrip("/").split("/")[-1] or "荣耀支持文档"

    main = soup.find("main") or soup.find("article") or soup.body or soup
    content = clean_text(main.get_text("\n", strip=True))
    if len(content) < 80:
        return None

    return DocumentSource(
        doc_id=safe_id(url, title),
        title=title[:500],
        content=content,
        source_url=url,
        metadata={
            "source": "honor",
            "brand": "荣耀",
            "doc_type": doc_type_from_url(url, title),
            "crawler": "hihonor_support",
        },
    )


def save_artifacts(url: str, html: str, document: DocumentSource | None) -> None:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
    raw_dir = PROJECT_ROOT / "data" / "raw" / "honor"
    processed_dir = PROJECT_ROOT / "data" / "processed" / "honor"
    raw_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{digest}.html").write_text(html, encoding="utf-8")
    if document:
        (processed_dir / f"{document.doc_id}.txt").write_text(
            f"{document.title}\n{document.source_url}\n\n{document.content}",
            encoding="utf-8",
        )


def crawl_honor_support(limit: int = 50, force: bool = False) -> tuple[list[DocumentSource], CrawlStats]:
    parser = robots_parser(HONOR_SUPPORT_URL)
    stats = CrawlStats()
    documents: list[DocumentSource] = []
    seen_urls: set[str] = set()
    queue = [HONOR_SUPPORT_URL]

    with httpx.Client(
        timeout=20.0,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        while queue and len(documents) < limit:
            url = queue.pop(0)
            if url in seen_urls:
                continue
            seen_urls.add(url)

            if not parser.can_fetch(USER_AGENT, url):
                stats.skipped_by_robots += 1
                continue

            time.sleep(1.0)
            try:
                response = client.get(url)
                response.raise_for_status()
            except Exception:
                stats.failed_pages += 1
                continue

            stats.fetched_pages += 1
            html = response.text
            document = extract_document(url, html)
            save_artifacts(url, html, document)
            if document and document.doc_id not in {item.doc_id for item in documents}:
                documents.append(document)
                stats.saved_documents += 1

            for link in extract_links(url, html):
                if link not in seen_urls and link not in queue:
                    queue.append(link)

    manifest = PROJECT_ROOT / "data" / "processed" / "honor" / "manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        json.dumps([doc.model_dump() for doc in documents], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return documents, stats


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crawl Honor support pages.")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    documents, stats = crawl_honor_support(limit=args.limit, force=args.force)
    print(
        f"Crawled {stats.fetched_pages} pages, saved {len(documents)} documents, "
        f"robots skipped {stats.skipped_by_robots}, failed {stats.failed_pages}."
    )


if __name__ == "__main__":
    main()
