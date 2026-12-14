"""主图组装：Guardrails → Supervisor → 三个域子 Agent。"""
from langgraph.graph import END, START, StateGraph

from ai.guardrails import guardrail_node, route_after_guardrail
from ai.graph_state import ChatState
from ai.subagents import (
    build_account_agent,
    build_chitchat_agent,
    build_news_agent,
    make_agent_node,
)
from ai.supervisor import route_after_supervisor, supervisor_node


def build_chat_graph(saver):
    graph = StateGraph(ChatState)

    graph.add_node("guardrail", guardrail_node)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node(
        "news_agent",
        make_agent_node("news_agent", build_news_agent()),
    )
    graph.add_node(
        "account_agent",
        make_agent_node("account_agent", build_account_agent()),
    )
    graph.add_node(
        "chitchat_agent",
        make_agent_node("chitchat_agent", build_chitchat_agent()),
    )

    graph.add_edge(START, "guardrail")
    graph.add_conditional_edges(
        "guardrail",
        route_after_guardrail,
        {"supervisor": "supervisor", END: END},
    )
    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {
            "news_agent": "news_agent",
            "account_agent": "account_agent",
            "chitchat_agent": "chitchat_agent",
            END: END,
        },
    )

    # news / account 完成后回到 Supervisor，判断是否还需要跨域调度。
    graph.add_edge("news_agent", "supervisor")
    graph.add_edge("account_agent", "supervisor")
    # 闲聊是终点，避免 Supervisor 反复派 chitchat。
    graph.add_edge("chitchat_agent", END)

    return graph.compile(checkpointer=saver)
