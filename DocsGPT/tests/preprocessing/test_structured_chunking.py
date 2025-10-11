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

from application.parser.chunking import Chunker
from application.parser.schema.base import Document


def _build_chunker(**kwargs) -> Chunker:
    params = {
        "chunking_strategy": "structured_chunk",
        "max_tokens": 400,
        "min_tokens": 10,
        "duplicate_headers": False,
        "structured_chunk_size": kwargs.pop("structured_chunk_size", 80),
        "structured_chunk_overlap": kwargs.pop("structured_chunk_overlap", 20),
    }
    params.update(kwargs)
    return Chunker(**params)


def test_chunk_metadata_contains_section_context():
    text = (
        "第一章 总则\n第一条 目的\n本规范适用于测试。\n"
        "\n"
        "第二章 范围\n第二条 适用范围\n覆盖所有模拟条款。"
    )
    doc = Document(text=text, doc_id="reg-1001", extra_info={"source": "law"})
    chunker = _build_chunker()

    chunks = chunker.chunk([doc])

    assert chunks, "Structured chunking should yield results"
    for chunk in chunks:
        meta = chunk.extra_info
        assert meta.get("chunk_id"), "chunk_id metadata is required"
        assert meta.get("section_index") is not None
        assert meta.get("section_window") is not None
        assert isinstance(meta.get("section_source"), str) and meta["section_source"].strip()
        if meta.get("section_heading"):
            assert meta["section_heading"].startswith("第"), "Heading should capture clause label"
        assert meta.get("token_count", 0) > 0


def test_structured_chunks_obey_overlap():
    body = " ".join(["法规测试段落" for _ in range(160)])
    text = "第一章 滑窗\n" + body
    chunker = _build_chunker(structured_chunk_size=60, structured_chunk_overlap=18)

    chunks = chunker.chunk([Document(text=text, doc_id="overlap")])

    assert len(chunks) > 1, "Expected sliding windows for long text"
    for chunk in chunks:
        assert chunk.extra_info["token_count"] <= 60

    overlap = chunker.structured_chunk_overlap
    encoding = chunker.encoding
    same_section_pairs = [
        (chunks[i], chunks[i + 1])
        for i in range(len(chunks) - 1)
        if chunks[i].extra_info.get("section_index") == chunks[i + 1].extra_info.get("section_index")
    ]

    assert same_section_pairs, "Need at least one pair in the same section to verify overlap"
    confirmed_overlap = False
    for first, second in same_section_pairs:
        first_tokens = encoding.encode(first.text)
        if len(first_tokens) < overlap:
            continue
        overlap_text = encoding.decode(first_tokens[-overlap:]).strip()
        if not overlap_text:
            continue
        assert overlap_text in second.text
        confirmed_overlap = True

    assert confirmed_overlap, "At least one pair should confirm overlap substring"


def test_semantic_adjustment_merges_short_tail():
    words = ["compliance" for _ in range(55)]
    text = "Article 1 Scope.\n" + " ".join(words)
    chunker = _build_chunker(
        structured_chunk_size=40,
        structured_chunk_overlap=10,
        enable_semantic_adjustment=True,
        semantic_min_chunk_tokens=30,
        semantic_max_chunk_tokens=120,
    )

    chunks = chunker.chunk([Document(text=text, doc_id="merge")])

    assert len(chunks) == 1, "Short trailing chunk should merge with previous one"
    meta = chunks[0].extra_info
    assert meta.get("semantic_adjusted") is True
    assert meta.get("merged_from"), "Merged chunk should record original IDs"


def test_semantic_adjustment_splits_lengthy_block():
    sentences = [f"Clause {idx} ensures safety." for idx in range(1, 22)]
    text = "Article 2 Details.\n" + " ".join(sentences)
    chunker = _build_chunker(
        structured_chunk_size=180,
        structured_chunk_overlap=40,
        enable_semantic_adjustment=True,
        semantic_min_chunk_tokens=30,
        semantic_max_chunk_tokens=70,
    )

    chunks = chunker.chunk([Document(text=text, doc_id="split")])

    assert len(chunks) > 1, "Long chunk without prior splits should be segmented semantically"
    for chunk in chunks:
        meta = chunk.extra_info
        assert meta.get("semantic_adjusted") is True
        assert meta.get("split_from"), "Split chunks should track their parent chunk"
        assert meta.get("token_count") <= 70


if __name__ == "__main__":
    pytest.main([__file__])
