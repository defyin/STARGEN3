"""RAG service that bridges to the DocsGPT knowledge base retrievers."""
from __future__ import annotations

import json
import logging
import math
import os
from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Iterable, List, Dict, Optional

from open_deep_research.configuration import Configuration, EmbeddingProvider
from open_deep_research.utils import log_event

DOCSGPT_AVAILABLE = True

try:  # DocsGPT integration
    from application.retriever.classic_rag import ClassicRAG
    from application.core.settings import settings as app_settings
    from application.vectorstore.base import EmbeddingsSingleton
    from application.core.mongo_db import MongoDB
except ModuleNotFoundError:  # pragma: no cover - allow fallback mode
    DOCSGPT_AVAILABLE = False
    class _MissingClassicRAG:
        """Fallback stub when DocsGPT retriever stack is not available."""

        def __init__(self, *_args, **_kwargs):
            raise RuntimeError("ClassicRAG unavailable in current environment")

        def search(self, *_args, **_kwargs):
            raise RuntimeError("ClassicRAG unavailable in current environment")

    class _FallbackEmbeddingsSingleton:
        _instance = None

        @classmethod
        def get_instance(cls, *_args, **_kwargs):
            if cls._instance is None:
                cls._instance = object()
            return cls._instance

    class _FallbackSettings:
        API_KEY = ""
        EMBEDDINGS_KEY = ""
        EMBEDDINGS_NAME = "openai_text-embedding-ada-002"

    ClassicRAG = _MissingClassicRAG  # type: ignore[assignment]
    app_settings = _FallbackSettings()
    EmbeddingsSingleton = _FallbackEmbeddingsSingleton  # type: ignore[assignment]
    MongoDB = None  # type: ignore[assignment]

from langchain_community.vectorstores import FAISS
from langchain_openai import OpenAIEmbeddings


LOGGER = logging.getLogger(__name__)


class _LengthFallbackEmbedding:
    """Deterministic embedding that depends on text length for offline mode."""

    def __init__(self, dimension: int = 16) -> None:
        self.dimension = dimension

    def _encode(self, text: str) -> list[float]:
        text = text or ""
        base = float(len(text))
        return [base + float(index) for index in range(self.dimension)]

    def embed_documents(self, texts: Iterable[str]):
        return [self._encode(text) for text in texts]

    def embed_query(self, text: str):
        return self._encode(text)

    def __call__(self, value: Any):
        if isinstance(value, str):
            return self.embed_query(value)
        return self.embed_documents(value)


class _SimpleVectorStore:
    """Minimal in-memory vector store used when FAISS backend is unavailable."""

    def __init__(self, embeddings, entries: list[tuple[str, dict, list[float]]]):
        self._embeddings = embeddings
        self._entries = entries

    @classmethod
    def build(cls, texts: list[str], embeddings, metadatas: list[dict]):
        vectors = embeddings.embed_documents(texts)
        entries = list(zip(texts, metadatas, vectors))
        return cls(embeddings, entries)

    def similarity_search_with_score(self, query: str, k: int = 4):
        query_vector = self._embeddings.embed_query(query)

        def _score(vector: list[float]) -> float:
            return sum(float(q) * float(v) for q, v in zip(query_vector, vector))

        ranked = sorted(self._entries, key=lambda item: _score(item[2]), reverse=True)
        results = []
        for text, metadata, vector in ranked[:k]:
            doc = type("Doc", (), {"page_content": text, "metadata": metadata})()
            results.append((doc, _score(vector)))
        return results


class _EmbeddingDimensionAdapter:
    """Pad or truncate embeddings to match the expected vector dimension."""

    def __init__(self, base_embedding, target_dimension: int):
        self._base = base_embedding
        self.dimension = target_dimension

    def _adjust(self, vector: list[float]) -> list[float]:
        if vector is None:
            return [0.0] * self.dimension
        length = len(vector)
        if length == self.dimension:
            return vector
        if length > self.dimension:
            return vector[: self.dimension]
        return vector + [0.0] * (self.dimension - length)

    def embed_documents(self, texts: Iterable[str]):
        vectors = self._base.embed_documents(texts)
        return [self._adjust(vector) for vector in vectors]

    def embed_query(self, text: str):
        vector = self._base.embed_query(text)
        return self._adjust(vector)

    def __call__(self, value: Any):
        if isinstance(value, str):
            return self.embed_query(value)
        return self.embed_documents(value)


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
            vectorstore_id = _resolve_collection_identifier(collection)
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

        try:
            faiss_store = FAISS.from_texts(texts, embeddings, metadatas=metadatas)
        except ImportError:
            faiss_store = _SimpleVectorStore.build(texts, embeddings, metadatas)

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
            if not DOCSGPT_AVAILABLE or os.getenv("DEEP_RESEARCH_FORCE_LOCAL_EMBEDDINGS", "").lower() in {"1", "true"}:
                target = getattr(self.config, "rag_embedding_dimensions", 16)
                return _LengthFallbackEmbedding(max(int(target or 16), 1))

            if provider == EmbeddingProvider.OPENAI:
                api_key = os.getenv("OPENAI_API_KEY") or app_settings.API_KEY
                if not api_key:
                    target = getattr(self.config, "rag_embedding_dimensions", 16)
                    return _LengthFallbackEmbedding(max(int(target or 16), 1))
                kwargs: Dict[str, Any] = {"model": model_name}
                api_base = getattr(self.config, "rag_embedding_api_base", None)
                if api_base:
                    kwargs["base_url"] = api_base
                embedding = OpenAIEmbeddings(openai_api_key=api_key, **kwargs)
                return self._ensure_embedding_dimension(embedding)

            if provider == EmbeddingProvider.SENTENCE_TRANSFORMERS:
                embedding = EmbeddingsSingleton.get_instance(model_name)
                return self._ensure_embedding_dimension(embedding)

            if provider == EmbeddingProvider.HUGGINGFACE:
                embedding = EmbeddingsSingleton.get_instance(model_name)
                return self._ensure_embedding_dimension(embedding)

            embeddings_name = getattr(app_settings, "EMBEDDINGS_NAME", "openai_text-embedding-ada-002")
            embedding = EmbeddingsSingleton.get_instance(
                embeddings_name, openai_api_key=app_settings.EMBEDDINGS_KEY
            )
            return self._ensure_embedding_dimension(embedding)
        except Exception as exc:  # pragma: no cover - defensive guard
            LOGGER.exception("Failed to initialise embeddings for fallback RAG: %s", exc)
            target = getattr(self.config, "rag_embedding_dimensions", 16)
            return _LengthFallbackEmbedding(max(int(target or 16), 1))

    def _ensure_embedding_dimension(self, embedding):
        target = getattr(self.config, "rag_embedding_dimensions", None)
        if not target or target <= 0 or embedding is None:
            return embedding

        # Avoid double-wrapping when the embedding already reports correct dimension
        current_dim = getattr(embedding, "dimension", None)
        if current_dim == target:
            return embedding

        return _EmbeddingDimensionAdapter(embedding, target)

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
_configurable_services: Dict[str, ConfigurableRAGService] = {}


def get_rag_service(config: Optional[Configuration] = None) -> RAGService:
    global _rag_service
    if _rag_service is None or config is not None:
        _rag_service = RAGService(config)
    return _rag_service


def get_configurable_rag_service(
    config: Optional[Configuration] = None,
) -> ConfigurableRAGService:
    if config is None:
        raise ValueError("Configuration is required to initialize RAG service")
    cache_key = json.dumps(
        {
            "rag_enabled": config.rag_enabled,
            "collections": tuple(config.rag_active_collections or []),
            "data_path": getattr(config, "rag_data_path", ""),
            "top_k": getattr(config.rag_retrieval_config, "default_top_k", None),
            "similarity": getattr(config.rag_retrieval_config, "similarity_threshold", None),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    service = _configurable_services.get(cache_key)
    if service is None:
        service = ConfigurableRAGService(config)
        _configurable_services[cache_key] = service
    return service


def _truncate(value: str, limit: int = 400) -> str:
    value = (value or "").strip()
    if not value or len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


async def build_node_knowledge_block(
    configuration: Configuration,
    node_name: Optional[str],
    query: str,
    *,
    max_items: int = 5,
    max_snippet_chars: int = 320,
) -> Optional[str]:
    """Return a formatted snippet list for the given node if knowledge is enabled."""
    if not node_name:
        return None
    node_cfg = configuration.get_node_knowledge(node_name)
    if node_cfg is None or not node_cfg.enabled:
        return None
    effective_query = (query or "").strip()
    if not effective_query:
        return None
    effective_query = _truncate(effective_query, 1024)

    effective_config = configuration.for_node(node_name)
    if not effective_config.node_rag_enabled(node_name):
        return None

    service = get_configurable_rag_service(effective_config)
    if not service.is_available():
        return None

    results = await service.search(
        effective_query,
        collection_names=node_cfg.collections,
        top_k=min(node_cfg.top_k or service.retrieval_config.default_top_k, max_items),
        similarity_threshold=node_cfg.similarity_threshold,
    )
    if not results:
        return None

    lines: list[str] = []
    for idx, item in enumerate(results[:max_items], start=1):
        content = _truncate(item.get("content", ""), max_snippet_chars)
        collection = item.get("collection") or "unknown"
        similarity = item.get("similarity")
        similarity_block = ""
        if isinstance(similarity, (int, float)):
            similarity_block = f" | 相似度: {similarity:.3f}"
        metadata = item.get("metadata") or {}
        source = metadata.get("source") or metadata.get("file_name")
        source_block = f" | 来源: {source}" if source else ""
        lines.append(f"{idx}. [{collection}{similarity_block}{source_block}] {content}")

    header = f"节点 {node_name} 的知识库参考 (检索:{effective_query}):"
    return header + "\n" + "\n".join(lines)


__all__ = [
    "RAGService",
    "ConfigurableRAGService",
    "get_rag_service",
    "get_configurable_rag_service",
    "build_node_knowledge_block",
]
_COLLECTION_DOC_ALIASES: Dict[str, str] = {
    "ultimate_success": "test_collection",
    "final_success": "test_collection",
    "working_rag": "general",
    "知识库最终版，已检查.txt": "test_collection",
    "指导原则未废止.txt": "test_collection",
    "test_txt.txt": "general",
}

_LEGACY_COLLECTION_HINTS: Dict[str, Dict[str, str]] = {
    "ultimate_success": {
        "id": "68d50f5842fe52f855f09856",
        "name": "知识库最终版，已检查.txt",
    },
    "final_success": {
        "id": "68d26a9242fe52f855f09854",
        "name": "指导原则未废止.txt",
    },
    "working_rag": {
        "id": "68d26a7342fe52f855f09853",
        "name": "test_txt.txt",
    },
}

_COLLECTION_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$", re.IGNORECASE)
_COLLECTION_CACHE: Dict[str, str] = {}
_SOURCES_COLLECTION = None
_SOURCES_COLLECTION_FAILED = False


def _get_sources_collection():
    """Return the DocsGPT sources collection if available."""
    global _SOURCES_COLLECTION, _SOURCES_COLLECTION_FAILED

    if _SOURCES_COLLECTION_FAILED:
        return None
    if _SOURCES_COLLECTION is not None:
        return _SOURCES_COLLECTION
    if not DOCSGPT_AVAILABLE or MongoDB is None:
        _SOURCES_COLLECTION_FAILED = True
        return None
    try:
        client = MongoDB.get_client()
        db = client[app_settings.MONGO_DB_NAME]
        _SOURCES_COLLECTION = db["sources"]
        return _SOURCES_COLLECTION
    except Exception as exc:  # pragma: no cover - defensive guard
        LOGGER.warning("Failed to access DocsGPT sources collection: %s", exc)
        _SOURCES_COLLECTION_FAILED = True
        return None


def _lookup_source_id_by_name(name: str) -> Optional[str]:
    key = (name or "").strip()
    if not key:
        return None
    cached = _COLLECTION_CACHE.get(key)
    if cached:
        return cached
    collection = _get_sources_collection()
    if collection is None:
        return None
    try:
        document = collection.find_one({"name": key})
        if not document:
            document = collection.find_one({"language": key})
    except Exception as exc:  # pragma: no cover - defensive guard
        LOGGER.debug("Lookup for DocsGPT source '%s' failed: %s", key, exc)
        return None
    if not document:
        return None
    identifier = str(document.get("_id"))
    if identifier:
        _COLLECTION_CACHE[key] = identifier
    return identifier


def _resolve_collection_identifier(collection: str) -> str:
    """Resolve a collection identifier to the underlying DocsGPT vectorstore ID."""
    text = (collection or "").strip()
    if not text:
        return collection

    cached = _COLLECTION_CACHE.get(text)
    if cached:
        return cached

    if _COLLECTION_ID_PATTERN.match(text):
        _COLLECTION_CACHE[text] = text
        return text

    identifier = _lookup_source_id_by_name(text)
    if identifier:
        _COLLECTION_CACHE[text] = identifier
        return identifier

    hint = _LEGACY_COLLECTION_HINTS.get(text)
    if hint:
        hint_id = hint.get("id")
        if hint_id:
            _COLLECTION_CACHE[text] = hint_id
            return hint_id
        hint_name = hint.get("name")
        if hint_name:
            identifier = _lookup_source_id_by_name(hint_name)
            if identifier:
                _COLLECTION_CACHE[text] = identifier
                return identifier

    for alias, hint in _LEGACY_COLLECTION_HINTS.items():
        hint_name = hint.get("name")
        if hint_name and text.lower() == hint_name.lower():
            identifier = _lookup_source_id_by_name(hint_name)
            if identifier:
                _COLLECTION_CACHE[text] = identifier
                return identifier
            hint_id = hint.get("id")
            if hint_id:
                _COLLECTION_CACHE[text] = hint_id
                return hint_id
        if text == alias and hint.get("id"):
            _COLLECTION_CACHE[text] = hint["id"]
            return hint["id"]

    return text
