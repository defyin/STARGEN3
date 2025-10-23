"""Operations APIs for runtime configuration and instance management."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import dotenv
from flask import Blueprint, jsonify, request

from application.core.logging_buffer import get_logs
from application.core.settings import settings
from application.writing.deep_research import _reset_registry_cache
from open_deep_research.instances import InstanceRegistry

ops_blueprint = Blueprint("ops", __name__, url_prefix="/api/ops")

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
ENV_FILE = Path(os.getenv("DOCSGPT_ENV_FILE", _PROJECT_ROOT / ".env"))
INSTANCE_ROOT = (
    _PROJECT_ROOT / "langchain_deep_research" / "configs" / "instances"
)


def _ensure_admin():
    if settings.AUTH_TYPE != "user_login":
        return None
    decoded = getattr(request, "decoded_token", None)
    if not decoded or decoded.get("role") != "admin":
        return jsonify({"success": False, "message": "Forbidden"}), 403
    return None


def _read_env_entries() -> List[Dict[str, str]]:
    if not ENV_FILE.exists():
        return []
    entries: List[Dict[str, str]] = []
    try:
        with ENV_FILE.open("r", encoding="utf-8") as handle:
            for line in handle.readlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                entries.append({"key": key.strip(), "value": value.strip()})
    except OSError:
        return []
    return entries


def _write_env_update(
    updates: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    if not ENV_FILE.exists():
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        ENV_FILE.touch()

    for item in updates:
        key = item.get("key")
        if not key:
            continue
        remove = bool(item.get("remove", False))
        value = item.get("value", "")
        if remove:
            dotenv.unset_key(str(ENV_FILE), key)
            os.environ.pop(key, None)
            if hasattr(settings, key):
                setattr(settings, key, None)
            continue

        dotenv.set_key(str(ENV_FILE), key, "" if value is None else str(value))
        os.environ[key] = "" if value is None else str(value)
        if hasattr(settings, key):
            setattr(settings, key, os.environ[key])

    dotenv.load_dotenv(ENV_FILE, override=True)
    return _read_env_entries()


def _resolve_instance_path(filename: str) -> Path:
    base = INSTANCE_ROOT.resolve()
    candidate = (INSTANCE_ROOT / filename).resolve()
    if not str(candidate).startswith(str(base)):
        raise ValueError("Invalid instance path")
    return candidate


def _list_instances() -> List[Dict[str, Any]]:
    registry = InstanceRegistry(root=INSTANCE_ROOT)
    results: List[Dict[str, Any]] = []
    for instance_id in registry.available():
        try:
            spec = registry.get_spec(instance_id)
        except Exception:
            continue
        file_name = spec.source_path.name if spec.source_path else None
        results.append(
            {
                "id": spec.id,
                "display_name": spec.display_name or spec.id,
                "description": spec.description or "",
                "tags": spec.tags,
                "metadata": spec.metadata or {},
                "filename": file_name,
            }
        )
    return results


@ops_blueprint.route("/env", methods=["GET"])
def get_env_entries():
    if (resp := _ensure_admin()) is not None:
        return resp
    entries = _read_env_entries()
    return jsonify({"success": True, "entries": entries})


@ops_blueprint.route("/env", methods=["PUT", "PATCH"])
def update_env_entries():
    if (resp := _ensure_admin()) is not None:
        return resp
    payload = request.get_json(silent=True) or {}
    updates = payload.get("entries", [])
    if not isinstance(updates, list):
        return (
            jsonify({"success": False, "message": "entries must be a list"}),
            400,
        )
    updated_entries = _write_env_update(updates)
    return jsonify({"success": True, "entries": updated_entries})


@ops_blueprint.route("/instances", methods=["GET"])
def list_instances():
    if (resp := _ensure_admin()) is not None:
        return resp
    instances = _list_instances()
    return jsonify({"success": True, "instances": instances})


@ops_blueprint.route("/instances", methods=["POST"])
def create_instance():
    if (resp := _ensure_admin()) is not None:
        return resp
    payload = request.get_json(silent=True) or {}
    filename = payload.get("filename")
    content = payload.get("content", "")
    if not filename or not isinstance(filename, str):
        return (
            jsonify({"success": False, "message": "filename is required"}),
            400,
        )
    if not filename.endswith((".yaml", ".yml")):
        return (
            jsonify(
                {
                    "success": False,
                    "message": "filename must end with .yaml or .yml",
                }
            ),
            400,
        )
    target = _resolve_instance_path(filename)
    if target.exists():
        return (
            jsonify({"success": False, "message": "Instance file already exists"}),
            409,
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content or "", encoding="utf-8")
    _reset_registry_cache()
    instances = _list_instances()
    return jsonify({"success": True, "instances": instances}), 201


@ops_blueprint.route("/instances/<path:filename>", methods=["GET"])
def read_instance(filename: str):
    if (resp := _ensure_admin()) is not None:
        return resp
    try:
        target = _resolve_instance_path(filename)
    except ValueError:
        return jsonify({"success": False, "message": "Invalid filename"}), 400
    if not target.exists():
        return jsonify({"success": False, "message": "Instance not found"}), 404
    content = target.read_text(encoding="utf-8")
    return jsonify(
        {
            "success": True,
            "filename": filename,
            "content": content,
        }
    )


@ops_blueprint.route("/instances/<path:filename>", methods=["PUT"])
def update_instance(filename: str):
    if (resp := _ensure_admin()) is not None:
        return resp
    payload = request.get_json(silent=True) or {}
    content = payload.get("content", "")
    try:
        target = _resolve_instance_path(filename)
    except ValueError:
        return jsonify({"success": False, "message": "Invalid filename"}), 400
    if not target.exists():
        return jsonify({"success": False, "message": "Instance not found"}), 404
    target.write_text(content or "", encoding="utf-8")
    _reset_registry_cache()
    instances = _list_instances()
    return jsonify({"success": True, "instances": instances})


@ops_blueprint.route("/instances/<path:filename>", methods=["DELETE"])
def delete_instance(filename: str):
    if (resp := _ensure_admin()) is not None:
        return resp
    try:
        target = _resolve_instance_path(filename)
    except ValueError:
        return jsonify({"success": False, "message": "Invalid filename"}), 400
    if not target.exists():
        return jsonify({"success": False, "message": "Instance not found"}), 404
    target.unlink()
    _reset_registry_cache()
    instances = _list_instances()
    return jsonify({"success": True, "instances": instances})


@ops_blueprint.route("/restart", methods=["POST"])
def restart_server():
    if (resp := _ensure_admin()) is not None:
        return resp

    delay = request.get_json(silent=True) or {}
    wait_seconds = delay.get("delay", 1)

    def _shutdown():
        time.sleep(max(0.5, float(wait_seconds)))
        os._exit(0)

    threading.Thread(target=_shutdown, daemon=True).start()
    return (
        jsonify({"success": True, "message": "Restart signal sent"}),
        202,
    )


@ops_blueprint.route("/logs", methods=["GET"])
def get_runtime_logs():
    if (resp := _ensure_admin()) is not None:
        return resp
    raw_limit = request.args.get("limit", "200")
    try:
        limit = int(raw_limit)
    except (TypeError, ValueError):
        limit = 200
    limit = max(1, min(limit, 1000))
    logs = get_logs(limit)
    return jsonify({"success": True, "logs": logs})
