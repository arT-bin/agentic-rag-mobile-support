import json
import sys
import time
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EVAL_PATH = PROJECT_ROOT / "data" / "evals" / "rag_eval_set.jsonl"


def load_cases() -> list[dict]:
    return [json.loads(line) for line in EVAL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    cases = load_cases()
    hits = 0
    latencies: list[float] = []
    with httpx.Client(timeout=60.0) as client:
        for case in cases:
            started = time.perf_counter()
            response = client.post(
                "http://127.0.0.1:8000/api/retrieval/debug",
                headers={"x-user-id": "eval-runner"},
                json={"query": case["query"], "top_k": 5, "strategy": "hybrid"},
            )
            response.raise_for_status()
            elapsed = (time.perf_counter() - started) * 1000
            latencies.append(elapsed)
            titles = " ".join(item["title"] + item["content"][:120] for item in response.json()["results"])
            if any(keyword in titles for keyword in case["expected_doc_keywords"]):
                hits += 1
    report = {
        "cases": len(cases),
        "hit_rate": round(hits / max(len(cases), 1), 4),
        "avg_latency_ms": round(sum(latencies) / max(len(latencies), 1), 2),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["hit_rate"] < 0.6:
        sys.exit(1)


if __name__ == "__main__":
    main()
