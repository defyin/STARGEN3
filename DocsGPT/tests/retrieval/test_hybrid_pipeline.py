import sys
import types
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

if "flask" not in sys.modules:
    dummy_flask = types.ModuleType("flask")

    def _jsonify(*args, **kwargs):  # pragma: no cover - simple stub
        return {"args": args, "kwargs": kwargs}

    def _make_response(*args, **kwargs):  # pragma: no cover - simple stub
        return args or kwargs

    dummy_flask.jsonify = _jsonify
    dummy_flask.make_response = _make_response
    sys.modules["flask"] = dummy_flask

if "werkzeug.utils" not in sys.modules:
    werkzeug_pkg = types.ModuleType("werkzeug")
    utils_pkg = types.ModuleType("werkzeug.utils")

    def _secure_filename(name):  # pragma: no cover - simple stub
        return str(name).replace("/", "_")

    utils_pkg.secure_filename = _secure_filename
    werkzeug_pkg.utils = utils_pkg
    sys.modules["werkzeug"] = werkzeug_pkg
    sys.modules["werkzeug.utils"] = utils_pkg

if "redis" not in sys.modules:
    redis_pkg = types.ModuleType("redis")

    class _DummyRedis:
        @classmethod
        def from_url(cls, *_args, **_kwargs):  # pragma: no cover - simple stub
            return cls()

        def get(self, *_args, **_kwargs):  # pragma: no cover - simple stub
            return None

        def set(self, *_args, **_kwargs):  # pragma: no cover - simple stub
            return True

    redis_pkg.Redis = _DummyRedis
    redis_pkg.ConnectionError = Exception
    sys.modules["redis"] = redis_pkg

if "pymongo" not in sys.modules:
    pymongo_pkg = types.ModuleType("pymongo")

    class _DummyMongoClient:  # pragma: no cover - simple stub
        def __init__(self, *_args, **_kwargs):
            pass

        def close(self):
            return None

    pymongo_pkg.MongoClient = _DummyMongoClient
    sys.modules["pymongo"] = pymongo_pkg

if "application.usage" not in sys.modules:
    usage_module = types.ModuleType("application.usage")

    def _noop_usage(*_args, **_kwargs):  # pragma: no cover - simple stub
        return None

    usage_module.gen_token_usage = _noop_usage
    usage_module.stream_token_usage = _noop_usage
    sys.modules["application.usage"] = usage_module

if "boto3" not in sys.modules:
    boto_pkg = types.ModuleType("boto3")

    def _dummy_client(*_args, **_kwargs):  # pragma: no cover - simple stub
        raise RuntimeError("boto3 unavailable in tests")

    boto_pkg.client = _dummy_client
    boto_pkg.resource = _dummy_client
    sys.modules["boto3"] = boto_pkg

if "botocore.exceptions" not in sys.modules:
    botocore_pkg = types.ModuleType("botocore")
    exceptions_pkg = types.ModuleType("botocore.exceptions")

    class _DummyClientError(Exception):  # pragma: no cover - simple stub
        pass

    exceptions_pkg.ClientError = _DummyClientError
    sys.modules["botocore"] = botocore_pkg
    sys.modules["botocore.exceptions"] = exceptions_pkg

if "google" not in sys.modules:
    sys.modules["google"] = types.ModuleType("google")

if "google.genai" not in sys.modules:
    genai_pkg = types.ModuleType("google.genai")

    class _DummyGenAIClient:  # pragma: no cover - simple stub
        def __init__(self, *_, **__):
            pass

    genai_pkg.Client = _DummyGenAIClient
    types_pkg = types.ModuleType("google.genai.types")
    types_pkg.Content = object
    sys.modules["google.genai.types"] = types_pkg
    genai_pkg.types = types_pkg
    sys.modules["google.genai"] = genai_pkg

if "rank_bm25" not in sys.modules:
    rank_pkg = types.ModuleType("rank_bm25")

    class _DummyBM25:  # pragma: no cover - simple stub
        def __init__(self, *_args, **_kwargs):
            pass

        def get_scores(self, _tokens):
            return []

    rank_pkg.BM25Okapi = _DummyBM25
    sys.modules["rank_bm25"] = rank_pkg

if "sentence_transformers" not in sys.modules:
    st_pkg = types.ModuleType("sentence_transformers")

    class _DummySentenceTransformer:  # pragma: no cover - simple stub
        def __init__(self, *_args, **_kwargs):
            pass

        def get_sentence_embedding_dimension(self):
            return 8

        def encode(self, texts):
            if isinstance(texts, str):
                texts = [texts]
            return [[float(len(text))] * 8 for text in texts]

    st_pkg.SentenceTransformer = _DummySentenceTransformer
    sys.modules["sentence_transformers"] = st_pkg

if "openai" not in sys.modules:
    openai_pkg = types.ModuleType("openai")

    class _DummyOpenAI:  # pragma: no cover - simple stub
        def __init__(self, *_args, **_kwargs):
            pass

        class embeddings:  # type: ignore[override]
            @staticmethod
            def create(*_a, **_kw):
                raise RuntimeError("OpenAI embeddings unavailable in tests")

    openai_pkg.OpenAI = _DummyOpenAI
    sys.modules["openai"] = openai_pkg

if "langchain_openai" not in sys.modules:
    lc_openai_pkg = types.ModuleType("langchain_openai")

    class _DummyOpenAIEmbeddings:  # pragma: no cover - simple stub
        def __init__(self, *_, **__):
            self.dimension = 8

        def embed_documents(self, texts):
            return [[float(len(text))] * self.dimension for text in texts]

        def embed_query(self, text):
            return [float(len(text))] * self.dimension

    lc_openai_pkg.OpenAIEmbeddings = _DummyOpenAIEmbeddings
    sys.modules["langchain_openai"] = lc_openai_pkg

from application.retriever import classic_rag


class _DummyVectorStore:
    def __init__(self, *, dense, bm25):
        self._dense = dense
        self._bm25 = bm25

    def similarity_search_with_relevance_scores(self, _query, k):
        docs = []
        for entry in self._dense[:k]:
            docs.append(
                (
                    types.SimpleNamespace(page_content=entry["text"], metadata=dict(entry["metadata"])),
                    entry["similarity"],
                )
            )
        return docs

    def bm25_search(self, _query, k):
        docs = []
        for entry in self._bm25[:k]:
            docs.append(
                (
                    types.SimpleNamespace(page_content=entry["text"], metadata=dict(entry["metadata"])),
                    entry["score"],
                )
            )
        return docs

    def search(self, _query, k):
        return [types.SimpleNamespace(page_content=entry["text"], metadata=dict(entry["metadata"])) for entry in self._dense[:k]]


@pytest.fixture(autouse=True)
def _patch_llm(monkeypatch):
    monkeypatch.setattr(
        classic_rag.LLMCreator,
        "create_llm",
        lambda *args, **kwargs: types.SimpleNamespace(gen=lambda *a, **k: ""),
    )
    yield


def _build_store(monkeypatch, dense, bm25, store_id="alpha"):
    store_instance = _DummyVectorStore(dense=dense, bm25=bm25)

    def _factory(_type, vectorstore_id, *_args, **_kwargs):
        if vectorstore_id != store_id:
            raise AssertionError(f"Unexpected vectorstore id {vectorstore_id}")
        return store_instance

    monkeypatch.setattr(classic_rag.VectorCreator, "create_vectorstore", _factory)
    return store_instance


def _default_dense():
    return [
        {
            "text": "Dense primary chunk",
            "metadata": {"chunk_id": "c1", "source": "alpha"},
            "similarity": 0.9,
        },
        {
            "text": "Dense secondary chunk",
            "metadata": {"chunk_id": "c2", "source": "alpha"},
            "similarity": 0.6,
        },
    ]


def _default_bm25():
    return [
        {
            "text": "Dense secondary chunk",
            "metadata": {"chunk_id": "c2", "source": "alpha"},
            "score": 4.0,
        }
    ]


def test_classic_rag_merges_dense_and_bm25(monkeypatch):
    monkeypatch.setattr(classic_rag, "ENABLE_HYBRID_RETRIEVAL", True)
    _build_store(monkeypatch, _default_dense(), _default_bm25())

    rag = classic_rag.ClassicRAG(
        source={"question": "法规", "active_docs": ["alpha"]},
        chat_history=[],
        chunks=2,
    )

    results = rag.search("法规")

    assert len(results) == 2
    by_id = {item["chunk_id"]: item for item in results}
    assert by_id["c1"]["bm25"] is None
    assert by_id["c2"]["bm25"] == 1.0
    assert by_id["c2"]["hybrid_score"] >= by_id["c1"]["hybrid_score"]


def test_classic_rag_handles_disabled_hybrid(monkeypatch):
    monkeypatch.setattr(classic_rag, "ENABLE_HYBRID_RETRIEVAL", False)
    _build_store(monkeypatch, _default_dense(), _default_bm25())

    rag = classic_rag.ClassicRAG(
        source={"question": "法规", "active_docs": ["alpha"]},
        chat_history=[],
        chunks=2,
    )

    results = rag.search("法规")
    by_id = {item["chunk_id"]: item for item in results}
    assert by_id["c2"].get("bm25") is None


def test_classic_rag_applies_reranker(monkeypatch):
    class _StubReranker:
        def __init__(self, *_, **__):
            pass

        def rerank(self, query, docs):
            assert query
            docs[0]["rerank_score"] = 0.2
            docs[1]["rerank_score"] = 0.9
            return sorted(docs, key=lambda item: item["rerank_score"], reverse=True)

    monkeypatch.setattr(classic_rag, "ENABLE_HYBRID_RETRIEVAL", True)
    monkeypatch.setattr(classic_rag, "ENABLE_RERANKER", True)
    monkeypatch.setattr(classic_rag, "RerankerService", _StubReranker)
    _build_store(monkeypatch, _default_dense(), [])

    rag = classic_rag.ClassicRAG(
        source={"question": "法规", "active_docs": ["alpha"]},
        chat_history=[],
        chunks=2,
    )

    results = rag.search("法规")
    assert results[0]["chunk_id"] == "c2"
    assert results[0]["rerank_score"] == 0.9


def test_classic_rag_reranker_failure_falls_back(monkeypatch):
    class _FailingReranker:
        def __init__(self, *_, **__):
            pass

        def rerank(self, _query, _docs):
            raise RuntimeError("reranker offline")

    monkeypatch.setattr(classic_rag, "ENABLE_HYBRID_RETRIEVAL", True)
    monkeypatch.setattr(classic_rag, "ENABLE_RERANKER", True)
    monkeypatch.setattr(classic_rag, "RerankerService", _FailingReranker)
    _build_store(monkeypatch, _default_dense(), [])

    rag = classic_rag.ClassicRAG(
        source={"question": "法规", "active_docs": ["alpha"]},
        chat_history=[],
        chunks=2,
    )

    results = rag.search("法规")
    assert results[0]["chunk_id"] == "c1"
    assert "rerank_score" not in results[0]
