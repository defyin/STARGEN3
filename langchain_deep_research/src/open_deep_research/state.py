'''
Author: error: error: git config user.name & please set dead value or install git && error: git config user.email & please set dead value or install git & please set dead value or install git
Date: 2025-07-31 15:19:53
LastEditors: error: error: git config user.name & please set dead value or install git && error: git config user.email & please set dead value or install git & please set dead value or install git
LastEditTime: 2025-08-18 16:04:47
FilePath: /analysis_deepresearch/langchain_open_deep_research/src/open_deep_research/state.py
Description: 这是默认设置,请设置`customMade`, 打开koroFileHeader查看配置 进行设置: https://github.com/OBKoro1/koro1FileHeader/wiki/%E9%85%8D%E7%BD%AE
'''
from typing import Annotated, Optional, List
from pydantic import BaseModel, Field
import operator
from langgraph.graph import MessagesState
from langchain_core.messages import MessageLikeRepresentation
from typing_extensions import TypedDict

###################
# Structured Outputs
###################
class ConductResearch(BaseModel):
    """Call this tool to conduct research on a specific topic."""
    research_topic: str = Field(
        description="The topic to research. Should be a single topic, and should be described in high detail (at least a paragraph).",
    )

class ResearchComplete(BaseModel):
    """Call this tool to indicate that the research is complete."""

class Summary(BaseModel):
    summary: str
    key_excerpts: str

class ClarifyWithUser(BaseModel):
    need_clarification: bool = Field(
        description="Whether the user needs to be asked a clarifying question.",
    )
    question: str = Field(
        description="A question to ask the user to clarify the report scope",
    )
    verification: str = Field(
        description="Verify message that we will start research after the user has provided the necessary information.",
    )

class ResearchQuestion(BaseModel):
    research_brief: str = Field(
        description="A research question that will be used to guide the research.",
    )

###################
# State Definitions
###################

def override_reducer(current_value, new_value):
    if isinstance(new_value, dict) and new_value.get("type") == "override":
        return new_value.get("value", new_value)
    else:
        return operator.add(current_value, new_value)


def bool_override_reducer(_current_value, new_value):
    if isinstance(new_value, dict) and new_value.get("type") == "override":
        return bool(new_value.get("value"))
    return bool(new_value)

class OutlineSectionSpec(BaseModel):
    """User-defined section specification for custom outline runs."""

    key: str = ""
    title: str = ""
    instructions: str = ""
    prompt_template: Optional[str] = None
    min_characters: Optional[int] = None
    continuation_prompts: List[str] = Field(default_factory=list)


class OutlinePlan(BaseModel):
    """Structured representation of the requested outline."""

    sections: List[OutlineSectionSpec] = Field(default_factory=list)
    notes: Optional[str] = None


class OutlineCollectionResult(BaseModel):
    """Structured output used when collecting user-defined outlines."""

    needs_clarification: bool = False
    clarification_prompt: Optional[str] = None
    outline: Optional[OutlinePlan] = None


class OutlineConfirmationResult(BaseModel):
    """Result of confirming whether the user accepted the proposed outline."""

    approved: bool = False
    request_follow_up: bool = False
    follow_up_hint: Optional[str] = None


class ResearchBriefConfirmationResult(BaseModel):
    """Confirmation payload for user-approved research briefs."""

    approved: bool = False
    revised_brief: Optional[str] = None
    needs_follow_up: bool = False
    follow_up_message: Optional[str] = None


class AgentInputState(MessagesState):
    """InputState is only 'messages'"""

class AgentState(MessagesState):
    supervisor_messages: Annotated[list[MessageLikeRepresentation], override_reducer]
    research_brief: Optional[str]
    research_brief_draft: Annotated[Optional[str], override_reducer] = None
    raw_notes: Annotated[list[str], override_reducer] = []
    notes: Annotated[list[str], override_reducer] = []
    final_report: str
    user_outline: Annotated[Optional[OutlinePlan], override_reducer] = None
    user_outline_draft: Annotated[Optional[OutlinePlan], override_reducer] = None
    outline_confirmation_pending: Annotated[bool, bool_override_reducer] = False
    outline_request_pending: Annotated[bool, bool_override_reducer] = False
    outline_last_user_message: Annotated[Optional[str], override_reducer] = None
    research_brief_confirmation_pending: Annotated[bool, bool_override_reducer] = False

class SupervisorState(TypedDict):
    supervisor_messages: Annotated[list[MessageLikeRepresentation], override_reducer]
    research_brief: str
    notes: Annotated[list[str], override_reducer] = []
    research_iterations: int = 0
    raw_notes: Annotated[list[str], override_reducer] = []

class ResearcherState(TypedDict):
    researcher_messages: Annotated[list[MessageLikeRepresentation], operator.add]
    tool_call_iterations: int = 0
    research_topic: str
    compressed_research: str
    raw_notes: Annotated[list[str], override_reducer] = []

class ResearcherOutputState(BaseModel):
    compressed_research: str
    raw_notes: Annotated[list[str], override_reducer] = []


class ReportSectionContinuation(BaseModel):
    """Continuation prompt specification for deterministic sections."""

    prompt_template: str = Field(default="", description="续写提示词模板")
    min_characters: Optional[int] = Field(
        default=None,
        description="当已写内容达到该长度时跳过续写",
    )


class ReportOutlineSection(BaseModel):
    """Represents a single section in the generated report outline."""

    key: str = ""
    title: str = ""
    objectives: str = ""
    required_source_ids: list[str] = Field(default_factory=list)
    prompt_template: Optional[str] = None
    min_characters: Optional[int] = None
    continuations: list[ReportSectionContinuation] = Field(default_factory=list)


class ReportOutline(BaseModel):
    """Structured container for the report outline returned by planning models."""

    sections: list[ReportOutlineSection] = Field(default_factory=list)
