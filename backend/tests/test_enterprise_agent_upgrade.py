import unittest
import uuid

from prometheus_client import generate_latest

from app.core.config import Settings
from app.models.schemas import DocumentSource
from app.services.agent.nodes import detect_intent
from app.services.mcp.factory import build_mcp_client
from app.services.rag import RAGService
from app.services.trace import TraceRecorder


def test_settings(**overrides) -> Settings:
    defaults = {
        "dashscope_api_key": None,
        "AMAP_WEB_SERVICE_KEY": "",
        "embedding_dimensions": 64,
        "qdrant_url": ":memory:",
        "qdrant_collection": f"test_{uuid.uuid4().hex}",
        "chunk_size": 120,
        "chunk_overlap": 10,
        "database_url": "postgresql+psycopg://invalid:invalid@127.0.0.1:1/invalid",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


class EnterpriseAgentUpgradeTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp_tools_list_and_call_service_center(self) -> None:
        client = build_mcp_client(test_settings())

        tools = client.list_tools()
        names = {tool["name"] for tool in tools}
        self.assertIn("service_center_query", names)
        service_tool = next(tool for tool in tools if tool["name"] == "service_center_query")
        self.assertIn("inputSchema", service_tool)
        self.assertIn("荣耀服务中心", service_tool["description"])

        result = client.call_tool(
            "service_center_query",
            {"city": "北京", "location": "北航学院路校区东门", "query": "附近有没有荣耀服务中心", "radius": 10000},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "local_fallback")
        self.assertGreaterEqual(len(result["centers"]), 1)

    async def test_service_center_question_uses_mcp_tool_path_and_trace(self) -> None:
        settings = test_settings()
        service = RAGService(settings)

        response = await service.chat("沈阳东北大学附近有没有荣耀服务中心", top_k=3, session_id="test-session")

        self.assertEqual(response.trace["intent"]["intent"], "工具调用")
        self.assertEqual(response.trace["intent"]["sub_intent"], "服务中心查询")
        self.assertEqual(response.trace["route"], "tool")
        self.assertEqual(response.trace["tool_select"]["tool"], "service_center_query")
        self.assertTrue(any(event["step"] == "tool_call" for event in response.trace["events"]))

    async def test_rag_path_records_retrieve_postprocess_answer_events(self) -> None:
        settings = test_settings()
        service = RAGService(settings)
        await service.ingest_documents(
            [
                DocumentSource(
                    doc_id="heat",
                    title="手机发热",
                    content="手机发热时建议关闭高负载应用、避免边充电边玩游戏、取下保护壳并重启观察。",
                )
            ],
            force=True,
        )

        response = await service.chat("手机发热怎么办", top_k=3, session_id="rag-session")
        event_nodes = {event["node"] for event in response.trace["events"] if event["step"] == "node"}

        self.assertEqual(response.trace["route"], "rag")
        self.assertIn("retrieve", event_nodes)
        self.assertIn("postprocess", event_nodes)
        self.assertIn("answer", event_nodes)
        self.assertGreaterEqual(len(response.trace["query_rewrite"]["rewrites"]), 1)
        self.assertGreaterEqual(response.trace["context_pack"]["chunk_count"], 1)

    async def test_low_relevance_trace_and_followup(self) -> None:
        settings = test_settings(min_relevance_score=0.99)
        service = RAGService(settings)
        await service.ingest_documents(
            [
                DocumentSource(
                    doc_id="charging",
                    title="充电慢",
                    content="手机充电慢时，请检查原装充电器、数据线和接口异物。",
                )
            ],
            force=True,
        )

        response = await service.chat("火星基地怎么买咖啡", top_k=3, session_id="low-session")

        self.assertTrue(response.need_followup)
        self.assertTrue(response.low_relevance_warning)
        self.assertTrue(any(event["step"] == "low_relevance" for event in response.trace["events"]))

    async def test_trace_query_and_metrics_are_available(self) -> None:
        settings = test_settings()
        service = RAGService(settings)
        await service.ingest_documents(
            [
                DocumentSource(
                    doc_id="heat",
                    title="手机发热",
                    content="手机发热时建议关闭高负载应用并避免边充电边使用。",
                )
            ],
            force=True,
        )
        response = await service.chat("手机发热怎么办", top_k=3, session_id="metric-session")

        trace = TraceRecorder(settings).get_trace(response.trace["trace_id"])
        session_traces = TraceRecorder(settings).get_session_traces("metric-session")
        metrics = generate_latest().decode("utf-8")

        self.assertIsNotNone(trace)
        self.assertGreaterEqual(len(trace["events"]), 1)
        self.assertGreaterEqual(len(session_traces), 1)
        self.assertIn("rag_agent_node_latency_seconds", metrics)
        self.assertIn("rag_mcp_tool_latency_seconds", metrics)


class EnterpriseAgentUnitTests(unittest.TestCase):
    def test_langgraph_route_intent_unit(self) -> None:
        self.assertEqual(detect_intent("手机发热怎么办")["intent"], "知识库查询")
        self.assertEqual(detect_intent("沈阳东北大学附近有没有荣耀服务中心")["intent"], "工具调用")


if __name__ == "__main__":
    unittest.main()
