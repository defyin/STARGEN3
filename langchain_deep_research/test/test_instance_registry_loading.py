import sys
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from open_deep_research.instances import InstanceRegistry
from application.writing import deep_research

os.environ.setdefault("FORWARD_SEMANTIC_API_KEY", "test-key")
os.environ.setdefault("FORWARD_SEMANTIC_API_BASE", "https://example.com/api")


def test_instance_registry_discovers_yaml_instances():
    root = Path(__file__).resolve().parents[1] / "configs" / "instances"
    registry = InstanceRegistry(root=root)

    available = set(registry.available())
    expected = {
        "gemini_forward_rag_complete",
        "gemini_forward_rag_brief",
        "gemini_forward_rag_analysis",
        "gemini_forward_rag_execution",
    }
    assert expected.issubset(available)

    spec = registry.get_spec("gemini_forward_rag_complete")
    assert spec.display_name == "完整研究框架（Gemini Forward RAG）"
    assert spec.config.rag["active_collections"] == [
        "知识库最终版，已检查.txt",
        "指导原则未废止.txt",
        "test_txt.txt",
    ]


def test_list_agents_matches_registry(monkeypatch):
    calls = {}

    def fake_load_env(path, override=True):
        calls["path"] = path
        calls["override"] = override

    monkeypatch.setattr(deep_research, "load_environment", fake_load_env)

    agents = deep_research.list_agents()
    assert agents, "list_agents should return at least one agent"

    agent_ids = {agent.id for agent in agents}
    assert "gemini_forward_rag_complete" in agent_ids
    assert calls["override"] is True


def _write_minimal_instance(path: Path, instance_id: str, name: str) -> None:
    content = f"""
id: {instance_id}
display_name: {name}
description: test instance {instance_id}
prompt:
  system: ""
  sections: []
config:
  rag:
    enabled: false
"""
    path.write_text(content.strip(), encoding="utf-8")


def test_list_agents_detects_new_yaml(tmp_path, monkeypatch):
    instances_root = tmp_path / "instances"
    instances_root.mkdir()

    _write_minimal_instance(instances_root / "alpha.yaml", "alpha_agent", "Alpha")

    fake_env = tmp_path / ".env"
    fake_env.write_text("", encoding="utf-8")

    captured_paths = []

    def fake_load_env(path, override=True):
        captured_paths.append((str(path), override))

    monkeypatch.setattr(deep_research, "_INSTANCE_ROOT", instances_root)
    monkeypatch.setattr(deep_research, "_DEFAULT_DOTENV", fake_env)
    monkeypatch.setattr(deep_research, "load_environment", fake_load_env)
    deep_research._reset_registry_cache()

    agents = deep_research.list_agents()
    assert {agent.id for agent in agents} == {"alpha_agent"}

    _write_minimal_instance(instances_root / "beta.yaml", "beta_agent", "Beta")

    agents_after = deep_research.list_agents()
    assert {agent.id for agent in agents_after} == {"alpha_agent", "beta_agent"}
    assert captured_paths  # environment loader invoked
