import unittest

from app.core.config import Settings
from app.services.agent.nodes import detect_intent, extract_location
from app.services.mcp.service_center import ServiceCenterQueryTool


class ServiceCenterToolRouteTests(unittest.TestCase):
    def test_service_center_intent_is_tool_call(self) -> None:
        intent = detect_intent("我在北航学院路校区东门，这周围有服务中心吗")

        self.assertEqual(intent["intent"], "工具调用")
        self.assertEqual(intent["sub_intent"], "服务中心查询")

    def test_location_extraction_and_local_fallback_result(self) -> None:
        settings = Settings(_env_file=None, AMAP_WEB_SERVICE_KEY="")
        location = extract_location("我在北航学院路校区东门，这周围有吗")
        result = ServiceCenterQueryTool(settings=settings).run(location)

        self.assertEqual(location["city"], "北京")
        self.assertIn("北航学院路校区东门", location["location"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["source"], "local_fallback")
        self.assertGreaterEqual(len(result["centers"]), 1)
        self.assertIn("五道口", result["centers"][0]["name"])

    def test_non_beijing_location_keeps_city_for_amap(self) -> None:
        location = extract_location("沈阳东北大学附近有没有荣耀服务中心")

        self.assertEqual(location["city"], "沈阳")
        self.assertIn("沈阳东北大学", location["location"])


if __name__ == "__main__":
    unittest.main()
