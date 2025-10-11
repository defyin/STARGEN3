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


def _make_chunker(size=120, overlap=20):
    return Chunker(
        chunking_strategy="structured_chunk",
        max_tokens=400,
        min_tokens=10,
        duplicate_headers=False,
        structured_chunk_size=size,
        structured_chunk_overlap=overlap,
    )


def test_structured_chunker_detects_headings():
    text = (
        "第一章 总则\n第一条 目的\n本标准用于测试。\n"
        "\n"
        "第二章 范围\n第二条 适用范围\n适用于所有医疗器械。"
    )
    doc = Document(text=text, doc_id="docA", extra_info={"source": "test"})
    chunker = _make_chunker()

    chunks = chunker.chunk([doc])

    assert len(chunks) >= 2, "Expected at least two structural chunks"
    assert all(chunk.extra_info.get("structured") for chunk in chunks)
    assert chunks[0].doc_id.startswith("docA-sec0"), "doc_id should contain section index"
    assert all("chunk_id" in chunk.extra_info for chunk in chunks)


def test_structured_chunker_sliding_window_for_long_section():
    long_section = "第一章 长度测试\n" + "这是测试句子。" * 120
    doc = Document(text=long_section, doc_id="docB")
    chunker = _make_chunker(size=60, overlap=15)

    chunks = chunker.chunk([doc])

    assert len(chunks) > 1, "Long section should be split into multiple windows"
    windows = [chunk.extra_info.get("section_window") for chunk in chunks]
    assert windows == sorted(windows), "Windows should be ordered incrementally"
    assert any(chunk.extra_info.get("section_window", 0) > 0 for chunk in chunks)


def test_structured_chunker_handles_plain_text():
    text = "这一段没有标题，但仍然需要被切分。" * 30
    doc = Document(text=text, doc_id="docC")
    chunker = _make_chunker(size=80, overlap=10)

    chunks = chunker.chunk([doc])

    assert len(chunks) > 0
    assert all("token_count" in chunk.extra_info for chunk in chunks)
