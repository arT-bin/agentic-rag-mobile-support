import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from app.api.retrieval import router as retrieval_router
from app.api.routes import router
from app.core.config import get_settings
from app.db.connection import init_db
from app.framework.limiter.middleware import RateLimitMiddleware
from app.middleware.metrics import metrics_middleware


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    app = FastAPI(title=settings.app_name)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware, settings=settings)
    app.middleware("http")(metrics_middleware)
    app.include_router(router, prefix=settings.api_prefix)
    app.include_router(retrieval_router, prefix=settings.api_prefix)
    app.mount("/metrics", make_asgi_app())

    @app.on_event("startup")
    def startup() -> None:
        init_db(settings)

    return app


app = create_app()
