"""Supervisor：根据用户诉求和上一轮子 Agent 结果做意图路由。

采用循环 handoff：子 Agent 完成后回到这里，再判断是否需要另一个域。
handoff 次数有上限，达到上限强制 finish，防止两个 Agent 来回踢皮球。
"""
import logging

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END

from ai.graph_state import MAX_HANDOFFS, ChatState, RouteDecision
from ai.llm import get_llm
from ai.messages import last_human_text, message_text, visible_messages
from ai.prompts import SUPERVISOR_PROMPT

logger = logging.getLogger(__name__)

_router_llm = None


def _get_router_llm():
    global _router_llm
    if _router_llm is None:
        _router_llm = get_llm(temperature=0, max_tokens=200).with_structured_output(RouteDecision)
    return _router_llm


def _format_context(state: ChatState) -> str:
    lines = ["最近对话："]
    for message in visible_messages(state.get("messages", []))[-8:]:
        role = "用户" if type(message).__name__ == "HumanMessage" else "助手"
        lines.append(f"{role}：{message_text(message)}")

    remaining = max(0, MAX_HANDOFFS - int(state.get("handoff_count", 0)))
    lines.extend(
        [
            "",
            f"上一轮子 Agent：{state.get('last_agent') or '无'}",
            f"上一轮结果：{state.get('last_result') or '无'}",
            f"剩余调度次数：{remaining}",
            "请决定下一步交给谁。",
        ]
    )
    return "\n".join(lines)


def _fallback_decision(state: ChatState) -> RouteDecision:
    """路由模型失败时的关键词兜底，保证请求还能往下走。"""
    if state.get("last_result"):
        return RouteDecision(next="finish", reason="已有子 Agent 结果，路由模型失败，直接结束")

    text = last_human_text(state.get("messages", []))
    if any(keyword in text for keyword in ("收藏", "历史", "浏览记录")):
        return RouteDecision(next="account_agent", task=text, reason="关键词兜底")
    if any(keyword in text for keyword in ("新闻", "文章", "分类", "报道", "正文", "搜")):
        return RouteDecision(next="news_agent", task=text, reason="关键词兜底")
    return RouteDecision(next="chitchat_agent", reason="关键词兜底")


async def supervisor_node(state: ChatState, config) -> dict:
    count = int(state.get("handoff_count", 0))
    if count >= MAX_HANDOFFS:
        return {"next_agent": "finish", "task": ""}

    try:
        decision = await _get_router_llm().ainvoke(
            [
                SystemMessage(content=SUPERVISOR_PROMPT),
                HumanMessage(content=_format_context(state)),
            ]
        )
        if isinstance(decision, dict):
            decision = RouteDecision(**decision)
    except Exception as exc:  # noqa: BLE001 - 路由失败不能中断整个对话
        logger.warning("Supervisor 路由失败，使用关键词兜底：%s", exc)
        decision = _fallback_decision(state)

    if decision.next == "finish":
        return {"next_agent": "finish", "task": ""}

    return {
        "next_agent": decision.next,
        "task": decision.task or "",
        "handoff_count": count + 1,
    }


_ROUTE_TO_NODE = {
    "news_agent": "news_agent",
    "account_agent": "account_agent",
    "chitchat_agent": "chitchat_agent",
}


def route_after_supervisor(state: ChatState) -> str:
    return _ROUTE_TO_NODE.get(state.get("next_agent", ""), END)
