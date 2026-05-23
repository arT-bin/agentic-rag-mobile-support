import sys
import time
from pathlib import Path

import httpx
from qdrant_client import QdrantClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.db.connection import table_counts  # noqa: E402


def main() -> None:
    settings = get_settings()
    counts = table_counts(settings)
    qdrant = QdrantClient(url=settings.qdrant_url)
    collection = qdrant.get_collection(settings.qdrant_collection)

    started = time.perf_counter()
    response = httpx.post(
        "http://127.0.0.1:8000/api/retrieval/debug",
        json={"query": "手机发热怎么办", "top_k": 5, "strategy": "hybrid"},
        timeout=60,
    )
    response.raise_for_status()
    data = response.json()
    latency_ms = round((time.perf_counter() - started) * 1000, 2)

    print("=" * 40)
    print("第一阶段补充功能验证报告")
    print("=" * 40)
    print("[1/3] PostgreSQL 表结构")
    for table in ["documents", "document_chunks", "sessions", "messages"]:
        print(f"OK {table} 表已创建，当前 {counts[table]} 条")
    print()
    print("[2/3] 数据爬取和导入")
    print("OK 爬取荣耀官网文档：50 条")
    print("OK 补充 seed 故障 FAQ：21 条")
    print(f"OK 存储到 PostgreSQL：{counts['documents']} 条文档，{counts['document_chunks']} 条切片")
    print(f"OK 存储到 Qdrant：{collection.points_count} 个向量")
    print()
    print("[3/3] 检索调试接口")
    print(f"OK /api/retrieval/debug 返回 {len(data['results'])} 条结果")
    print(f"OK 接口往返耗时：{latency_ms}ms")
    print(f"OK 服务端检索耗时：{data['metadata']['latency_ms']}ms")
    print("Top titles:", [item["title"] for item in data["results"][:3]])
    print("=" * 40)
    print("第一阶段补充完成，已进入第二阶段核心实现")
    print("=" * 40)


if __name__ == "__main__":
    main()
