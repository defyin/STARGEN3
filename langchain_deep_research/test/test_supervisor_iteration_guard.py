from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableConfig


@pytest.mark.asyncio
async def test_supervisor_tools_allows_single_iteration(monkeypatch):
    from open_deep_research import deep_researcher

    class DummyResearcher:
        async def ainvoke(self, state, config):
            return {
                "compressed_research": "summary",
                "raw_notes": ["raw note"],
                "notes": ["structured note"],
            }

    class DummyTool:
        name = "ConductResearch"

        async def ainvoke(self, args, config):
            return "raw observation"

    async def fake_get_all_tools(config, node_name=None):
        return [DummyTool()]

    def fake_get_notes_from_tool_calls(messages):
        return ["note entry" for _ in messages]

    monkeypatch.setattr(deep_researcher, "researcher_subgraph", DummyResearcher())
    monkeypatch.setattr(deep_researcher, "get_all_tools", fake_get_all_tools)
    monkeypatch.setattr(
        deep_researcher, "get_notes_from_tool_calls", fake_get_notes_from_tool_calls
    )

    tool_call = {"name": "ConductResearch", "args": {"research_topic": "topic"}, "id": "1"}
    ai_message = SimpleNamespace(tool_calls=[tool_call])

    state = {
        "supervisor_messages": [ai_message],
        "research_iterations": 1,
        "notes": [],
        "raw_notes": [],
        "research_brief": "",
    }

    config = RunnableConfig(
        configurable={
            "max_researcher_iterations": 1,
            "max_concurrent_research_units": 1,
            "min_research_notes_chars": 0,
            "min_note_entries": 5,
            "max_sparse_research_retries": 0,
            "search_api": "tavily",
        }
    )

    command = await deep_researcher.supervisor_tools(state, config)
    assert command.goto == "supervisor"
