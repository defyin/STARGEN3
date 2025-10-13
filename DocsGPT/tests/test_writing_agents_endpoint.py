from collections import defaultdict
from pathlib import Path
import importlib

import pytest


def _write_instance(path: Path, instance_id: str) -> None:
    path.write_text(
        f"""
id: {instance_id}
display_name: {instance_id.title()}
description: auto-generated instance for tests
prompt:
  system: ""
  sections: []
config:
  rag:
    enabled: false
""".strip(),
        encoding="utf-8",
    )


def test_writing_agents_endpoint_serves_dynamic_instances(monkeypatch, tmp_path):
    instances_root = tmp_path / "instances"
    instances_root.mkdir()

    _write_instance(instances_root / "alpha.yaml", "alpha_agent")
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")

    monkeypatch.setattr(
        "application.security.user_service.ensure_user_indexes",
        lambda: None,
        raising=False,
    )
    monkeypatch.setattr(
        "application.security.user_service.ensure_default_admin",
        lambda: None,
        raising=False,
    )

    class DummyMongoCollection:
        def __init__(self):
            self._docs: dict = {}

        def create_index(self, *_args, **_kwargs):
            return None

        def update_one(self, flt, update, upsert=False):
            doc_id = flt.get("_id") if isinstance(flt, dict) else None
            if doc_id is None:
                return None
            current = self._docs.get(doc_id, {})
            if "$set" in update:
                current.update(update["$set"])
            else:
                current.update(update)
            self._docs[doc_id] = current
            return None

        def find_one(self, flt=None):
            if not flt:
                return next(iter(self._docs.values()), None)
            doc_id = flt.get("_id") if isinstance(flt, dict) else None
            if doc_id is None:
                return None
            return self._docs.get(doc_id)

        def insert_one(self, doc):
            doc_id = doc.get("_id")
            if doc_id is not None:
                self._docs[doc_id] = dict(doc)

        def find(self, *_args, **_kwargs):
            return list(self._docs.values())

    class DummyMongoDatabase(defaultdict):
        def __init__(self):
            super().__init__(DummyMongoCollection)

    class DummyMongoClient(defaultdict):
        def __init__(self):
            super().__init__(DummyMongoDatabase)

    dummy_client = DummyMongoClient()

    monkeypatch.setattr(
        "application.core.mongo_db.MongoDB.get_client",
        lambda: dummy_client,
        raising=False,
    )

    class PatchedConfigService:
        def __init__(self):
            self.collection = dummy_client["docsgpt"]["writing_configs"]

        def get_global_config(self):
            document = self.collection.find_one({"_id": "global"})
            return document.get("config", {}) if document else {}

        def upsert_global_config(self, payload):
            self.collection.update_one(
                {"_id": "global"},
                {"$set": {"config": payload or {}}},
                upsert=True,
            )
            return payload or {}

    monkeypatch.setattr(
        "application.writing.service.WritingConfigService",
        PatchedConfigService,
        raising=False,
    )

    deep_research = importlib.import_module("application.writing.deep_research")
    monkeypatch.setattr(deep_research, "_INSTANCE_ROOT", instances_root)
    monkeypatch.setattr(deep_research, "_DEFAULT_DOTENV", env_file)
    monkeypatch.setattr(deep_research, "load_environment", lambda *_a, **_kw: None)
    deep_research._reset_registry_cache()

    app_module = importlib.import_module("application.app")
    monkeypatch.setattr(app_module.settings, "AUTH_TYPE", "none", raising=False)

    writing_routes = importlib.import_module("application.api.writing.routes")

    class DummyConfigService:
        def __init__(self):
            self._config: dict = {}

        def get_global_config(self):
            return dict(self._config)

        def upsert_global_config(self, payload):
            self._config.update(payload or {})
            return dict(self._config)

    from application.writing.service import WritingService

    monkeypatch.setattr(
        writing_routes,
        "writing_service",
        WritingService(config_service=DummyConfigService()),
    )

    monkeypatch.setattr(
        writing_routes,
        "_require_user",
        lambda: ({"sub": "tester"}, None),
    )

    with app_module.app.test_client() as client:
        response = client.get("/api/writing/agents")
        assert response.status_code == 200
        assert response.headers.get("Access-Control-Allow-Origin") == "*"

        payload = response.get_json()
        agent_ids = {item["id"] for item in payload}
        assert agent_ids == {"alpha_agent"}

        _write_instance(instances_root / "beta.yaml", "beta_agent")

        refreshed = client.get("/api/writing/agents")
        assert refreshed.status_code == 200
        refreshed_payload = refreshed.get_json()
        refreshed_ids = {item["id"] for item in refreshed_payload}
        assert refreshed_ids == {"alpha_agent", "beta_agent"}

    deep_research._reset_registry_cache()
