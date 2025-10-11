"""Application package bootstrap utilities."""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_deep_research_on_path() -> None:
    """Expose the langchain_deep_research sources as a local package."""

    repo_root = Path(__file__).resolve().parents[1]
    lookup_roots = [
        repo_root / "langchain_deep_research",
        repo_root.parent / "langchain_deep_research",
    ]

    for root in lookup_roots:
        for candidate in (root, root / "src"):
            if candidate.exists():
                candidate_str = str(candidate)
                if candidate_str not in sys.path:
                    sys.path.insert(0, candidate_str)


_ensure_deep_research_on_path()

__all__ = ["_ensure_deep_research_on_path"]
