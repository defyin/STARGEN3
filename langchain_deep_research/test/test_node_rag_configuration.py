import os
import sys
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PACKAGE_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from open_deep_research.configuration import Configuration
from open_deep_research.instances import InstanceRegistry
from open_deep_research.rag_service import build_node_knowledge_block
from open_deep_research.utils import get_all_tools


INSTANCE_ID = "gemini_forward_rag_complete"

os.environ.setdefault("FORWARD_SEMANTIC_API_KEY", "test-key")
os.environ.setdefault("FORWARD_SEMANTIC_API_BASE", "https://example.com/api")


def _load_instance_and_config():
    registry = InstanceRegistry()
    instance = registry.get(INSTANCE_ID)
    runnable_config = instance.build_config()
    config = Configuration.from_runnable_config(runnable_config)
    return instance, runnable_config, config


def test_node_rag_toggles_from_yaml():
    _, _, config = _load_instance_and_config()

    assert config.node_rag_enabled("clarify_with_user") is False
    assert config.node_rag_enabled("write_research_brief") is True
    assert config.node_rag_enabled("supervisor") is True
    assert config.node_rag_enabled("researcher") is True
    assert config.node_rag_enabled("final_report_generation") is True

    write_brief_cfg = config.for_node("write_research_brief")
    assert write_brief_cfg.rag_active_collections == ["知识库最终版，已检查.txt"]
    assert write_brief_cfg.rag_retrieval_config.default_top_k == 3
    assert write_brief_cfg.rag_retrieval_config.similarity_threshold == 0.45

    clarify_cfg = config.for_node("clarify_with_user")
    assert clarify_cfg.rag_enabled is False


@pytest.mark.asyncio
async def test_get_all_tools_respects_node_disable():
    instance, runnable_config, _ = _load_instance_and_config()
    # researcher retains vector search tools
    researcher_tools = await get_all_tools(runnable_config, node_name="researcher")
    tool_names = {getattr(tool, "name", None) for tool in researcher_tools}
    assert "vector_search" in tool_names

    # clarification node should not expose RAG tools
    clarify_tools = await get_all_tools(runnable_config, node_name="clarify_with_user")
    clarify_names = {getattr(tool, "name", None) for tool in clarify_tools}
    assert "vector_search" not in clarify_names


@pytest.mark.asyncio
async def test_build_node_knowledge_block_uses_local_documents(monkeypatch):
    from open_deep_research import rag_service as rag_service_module

    class _StubClassicRAG:
        def __init__(self, params, *_args, **_kwargs):
            docs = params.get("active_docs") or []
            self.collection = docs[0] if docs else "default"

        def search(self, _query):
            if self.collection == "test_collection":
                return [
                    {
                        "text": "本地知识块内容",
                        "similarity": 0.88,
                        "source": "test_collection/file.txt",
                    }
                ]
            return []

    monkeypatch.setattr(rag_service_module, "ClassicRAG", _StubClassicRAG)

    _, runnable_config, config = _load_instance_and_config()
    data_root = Path(__file__).resolve().parents[2] / "langchain_deep_research" / "data"

    custom_config = Configuration(
        rag_enabled=True,
        rag_data_path=str(data_root),
        rag_active_collections=["test_collection"],
        node_knowledge_bases={
            "write_research_brief": {
                "enabled": True,
                "collections": ["test_collection"],
                "top_k": 2,
            }
        },
    )

    snippet = await build_node_knowledge_block(
        custom_config,
        "write_research_brief",
        "人工智能 历史 发展",
    )

    assert snippet is not None
    assert "test_collection" in snippet
    assert "本地知识块内容" in snippet
    assert "节点 write_research_brief 的知识库参考" in snippet
