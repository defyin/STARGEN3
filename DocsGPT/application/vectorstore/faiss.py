"""
faiss.py - 向量存储操作
功能：向量存储操作，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
import os  # 操作系统接口
import tempfile
import io
import logging
import re

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document as LCDocument
from rank_bm25 import BM25Okapi

from application.core.settings import settings
from application.parser.schema.base import Document
from application.vectorstore.base import BaseVectorStore
from application.storage.storage_creator import StorageCreator

logger = logging.getLogger(__name__)

def get_vectorstore(path: str) -> str:
    if path:
        vectorstore = f"indexes/{path}"
    else:
        vectorstore = "indexes"
    return vectorstore


class FaissStore(BaseVectorStore):
    def __init__(self, source_id: str, embeddings_key: str, docs_init=None):
        super().__init__()
        self.source_id = source_id
        self.path = get_vectorstore(source_id)
        self.embeddings = self._get_embeddings(settings.EMBEDDINGS_NAME, embeddings_key)
        self.storage = StorageCreator.get_storage()
        self._bm25 = None
        self._bm25_doc_ids = None
        self._tokenizer = re.compile(r"\w+")

        try:
            if docs_init:
                self.docsearch = FAISS.from_documents(docs_init, self.embeddings)
            else:
                with tempfile.TemporaryDirectory() as temp_dir:
                    faiss_path = f"{self.path}/index.faiss"
                    pkl_path = f"{self.path}/index.pkl"

                    if not self.storage.file_exists(
                        faiss_path
                    ) or not self.storage.file_exists(pkl_path):
                        raise FileNotFoundError(
                            f"Index files not found in storage at {self.path}"
                        )

                    faiss_file = self.storage.get_file(faiss_path)
                    pkl_file = self.storage.get_file(pkl_path)

                    local_faiss_path = os.path.join(temp_dir, "index.faiss")
                    local_pkl_path = os.path.join(temp_dir, "index.pkl")

                    with open(local_faiss_path, "wb") as f:
                        f.write(faiss_file.read())

                    with open(local_pkl_path, "wb") as f:
                        f.write(pkl_file.read())

                    self.docsearch = FAISS.load_local(
                        temp_dir, self.embeddings, allow_dangerous_deserialization=True
                    )
        except Exception as e:
            raise Exception(f"Error loading FAISS index: {str(e)}")

        self.assert_embedding_dimensions(self.embeddings)

    def _rebuild_index(self):
        """Rebuild FAISS index when embedding dimensionality changes."""
        docs = list(self.docsearch.docstore._dict.values())
        if not docs:
            logger.warning(
                "No documents available to rebuild index for source %s", self.source_id
            )
            return
        formatted_docs = []
        for doc in docs:
            if hasattr(doc, "page_content") and hasattr(doc, "metadata"):
                formatted_docs.append(doc)
            elif isinstance(doc, dict):
                page_content = doc.get("page_content") or doc.get("text") or ""
                metadata = doc.get("metadata", {})
                formatted_docs.append(
                    LCDocument(page_content=page_content, metadata=metadata)
                )
        if not formatted_docs:
            logger.warning(
                "Unable to rebuild index for source %s due to empty document set",
                self.source_id,
            )
            return
        logger.warning(
            "Rebuilding FAISS index for source %s due to dimension mismatch",
            self.source_id,
        )
        self.docsearch = FAISS.from_documents(formatted_docs, self.embeddings)
        self._save_to_storage()

    def search(self, *args, **kwargs):
        try:
            return self.docsearch.similarity_search(*args, **kwargs)
        except AssertionError as exc:
            logger.warning(
                "AssertionError during FAISS search for source %s (%s). Attempting rebuild.",
                self.source_id,
                repr(exc),
            )
            self._rebuild_index()
            return self.docsearch.similarity_search(*args, **kwargs)

    def _tokenize(self, text: str):
        return [token.lower() for token in self._tokenizer.findall(text)]

    def _ensure_bm25(self):
        docstore = self.docsearch.docstore._dict
        doc_ids = list(docstore.keys())
        if self._bm25 and self._bm25_doc_ids == doc_ids:
            return True

        corpus = []
        for doc_id in doc_ids:
            doc = docstore[doc_id]
            corpus.append(self._tokenize(doc.page_content))

        if not corpus:
            self._bm25 = None
            self._bm25_doc_ids = None
            return False

        self._bm25 = BM25Okapi(corpus)
        self._bm25_doc_ids = doc_ids
        return True

    def bm25_search(self, query: str, k: int = 5):
        if not self._ensure_bm25():
            return []
        tokens = self._tokenize(query)
        if not tokens:
            return []

        scores = self._bm25.get_scores(tokens)
        pairs = list(zip(self._bm25_doc_ids, scores))
        pairs.sort(key=lambda x: x[1], reverse=True)
        results = []
        for doc_id, score in pairs[:k]:
            if score <= 0:
                continue
            doc = self.docsearch.docstore._dict[doc_id]
            results.append((doc, float(score)))
        return results

    def add_texts(self, *args, **kwargs):
        return self.docsearch.add_texts(*args, **kwargs)

    def _save_to_storage(self):
        """
        Save the FAISS index to storage using temporary directory pattern.
        Works consistently for both local and S3 storage.
        """
        with tempfile.TemporaryDirectory() as temp_dir:
            self.docsearch.save_local(temp_dir)

            faiss_path = os.path.join(temp_dir, "index.faiss")
            pkl_path = os.path.join(temp_dir, "index.pkl")

            with open(faiss_path, "rb") as f_faiss:
                faiss_data = f_faiss.read()

            with open(pkl_path, "rb") as f_pkl:
                pkl_data = f_pkl.read()

            storage_path = get_vectorstore(self.source_id)
            self.storage.save_file(io.BytesIO(faiss_data), f"{storage_path}/index.faiss")
            self.storage.save_file(io.BytesIO(pkl_data), f"{storage_path}/index.pkl")

        return True

    def save_local(self, path=None):
        if path:
            os.makedirs(path, exist_ok=True)
            self.docsearch.save_local(path)

        self._save_to_storage()

        return True

    def delete_index(self, *args, **kwargs):
        return self.docsearch.delete(*args, **kwargs)

    def assert_embedding_dimensions(self, embeddings):
        """Check and, if necessary, realign FAISS index dimensionality with the embedding model."""
        word_embedding_dimension = getattr(embeddings, "dimension", None)
        if word_embedding_dimension is None:
            # Some embeddings (e.g. API-only) do not expose dimension proactively.
            return

        index_dimension = getattr(getattr(self.docsearch, "index", None), "d", None)
        if index_dimension == word_embedding_dimension:
            return

        if index_dimension is None:
            raise ValueError(
                "FAISS index dimension unavailable; cannot validate embedding compatibility."
            )

        logger.warning(
            "Embedding dimension mismatch detected for source %s: index=%s, embeddings=%s. "
            "Attempting to rebuild FAISS index with current embeddings.",
            self.source_id,
            index_dimension,
            word_embedding_dimension,
        )
        self._rebuild_index()
        rebuilt_dimension = getattr(getattr(self.docsearch, "index", None), "d", None)

        if rebuilt_dimension != word_embedding_dimension:
            raise ValueError(
                f"Embedding dimension mismatch persists after rebuild: "
                f"embeddings.dimension ({word_embedding_dimension}) != "
                f"docsearch index dimension ({rebuilt_dimension})"
            )

    def get_chunks(self):
        chunks = []
        if self.docsearch:
            for doc_id, doc in self.docsearch.docstore._dict.items():
                chunk_data = {
                    "doc_id": doc_id,
                    "text": doc.page_content,
                    "metadata": doc.metadata,
                }
                chunks.append(chunk_data)
        return chunks

    def add_chunk(self, text, metadata=None):
        """Add a new chunk and save to storage."""
        metadata = metadata or {}
        doc = Document(text=text, extra_info=metadata).to_langchain_format()
        doc_id = self.docsearch.add_documents([doc])
        self._save_to_storage()
        return doc_id



    def delete_chunk(self, chunk_id):
        """Delete a chunk and save to storage."""
        self.delete_index([chunk_id])
        self._save_to_storage()
        return True
