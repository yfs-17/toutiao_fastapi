"""多 Agent 主图与 RAG 图的状态定义。"""
import os
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel


# 一次用户请求最多调度几个子 Agent。达到上限后强制结束，
# 防止 Supervisor 在两个域之间来回踢皮球，也兜住路由模型的偶发错误。
MAX_HANDOFFS = int(os.getenv("MAX_HANDOFFS", "3"))


class ChatState(TypedDict, total=False):
    """主图状态。

    messages 只保存用户消息和每个子 Agent 的最终回复；
    子 Agent 内部的 tool_calls / ToolMessage 由 wrapper 过滤，不进入这里。
    """

    messages: Annotated[list[AnyMessage], add_messages]
    handoff_count: int
    next_agent: str
    task: str
    last_agent: str
    last_result: str
    blocked: bool


class RouteDecision(BaseModel):
    """Supervisor 的结构化路由结果。"""

    next: Literal["news_agent", "account_agent", "chitchat_agent", "finish"]
    task: str = ""
    reason: str = ""


class GuardVerdict(BaseModel):
    """Guardrails 的结构化判定结果。"""

    allowed: bool
    category: Literal["ok", "prompt_injection", "privilege_escalation", "unsafe"] = "ok"
    reason: str = ""


class RagState(TypedDict, total=False):
    """三级 RAG 图的状态。"""

    query: str
    history: list[str]
    category_id: int | None
    top_k: int
    rewritten: str
    attempt: int
    feedback: str
    hits: list[dict]
    sufficient: bool
    context: str
