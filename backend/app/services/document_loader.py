import json
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.models.schemas import DocumentSource
from app.services.chunker import clean_text


def _safe_doc_id(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "-", value).strip("-")
    return normalized[:80] or "document"


def load_seed_jsonl(path: Path) -> list[DocumentSource]:
    documents: list[DocumentSource] = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            item = json.loads(line)
            title = item["title"].strip()
            doc_id = item.get("doc_id") or _safe_doc_id(title)
            documents.append(
                DocumentSource(
                    doc_id=doc_id,
                    title=title,
                    content=clean_text(item["content"]),
                    source_url=item.get("source_url"),
                    metadata={**item.get("metadata", {}), "line_number": line_number},
                )
            )
    return documents


def load_text_file(path: Path) -> DocumentSource:
    content = path.read_text(encoding="utf-8")
    return DocumentSource(
        doc_id=_safe_doc_id(path.stem),
        title=path.stem,
        content=clean_text(content),
        source_url=str(path),
        metadata={"source_type": "local_file"},
    )


def fetch_url(url: str, timeout: float = 20.0) -> DocumentSource:
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError("beautifulsoup4 is required for URL imports. Run pip install -r backend/requirements.txt") from exc

    response = httpx.get(
        url,
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": "phone-support-agent/0.1"},
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else urlparse(url).path
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = main.get_text("\n", strip=True)
    return DocumentSource(
        doc_id=_safe_doc_id(urlparse(url).path or title),
        title=title,
        content=clean_text(text),
        source_url=url,
        metadata={"source_type": "url"},
    )
