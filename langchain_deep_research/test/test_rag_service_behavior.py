import sys
import types
from pathlib import Path

import pytest


class _PlaceholderClassicRAG:
    def __init__(self, *_, **__):
        raise RuntimeError(
            "ClassicRAG placeholder used before test patching; ensure tests patch correctly"
        )


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
for candidate in (
    PACKAGE_ROOT,
    PACKAGE_ROOT / "src",
    PROJECT_ROOT / "DocsGPT",
):
    candidate_str = str(candidate)
    if candidate.exists() and candidate_str not in sys.path:
        sys.path.insert(0, candidate_str)


if "redis" not in sys.modules:
    dummy_redis = types.ModuleType("redis")

    class _DummyRedis:
        @classmethod
        def from_url(cls, *_, **__):
            return cls()

        def get(self, *_args, **_kwargs):
            return None

        def set(self, *_args, **_kwargs):
            return True

    dummy_redis.Redis = _DummyRedis
    dummy_redis.ConnectionError = Exception
    sys.modules["redis"] = dummy_redis


if "application" not in sys.modules:
    application_pkg = types.ModuleType("application")
    retriever_pkg = types.ModuleType("application.retriever")
    classic_pkg = types.ModuleType("application.retriever.classic_rag")
    classic_pkg.ClassicRAG = _PlaceholderClassicRAG
    retriever_pkg.classic_rag = classic_pkg
    core_pkg = types.ModuleType("application.core")
    settings_pkg = types.ModuleType("application.core.settings")
    vectorstore_pkg = types.ModuleType("application.vectorstore")
    vectorstore_base_pkg = types.ModuleType("application.vectorstore.base")

    class _MockSettings:
        API_KEY = ""
        EMBEDDINGS_KEY = ""
        EMBEDDINGS_NAME = "openai_text-embedding-ada-002"

    class _MockEmbeddingsSingleton:
        _instance = object()

        @staticmethod
        def get_instance(*_args, **_kwargs):  # pragma: no cover - simple stub
            return _MockEmbeddingsSingleton._instance

    settings_pkg.settings = _MockSettings()
    core_pkg.settings = settings_pkg.settings
    vectorstore_base_pkg.EmbeddingsSingleton = _MockEmbeddingsSingleton

    application_pkg.retriever = retriever_pkg
    application_pkg.core = core_pkg
    application_pkg.vectorstore = vectorstore_pkg
    vectorstore_pkg.base = vectorstore_base_pkg

    sys.modules["application"] = application_pkg
    sys.modules["application.retriever"] = retriever_pkg
    sys.modules["application.retriever.classic_rag"] = classic_pkg
    sys.modules["application.core"] = core_pkg
    sys.modules["application.core.settings"] = settings_pkg
    sys.modules["application.vectorstore"] = vectorstore_pkg
    sys.modules["application.vectorstore.base"] = vectorstore_base_pkg


from open_deep_research.configuration import Configuration
from open_deep_research.rag_service import (
    ConfigurableRAGService,
    RAGService,
    build_node_knowledge_block,
)
from open_deep_research.configuration import EmbeddingProvider


class _DummyClassicRAG:
    responses: dict[str, list[dict]] = {}

    def __init__(self, params, *_, **__):  # type: ignore[override]
        collections = params.get("active_docs") or []
        self.collection = collections[0] if collections else "default"

    def search(self, _query):
        return list(self.responses.get(self.collection, []))


@pytest.mark.asyncio
async def test_rag_service_sorts_and_limits(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    monkeypatch.setattr(rag_service_module, "ClassicRAG", _DummyClassicRAG)

    _DummyClassicRAG.responses = {
        "alpha": [
            {"text": "A", "similarity": 0.9},
            {"text": "B", "similarity": 0.7},
        ],
        "beta": [
            {"text": "C", "similarity": 0.85},
            {"text": "D", "similarity": 0.65},
        ],
    }

    service = RAGService(collections=["alpha", "beta"])
    results = await service.search("query", top_k=3)

    assert [item["content"] for item in results] == ["A", "C", "B"]
    assert all(value["similarity"] is not None for value in results)


@pytest.mark.asyncio
async def test_configurable_service_applies_similarity_threshold(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    monkeypatch.setattr(rag_service_module, "ClassicRAG", _DummyClassicRAG)

    _DummyClassicRAG.responses = {
        "alpha": [
            {"text": "A", "similarity": 0.95},
            {"text": "B", "similarity": 0.4},
        ],
        "beta": [
            {"text": "C", "similarity": None},
        ],
    }

    config = Configuration(rag_enabled=True, rag_active_collections=["alpha", "beta"])
    configurable_service = ConfigurableRAGService(config)

    results = await configurable_service.search(
        "query", similarity_threshold=0.8, top_k=5
    )

    texts = [item["content"] for item in results]
    assert "A" in texts
    assert "B" not in texts  # filtered by threshold
    assert "C" in texts  # similarity None should bypass threshold


@pytest.mark.asyncio
async def test_rag_service_fallback_builds_index(tmp_path, monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    docs_dir = tmp_path / "documents" / "sample"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "doc.txt").write_text("RAG fallback testing content", encoding="utf-8")

    class _InitFailingRAG:
        def __init__(self, *_args, **_kwargs):  # pragma: no cover - forced failure
            raise RuntimeError("Missing index")

    class _StaticEmbeddings:
        def __init__(self, dimension: int = 8):
            self.dimension = dimension

        def embed_documents(self, texts):
            return [[float(len(text)) for _ in range(self.dimension)] for text in texts]

        def embed_query(self, text):
            return [float(len(text)) for _ in range(self.dimension)]

        def __call__(self, text):  # pragma: no cover - compatibility hook
            if isinstance(text, str):
                return self.embed_query(text)
            return self.embed_documents(text)

    monkeypatch.setattr(rag_service_module, "ClassicRAG", _InitFailingRAG)
    class _MockFAISS:
        def __init__(self):
            self._store: list[tuple[str, dict]] = []

        @classmethod
        def from_texts(cls, texts, _embeddings, metadatas=None):
            instance = cls()
            meta_iter = metadatas or [{} for _ in texts]
            instance._store = list(zip(texts, meta_iter))
            return instance

        def similarity_search_with_score(self, _query, k=4):
            results = []
            for text, metadata in self._store[:k]:
                doc = types.SimpleNamespace(page_content=text, metadata=metadata)
                results.append((doc, 0.5))
            return results

    monkeypatch.setattr(rag_service_module, "FAISS", _MockFAISS)
    monkeypatch.setattr(RAGService, "_build_embeddings", lambda self: _StaticEmbeddings())

    config = Configuration(
        rag_enabled=True,
        rag_active_collections=["sample"],
        rag_data_path=str(tmp_path),
        rag_embedding_provider=EmbeddingProvider.SENTENCE_TRANSFORMERS,
        rag_embedding_model="sentence-transformers/all-MiniLM-L6-v2",
    )

    service = RAGService(config)
    results = await service.search("测试RAG", top_k=2)

    assert results
    assert results[0]["content"]


def test_configuration_node_overrides():
    config = Configuration(
        rag_enabled=True,
        rag_active_collections=["base"],
        node_knowledge_bases={
            "supervisor": {"enabled": False},
            "write_research_brief": {
                "collections": ["alpha"],
                "top_k": 2,
                "similarity_threshold": 0.25,
            },
        },
    )

    supervisor_cfg = config.for_node("supervisor")
    assert supervisor_cfg.rag_enabled is False

    brief_cfg = config.for_node("write_research_brief")
    assert brief_cfg.rag_active_collections == ["alpha"]
    assert brief_cfg.rag_retrieval_config.default_top_k == 2
    assert brief_cfg.rag_retrieval_config.similarity_threshold == 0.25


@pytest.mark.asyncio
async def test_build_node_knowledge_block_formats_results(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    monkeypatch.setattr(rag_service_module, "ClassicRAG", _DummyClassicRAG)

    _DummyClassicRAG.responses = {
        "alpha": [
            {"text": "DocA content about testing.", "similarity": 0.91, "source": "docA.txt"},
            {"text": "DocB supporting details.", "similarity": 0.74, "source": "docB.txt"},
        ]
    }

    config = Configuration(
        rag_enabled=True,
        rag_active_collections=["alpha"],
        node_knowledge_bases={
            "supervisor": {
                "collections": ["alpha"],
                "top_k": 2,
                "description": "unit test path",
            }
        },
    )

    block = await build_node_knowledge_block(config, "supervisor", "测试知识库检索")

    assert block is not None
    assert "节点 supervisor 的知识库参考" in block
    assert "DocA content" in block
    assert "alpha" in block


def test_resolve_collection_identifier_legacy_alias(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    monkeypatch.setattr(rag_service_module, "_get_sources_collection", lambda: None)
    rag_service_module._COLLECTION_CACHE.clear()

    identifier = rag_service_module._resolve_collection_identifier("ultimate_success")
    assert identifier == "68d50f5842fe52f855f09856"


def test_resolve_collection_identifier_human_name(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    monkeypatch.setattr(rag_service_module, "_get_sources_collection", lambda: None)
    rag_service_module._COLLECTION_CACHE.clear()

    identifier = rag_service_module._resolve_collection_identifier("知识库最终版，已检查.txt")
    assert identifier == "68d50f5842fe52f855f09856"


def test_resolve_collection_identifier_via_database(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    rag_service_module._COLLECTION_CACHE.clear()

    class _MockCollection:
        def __init__(self):
            self.queries = []

        def find_one(self, query):
            self.queries.append(query)
            if query.get("name") == "自定义知识库":
                return {"_id": "abc123def456abc123def456"}
            return None

    dummy_collection = _MockCollection()
    monkeypatch.setattr(rag_service_module, "_get_sources_collection", lambda: dummy_collection)

    identifier = rag_service_module._resolve_collection_identifier("自定义知识库")
    assert identifier == "abc123def456abc123def456"
    assert {"name": "自定义知识库"} in dummy_collection.queries
