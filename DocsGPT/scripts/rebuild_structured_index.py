#!/usr/bin/env python3
"""Rebuild FAISS indexes using the new structured chunking strategy."""

import argparse
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path

from bson.objectid import ObjectId

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from application.parser.chunking import Chunker
from application.parser.embedding_pipeline import embed_and_store_documents
from application.parser.file.bulk import SimpleDirectoryReader
from application.parser.schema.base import Document
from application.storage.storage_creator import StorageCreator
from application.core.mongo_db import MongoDB
from application.core.settings import settings
from application.vectorstore.faiss import get_vectorstore
from application.utils import count_tokens_docs

logging.basicConfig(level=logging.INFO)


def rebuild_index(source_id: str) -> bool:
    client = MongoDB.get_client()
    db = client[settings.MONGO_DB_NAME]
    sources_collection = db["sources"]

    doc = sources_collection.find_one({"_id": ObjectId(source_id)})
    if not doc:
        logging.error("Source %s not found", source_id)
        return False

    storage = StorageCreator.get_storage()
    file_path = doc.get("file_path")
    if not file_path:
        logging.error("Source %s has no file_path", source_id)
        return False

    with tempfile.TemporaryDirectory() as temp_dir:
        local_dir = Path(temp_dir)
        if storage.is_directory(file_path):
            for rel_path in storage.list_files(file_path):
                if storage.is_directory(rel_path):
                    continue
                local_path = local_dir / Path(rel_path).name
                with open(local_path, "wb") as handle:
                    handle.write(storage.get_file(rel_path).read())
        else:
            local_path = local_dir / Path(file_path).name
            with open(local_path, "wb") as handle:
                handle.write(storage.get_file(file_path).read())

        reader = SimpleDirectoryReader(input_dir=str(local_dir))
        raw_docs = reader.load_data()

        chunker = Chunker(
            chunking_strategy="structured_chunk",
            max_tokens=int(os.getenv("CLASSIC_MAX_TOKENS", "1250")),
            min_tokens=150,
            duplicate_headers=False,
            structured_chunk_size=int(os.getenv("STRUCTURED_CHUNK_SIZE", "600")),
            structured_chunk_overlap=int(os.getenv("STRUCTURED_CHUNK_OVERLAP", "120")),
        )
        chunked_docs = chunker.chunk(raw_docs)
        docs = [Document.to_langchain_format(raw_doc) for raw_doc in chunked_docs]
        tokens = count_tokens_docs(docs)

        vector_dir = Path(temp_dir) / "vector_store"
        vector_dir.mkdir(parents=True, exist_ok=True)

        class _TaskStub:
            def update_state(self, *args, **kwargs):
                return None

        embed_and_store_documents(docs, str(vector_dir), ObjectId(source_id), _TaskStub())

        storage_path = get_vectorstore(source_id)
        with open(vector_dir / "index.faiss", "rb") as faiss_handle:
            storage.save_file(faiss_handle, f"{storage_path}/index.faiss")
        with open(vector_dir / "index.pkl", "rb") as pkl_handle:
            storage.save_file(pkl_handle, f"{storage_path}/index.pkl")

    sources_collection.update_one(
        {"_id": ObjectId(source_id)}, {"$set": {"tokens": tokens, "chunk_version": 2}}
    )
    logging.info("Rebuilt index for %s", source_id)
    return True


def main():
    parser = argparse.ArgumentParser(description="Rebuild indexes with structured chunking.")
    parser.add_argument("source_ids", nargs="*", help="Specific source IDs to rebuild")
    parser.add_argument("--all", action="store_true", help="Rebuild all sources")
    args = parser.parse_args()

    client = MongoDB.get_client()
    db = client[settings.MONGO_DB_NAME]
    sources_collection = db["sources"]

    if args.all:
        ids = [str(doc["_id"]) for doc in sources_collection.find({}, {"_id": 1})]
    else:
        ids = args.source_ids

    if not ids:
        logging.error("No sources specified")
        return

    for source_id in ids:
        rebuild_index(source_id)


if __name__ == "__main__":
    main()
