import sys
from pathlib import Path

from langchain_core.documents import Document as LCDocument

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from application.retriever.classic_rag import _merge_and_select


def test_merge_and_select_combines_scores():
    dense_entry = {
        "title": "Doc1",
        "text": "内容A",
        "source": "collection",
        "metadata": {"chunk_id": "c1"},
        "chunk_id": "c1",
        "similarity": 0.6,
        "bm25": None,
        "hybrid_score": 0.6,
    }
    result_map = {"c1": dense_entry}

    bm25_doc = LCDocument(page_content="内容A", metadata={"chunk_id": "c1"})
    merged = _merge_and_select(result_map, [(bm25_doc, 5.0)], "collection", 5)

    assert merged[0]["bm25"] == 1.0
    assert merged[0]["hybrid_score"] == 1.0


def test_merge_and_select_adds_new_entries():
    result_map = {}
    bm25_doc = LCDocument(page_content="内容B", metadata={"chunk_id": "c2"})
    merged = _merge_and_select(result_map, [(bm25_doc, 3.0)], "collection", 3)

    assert merged[0]["chunk_id"] == "c2"
    assert merged[0]["bm25"] == 1.0
    assert merged[0]["hybrid_score"] == 1.0
