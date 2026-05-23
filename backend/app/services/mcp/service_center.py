from typing import Any

from app.core.config import Settings, get_settings
from app.services.mcp.amap import AmapWebServiceClient


HONOR_KEYWORDS = ["荣耀授权服务中心", "荣耀服务中心", "HONOR服务中心", "荣耀售后服务"]

LOCAL_CENTERS = [
    {
        "name": "荣耀授权服务中心（北京五道口店）",
        "area": "海淀区",
        "address": "北京市海淀区成府路与中关村东路交叉口附近",
        "hours": "10:00-19:00",
        "phone": "95030",
        "distance_km": 1.8,
        "source": "local_fallback",
        "keywords": ["北京", "北航", "学院路", "五道口", "东门", "中关村", "海淀"],
    },
    {
        "name": "荣耀授权服务中心（北京中关村店）",
        "area": "海淀区",
        "address": "北京市海淀区中关村大街商圈附近",
        "hours": "10:00-19:00",
        "phone": "95030",
        "distance_km": 3.2,
        "source": "local_fallback",
        "keywords": ["北京", "中关村", "海淀", "北航", "学院路"],
    },
    {
        "name": "荣耀授权服务中心（北京西直门店）",
        "area": "西城区",
        "address": "北京市西城区西直门商圈附近",
        "hours": "10:00-19:00",
        "phone": "95030",
        "distance_km": 6.5,
        "source": "local_fallback",
        "keywords": ["北京", "西直门", "学院南路", "海淀"],
    },
]


class ServiceCenterQueryTool:
    name = "service_center_query"
    description = (
        "当用户询问荣耀服务中心、附近门店、售后网点、维修点、到店地址时使用。"
        "工具会优先调用高德 Web Service 地理编码和周边搜索，失败时使用本地兜底。"
    )
    input_schema = {
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "城市名称，例如沈阳、北京"},
            "location": {"type": "string", "description": "用户当前位置、学校、商圈或地址"},
            "query": {"type": "string", "description": "原始用户问题"},
            "radius": {"type": "integer", "description": "周边搜索半径，单位米", "default": 10000},
        },
        "required": ["query"],
    }
    output_schema = {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "city": {"type": "string"},
            "location": {"type": "string"},
            "centers": {"type": "array"},
            "source": {"type": "string"},
            "note": {"type": "string"},
        },
    }

    def __init__(
        self,
        settings: Settings | None = None,
        amap_client: AmapWebServiceClient | None = None,
    ):
        self.settings = settings or get_settings()
        self.amap = amap_client or AmapWebServiceClient(
            self.settings.amap_web_service_key,
            self.settings.amap_base_url,
        )

    def run(self, arguments: dict[str, Any]) -> dict[str, Any]:
        city = arguments.get("city") or ""
        location = arguments.get("location") or arguments.get("query") or city
        query = arguments.get("query") or location
        radius = int(arguments.get("radius") or 10000)

        geocode = self.amap.geocode(location, city=city) if self.amap.enabled else None
        search_city = self._string_or_empty((geocode or {}).get("city")) or city
        centers = self._search_amap(geocode, search_city, radius=radius)
        source = "amap" if centers else "local_fallback"
        if not centers:
            centers = self._rank_local(f"{query} {location} {city}")

        return {
            "ok": True,
            "city": search_city or city or "未知城市",
            "location": location,
            "geocode": geocode,
            "centers": centers,
            "source": source,
            "note": (
                "结果来自高德 Web Service，建议到店前通过荣耀官方客服 95030 或荣耀官方渠道确认。"
                if source == "amap"
                else "当前使用本地兜底服务中心样例；请补充更具体位置或检查高德 API 配置。"
            ),
        }

    def _search_amap(self, geocode: dict[str, Any] | None, city: str | None, radius: int = 10000) -> list[dict[str, Any]]:
        if not geocode:
            return []
        location = geocode.get("location")
        centers: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for keyword in HONOR_KEYWORDS:
            for center in self.amap.search_around(location, keyword, city=city, radius=radius, limit=8):
                name = center.get("name", "")
                address = center.get("address", "")
                key = (name, address)
                if key in seen:
                    continue
                seen.add(key)
                centers.append(center)
        centers.sort(key=self._center_sort_key)
        return centers[:5]

    def _center_sort_key(self, center: dict[str, Any]) -> tuple[int, float]:
        name = center.get("name", "")
        if "荣耀官方授权" in name or "荣耀授权" in name:
            priority = 0
        elif "荣耀" in name or "HONOR" in name.upper():
            priority = 1
        else:
            priority = 2
        distance = center.get("distance_km") if center.get("distance_km") is not None else 999
        return priority, float(distance)

    def _rank_local(self, text: str) -> list[dict[str, Any]]:
        ranked = []
        for center in LOCAL_CENTERS:
            score = sum(1 for keyword in center["keywords"] if keyword in text)
            ranked.append((score, center))
        ranked.sort(key=lambda item: (-item[0], item[1]["distance_km"]))
        return [
            {key: value for key, value in center.items() if key != "keywords"}
            for score, center in ranked[:3]
            if score > 0
        ]

    def _string_or_empty(self, value: Any) -> str:
        if isinstance(value, list):
            return ""
        return str(value or "")
