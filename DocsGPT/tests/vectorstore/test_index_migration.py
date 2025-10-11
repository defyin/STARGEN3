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

if "pymongo" not in sys.modules:
    pymongo_pkg = types.ModuleType("pymongo")

    class _DummyMongoClient:  # pragma: no cover - simple stub
        def __init__(self, *_args, **_kwargs):
            pass

        def close(self):
            return None

    pymongo_pkg.MongoClient = _DummyMongoClient
    sys.modules["pymongo"] = pymongo_pkg

if "boto3" not in sys.modules:
    boto_pkg = types.ModuleType("boto3")

    def _dummy_client(*_args, **_kwargs):  # pragma: no cover - simple stub
        raise RuntimeError("boto3 client not available in tests")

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
        def __init__(self, *_, **__):
            pass

        class embeddings:  # type: ignore[override]
            @staticmethod
            def create(*_, **__):
                raise RuntimeError("Embeddings not available in tests")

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

if "bson.objectid" not in sys.modules:
    bson_pkg = types.ModuleType("bson")
    objectid_pkg = types.ModuleType("bson.objectid")
    objectid_pkg.ObjectId = lambda value=None: _object_id(value)  # type: ignore[assignment]
    bson_pkg.objectid = objectid_pkg
    sys.modules["bson"] = bson_pkg
    sys.modules["bson.objectid"] = objectid_pkg

if "retry" not in sys.modules:
    retry_pkg = types.ModuleType("retry")

    def _retry_decorator(*_args, **_kwargs):  # pragma: no cover - simple stub
        def _inner(fn):
            return fn

        return _inner

    retry_pkg.retry = _retry_decorator
    sys.modules["retry"] = retry_pkg

from application.core import mongo_db
from application.core.settings import settings
from application.parser.schema.base import Document
from application.storage import storage_creator
from application.vectorstore import vector_creator

from scripts import rebuild_structured_index


class _FakeObjectId(str):
    def __new__(cls, value=None):
        if value is None:
            value = "0" * 24
        return str.__new__(cls, str(value))


def _object_id(value=None):
    if isinstance(value, _FakeObjectId):
        return value
    return _FakeObjectId(value)


class _FakeStorage:
    def __init__(self):
        self.saved_files: dict[str, bytes] = {}

    def save_file(self, file_data, path: str, **_kwargs):
        if hasattr(file_data, "read"):
            data = file_data.read()
        else:
            data = bytes(file_data)
        self.saved_files[path] = data
        return {"path": path}

    def get_file(self, path: str):
        return open(path, "rb")

    def process_file(self, *_args, **_kwargs):  # pragma: no cover - not needed
        raise NotImplementedError

    def delete_file(self, *_args, **_kwargs):  # pragma: no cover - not needed
        return True

    def file_exists(self, path: str) -> bool:
        if Path(path).exists():
            return True
        return path in self.saved_files

    def list_files(self, directory: str):
        base = Path(directory)
        if base.is_dir():
            return [str(p) for p in base.iterdir() if p.is_file()]
        return []

    def is_directory(self, path: str) -> bool:
        return Path(path).is_dir()

    def remove_directory(self, *_args, **_kwargs):  # pragma: no cover
        return True


class _FakeVectorStore:
    def __init__(self, *_, docs_init=None, **__):
        self._docs: list[Document] = []
        if docs_init:
            for doc in docs_init:
                self._docs.append(Document.from_langchain_format(doc))

    def add_texts(self, texts, metadatas=None):
        metadatas = metadatas or [{} for _ in texts]
        for text, meta in zip(texts, metadatas, strict=False):
            self._docs.append(Document(text=text, extra_info=meta))

    def delete_index(self):  # pragma: no cover - not called in this test path
        self._docs.clear()

    def save_local(self, folder_name):
        folder = Path(folder_name)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.faiss").write_bytes(b"FAISS")
        payload = "\n".join(
            f"{doc.extra_info.get('chunk_id')}::{doc.extra_info.get('section_heading')}"
            for doc in self._docs
        )
        (folder / "index.pkl").write_bytes(payload.encode("utf-8"))

    @property
    def docs(self):
        return list(self._docs)


class _FakeCollection:
    def __init__(self, record):
        self.record = record
        self.updated = None

    def find_one(self, query):
        return self.record if query.get("_id") == self.record.get("_id") else None

    def update_one(self, selector, update):
        self.updated = (selector, update)
        self.record.update(update.get("$set", {}))


class _FakeDB:
    def __init__(self, sources_collection):
        self.sources_collection = sources_collection

    def __getitem__(self, name):
        if name == "sources":
            return self.sources_collection
        raise KeyError(name)


class _FakeClient:
    def __init__(self, db):
        self._db = db

    def __getitem__(self, name):
        if name == settings.MONGO_DB_NAME:
            return self._db
        raise KeyError(name)


@pytest.fixture(autouse=True)
def _reset_singletons(monkeypatch):
    mongo_db.MongoDB._client = None
    storage_creator.StorageCreator._instance = None
    monkeypatch.setattr(vector_creator.VectorCreator, "create_vectorstore", lambda *args, **kwargs: _FakeVectorStore(*args, **kwargs))
    monkeypatch.setattr(settings, "VECTOR_STORE", "faiss")
    monkeypatch.setattr(rebuild_structured_index, "ObjectId", _object_id)
    yield
    mongo_db.MongoDB._client = None
    storage_creator.StorageCreator._instance = None


def test_rebuild_index_generates_structured_chunks(tmp_path, monkeypatch):
    source_root = tmp_path / "sources"
    source_root.mkdir()
    document_path = source_root / "法规.txt"
    document_path.write_text(
        "第一条 职责范围\n本条款定义职责。\n\n第二条 程序要求\n在本节列出关键步骤。",
        encoding="utf-8",
    )

    source_id = _object_id("1234567890abcdef12345678")
    record = {"_id": source_id, "file_path": str(document_path)}
    collection = _FakeCollection(record)
    db = _FakeDB(collection)
    client = _FakeClient(db)

    fake_storage = _FakeStorage()
    storage_creator.StorageCreator._instance = fake_storage
    monkeypatch.setattr(mongo_db.MongoDB, "get_client", lambda: client)

    result = rebuild_structured_index.rebuild_index(str(source_id))

    assert result is True
    assert collection.updated is not None
    selector, update = collection.updated
    assert selector == {"_id": source_id}
    assert update["$set"]["chunk_version"] == 2
    assert update["$set"]["tokens"] > 0

    expected_prefix = f"indexes/{source_id}/"
    saved_paths = set(fake_storage.saved_files.keys())
    assert f"{expected_prefix}index.faiss" in saved_paths
    assert f"{expected_prefix}index.pkl" in saved_paths

    stored_payload = fake_storage.saved_files[f"{expected_prefix}index.pkl"].decode("utf-8")
    assert "-sec0-win0" in stored_payload
    assert "第一条" in stored_payload
