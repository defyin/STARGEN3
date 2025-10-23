"""YAML-driven registry for reusable research instances."""
from __future__ import annotations

import os
import sys
from copy import deepcopy
import logging
import re
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

import yaml
from pydantic import BaseModel, Field, ValidationError, ConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.append(str(_PROJECT_ROOT))

from Instant.instance_base import ResearchInstance

_LOGGER = logging.getLogger(__name__)


def _resolve_instance_root() -> Path:
    """Locate the directory containing YAML instance definitions."""

    candidates = [
        Path(__file__).resolve().parents[3] / "configs" / "instances",
        Path(__file__).resolve().parents[3].parent / "configs" / "instances",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


_DEFAULT_INSTANCE_ROOT = _resolve_instance_root()
_ENV_PATTERN_START = "${"


def _slugify(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        return "instance"
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", stripped).strip("-").lower()
    return slug or "instance"


class PromptSpec(BaseModel):
    system: str
    post: Optional[str] = None
    sections: list[str] = Field(default_factory=list)
    ensure_clarification: Optional[bool] = None

    model_config = ConfigDict(extra="forbid")


class InstanceConfigSpec(BaseModel):
    runtime: Dict[str, Any] = Field(default_factory=dict)
    models: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    search: Dict[str, Any] = Field(default_factory=dict)
    rag: Dict[str, Any] = Field(default_factory=dict)
    tools: Dict[str, Any] = Field(default_factory=dict)
    pipeline: Dict[str, Any] = Field(default_factory=dict)
    final_report: Dict[str, Any] = Field(default_factory=dict)
    custom_outline: Dict[str, Any] = Field(default_factory=dict)
    prompts: Dict[str, Any] = Field(default_factory=dict)
    debug: Dict[str, Any] = Field(default_factory=dict)
    extra: Dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(extra="allow")


class InstanceSpec(BaseModel):
    id: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    extends: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    prompt: PromptSpec
    config: InstanceConfigSpec = Field(default_factory=InstanceConfigSpec)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    source_path: Optional[Path] = None

    model_config = ConfigDict(extra="allow")


class InstanceRegistry:
    """Loads and caches instance specifications from YAML files."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self._root = root or _DEFAULT_INSTANCE_ROOT
        self._raw_specs: Dict[str, Dict[str, Any]] = {}
        self._paths: Dict[str, Path] = {}
        self._spec_cache: Dict[str, InstanceSpec] = {}
        self._instance_cache: Dict[str, ResearchInstance] = {}
        self._load_raw_specs()

    def reload(self) -> None:
        """Clear caches and reload YAML files."""
        self._raw_specs.clear()
        self._paths.clear()
        self._spec_cache.clear()
        self._instance_cache.clear()
        self._load_raw_specs()

    def available(self) -> list[str]:
        """Return the list of available instance identifiers."""
        return sorted(self._raw_specs.keys())

    def get_spec(self, instance_id: str) -> InstanceSpec:
        """Return the resolved instance specification."""
        if instance_id in self._spec_cache:
            return self._spec_cache[instance_id]

        if instance_id not in self._raw_specs:
            raise KeyError(f"Instance '{instance_id}' not found in {self._root}")

        resolved_data = self._resolve_spec_data(instance_id, stack=[])
        resolved_data = _resolve_env_placeholders(resolved_data)
        resolved_data.setdefault("id", instance_id)
        resolved_data.setdefault("tags", [])
        resolved_data.setdefault("metadata", {})
        try:
            spec = InstanceSpec.model_validate({
                **resolved_data,
                "source_path": self._paths.get(instance_id),
            })
        except ValidationError as exc:  # pragma: no cover - runtime validation feedback
            raise RuntimeError(
                f"Invalid configuration for instance '{instance_id}'\n{exc}") from exc

        self._spec_cache[instance_id] = spec
        return spec

    def get(self, instance_id: str) -> ResearchInstance:
        """Return a fully constructed ResearchInstance."""
        if instance_id in self._instance_cache:
            return self._instance_cache[instance_id]

        spec = self.get_spec(instance_id)
        instance = _instance_from_spec(spec)
        self._instance_cache[instance_id] = instance
        return instance

    def _load_raw_specs(self) -> None:
        if not self._root.exists():
            return
        for path in sorted(self._root.glob("*.yml")) + sorted(self._root.glob("*.yaml")):
            with path.open("r", encoding="utf-8") as handle:
                data = yaml.safe_load(handle) or {}
            if not isinstance(data, dict):
                raise RuntimeError(f"YAML file {path} must define a mapping at the top level")
            declared_id = str(data.get("id") or path.stem)
            instance_id = declared_id
            if instance_id in self._raw_specs:
                base_candidate = _slugify(path.stem) or "instance"
                candidate = base_candidate
                suffix = 1
                while candidate in self._raw_specs:
                    suffix += 1
                    candidate = f"{base_candidate}-{suffix}"
                _LOGGER.warning(
                    "Duplicate instance id '%s' found in %s; using fallback id '%s'",
                    declared_id,
                    path,
                    candidate,
                )
                instance_id = candidate
                data["id"] = instance_id
            else:
                data.setdefault("id", instance_id)
            data.setdefault("tags", [])
            self._raw_specs[instance_id] = data
            self._paths[instance_id] = path

    def _resolve_spec_data(self, instance_id: str, stack: list[str]) -> Dict[str, Any]:
        if instance_id in stack:
            cycle = " -> ".join(stack + [instance_id])
            raise RuntimeError(f"Cyclic instance inheritance detected: {cycle}")

        raw = deepcopy(self._raw_specs[instance_id])
        parent_id = raw.pop("extends", None)
        if not parent_id:
            return raw

        if parent_id not in self._raw_specs:
            raise KeyError(
                f"Instance '{instance_id}' extends unknown base '{parent_id}'")

        parent_data = self._resolve_spec_data(parent_id, stack + [instance_id])
        merged = _deep_merge(parent_data, raw)
        merged.setdefault("id", raw.get("id", instance_id))
        return merged


def _resolve_env_placeholders(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _resolve_env_placeholders(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_env_placeholders(v) for v in value]
    if isinstance(value, str):
        if value.startswith("env:"):
            name, default = _split_env_expression(value[4:])
            resolved = os.getenv(name, default)
            if resolved is None:
                raise RuntimeError(f"Environment variable '{name}' is required")
            return resolved
        if _ENV_PATTERN_START in value:
            return _interpolate_braced_env(value)
        return value
    return value


def _split_env_expression(value: str) -> tuple[str, Optional[str]]:
    if ":" in value:
        name, default = value.split(":", 1)
        default = default if default != "" else None
        return name.strip(), default
    return value.strip(), None


def _interpolate_braced_env(text: str) -> str:
    result: list[str] = []
    idx = 0
    while idx < len(text):
        start = text.find("${", idx)
        if start == -1:
            result.append(text[idx:])
            break
        result.append(text[idx:start])
        end = text.find("}", start)
        if end == -1:
            raise RuntimeError(f"Unclosed environment placeholder in '{text}'")
        inner = text[start + 2 : end]
        name, default = _split_env_expression(inner)
        value = os.getenv(name, default)
        if value is None:
            raise RuntimeError(f"Environment variable '{name}' is required")
        result.append(value)
        idx = end + 1
    return "".join(result)


def _deep_merge(base: Mapping[str, Any], update: Mapping[str, Any]) -> Dict[str, Any]:
    result: Dict[str, Any] = dict(deepcopy(base))
    for key, value in update.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, Mapping):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _instance_from_spec(spec: InstanceSpec) -> ResearchInstance:
    overrides, metadata = _extract_overrides_and_metadata(spec)
    ensure = True if spec.prompt.ensure_clarification is None else spec.prompt.ensure_clarification
    return ResearchInstance(
        name=spec.id,
        system_instruction=spec.prompt.system,
        sections=spec.prompt.sections,
        config_overrides=overrides,
        post_instruction=spec.prompt.post,
        ensure_clarification=ensure,
        metadata=metadata,
    )


def _extract_overrides_and_metadata(spec: InstanceSpec) -> tuple[Dict[str, Any], Dict[str, Any]]:
    overrides: Dict[str, Any] = {}
    metadata: Dict[str, Any] = {}

    cfg = spec.config

    if cfg.runtime:
        overrides.update(cfg.runtime)

    if cfg.models:
        overrides.update(_extract_model_settings(cfg.models))

    if cfg.search:
        overrides.update(_extract_search_settings(cfg.search, metadata))

    if cfg.rag:
        overrides.update(_extract_rag_settings(cfg.rag))

    if cfg.tools:
        overrides.update(_extract_tool_settings(cfg.tools, metadata))

    if cfg.pipeline:
        overrides.update(_extract_pipeline_settings(cfg.pipeline))

    if cfg.final_report:
        overrides.update(_extract_final_report_settings(cfg.final_report))

    if cfg.custom_outline:
        overrides.update(_extract_custom_outline_settings(cfg.custom_outline))

    if cfg.prompts:
        overrides["prompt_overrides"] = cfg.prompts

    metadata.update({
        "id": spec.id,
        "display_name": spec.display_name,
        "description": spec.description,
        "tags": spec.tags,
        "source_path": str(spec.source_path) if spec.source_path else None,
        "debug": cfg.debug or {},
        "extra": cfg.extra or {},
        "metadata": spec.metadata or {},
    })

    # Clean out None values for neatness
    metadata = {k: v for k, v in metadata.items() if v not in (None, {}, [])}
    return overrides, metadata


def _extract_model_settings(models_block: Mapping[str, Any]) -> Dict[str, Any]:
    mapping = {
        "summarization": ("summarization_model", "summarization_model_max_tokens"),
        "research": ("research_model", "research_model_max_tokens"),
        "compression": ("compression_model", "compression_model_max_tokens"),
        "final_report": ("final_report_model", "final_report_model_max_tokens"),
    }
    overrides: Dict[str, Any] = {}
    for role, fields in mapping.items():
        model_info = models_block.get(role)
        if not isinstance(model_info, Mapping):
            continue
        model_field, token_field = fields
        if "model" in model_info and model_info["model"] is not None:
            overrides[model_field] = model_info["model"]
        if "max_tokens" in model_info and model_info["max_tokens"] is not None:
            overrides[token_field] = model_info["max_tokens"]
    return overrides


def _extract_search_settings(search_block: Mapping[str, Any], metadata: Dict[str, Any]) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    if "api" in search_block:
        overrides["search_api"] = search_block["api"]
    metadata_search: Dict[str, Any] = {}
    for key in ("timeouts", "retry", "content_limits"):
        if key in search_block:
            metadata_search[key] = search_block[key]
    if metadata_search:
        metadata["search"] = metadata_search
    return overrides


def _extract_rag_settings(rag_block: Mapping[str, Any]) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    if "enabled" in rag_block:
        overrides["rag_enabled"] = rag_block["enabled"]
    if "data_path" in rag_block:
        overrides["rag_data_path"] = rag_block["data_path"]
    if "embedding_provider" in rag_block:
        overrides["rag_embedding_provider"] = rag_block["embedding_provider"]
    if "embedding_model" in rag_block:
        overrides["rag_embedding_model"] = rag_block["embedding_model"]
    if "embedding_api_base" in rag_block:
        overrides["rag_embedding_api_base"] = rag_block["embedding_api_base"]
    if "embedding_dimensions" in rag_block:
        overrides["rag_embedding_dimensions"] = rag_block["embedding_dimensions"]
    if "active_collections" in rag_block:
        overrides["rag_active_collections"] = rag_block["active_collections"]
    if "retrieval" in rag_block and isinstance(rag_block["retrieval"], Mapping):
        overrides["rag_retrieval_config"] = rag_block["retrieval"]
    if "high_recall" in rag_block and isinstance(rag_block["high_recall"], Mapping):
        overrides["high_recall_config"] = rag_block["high_recall"]
    if "nodes" in rag_block and isinstance(rag_block["nodes"], Mapping):
        node_configs: Dict[str, Dict[str, Any]] = {}
        for node_name, node_value in rag_block["nodes"].items():
            if not isinstance(node_value, Mapping):
                continue
            node_dict: Dict[str, Any] = {}
            for key in ("enabled", "data_path", "top_k", "similarity_threshold", "include_metadata", "description"):
                if key in node_value:
                    node_dict[key] = node_value[key]
            collections = node_value.get("collections")
            if isinstance(collections, str):
                node_dict["collections"] = [collections]
            elif isinstance(collections, Iterable):
                node_dict["collections"] = [str(item) for item in collections]
            if node_dict:
                node_configs[node_name] = node_dict
        if node_configs:
            overrides["node_knowledge_bases"] = node_configs
    return overrides


def _extract_tool_settings(tools_block: Mapping[str, Any], metadata: Dict[str, Any]) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    if "forward_semantic" in tools_block:
        forward = tools_block["forward_semantic"]
        if isinstance(forward, Mapping):
            if "enabled" in forward:
                overrides["enable_forward_semantic_tool"] = forward["enabled"]
            if "base_url" in forward:
                overrides["forward_semantic_base_url"] = forward["base_url"]
            if "api_key" in forward:
                overrides["forward_semantic_api_key"] = forward["api_key"]
            if "rate_limit_seconds" in forward:
                overrides["forward_semantic_rate_limit_seconds"] = forward["rate_limit_seconds"]
            if "max_results" in forward:
                overrides["forward_semantic_max_results"] = forward["max_results"]
            if "fields" in forward:
                overrides["forward_semantic_fields"] = forward["fields"]
            if "recommendations_enabled" in forward:
                overrides["forward_semantic_recommendations_enabled"] = forward["recommendations_enabled"]
            if "recommendation_limit" in forward:
                overrides["forward_semantic_recommendation_limit"] = forward["recommendation_limit"]
            if "endpoint_path" in forward:
                overrides["forward_semantic_endpoint_path"] = forward["endpoint_path"]
            if "http_method" in forward:
                overrides["forward_semantic_http_method"] = forward["http_method"]
    if "semantic_scholar" in tools_block:
        scholar = tools_block["semantic_scholar"]
        if isinstance(scholar, Mapping):
            if "enabled" in scholar:
                overrides["enable_semantic_scholar_tool"] = scholar["enabled"]
            if "api_key" in scholar:
                overrides["semantic_scholar_api_key"] = scholar["api_key"]
            if "contact_email" in scholar:
                overrides["semantic_scholar_contact_email"] = scholar["contact_email"]
            if "max_results" in scholar:
                overrides["semantic_scholar_max_results"] = scholar["max_results"]
            if "max_results_cap" in scholar:
                overrides["semantic_scholar_max_results_cap"] = scholar["max_results_cap"]
            if "rate_limit_seconds" in scholar:
                overrides["semantic_scholar_rate_limit_seconds"] = scholar["rate_limit_seconds"]
            if "fields" in scholar:
                overrides["semantic_scholar_fields"] = scholar["fields"]
    if "pubmed" in tools_block:
        pubmed = tools_block["pubmed"]
        if isinstance(pubmed, Mapping):
            if "enabled" in pubmed:
                overrides["enable_pubmed_tool"] = pubmed["enabled"]
            if "api_key" in pubmed:
                overrides["pubmed_api_key"] = pubmed["api_key"]
            if "email" in pubmed:
                overrides["pubmed_email"] = pubmed["email"]
            if "max_results" in pubmed:
                overrides["pubmed_max_results"] = pubmed["max_results"]
            if "max_results_cap" in pubmed:
                overrides["pubmed_max_results_cap"] = pubmed["max_results_cap"]
            if "rate_limit_seconds" in pubmed:
                overrides["pubmed_rate_limit_seconds"] = pubmed["rate_limit_seconds"]
    if "arxiv" in tools_block:
        arxiv = tools_block["arxiv"]
        if isinstance(arxiv, Mapping):
            if "enabled" in arxiv:
                overrides["enable_arxiv_tool"] = arxiv["enabled"]
            if "max_results" in arxiv:
                overrides["arxiv_max_results"] = arxiv["max_results"]
            if "max_results_cap" in arxiv:
                overrides["arxiv_max_results_cap"] = arxiv["max_results_cap"]
            if "rate_limit_seconds" in arxiv:
                overrides["arxiv_rate_limit_seconds"] = arxiv["rate_limit_seconds"]
            if "category_filter" in arxiv:
                overrides["arxiv_category_filter"] = arxiv["category_filter"]
    if "mcp" in tools_block:
        mcp_block = tools_block["mcp"]
        if isinstance(mcp_block, Mapping):
            overrides["mcp_config"] = {
                k: v
                for k, v in mcp_block.items()
                if k in {"url", "tools", "auth_required"}
            }
            if "prompt" in mcp_block:
                overrides["mcp_prompt"] = mcp_block["prompt"]
    return overrides


def _extract_pipeline_settings(pipeline_block: Mapping[str, Any]) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    for key in (
        "enable_academic_researcher",
        "academic_max_queries",
        "academic_batch_size",
        "academic_pipeline_max_runs",
    ):
        if key in pipeline_block:
            overrides[key] = pipeline_block[key]
    return overrides


def _extract_final_report_settings(final_block: Mapping[str, Any]) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    if "mode" in final_block:
        overrides["final_report_mode"] = final_block["mode"]
    sections = final_block.get("sections")
    if isinstance(sections, list):
        overrides["final_report_sections"] = sections
    return overrides


def _extract_custom_outline_settings(custom_block: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(custom_block, Mapping):
        return {}
    return {"custom_outline": dict(custom_block)}


_registry = InstanceRegistry()


def list_instances() -> list[str]:
    """List all available instance identifiers."""
    return _registry.available()


def load_instance(instance_id: str) -> ResearchInstance:
    """Return a ResearchInstance built from YAML configuration."""
    return _registry.get(instance_id)


__all__ = [
    "InstanceRegistry",
    "InstanceSpec",
    "list_instances",
    "load_instance",
]
