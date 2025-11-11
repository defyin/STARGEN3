"""
classic_rag.py - 信息检索功能
功能：信息检索功能，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
import logging  # 日志记录
import os

logger = logging.getLogger(__name__)

ENABLE_HYBRID_RETRIEVAL = os.getenv("ENABLE_HYBRID_RETRIEVAL", "true").lower() == "true"
HYBRID_BM25_EXPANSION = int(os.getenv("HYBRID_BM25_EXPANSION", "2"))
ENABLE_RERANKER = os.getenv("ENABLE_RERANKER", "false").lower() == "true"


def _resolve_bool_env(env_key: str, fallback: bool) -> bool:
    """Return a boolean flag based on the latest environment value."""

    value = os.getenv(env_key)
    if value is None:
        return fallback
    return value.lower() == "true"


def _resolve_int_env(env_key: str, fallback: int) -> int:
    """Return an integer flag based on the latest environment value."""

    value = os.getenv(env_key)
    if value is None:
        return fallback
    try:
        return int(value)
    except ValueError:
        logging.warning(
            "Invalid integer for %s=%s, falling back to %s",
            env_key,
            value,
            fallback,
        )
        return fallback


def _merge_and_select(result_map, bm25_candidates, vectorstore_id, limit):
    if bm25_candidates:
        max_score = max(score for _, score in bm25_candidates) or 1.0
    else:
        max_score = 1.0

    for bm25_doc, score in bm25_candidates:
        metadata = bm25_doc.metadata or {}
        page_content = bm25_doc.page_content
        chunk_id = metadata.get("chunk_id") or metadata.get("doc_id")
        if not chunk_id:
            chunk_id = f"{vectorstore_id}:{hash(page_content)}"
        normalized = score / max_score if max_score else 0.0
        entry = result_map.get(chunk_id)
        if entry:
            entry["bm25"] = normalized
            entry["hybrid_score"] = max(
                entry.get("hybrid_score", 0.0), normalized
            )
        else:
            title = metadata.get("title", metadata.get("post_title", page_content))
            if isinstance(title, str):
                title = title.split("/")[-1]
            else:
                title = str(title).split("/")[-1]
            metadata_copy = dict(metadata)
            result_map[chunk_id] = {
                "title": title,
                "text": page_content,
                "source": metadata.get("source") or vectorstore_id,
                "metadata": metadata_copy,
                "chunk_id": chunk_id,
                "similarity": None,
                "bm25": normalized,
                "hybrid_score": normalized,
            }

    for entry in result_map.values():
        if "hybrid_score" not in entry:
            base_score = entry.get("similarity")
            if base_score is None:
                base_score = entry.get("bm25", 0.0)
            entry["hybrid_score"] = base_score or 0.0

    merged_entries = sorted(
        result_map.values(),
        key=lambda item: item.get("hybrid_score")
        or item.get("similarity")
        or item.get("bm25")
        or 0,
        reverse=True,
    )
    return merged_entries[:limit]

from application.core.settings import settings
from application.llm.llm_creator import LLMCreator
from application.retriever.base import BaseRetriever
from application.retriever.reranker import RerankerService
from application.vectorstore.vector_creator import VectorCreator


class ClassicRAG(BaseRetriever):
    def __init__(
        self,
        source,
        chat_history=None,
        prompt="",
        chunks=2,
        token_limit=150,
        gpt_model="docsgpt",
        user_api_key=None,
        llm_name=settings.LLM_PROVIDER,
        api_key=settings.API_KEY,
        decoded_token=None,
    ):
        """Initialize ClassicRAG retriever with vectorstore sources and LLM configuration"""
        self.original_question = source.get("question", "")
        self.chat_history = chat_history if chat_history is not None else []
        self.prompt = prompt
        if isinstance(chunks, str):
            try:
                self.chunks = int(chunks)
            except ValueError:
                logging.warning(
                    f"Invalid chunks value '{chunks}', using default value 2"
                )
                self.chunks = 2
        else:
            self.chunks = chunks
        self.gpt_model = gpt_model
        self.token_limit = (
            token_limit
            if token_limit
            < settings.LLM_TOKEN_LIMITS.get(
                self.gpt_model, settings.DEFAULT_MAX_HISTORY
            )
            else settings.LLM_TOKEN_LIMITS.get(
                self.gpt_model, settings.DEFAULT_MAX_HISTORY
            )
        )
        self.user_api_key = user_api_key
        self.llm_name = llm_name
        self.api_key = api_key
        self.llm = LLMCreator.create_llm(
            self.llm_name,
            api_key=self.api_key,
            user_api_key=self.user_api_key,
            decoded_token=decoded_token,
        )

        self.enable_hybrid = _resolve_bool_env(
            "ENABLE_HYBRID_RETRIEVAL", ENABLE_HYBRID_RETRIEVAL
        )
        self.hybrid_bm25_expansion = _resolve_int_env(
            "HYBRID_BM25_EXPANSION", HYBRID_BM25_EXPANSION
        )

        reranker_enabled = _resolve_bool_env("ENABLE_RERANKER", ENABLE_RERANKER)
        self.reranker = RerankerService() if reranker_enabled else None

        if "active_docs" in source and source["active_docs"] is not None:
            if isinstance(source["active_docs"], list):
                self.vectorstores = source["active_docs"]
            else:
                self.vectorstores = [source["active_docs"]]
        else:
            self.vectorstores = []
        self.question = self._rephrase_query()
        self.decoded_token = decoded_token
        self._validate_vectorstore_config()

    def _validate_vectorstore_config(self):
        """Validate vectorstore IDs and remove any empty/invalid entries"""
        if not self.vectorstores:
            logging.warning("No vectorstores configured for retrieval")
            return
        invalid_ids = [
            vs_id for vs_id in self.vectorstores if not vs_id or not vs_id.strip()
        ]
        if invalid_ids:
            logging.warning(f"Found invalid vectorstore IDs: {invalid_ids}")
            self.vectorstores = [
                vs_id for vs_id in self.vectorstores if vs_id and vs_id.strip()
            ]

    def _rephrase_query(self):
        """Rephrase user query with chat history context for better retrieval"""
        if (
            not self.original_question
            or not self.chat_history
            or self.chat_history == []
            or self.chunks == 0
            or not self.vectorstores
        ):
            return self.original_question
        prompt = f"""Given the following conversation history:

        {self.chat_history}



        Rephrase the following user question to be a standalone search query 

        that captures all relevant context from the conversation:

        """

        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": self.original_question},
        ]

        try:
            rephrased_query = self.llm.gen(model=self.gpt_model, messages=messages)
            logger.debug("Rephrased query: %s", rephrased_query)
            return rephrased_query if rephrased_query else self.original_question
        except Exception as e:
            logging.error(f"Error rephrasing query: {e}", exc_info=True)
            return self.original_question

    def _get_data(self):
        """Retrieve relevant documents from configured vectorstores"""
        if self.chunks == 0 or not self.vectorstores:
            return []
        all_docs = []
        chunks_per_source = max(1, self.chunks // len(self.vectorstores))

        for vectorstore_id in self.vectorstores:
            if not vectorstore_id:
                continue
            try:
                docsearch = VectorCreator.create_vectorstore(
                    settings.VECTOR_STORE, vectorstore_id, settings.EMBEDDINGS_KEY
                )

                docs_iterable = None
                if hasattr(docsearch, "similarity_search_with_relevance_scores"):
                    try:
                        docs_iterable = docsearch.similarity_search_with_relevance_scores(  # type: ignore[attr-defined]
                            self.question, k=chunks_per_source
                        )
                    except Exception as err:  # pragma: no cover - defensive
                        logging.warning(
                            "similarity_search_with_relevance_scores failed for %s: %s",
                            vectorstore_id,
                            err,
                        )
                        docs_iterable = None

                if docs_iterable is None:
                    docs = docsearch.search(self.question, k=chunks_per_source)
                    docs_iterable = ((doc, None) for doc in docs)

                result_map = {}
                for doc, relevance in docs_iterable:
                    if hasattr(doc, "page_content") and hasattr(doc, "metadata"):
                        page_content = doc.page_content
                        metadata = doc.metadata
                    else:
                        page_content = doc.get("text", doc.get("page_content", ""))
                        metadata = doc.get("metadata", {})

                    title = metadata.get("title", metadata.get("post_title", page_content))
                    if isinstance(title, str):
                        title = title.split("/")[-1]
                    else:
                        title = str(title).split("/")[-1]

                    chunk_id = metadata.get("chunk_id") or metadata.get("doc_id")
                    if not chunk_id:
                        chunk_id = f"{vectorstore_id}:{hash(page_content)}"

                    metadata_copy = dict(metadata)
                    entry = {
                        "title": title,
                        "text": page_content,
                        "source": metadata.get("source") or vectorstore_id,
                        "metadata": metadata_copy,
                        "chunk_id": chunk_id,
                        "similarity": None,
                        "bm25": None,
                    }
                    if relevance is not None:
                        try:
                            entry["similarity"] = float(relevance)
                            entry["hybrid_score"] = float(relevance)
                        except (TypeError, ValueError):
                            entry["hybrid_score"] = 0.0
                        else:
                            entry["hybrid_score"] = 0.0
                    else:
                        entry["hybrid_score"] = 0.0
                    result_map[chunk_id] = entry

                bm25_candidates = []
                if self.enable_hybrid:
                    try:
                        bm25_candidates = docsearch.bm25_search(
                            self.question,
                            k=chunks_per_source * max(1, self.hybrid_bm25_expansion),
                        )
                    except Exception as err:  # pragma: no cover - defensive
                        logging.warning(
                            "BM25 search failed for %s: %s", vectorstore_id, err
                        )

                merged_entries = _merge_and_select(
                    result_map, bm25_candidates, vectorstore_id, chunks_per_source
                )
                all_docs.extend(merged_entries)
            except Exception as e:
                logging.error(
                    f"Error searching vectorstore {vectorstore_id}: {e}",
                    exc_info=True,
                )
                continue
        return self._apply_reranker(all_docs)

    def search(self, query: str = ""):
        """Search for documents using optional query override"""
        if query:
            self.original_question = query
            self.question = self._rephrase_query()
        return self._get_data()

    def get_params(self):
        """Return current retriever configuration parameters"""
        return {
            "question": self.original_question,
            "rephrased_question": self.question,
            "sources": self.vectorstores,
            "chunks": self.chunks,
            "token_limit": self.token_limit,
            "gpt_model": self.gpt_model,
            "user_api_key": self.user_api_key,
        }

    def _apply_reranker(self, docs):
        if not self.reranker or not docs:
            return docs
        query = self.question or self.original_question or ""
        try:
            return self.reranker.rerank(query, docs)
        except Exception as exc:  # pragma: no cover - reranker failures fallback silently
            logging.warning("Reranker invocation failed; using original ranking: %s", exc)
            return docs
