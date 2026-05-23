import math
import re
from collections import Counter

from app.core.config import Settings
from app.db.connection import load_all_chunks
from app.models.schemas import SearchResult


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", lowered)
    domain_terms = [
        "发热",
        "充电",
        "快充",
        "耗电",
        "黑屏",
        "开机",
        "卡顿",
        "闪退",
        "信号",
        "wifi",
        "蓝牙",
        "触屏",
        "屏幕",
        "相机",
        "拍照",
        "扬声器",
        "麦克风",
        "指纹",
        "保修",
        "寄修",
        "服务中心",
    ]
    tokens.extend(term for term in domain_terms if term in lowered)
    return tokens


class BM25Retriever:
    def __init__(self, settings: Settings):
        self.settings = settings

    def search(self, query: str, limit: int = 20) -> list[SearchResult]:
        rows = load_all_chunks(self.settings)
        if not rows:
            return []
        tokenized = [tokenize(row["text"]) for row in rows]
        query_tokens = tokenize(query)
        avgdl = sum(len(tokens) for tokens in tokenized) / max(len(tokenized), 1)
        df = Counter(token for tokens in tokenized for token in set(tokens))
        scores: list[tuple[float, dict]] = []
        for row, tokens in zip(rows, tokenized, strict=True):
            counts = Counter(tokens)
            score = 0.0
            for token in query_tokens:
                if token not in counts:
                    continue
                idf = math.log(1 + (len(rows) - df[token] + 0.5) / (df[token] + 0.5))
                denom = counts[token] + 1.5 * (1 - 0.75 + 0.75 * len(tokens) / max(avgdl, 1))
                score += idf * counts[token] * 2.5 / denom
            title_text = f"{row['title']} {row['text']}"
            for token in set(query_tokens):
                if len(token) > 1 and token in row["title"]:
                    score += 30.0
                elif len(token) > 1 and token in title_text:
                    score += 8.0
            if row["title"] in {"荣耀手机支持", "荣耀平板支持", "荣耀笔记本支持", "荣耀音频支持", "荣耀智慧屏支持"}:
                score *= 0.4
            if score > 0:
                scores.append((score, row))
        scores.sort(key=lambda item: item[0], reverse=True)
        return [
            SearchResult(
                chunk_id=row["chunk_id"],
                doc_id=row["doc_id"],
                title=row["title"],
                text=row["text"],
                score=float(score),
                source_url=row["source_url"],
                metadata={"retriever": "bm25", "doc_type": row.get("doc_type")},
            )
            for score, row in scores[:limit]
        ]
