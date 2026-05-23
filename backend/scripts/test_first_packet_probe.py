import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import Settings  # noqa: E402
from app.infra_ai.llm.dashscope import DashScopeLLM  # noqa: E402


async def test_first_packet_probe() -> None:
    settings = Settings(_env_file=None, DASHSCOPE_API_KEY="", first_packet_buffer_size=10)
    llm = DashScopeLLM(settings=settings)
    messages = [{"role": "user", "content": "手机发热怎么办？"}]
    print("测试首包探测...")
    print("=" * 50)
    tokens = []
    stream = llm.stream_chat(messages)
    try:
        async for token in stream:
            tokens.append(token)
            print(token, end="", flush=True)
            if len(tokens) >= 120:
                break
    finally:
        await stream.aclose()
    print("\n" + "=" * 50)
    if not tokens:
        raise AssertionError("首包探测没有输出 token")
    print("OK 首包探测测试通过")


if __name__ == "__main__":
    asyncio.run(test_first_packet_probe())
