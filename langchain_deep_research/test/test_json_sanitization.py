import sys
from pathlib import Path

TEST_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = TEST_ROOT.parent
for path in (REPO_ROOT, TEST_ROOT):
    resolved = str(path)
    if resolved not in sys.path:
        sys.path.insert(0, resolved)

from langchain_deep_research.src.open_deep_research.deep_researcher import (
    _normalize_json_text,
    _parse_json_response,
)


def test_normalize_json_text_strips_code_fences_and_prefix():
    raw = "```json\n{\"foo\": 1, \"bar\": true}\n```"
    assert _normalize_json_text(raw) == '{"foo": 1, "bar": true}'


def test_normalize_json_text_removes_leading_json_keyword():
    raw = "json   \n{\"need_clarification\": false}"
    assert _normalize_json_text(raw) == '{"need_clarification": false}'


def test_parse_json_response_handles_list_content():
    payload = _parse_json_response(
        [
            {"text": "```json"},
            {"text": "\n{\"question\": \"?\", \"need_clarification\": true}\n"},
            {"text": "```"},
        ]
    )
    assert payload["need_clarification"] is True
    assert payload["question"] == "?"
