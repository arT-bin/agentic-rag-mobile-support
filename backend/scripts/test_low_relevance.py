import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_low_relevance() -> None:
    print("测试低相关性检索结果处理...")
    print("=" * 50)
    test_cases = ["今天天气怎么样", "推荐一部电影", "Python 怎么学"]
    with httpx.Client(timeout=60.0) as client:
        for index, question in enumerate(test_cases, start=1):
            response = client.post(
                "http://127.0.0.1:8000/api/chat",
                json={"question": question, "session_id": f"test_low_rel_{index}"},
                headers={"x-user-id": f"low-rel-{index}", "x-forwarded-for": f"10.10.0.{index}"},
            )
            response.raise_for_status()
            result = response.json()
            print(f"\n测试 {index}: {question}")
            print(f"实际回答: {result['answer'][:120]}...")
            if "没有找到" in result["answer"] or result.get("low_relevance_warning"):
                print("OK 正确处理了低相关性情况")
            else:
                raise AssertionError(f"低相关性问题未正确处理: {question}")
            if result.get("need_followup"):
                print(f"OK 触发了追问: {result.get('followup_question', '')[:60]}...")
            if result.get("low_relevance_warning"):
                print("OK 标记了低相关性警告")
    print("=" * 50)
    print("测试完成")


if __name__ == "__main__":
    test_low_relevance()
