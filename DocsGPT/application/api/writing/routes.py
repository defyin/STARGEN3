"""Writing API routes for the LangGraph-powered research workspace."""
from __future__ import annotations

import json
import logging
import threading
from queue import Empty, Queue
from typing import Any, Dict, Iterator, Optional

from flask import Blueprint, Response, jsonify, make_response, request
from flask_restx import Namespace, Resource, fields

from application.api import api
from application.api.answer.services.conversation_service import ConversationService
from application.core.settings import settings
from application.writing import WritingConfigService, WritingRunContext, WritingService
from application.writing.deep_research import run_session_sync as run_research_session_sync
from open_deep_research.session_runner import ClarificationMissingError, ResearchCancelledError

writing_blueprint = Blueprint("writing", __name__)
writing_ns = Namespace(
    "writing",
    description="LangGraph writing operations",
    path="/api/writing",
)
api.add_namespace(writing_ns)

config_service = WritingConfigService()
writing_service = WritingService(config_service=config_service)
conversation_service = ConversationService()

_STREAM_LOGGER = logging.getLogger(__name__)
_INSTANCE_LOGGER_NAME = "open_deep_research.instance"


def _require_user():
    decoded_token = getattr(request, "decoded_token", None)
    if not decoded_token:
        return None, make_response(jsonify({"success": False, "message": "Unauthorized"}), 401)
    return decoded_token, None


def _require_admin(decoded_token: Dict[str, Any]):
    if settings.AUTH_TYPE == "user_login" and decoded_token.get("role") != "admin":
        return make_response(jsonify({"success": False, "message": "Forbidden"}), 403)
    return None


config_model = writing_ns.model(
    "WritingConfig",
    {
        "graph_endpoint": fields.String(required=False, description="LangGraph endpoint URL"),
        "graph_id": fields.String(required=False, description="LangGraph graph identifier"),
        "api_key": fields.String(required=False, description="Credential for LangGraph"),
        "model": fields.String(required=False, description="Preferred model name"),
        "temperature": fields.Float(required=False, description="Generation temperature"),
        "system_prompt": fields.String(required=False, description="Default system prompt"),
        "metadata": fields.Raw(required=False, description="Additional configuration metadata"),
    },
)

agent_model = writing_ns.model(
    "WritingAgent",
    {
        "id": fields.String(required=True, description="Agent identifier"),
        "name": fields.String(required=True, description="Display name"),
        "description": fields.String(required=False, description="Short description"),
        "tags": fields.List(fields.String, description="Classification tags"),
        "metadata": fields.Raw(description="Additional metadata"),
    },
)

message_model = writing_ns.model(
    "WritingMessage",
    {
        "prompt": fields.String(required=True, description="User prompt"),
        "conversation_id": fields.String(required=False, description="Conversation identifier"),
        "agent_id": fields.String(required=False, description="Selected agent identifier"),
        "overrides": fields.Raw(required=False, description="Runtime overrides (config, clarifications, etc.)"),
    },
)


@writing_ns.route("/config")
class WritingConfigResource(Resource):
    """Manage writing configuration."""

    @writing_ns.doc(description="Get the effective writing configuration")
    def get(self):
        decoded_token, error_resp = _require_user()
        if error_resp:
            return error_resp

        config = config_service.get_global_config()
        return make_response(jsonify({"success": True, "config": config}), 200)

    @writing_ns.expect(config_model, validate=True)
    @writing_ns.doc(description="Update the global writing configuration")
    def put(self):
        decoded_token, error_resp = _require_user()
        if error_resp:
            return error_resp

        admin_error = _require_admin(decoded_token)
        if admin_error:
            return admin_error

        payload = request.get_json() or {}
        config = config_service.upsert_global_config(payload)
        return make_response(jsonify({"success": True, "config": config}), 200)


@writing_ns.route("/agents")
class WritingAgentsResource(Resource):
    """Expose available deep research agents."""

    @writing_ns.marshal_list_with(agent_model, code=200, description="List of available writing agents")
    def get(self):
        decoded_token, error_resp = _require_user()
        if error_resp:
            return error_resp

        agents = writing_service.list_agents()
        return agents


@writing_ns.route("/messages")
class WritingMessageResource(Resource):
    """Handle writing messages."""

    @writing_ns.expect(message_model, validate=True)
    @writing_ns.doc(description="Generate a writing response using the selected agent")
    def post(self):
        decoded_token, error_resp = _require_user()
        if error_resp:
            return error_resp

        payload = request.get_json() or {}
        prompt = payload.get("prompt")
        conversation_id = payload.get("conversation_id")
        agent_id = payload.get("agent_id")
        overrides = payload.get("overrides") or {}

        if not prompt:
            return make_response(
                jsonify({"success": False, "message": "prompt is required"}), 400
            )

        result = writing_service.generate(
            prompt=prompt,
            agent_id=agent_id,
            overrides=overrides,
        )

        # Persist conversation using the standard conversation service
        conversation_id = conversation_service.save_conversation(
            conversation_id=conversation_id,
            question=prompt,
            response=result.get("response", ""),
            thought=result.get("thought", ""),
            sources=result.get("sources", []),
            tool_calls=result.get("tool_calls", []),
            llm=None,
            gpt_model=result.get("config", {}).get("model", "writing"),
            decoded_token=decoded_token,
            agent_id=agent_id,
            attachment_ids=None,
            mode="writing",
        )

        conversation_summary = {
            "conversation_id": conversation_id,
            "response": result.get("response", ""),
            "thought": result.get("thought", ""),
            "sources": result.get("sources", []),
            "tool_calls": result.get("tool_calls", []),
            "mode": "writing",
            "agent_id": agent_id,
            "requiresClarification": result.get("requiresClarification", False),
            "clarification": result.get("clarification"),
            "metadata": result.get("metadata"),
        }

        return make_response(jsonify({"success": True, "data": conversation_summary}), 200)


@writing_ns.route("/stream")
class WritingStreamResource(Resource):
    """Stream writing responses with real-time log updates."""

    @writing_ns.expect(message_model, validate=True)
    @writing_ns.doc(description="Stream a writing response using the selected agent")
    def post(self):
        decoded_token, error_resp = _require_user()
        if error_resp:
            return error_resp

        payload = request.get_json() or {}
        prompt = payload.get("prompt")
        conversation_id = payload.get("conversation_id")
        agent_id = payload.get("agent_id")
        overrides = payload.get("overrides") or {}

        if not prompt:
            return make_response(
                jsonify({"success": False, "message": "prompt is required"}), 400
            )

        context = writing_service.prepare_run(agent_id, overrides)
        if not context.has_agent:
            return make_response(
                jsonify({"success": False, "message": "agent_id is required"}), 400
            )

        stream = _stream_writing_session(
            prompt=prompt,
            conversation_id=conversation_id,
            context=context,
            decoded_token=decoded_token,
        )

        return Response(stream, mimetype="text/event-stream")


class _QueueLogHandler(logging.Handler):
    """Logging handler that forwards log records to a queue."""

    def __init__(self, queue: Queue):
        super().__init__(level=logging.INFO)
        self.queue = queue
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record: logging.LogRecord) -> None:  # noqa: D401
        try:
            message = self.format(record)
        except Exception:  # pragma: no cover - defensive guard
            message = record.getMessage()
        try:
            self.queue.put({"message": message, "level": record.levelname})
        except Exception:  # pragma: no cover - defensive guard
            pass


def _stream_writing_session(
    *,
    prompt: str,
    conversation_id: Optional[str],
    context: WritingRunContext,
    decoded_token: Dict[str, Any],
) -> Iterator[str]:
    log_queue: Queue[Optional[Dict[str, str]]] = Queue()
    progress_logs: list[str] = []
    completion_event = threading.Event()
    cancel_event = threading.Event()
    outcome: Dict[str, Any] = {}

    instance_logger = logging.getLogger(_INSTANCE_LOGGER_NAME)
    handler = _QueueLogHandler(log_queue)
    instance_logger.addHandler(handler)

    def _run_session() -> None:
        try:
            outcome["result"] = run_research_session_sync(
                context.agent_id,  # type: ignore[arg-type]
                prompt,
                overrides=context.runtime_overrides,
                clarification_responses=context.clarification_responses,
                cancel_event=cancel_event,
            )
        except ClarificationMissingError as exc:
            outcome["clarification"] = exc
        except ResearchCancelledError:
            outcome["cancelled"] = True
        except Exception as exc:  # pragma: no cover - defensive guard
            outcome["error"] = exc
            _STREAM_LOGGER.exception("Writing stream execution failed", exc_info=exc)
        finally:
            completion_event.set()
            log_queue.put(None)

    worker = threading.Thread(target=_run_session, daemon=True)
    worker.start()

    try:
        initial_config_event = json.dumps({"type": "config", "config": context.merged_config})
        yield f"data: {initial_config_event}\n\n"

        while True:
            try:
                item = log_queue.get(timeout=0.1)
            except Empty:
                if completion_event.is_set():
                    break
                continue

            if item is None:
                break

            message = (item.get("message") or "").strip()
            if not message:
                continue
            progress_logs.append(message)
            payload = {
                "type": "log",
                "message": message,
                "level": item.get("level", "INFO"),
            }
            yield f"data: {json.dumps(payload)}\n\n"
    except GeneratorExit:
        cancel_event.set()
        raise
    except (ConnectionError, BrokenPipeError):
        cancel_event.set()
        raise
    finally:
        cancel_event.set()
        instance_logger.removeHandler(handler)

    log_text = "\n".join(progress_logs)

    if "error" in outcome:
        error_message = str(outcome["error"])
        yield f"data: {json.dumps({'type': 'error', 'error': error_message})}\n\n"
        yield "data: {\"type\": \"end\"}\n\n"
        return

    if outcome.get("cancelled"):
        yield "data: {\"type\": \"cancelled\"}\n\n"
        yield "data: {\"type\": \"end\"}\n\n"
        return

    if "clarification" in outcome:
        clarification: ClarificationMissingError = outcome["clarification"]
        saved_id = _save_conversation_entry(
            conversation_id=conversation_id,
            prompt=prompt,
            response=clarification.question,
            thought=log_text,
            decoded_token=decoded_token,
            context=context,
        )
        if saved_id:
            yield f"data: {json.dumps({'type': 'id', 'id': saved_id})}\n\n"

        clarification_payload = {
            "type": "clarification",
            "question": clarification.question,
            "index": clarification.index,
            "agent_id": context.agent_id,
        }
        yield f"data: {json.dumps(clarification_payload)}\n\n"
        yield "data: {\"type\": \"end\"}\n\n"
        return

    result = outcome.get("result")
    if result is None:
        yield "data: {\"type\": \"end\"}\n\n"
        return

    payload = writing_service.build_success_payload(result, context)
    if log_text:
        payload["thought"] = log_text

    saved_id = _save_conversation_entry(
        conversation_id=conversation_id,
        prompt=prompt,
        response=payload.get("response", ""),
        thought=payload.get("thought", ""),
        decoded_token=decoded_token,
        context=context,
        sources=payload.get("sources", []),
    )
    if saved_id:
        yield f"data: {json.dumps({'type': 'id', 'id': saved_id})}\n\n"

    if payload.get("thought"):
        yield f"data: {json.dumps({'type': 'thought', 'thought': payload['thought']})}\n\n"

    yield f"data: {json.dumps({'type': 'answer', 'answer': payload.get('response', '')})}\n\n"

    sources = payload.get("sources") or []
    if sources:
        yield f"data: {json.dumps({'type': 'source', 'source': sources})}\n\n"

    metadata = payload.get("metadata")
    if metadata:
        yield f"data: {json.dumps({'type': 'metadata', 'metadata': metadata})}\n\n"

    yield "data: {\"type\": \"end\"}\n\n"


def _save_conversation_entry(
    *,
    conversation_id: Optional[str],
    prompt: str,
    response: str,
    thought: str,
    decoded_token: Dict[str, Any],
    context: WritingRunContext,
    sources: Optional[list[Dict[str, Any]]] = None,
) -> Optional[str]:
    try:
        return conversation_service.save_conversation(
            conversation_id=conversation_id,
            question=prompt,
            response=response,
            thought=thought,
            sources=sources or [],
            tool_calls=[],
            llm=None,
            gpt_model=context.merged_config.get("model", "writing"),
            decoded_token=decoded_token,
            agent_id=context.agent_id,
            attachment_ids=None,
            mode="writing",
        )
    except Exception as exc:  # pragma: no cover - defensive guard
        _STREAM_LOGGER.exception("Failed to persist writing conversation", exc_info=exc)
        return conversation_id
