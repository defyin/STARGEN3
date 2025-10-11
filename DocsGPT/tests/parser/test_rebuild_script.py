import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from application.parser.chunking import Chunker


def test_window_function_respects_overlap():
    chunker = Chunker(
        chunking_strategy="structured_chunk",
        structured_chunk_size=10,
        structured_chunk_overlap=4,
        min_tokens=1,
    )
    tokens = list(range(25))
    windows = list(chunker._window_tokens(tokens))

    assert windows[0] == list(range(10))
    assert windows[1][0] == 6  # 10 - overlap
    assert windows[-1][-1] == 24


def test_structure_split_counts_headings():
    text = "第一章 总则\n内容\n\n第二章 范围\n内容"
    chunker = Chunker(
        chunking_strategy="structured_chunk",
        structured_chunk_size=80,
        structured_chunk_overlap=10,
        min_tokens=1,
    )
    sections = chunker._split_by_structure(text)
    assert len(sections) == 2


def test_structure_split_counts_paragraphs():
    text = "段落一\n\n段落二"
    chunker = Chunker(
        chunking_strategy="structured_chunk",
        structured_chunk_size=80,
        structured_chunk_overlap=10,
        min_tokens=1,
    )
    sections = chunker._split_by_structure(text)
    assert len(sections) == 2
