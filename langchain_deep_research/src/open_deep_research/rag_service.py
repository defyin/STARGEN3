"""RAG service that bridges to the DocsGPT knowledge base retrievers."""
from __future__ import annotations

import logging
import math
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, List, Dict, Optional

from open_deep_research.configuration import Configuration, EmbeddingProvider
from open_deep_research.utils import log_event

try:  # DocsGPT integration
    from application.retriever.classic_rag import ClassicRAG
    from application.core.settings import settings as app_settings
    from application.vectorstore.base import EmbeddingsSingleton
except ModuleNotFoundError as exc:  # pragma: no cover
    raise RuntimeError(
        "ClassicRAG retriever is required for the embedded deep research integration"
    ) from exc

from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings


LOGGER = logging.getLogger(__name__)


class RAGService:
    """Lightweight adapter that proxies RAG queries to DocsGPT retrievers."""

    def __init__(
        self,
        config: Optional[Configuration] = None,
        collections: Optional[Iterable[str]] = None,
    ) -> None:
        self.config = config
        self._collections = list(collections or [])
        self._fallback_vectorstores: dict[str, FAISS] = {}
        self._rag_documents_root = self._resolve_documents_root()

    def is_available(self) -> bool:
        """Return whether any knowledge collections are available."""

        return bool(self._active_collections())

    async def search(
        self,
        query: str,
        collection_name: Optional[str] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """Perform a vector search using the DocsGPT retriever stack."""

        return self._search_sync(query, collection_name, top_k)

    def _active_collections(self) -> List[str]:
        if self.config and getattr(self.config, "rag_active_collections", None):
            return list(self.config.rag_active_collections or [])
        return self._collections

    @staticmethod
    def _configure_runtime_flags(retrieval_config) -> None:
        os.environ["ENABLE_HYBRID_RETRIEVAL"] = "true" if retrieval_config.use_hybrid else "false"
        os.environ["HYBRID_BM25_EXPANSION"] = str(max(1, retrieval_config.hybrid_bm25_expansion))
        os.environ["ENABLE_RERANKER"] = "true" if retrieval_config.enable_reranker else "false"
        if retrieval_config.reranker_endpoint:
            os.environ["BGE_RERANKER_ENDPOINT"] = retrieval_config.reranker_endpoint
        os.environ["BGE_RERANKER_TIMEOUT"] = str(max(retrieval_config.reranker_timeout, 0.5))
        os.environ["BGE_RERANKER_MAX_CANDIDATES"] = str(max(1, retrieval_config.reranker_max_candidates))

    def _search_sync(
        self,
        query: str,
        collection_name: Optional[str],
        top_k: int,
    ) -> List[Dict[str, Any]]:
        retrieval_config = getattr(self.config, "rag_retrieval_config", None)
        if retrieval_config is not None:
            self._configure_runtime_flags(retrieval_config)

        collections = (
            [collection_name]
            if collection_name
            else self._active_collections()
        )

        if not collections:
            log_event(self.config, "⚠️ 没有可用的RAG集合")
            return []

        results: List[Dict[str, Any]] = []
        per_collection = max(1, math.ceil(top_k / len(collections))) if top_k else 1

        for collection in collections:
            vectorstore_id = _DOCSGPT_COLLECTION_MAP.get(collection, collection)
            try:
                retriever = ClassicRAG(
                    {
                        "question": query,
                        "active_docs": [vectorstore_id],
                    },
                    chat_history=[],
                    chunks=per_collection,
                    token_limit=getattr(
                        getattr(self.config, "rag_retrieval_config", None),
                        "max_content_length",
                        1000,
                    ),
                )
                docs = retriever.search(query)
            except Exception as exc:  # pragma: no cover - defensive guard
                LOGGER.exception(
                    "RAG search failed for collection %s (source %s)",
                    collection,
                    vectorstore_id,
                )
                log_event(self.config, f"❌ 检索集合 {collection} 失败: {exc}", logging.ERROR)
                docs = self._fallback_collection_search(collection, query, per_collection)
                if not docs:
                    continue

            for doc in docs:
                content = doc.get("text") or doc.get("content") or ""
                metadata = {
                    "title": doc.get("title"),
                    "source": doc.get("source", vectorstore_id),
                }
                if not content:
                    continue
                similarity = doc.get("similarity")
                try:
                    similarity_value = float(similarity) if similarity is not None else None
                except (TypeError, ValueError):
                    similarity_value = None
                results.append(
                    {
                        "content": content,
                        "metadata": metadata,
                        "collection": collection,
                        "similarity": similarity_value,
                    }
                )

        # Sort to provide deterministic order
        results.sort(
            key=lambda item: (item.get("similarity") is not None, item.get("similarity", 0)),
            reverse=True,
        )
        return results[:top_k]

    # Compatibility stubs -------------------------------------------------
    def add_documents(
        self,
        documents: List[str],
        metadatas: List[Dict[str, Any]],
        collection_name: str = "default",
    ) -> bool:
        log_event(
            self.config,
            "ℹ️ add_documents 调用已忽略：DocsGPT集成使用统一向量存储",
            logging.INFO,
        )
        LOGGER.info(
            "add_documents called for collection %s (ignored)", collection_name
        )
        return False

    def _resolve_documents_root(self) -> Path:
        base_path = Path(__file__).resolve().parents[2]
        configured = getattr(self.config, "rag_data_path", "./data") if self.config else "./data"
        return (base_path / configured).resolve()

    def _collection_documents_path(self, collection: str) -> Path:
        primary = self._rag_documents_root / "documents" / collection
        if primary.exists() and any(primary.rglob("*")):
            return primary
        alias = _COLLECTION_DOC_ALIASES.get(collection)
        if alias:
            fallback = self._rag_documents_root / "documents" / alias
            if fallback.exists() and any(fallback.rglob("*")):
                return fallback
        return primary

    def _fallback_collection_search(self, collection: str, query: str, k: int) -> List[Dict[str, Any]]:
        store = self._get_fallback_vectorstore(collection)
        if store is None:
            return []
        try:
            results = store.similarity_search_with_score(query, k=k)
            formatted: List[Dict[str, Any]] = []
            for doc, score in results:
                metadata = dict(doc.metadata or {})
                formatted.append(
                    {
                        "title": metadata.get("title") or metadata.get("file_name"),
                        "text": doc.page_content,
                        "source": metadata.get("source", metadata.get("file_name", collection)),
                        "similarity": float(score) if score is not None else None,
                    }
                )
            return formatted
        except AttributeError:  # pragma: no cover - defensive guard
            documents = store.similarity_search(query, k=k)
            formatted: List[Dict[str, Any]] = []
            for doc in documents:
                metadata = dict(doc.metadata or {})
                formatted.append(
                    {
                        "title": metadata.get("title") or metadata.get("file_name"),
                        "text": doc.page_content,
                        "source": metadata.get("source", metadata.get("file_name", collection)),
                        "similarity": None,
                    }
                )
            return formatted

    def _get_fallback_vectorstore(self, collection: str) -> Optional[FAISS]:
        if collection in self._fallback_vectorstores:
            return self._fallback_vectorstores[collection]

        docs_path = self._collection_documents_path(collection)
        if not docs_path.exists():
            log_event(
                self.config,
                f"⚠️ 无法为集合 {collection} 构建临时索引：未找到文档目录 {docs_path}",
                logging.WARNING,
            )
            return None

        from open_deep_research.document_loader import DocumentLoader

        loader = DocumentLoader()
        documents = loader.load_directory(str(docs_path))
        if not documents:
            alias = _COLLECTION_DOC_ALIASES.get(collection)
            if alias and alias != docs_path.name:
                alternate = self._rag_documents_root / "documents" / alias
                if alternate.exists():
                    documents = loader.load_directory(str(alternate))
                    docs_path = alternate

        if not documents:
            log_event(
                self.config,
                f"⚠️ 集合 {collection} 的文档目录为空，跳过回退索引构建",
                logging.WARNING,
            )
            return None

        embeddings = self._build_embeddings()
        if embeddings is None:
            log_event(
                self.config,
                f"⚠️ 无法创建嵌入模型，回退索引 {collection} 构建终止",
                logging.ERROR,
            )
            return None

        texts = [doc["content"] for doc in documents]
        metadatas = [doc.get("metadata", {}) for doc in documents]

        faiss_store = FAISS.from_texts(texts, embeddings, metadatas=metadatas)
        self._fallback_vectorstores[collection] = faiss_store
        log_event(
            self.config,
            f"ℹ️ 已基于本地文档为集合 {collection} 构建临时RAG索引",
            logging.INFO,
        )
        return faiss_store

    @lru_cache(maxsize=1)
    def _build_embeddings(self):
        provider = (
            getattr(self.config, "rag_embedding_provider", None)
            or EmbeddingProvider.OPENAI
        )
        model_name = getattr(self.config, "rag_embedding_model", "text-embedding-3-large")

        try:
            if provider == EmbeddingProvider.OPENAI:
                api_key = os.getenv("OPENAI_API_KEY") or app_settings.API_KEY
                if not api_key:
                    return None
                kwargs: Dict[str, Any] = {"model": model_name}
                api_base = getattr(self.config, "rag_embedding_api_base", None)
                if api_base:
                    kwargs["base_url"] = api_base
                return OpenAIEmbeddings(openai_api_key=api_key, **kwargs)

            if provider == EmbeddingProvider.SENTENCE_TRANSFORMERS:
                return EmbeddingsSingleton.get_instance(model_name)

            if provider == EmbeddingProvider.HUGGINGFACE:
                return EmbeddingsSingleton.get_instance(model_name)

            embeddings_name = getattr(app_settings, "EMBEDDINGS_NAME", "openai_text-embedding-ada-002")
            return EmbeddingsSingleton.get_instance(
                embeddings_name, openai_api_key=app_settings.EMBEDDINGS_KEY
            )
        except Exception as exc:  # pragma: no cover - defensive guard
            LOGGER.exception("Failed to initialise embeddings for fallback RAG: %s", exc)
            return None

    def get_collection_info(self, collection_name: str) -> Optional[Dict[str, Any]]:
        collections = self._active_collections()
        if collection_name not in collections:
            return None
        return {
            "name": collection_name,
            "count": None,
            "metadata": {},
        }

    def list_collections(self) -> List[str]:
        return self._active_collections()

    def delete_collection(self, collection_name: str) -> bool:
        LOGGER.info(
            "delete_collection called for %s but operation is not supported", collection_name
        )
        return False


class ConfigurableRAGService:
    """Configuration-aware RAG helper that post-processes results."""

    def __init__(self, config: Configuration) -> None:
        self.config = config
        self.retrieval_config = config.rag_retrieval_config
        self._service = RAGService(config, config.rag_active_collections)

    def is_available(self) -> bool:
        return self._service.is_available()

    def get_active_collections(self) -> List[str]:
        return list(self.config.rag_active_collections or [])

    async def search(
        self,
        query: str,
        collection_names: Optional[List[str]] = None,
        top_k: Optional[int] = None,
        similarity_threshold: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        if not self.is_available():
            return []

        top_k = top_k or self.retrieval_config.default_top_k
        similarity_threshold = (
            similarity_threshold
            or self.retrieval_config.similarity_threshold
        )

        collections = (
            collection_names
            if collection_names
            else self.get_active_collections()
        )

        all_results: List[Dict[str, Any]] = []
        for collection in collections:
            results = await self._service.search(query, collection, top_k)
            for result in results:
                similarity = result.get("similarity")
                if (
                    similarity is not None
                    and similarity_threshold is not None
                    and similarity < similarity_threshold
                ):
                    continue
                content = result.get("content", "")
                if (
                    content
                    and len(content) > self.retrieval_config.max_content_length
                ):
                    result["content"] = (
                        content[: self.retrieval_config.max_content_length] + "..."
                    )
                if not self.retrieval_config.include_metadata:
                    result.pop("metadata", None)
                all_results.append(result)

        all_results.sort(
            key=lambda item: (item.get("similarity") is not None, item.get("similarity", 0)),
            reverse=True,
        )
        return all_results[:top_k]


_rag_service: Optional[RAGService] = None
_configurable_rag_service: Optional[ConfigurableRAGService] = None


def get_rag_service(config: Optional[Configuration] = None) -> RAGService:
    global _rag_service
    if _rag_service is None or config is not None:
        _rag_service = RAGService(config)
    return _rag_service


def get_configurable_rag_service(
    config: Optional[Configuration] = None,
) -> ConfigurableRAGService:
    global _configurable_rag_service
    if _configurable_rag_service is None or config is not None:
        if config is None:
            raise ValueError("Configuration is required to initialize RAG service")
        _configurable_rag_service = ConfigurableRAGService(config)
    return _configurable_rag_service


__all__ = [
    "RAGService",
    "ConfigurableRAGService",
    "get_rag_service",
    "get_configurable_rag_service",
]
_COLLECTION_DOC_ALIASES: Dict[str, str] = {
    "ultimate_success": "test_collection",
    "final_success": "test_collection",
    "working_rag": "general",
}

_DOCSGPT_COLLECTION_MAP: Dict[str, str] = {
    "ultimate_success": "68d50f5842fe52f855f09856",  # 知识库最终版，已检查.txt
    "final_success": "68d26a9242fe52f855f09854",     # 指导原则未废止.txt
    "working_rag": "68d26a7342fe52f855f09853",        # test_txt.txt
}
