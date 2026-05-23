from pathlib import Path
from uuid import uuid4

from app.core.config import Settings
from app.framework.cache.redis_cache import RedisCache
from app.framework.queue.redis_queue import RedisQueue
from app.models.schemas import DocumentSource, ImportTaskStatus
from app.services.document_loader import fetch_url, load_text_file
from app.services.rag import RAGService


class ImportTaskManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cache = RedisCache(settings.redis_url)
        self.queue = RedisQueue(settings.redis_url, "document_import")

    def submit(self, urls: list[str], local_paths: list[str]) -> str:
        task_id = str(uuid4())
        payload = {"task_id": task_id, "urls": urls, "local_paths": local_paths}
        self._set_status(task_id, "queued", 0, "任务已进入 Redis 队列")
        self.queue.push(payload)
        return task_id

    async def process(self, task_id: str, urls: list[str], local_paths: list[str]) -> None:
        self._set_status(task_id, "running", 10, "开始加载文档")
        try:
            documents: list[DocumentSource] = [fetch_url(url) for url in urls]
            documents.extend(load_text_file(Path(path)) for path in local_paths)
            self._set_status(task_id, "running", 45, f"已加载 {len(documents)} 篇文档，开始入库")
            result = await RAGService(self.settings).ingest_documents(documents)
            self._set_status(
                task_id,
                "succeeded",
                100,
                "导入完成",
                {
                    "imported_documents": result.imported_documents,
                    "imported_chunks": result.imported_chunks,
                    "collection": result.collection,
                },
            )
        except Exception as exc:
            self._set_status(task_id, "failed", 100, str(exc))

    def status(self, task_id: str) -> ImportTaskStatus:
        data = self.cache.get_json(self._key(task_id))
        if not data:
            return ImportTaskStatus(task_id=task_id, status="not_found", message="任务不存在")
        return ImportTaskStatus(**data)

    def _set_status(
        self,
        task_id: str,
        status: str,
        progress: int,
        message: str,
        result: dict | None = None,
    ) -> None:
        self.cache.set_json(
            self._key(task_id),
            {
                "task_id": task_id,
                "status": status,
                "progress": progress,
                "message": message,
                "result": result,
            },
            ttl_seconds=86400,
        )

    def _key(self, task_id: str) -> str:
        return f"import_task:{task_id}"
