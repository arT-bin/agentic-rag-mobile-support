from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.core.config import Settings, get_settings
from app.models.schemas import ChatRequest, ChatResponse, ImportRequest, ImportTaskResponse, ImportTaskStatus
from app.services.import_tasks import ImportTaskManager
from app.services.mcp.factory import build_mcp_server
from app.services.rag import RAGService
from app.services.trace import TraceRecorder

router = APIRouter()


def get_rag_service(settings: Settings = Depends(get_settings)) -> RAGService:
    return RAGService(settings)


@router.get("/health")
def health(settings: Settings = Depends(get_settings)) -> dict[str, str]:
    return {"status": "ok", "collection": settings.qdrant_collection}


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, rag: RAGService = Depends(get_rag_service)) -> ChatResponse:
    return await rag.chat(request.question, top_k=request.top_k, session_id=request.session_id)


@router.post("/mcp")
def mcp_jsonrpc(payload: dict, settings: Settings = Depends(get_settings)) -> dict:
    return build_mcp_server(settings).handle(payload)


@router.get("/mcp/tools")
def mcp_tools(settings: Settings = Depends(get_settings)) -> dict:
    return build_mcp_server(settings).tools_list()


@router.get("/traces/{trace_id}")
def get_trace(trace_id: str, settings: Settings = Depends(get_settings)) -> dict:
    recorder = TraceRecorder(settings)
    trace = recorder.get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="trace not found")
    trace["total_cost_cny"] = recorder.get_trace_cost(trace_id)
    return trace


@router.get("/sessions/{session_id}/traces")
def get_session_traces(session_id: str, settings: Settings = Depends(get_settings)) -> dict:
    return {"session_id": session_id, "traces": TraceRecorder(settings).get_session_traces(session_id)}


@router.post("/knowledge/import", response_model=ImportTaskResponse)
async def import_knowledge(
    request: ImportRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> ImportTaskResponse:
    manager = ImportTaskManager(settings)
    urls = [str(url) for url in request.urls]
    task_id = manager.submit(urls, request.local_paths)
    background_tasks.add_task(manager.process, task_id, urls, request.local_paths)
    return ImportTaskResponse(task_id=task_id, status="queued")


@router.get("/knowledge/tasks/{task_id}", response_model=ImportTaskStatus)
def get_import_task(task_id: str, settings: Settings = Depends(get_settings)) -> ImportTaskStatus:
    return ImportTaskManager(settings).status(task_id)
