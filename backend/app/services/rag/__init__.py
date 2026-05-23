__all__ = ["RAGService"]


def __getattr__(name: str):
    if name == "RAGService":
        from app.services.rag.service import RAGService

        return RAGService
    raise AttributeError(name)
