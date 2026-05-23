import time

import httpx


def test_monitoring() -> None:
    """Smoke test Prometheus metrics without spending time on real LLM calls."""

    print("测试监控系统...")
    print("=" * 50)
    questions = [
        "今天天气怎么样",
        "今天天气怎么样",
        "推荐一部电影",
        "推荐一部电影",
        "Python 怎么学",
        "Python 怎么学",
    ]

    with httpx.Client(timeout=60.0) as client:
        for index, question in enumerate(questions, 1):
            response = client.post(
                "http://127.0.0.1:8000/api/chat",
                headers={"x-user-id": f"monitoring-{index}", "x-forwarded-for": f"10.20.0.{index}"},
                json={"question": question, "session_id": f"monitoring_{index}"},
            )
            print(f"请求 {index}/{len(questions)}: {response.status_code}")
            if response.status_code != 200:
                raise AssertionError(f"chat request failed: {response.status_code} {response.text}")
            time.sleep(0.05)

        metrics = client.get("http://127.0.0.1:8000/metrics/")
        metrics.raise_for_status()
        body = metrics.text

    required = [
        "rag_request_total",
        "rag_request_latency_seconds",
        "rag_cache_hit_total",
        "rag_retrieval_results_count",
        "rag_rerank_score",
    ]
    for metric in required:
        if metric not in body:
            raise AssertionError(f"指标缺失: {metric}")

    print("=" * 50)
    print("OK 监控系统测试通过")
    print("Prometheus: http://localhost:9090")
    print("Grafana: http://localhost:3001 (admin/admin)")


if __name__ == "__main__":
    test_monitoring()
