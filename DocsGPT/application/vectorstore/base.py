"""
base.py - 向量存储操作
功能：向量存储操作，处理相关业务逻辑
创建时间：2024年
依赖：OpenAI API
"""
import os  # 操作系统接口
from abc import ABC, abstractmethod
from typing import Iterable, List, Optional

import logging
from openai import OpenAI

from langchain_openai import OpenAIEmbeddings
from sentence_transformers import SentenceTransformer

from application.core.settings import settings


logger = logging.getLogger(__name__)


class EmbeddingsWrapper:
    def __init__(self, model_name, *args, **kwargs):
        self.model = SentenceTransformer(
            model_name,
            config_kwargs={"allow_dangerous_deserialization": True},
            *args,
            **kwargs
        )
        self.dimension = self.model.get_sentence_embedding_dimension()

    def embed_query(self, query: str):
        return self.model.encode(query).tolist()

    def embed_documents(self, documents: list):
        return self.model.encode(documents).tolist()

    def __call__(self, text):
        if isinstance(text, str):
            return self.embed_query(text)
        elif isinstance(text, list):
            return self.embed_documents(text)
        else:
            raise ValueError("Input must be a string or a list of strings")


class GeminiEmbeddingsWrapper:
    def __init__(
        self,
        model_name: Optional[str] = None,
        api_key: Optional[str] = None,
        batch_size: int = 16,
        embed_config: Optional[dict] = None,
        embeddings_key: Optional[str] = None,
        **_: Optional[dict],
    ) -> None:
        self.primary_model = settings.DOCSGPT_PUBLIC_EMBEDDING_MODEL
        self.primary_client = OpenAI(
            api_key=settings.DOCSGPT_PUBLIC_API_KEY,
            base_url=settings.DOCSGPT_PUBLIC_BASE_URL,
        )
        fallback_key = (
            settings.CHAT_FALLBACK_EMBEDDING_API_KEY or embeddings_key
        )
        fallback_base_url = settings.CHAT_FALLBACK_EMBEDDING_BASE_URL
        fallback_model = (
            settings.CHAT_FALLBACK_EMBEDDING_MODEL
            or model_name
            or os.getenv("GEMINI_EMBEDDING_MODEL")
        )
        if fallback_base_url:
            trimmed_base = fallback_base_url.rstrip("/")
            if trimmed_base.endswith("/embeddings"):
                trimmed_base = trimmed_base[: -len("/embeddings")]
            if not trimmed_base.endswith("/v1"):
                trimmed_base = f"{trimmed_base}/v1"
            fallback_base_url = trimmed_base
        self.fallback_client = None
        self.fallback_model = None
        if fallback_key and fallback_base_url and fallback_model:
            self.fallback_client = OpenAI(
                api_key=fallback_key,
                base_url=fallback_base_url,
            )
            self.fallback_model = fallback_model
        self.batch_size = max(1, batch_size)
        self._config = embed_config
        self.dimension: Optional[int] = None

    def _embed_with_client(self, client: OpenAI, model: str, batch: List[str]):
        response = client.embeddings.create(model=model, input=batch)
        return [item.embedding for item in response.data]

    def _embed_batch(self, batch: List[str]) -> List[List[float]]:
        errors = []
        if self.primary_client:
            try:
                embeddings = self._embed_with_client(
                    self.primary_client, self.primary_model, batch
                )
                if embeddings:
                    if self.dimension is None:
                        self.dimension = len(embeddings[0])
                    return embeddings
            except Exception as exc:  # pragma: no cover - relies on external service
                logger.warning(
                    "Primary DocsGPT embeddings failed: %s", exc
                )
                errors.append(exc)
        if self.fallback_client:
            try:
                embeddings = self._embed_with_client(
                    self.fallback_client, self.fallback_model, batch
                )
                if embeddings:
                    if self.dimension is None:
                        self.dimension = len(embeddings[0])
                    return embeddings
            except Exception as exc:  # pragma: no cover - relies on external service
                logger.error("Fallback embeddings failed: %s", exc)
                errors.append(exc)
        if errors:
            raise RuntimeError(
                "All embedding providers failed: "
                + " | ".join(str(error) for error in errors)
            )
        return []

    def _embed_texts(self, texts: Iterable[str]) -> List[List[float]]:
        texts_list = [text or "" for text in texts]
        if not texts_list:
            return []

        results: List[List[float]] = []
        for start in range(0, len(texts_list), self.batch_size):
            batch = texts_list[start : start + self.batch_size]
            results.extend(self._embed_batch(batch))
        return results

    def embed_query(self, query: str) -> List[float]:
        embeddings = self._embed_texts([query])
        if embeddings:
            return embeddings[0]
        if self.dimension:
            return [0.0] * self.dimension
        return []

    def embed_documents(self, documents: List[str]) -> List[List[float]]:
        embeddings = self._embed_texts(documents)
        if embeddings:
            return embeddings
        if self.dimension:
            return [[0.0] * self.dimension for _ in documents]
        return [[] for _ in documents]

    def __call__(self, text):
        if isinstance(text, str):
            return self.embed_query(text)
        if isinstance(text, list):
            return self.embed_documents(text)
        raise ValueError("Input must be a string or a list of strings")


class EmbeddingsSingleton:
    _instances = {}

    @staticmethod
    def get_instance(embeddings_name, *args, **kwargs):
        if embeddings_name not in EmbeddingsSingleton._instances:
            EmbeddingsSingleton._instances[embeddings_name] = (
                EmbeddingsSingleton._create_instance(embeddings_name, *args, **kwargs)
            )
        return EmbeddingsSingleton._instances[embeddings_name]

    @staticmethod
    def _create_instance(embeddings_name, *args, **kwargs):
        if embeddings_name == "openai_text-embedding-ada-002":
            params = dict(kwargs)
            params.setdefault("model", "text-embedding-ada-002")
            return OpenAIEmbeddings(**params)

        if embeddings_name.startswith("openai_"):
            params = dict(kwargs)
            params.setdefault("model", embeddings_name.split("openai_", 1)[1])
            return OpenAIEmbeddings(**params)

        if embeddings_name in {
            "text-embedding-ada-002",
            "text-embedding-3-large",
            "text-embedding-3-small",
        } or embeddings_name.startswith("text-embedding-"):
            params = dict(kwargs)
            params.setdefault("model", embeddings_name)
            return OpenAIEmbeddings(**params)

        if embeddings_name in {
            "huggingface_sentence-transformers/all-mpnet-base-v2",
            "huggingface_sentence-transformers-all-mpnet-base-v2",
        }:
            return EmbeddingsWrapper("sentence-transformers/all-mpnet-base-v2", *args, **kwargs)

        if embeddings_name == "huggingface_hkunlp/instructor-large":
            return EmbeddingsWrapper("hkunlp/instructor-large", *args, **kwargs)

        if embeddings_name == "custom_gemini_embedding":
            return GeminiEmbeddingsWrapper(*args, **kwargs)

        return EmbeddingsWrapper(embeddings_name, *args, **kwargs)


class BaseVectorStore(ABC):
    def __init__(self):
        pass

    @abstractmethod
    def search(self, *args, **kwargs):
        """Search for similar documents/chunks in the vectorstore"""
        pass

    @abstractmethod
    def add_texts(self, texts, metadatas=None, *args, **kwargs):
        """Add texts with their embeddings to the vectorstore"""
        pass

    def delete_index(self, *args, **kwargs):
        """Delete the entire index/collection"""
        pass

    def save_local(self, *args, **kwargs):
        """Save vectorstore to local storage"""
        pass

    def get_chunks(self, *args, **kwargs):
        """Get all chunks from the vectorstore"""
        pass

    def add_chunk(self, text, metadata=None, *args, **kwargs):
        """Add a single chunk to the vectorstore"""
        pass

    def delete_chunk(self, chunk_id, *args, **kwargs):
        """Delete a specific chunk from the vectorstore"""
        pass

    def is_azure_configured(self):
        return (
            settings.OPENAI_API_BASE
            and settings.OPENAI_API_VERSION
            and settings.AZURE_DEPLOYMENT_NAME
        )

    def _get_embeddings(self, embeddings_name, embeddings_key=None):
        if embeddings_name == "openai_text-embedding-ada-002":
            if self.is_azure_configured():
                os.environ["OPENAI_API_TYPE"] = "azure"
                embedding_instance = EmbeddingsSingleton.get_instance(
                    embeddings_name, model=settings.AZURE_EMBEDDINGS_DEPLOYMENT_NAME
                )
            else:
                embedding_instance = EmbeddingsSingleton.get_instance(
                    embeddings_name, openai_api_key=embeddings_key
                )
        elif embeddings_name == "huggingface_sentence-transformers/all-mpnet-base-v2":
            if os.path.exists("./models/all-mpnet-base-v2"):
                embedding_instance = EmbeddingsSingleton.get_instance(
                    embeddings_name="./models/all-mpnet-base-v2",
                )
            else:
                embedding_instance = EmbeddingsSingleton.get_instance(
                    embeddings_name,
                )
        elif embeddings_name == "custom_gemini_embedding":
            embedding_instance = EmbeddingsSingleton.get_instance(
                embeddings_name, embeddings_key=embeddings_key
            )
        elif embeddings_name.startswith("openai_text-embedding-"):
            embedding_kwargs = {}
            model_name = embeddings_name.split("openai_", 1)[1]
            key = (
                embeddings_key
                or settings.EMBEDDINGS_KEY
                or settings.API_KEY
                or settings.DOCSGPT_PUBLIC_API_KEY
            )
            if key:
                embedding_kwargs["openai_api_key"] = key
            base_url = (
                settings.OPENAI_API_BASE
                or settings.OPENAI_BASE_URL
                or settings.DOCSGPT_PUBLIC_BASE_URL
            )
            if base_url:
                embedding_kwargs["openai_api_base"] = base_url.rstrip("/")
            embedding_kwargs["model"] = model_name
            embedding_instance = EmbeddingsSingleton.get_instance(
                embeddings_name, **embedding_kwargs
            )
        elif embeddings_name.startswith("text-embedding-") or embeddings_name in {
            "text-embedding-ada-002",
        }:
            embedding_kwargs = {}
            key = (
                embeddings_key
                or settings.EMBEDDINGS_KEY
                or settings.API_KEY
                or settings.DOCSGPT_PUBLIC_API_KEY
            )
            if key:
                embedding_kwargs["openai_api_key"] = key
            base_url = (
                settings.OPENAI_API_BASE
                or settings.OPENAI_BASE_URL
                or settings.DOCSGPT_PUBLIC_BASE_URL
            )
            if base_url:
                embedding_kwargs["openai_api_base"] = base_url.rstrip("/")
            embedding_kwargs["model"] = embeddings_name
            embedding_instance = EmbeddingsSingleton.get_instance(
                embeddings_name, **embedding_kwargs
            )
        else:
            embedding_instance = EmbeddingsSingleton.get_instance(embeddings_name)

        return embedding_instance
