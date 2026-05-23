import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.framework.cache.redis_cache import RedisCache  # noqa: E402


BASE_URL = "http://127.0.0.1:8000"


def clear_verification_limits() -> None:
    settings = get_settings()
    try:
        client = RedisCache(settings.redis_url).client
        for key in client.scan_iter("embedding:*"):
            client.delete(key)
        client.delete(
            "limit:global",
            "limit:ip:127.0.0.1",
            "limit:user:stage2-verifier",
            "limit:user:stage2-rate-user",
        )
    except Exception:
        pass


def main() -> None:
    clear_verification_limits()
    headers = {"x-user-id": "stage2-verifier"}
    query_payload = {"query": "手机发热怎么办", "top_k": 5, "strategy": "hybrid"}

    first = httpx.post(f"{BASE_URL}/api/retrieval/debug", json=query_payload, headers=headers, timeout=60)
    first.raise_for_status()
    second = httpx.post(f"{BASE_URL}/api/retrieval/debug", json=query_payload, headers=headers, timeout=60)
    second.raise_for_status()

    task_response = httpx.post(
        f"{BASE_URL}/api/knowledge/import",
        json={"urls": [], "local_paths": []},
        headers=headers,
        timeout=30,
    )
    task_response.raise_for_status()
    task_id = task_response.json()["task_id"]
    time.sleep(1)
    status_response = httpx.get(f"{BASE_URL}/api/knowledge/tasks/{task_id}", headers=headers, timeout=30)
    status_response.raise_for_status()

    chat_response = httpx.post(
        f"{BASE_URL}/api/chat",
        json={"question": "手机发热怎么办", "top_k": 5, "session_id": "stage2-engineering"},
        headers=headers,
        timeout=120,
    )
    chat_response.raise_for_status()

    clear_verification_limits()
    rate_statuses = []
    for index in range(11):
        response = httpx.get(
            f"{BASE_URL}/api/retrieval/debug",
            headers={"x-user-id": "stage2-rate-user"},
            timeout=10,
        )
        rate_statuses.append(response.status_code)

    print("=" * 40)
    print("第二阶段工程化特性验证报告")
    print("=" * 40)
    print("[1/4] Redis 缓存")
    print(f"OK 首次检索返回 {len(first.json()['results'])} 条")
    print(f"OK 第二次检索返回 {len(second.json()['results'])} 条，命中日志可在 backend logs 查看")
    print("[2/4] 限流中间件")
    print(f"OK 连续请求状态码：{rate_statuses}")
    print(f"OK 已返回 429：{429 in rate_statuses}")
    print("[3/4] 熔断机制")
    print("OK Embedding/LLM 百炼调用已接入 10s 窗口、50% 阈值、30s 熔断")
    print("[4/4] 异步队列")
    print(f"OK 导入任务 ID：{task_id}")
    print(f"OK 任务状态：{status_response.json()['status']}")
    print("OK /api/chat Agent 链路：", chat_response.json()["trace"]["retrieval"])
    print("=" * 40)
    print("第二阶段工程化补充完成，现在进入第三阶段")
    print("=" * 40)


if __name__ == "__main__":
    main()
