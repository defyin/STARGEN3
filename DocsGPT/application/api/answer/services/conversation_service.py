"""
conversation_service.py - API接口定义和路由处理
功能：API接口定义和路由处理，处理相关业务逻辑
创建时间：2024年
依赖：MongoDB数据库
"""
import logging  # 日志记录
from datetime import datetime, timezone  # 日期时间处理
from typing import Any, Dict, List, Optional  # 类型提示

from application.core.mongo_db import MongoDB

from application.core.settings import settings
from bson import ObjectId


logger = logging.getLogger(__name__)


class ConversationService:
    def __init__(self):
        mongo = MongoDB.get_client()
        db = mongo[settings.MONGO_DB_NAME]
        self.conversations_collection = db["conversations"]
        self.agents_collection = db["agents"]

    def get_conversation(
        self, conversation_id: str, user_id: str
    ) -> Optional[Dict[str, Any]]:
        """Retrieve a conversation with proper access control"""
        if not conversation_id or not user_id:
            return None
        try:
            conversation = self.conversations_collection.find_one(
                {
                    "_id": ObjectId(conversation_id),
                    "$or": [{"user": user_id}, {"shared_with": user_id}],
                }
            )

            if not conversation:
                logger.warning(
                    f"Conversation not found or unauthorized - ID: {conversation_id}, User: {user_id}"
                )
                return None
            conversation["_id"] = str(conversation["_id"])
            return conversation
        except Exception as e:
            logger.error(f"Error fetching conversation: {str(e)}", exc_info=True)
            return None

    def save_conversation(
        self,
        conversation_id: Optional[str],
        question: str,
        response: str,
        thought: str,
        sources: List[Dict[str, Any]],
        tool_calls: List[Dict[str, Any]],
        llm: Any,
        gpt_model: str,
        decoded_token: Dict[str, Any],
        index: Optional[int] = None,
        api_key: Optional[str] = None,
        agent_id: Optional[str] = None,
        is_shared_usage: bool = False,
        shared_token: Optional[str] = None,
        attachment_ids: Optional[List[str]] = None,
        mode: Optional[str] = None,
    ) -> str:
        """Save or update a conversation in the database"""
        user_id = decoded_token.get("sub")
        if not user_id:
            raise ValueError("User ID not found in token")
        current_time = datetime.now(timezone.utc)

        mode_value = mode or (None if conversation_id else "chat")

        # clean up in sources array such that we save max 1k characters for text part
        for source in sources:
            if "text" in source and isinstance(source["text"], str):
                source["text"] = source["text"][:1000]

        if conversation_id is not None and index is not None:
            # Update existing conversation with new query

            update_fields = {
                f"queries.{index}.prompt": question,
                f"queries.{index}.response": response,
                f"queries.{index}.thought": thought,
                f"queries.{index}.sources": sources,
                f"queries.{index}.tool_calls": tool_calls,
                f"queries.{index}.timestamp": current_time,
                f"queries.{index}.attachments": attachment_ids,
            }
            if mode_value:
                update_fields["mode"] = mode_value
            if agent_id:
                update_fields["agent_id"] = agent_id

            result = self.conversations_collection.update_one(
                {
                    "_id": ObjectId(conversation_id),
                    "user": user_id,
                    f"queries.{index}": {"$exists": True},
                },
                {
                    "$set": update_fields
                },
            )

            if result.matched_count == 0:
                raise ValueError("Conversation not found or unauthorized")
            self.conversations_collection.update_one(
                {
                    "_id": ObjectId(conversation_id),
                    "user": user_id,
                    f"queries.{index}": {"$exists": True},
                },
                {"$push": {"queries": {"$each": [], "$slice": index + 1}}},
            )
            return conversation_id
        elif conversation_id:
            # Append new message to existing conversation

            update_document: Dict[str, Any] = {
                "$push": {
                    "queries": {
                        "prompt": question,
                        "response": response,
                        "thought": thought,
                        "sources": sources,
                        "tool_calls": tool_calls,
                        "timestamp": current_time,
                        "attachments": attachment_ids,
                    }
                }
            }
            set_document: Dict[str, Any] = {}
            if mode_value:
                set_document["mode"] = mode_value
            if agent_id:
                set_document["agent_id"] = agent_id
            if set_document:
                update_document["$set"] = set_document

            result = self.conversations_collection.update_one(
                {"_id": ObjectId(conversation_id), "user": user_id},
                update_document,
            )

            if result.matched_count == 0:
                raise ValueError("Conversation not found or unauthorized")
            return conversation_id
        else:
            # Create new conversation

            messages_summary = [
                {
                    "role": "assistant",
                    "content": "Summarise following conversation in no more than 3 "
                    "words, respond ONLY with the summary, use the same "
                    "language as the user query",
                },
                {
                    "role": "user",
                    "content": "Summarise following conversation in no more than 3 words, "
                    "respond ONLY with the summary, use the same language as the "
                    "user query \n\nUser: " + question + "\n\n" + "AI: " + response,
                },
            ]

            if llm is not None and hasattr(llm, "gen"):
                try:
                    completion = llm.gen(
                        model=gpt_model, messages=messages_summary, max_tokens=30
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to generate conversation summary: %s", exc
                    )
                    completion = question[:30] if question else "Writing"
            else:
                completion = question[:30] if question else "Writing"

            conversation_data = {
                "user": user_id,
                "date": current_time,
                "name": completion,
                "queries": [
                    {
                        "prompt": question,
                        "response": response,
                        "thought": thought,
                        "sources": sources,
                        "tool_calls": tool_calls,
                        "timestamp": current_time,
                        "attachments": attachment_ids,
                    }
                ],
            }
            conversation_data["mode"] = mode_value or "chat"
            if agent_id:
                conversation_data["agent_id"] = agent_id

            if api_key:
                if agent_id:
                    conversation_data["agent_id"] = agent_id
                    if is_shared_usage:
                        conversation_data["is_shared_usage"] = is_shared_usage
                        conversation_data["shared_token"] = shared_token
                agent = self.agents_collection.find_one({"key": api_key})
                if agent:
                    conversation_data["api_key"] = agent["key"]
            result = self.conversations_collection.insert_one(conversation_data)
            return str(result.inserted_id)
