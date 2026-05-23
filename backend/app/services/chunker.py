import re

from app.models.schemas import DocumentChunk, DocumentSource


BOILERPLATE_PATTERNS = [
    r"^\s*首页\s*[>/].*$",
    r"^\s*荣耀商城\s*$",
    r"^\s*版权所有.*$",
    r"^\s*隐私政策.*$",
    r"^\s*联系我们.*$",
]


def clean_text(text: str) -> str:
    text = text.replace("\u3000", " ")
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line:
            continue
        if any(re.search(pattern, line) for pattern in BOILERPLATE_PATTERNS):
            continue
        lines.append(line)
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def split_text(text: str, chunk_size: int = 512, overlap: int = 50) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between 0 and chunk_size")

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", clean_text(text)) if p.strip()]
    chunks: list[str] = []
    current = ""

    def flush_current() -> None:
        nonlocal current
        if current.strip():
            chunks.append(current.strip())
            current = ""

    for paragraph in paragraphs:
        if len(paragraph) > chunk_size:
            flush_current()
            start = 0
            step = chunk_size - overlap
            while start < len(paragraph):
                part = paragraph[start : start + chunk_size].strip()
                if part:
                    chunks.append(part)
                start += step
            continue

        candidate = f"{current}\n\n{paragraph}".strip() if current else paragraph
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            flush_current()
            current = paragraph

    flush_current()
    return chunks


def chunk_document(
    document: DocumentSource,
    chunk_size: int = 512,
    overlap: int = 50,
) -> list[DocumentChunk]:
    chunks = split_text(document.content, chunk_size=chunk_size, overlap=overlap)
    return [
        DocumentChunk(
            chunk_id=f"{document.doc_id}-{index}",
            doc_id=document.doc_id,
            title=document.title,
            text=chunk,
            chunk_index=index,
            source_url=document.source_url,
            metadata=document.metadata,
        )
        for index, chunk in enumerate(chunks)
    ]
