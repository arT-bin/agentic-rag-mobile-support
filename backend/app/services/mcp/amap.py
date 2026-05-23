import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class AmapWebServiceClient:
    """Small wrapper around AMap Web Service APIs used by MCP tools."""

    def __init__(self, api_key: str | None, base_url: str = "https://restapi.amap.com"):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def geocode(self, address: str, city: str | None = None) -> dict[str, Any] | None:
        if not self.enabled or not address:
            return None
        payload = self._get(
            "/v3/geocode/geo",
            {
                "address": address,
                "city": city or "",
                "output": "json",
            },
        )
        geocodes = payload.get("geocodes") or []
        if not geocodes:
            return None
        first = geocodes[0]
        location = first.get("location")
        if not location:
            return None
        return {
            "formatted_address": first.get("formatted_address") or address,
            "province": first.get("province"),
            "city": first.get("city") or city,
            "district": first.get("district"),
            "location": location,
        }

    def search_around(
        self,
        location: str,
        keywords: str,
        city: str | None = None,
        radius: int = 10000,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        if not self.enabled or not location:
            return []
        payload = self._get(
            "/v3/place/around",
            {
                "location": location,
                "keywords": keywords,
                "city": city or "",
                "radius": radius,
                "offset": limit,
                "page": 1,
                "extensions": "all",
                "output": "json",
            },
        )
        pois = payload.get("pois") or []
        return [self._normalize_poi(item) for item in pois[:limit]]

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            return {}
        params = {**params, "key": self.api_key}
        try:
            with httpx.Client(timeout=8.0) as client:
                response = client.get(f"{self.base_url}{path}", params=params)
                response.raise_for_status()
                payload = response.json()
        except Exception as exc:
            logger.warning("amap request failed: path=%s error=%s", path, exc)
            return {}
        if payload.get("status") != "1":
            logger.warning(
                "amap api returned failure: path=%s infocode=%s info=%s",
                path,
                payload.get("infocode"),
                payload.get("info"),
            )
            return {}
        return payload

    def _normalize_poi(self, poi: dict[str, Any]) -> dict[str, Any]:
        address = poi.get("address")
        if isinstance(address, list):
            address = ""
        distance = poi.get("distance")
        try:
            distance_km = round(float(distance) / 1000, 2) if distance else None
        except (TypeError, ValueError):
            distance_km = None
        return {
            "name": poi.get("name") or "未知服务中心",
            "area": poi.get("adname") or poi.get("cityname"),
            "address": address or poi.get("pname") or "",
            "hours": "请电话确认",
            "phone": poi.get("tel") or "请通过荣耀官方客服 95030 确认",
            "distance_km": distance_km,
            "location": poi.get("location"),
            "source": "amap",
        }
