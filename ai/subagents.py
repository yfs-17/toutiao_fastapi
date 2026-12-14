"""三个域子 Agent 的构建与消息隔离。

每个子 Agent 都是一个独立的 create_agent 图，只拿到本域工具：
- news_agent：新闻浏览 / 搜索 / 正文检索
- account_agent：收藏 / 浏览历史
- chitchat_agent：无工具闲聊

wrapper 节点负责两件事：
1. 只把子 Agent 的最终回复写回主图，避免 tool_calls / ToolMessage 污染主历史；
2. 把 Supervisor 的 task 作为一条带稳定 id 的调度消息传给子 Agent。
"""
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.runtime import Runtime

from ai.context import AgentContext
from ai.graph_state import ChatState
from ai.llm import get_llm
from ai.messages import last_final_ai, message_text, visible_messages
from ai.prompts import ACCOUNT_PROMPT, CHITCHAT_PROMPT, NEWS_PROMPT
from ai.tools import ACCOUNT_TOOLS, NEWS_TOOLS


def build_news_agent():
    return create_agent(
        get_llm(),
        NEWS_TOOLS,
        system_prompt=NEWS_PROMPT,
        context_schema=AgentContext,
        name="news_agent",
    )


def build_account_agent():
    return create_agent(
        get_llm(),
        ACCOUNT_TOOLS,
        system_prompt=ACCOUNT_PROMPT,
        context_schema=AgentContext,
        name="account_agent",
    )


def build_chitchat_agent():
    return create_agent(
        get_llm(),
        tools=None,
        system_prompt=CHITCHAT_PROMPT,
        context_schema=AgentContext,
        name="chitchat_agent",
    )


def make_agent_node(agent_name: str, graph):
    """把一个编译好的子 Agent 包装成主图节点。"""

    async def node(
        state: ChatState,
        config,
        runtime: Runtime[AgentContext],
    ) -> dict:
        messages = visible_messages(state.get("messages", []))

        task = (state.get("task") or "").strip()
        if task:
            note = f"【系统调度】{task}"
            last_result = (state.get("last_result") or "").strip()
            if last_result:
                note += f"\n【上一轮结果】{last_result}"
            thread_id = (config.get("configurable") or {}).get("thread_id", "")
            messages = [
                *messages,
                HumanMessage(
                    content=note,
                    id=f"handoff:{thread_id}:{agent_name}:{state.get('handoff_count', 0)}",
                ),
            ]

        result = await graph.ainvoke(
            {"messages": messages},
            config=config,
            context=runtime.context,
        )

        final = last_final_ai(result.get("messages", []))
        if final is None:
            final = AIMessage(content="抱歉，我没有生成有效回复，请再试一次。")
        return {
            "messages": [final],
            "last_agent": agent_name,
            "last_result": message_text(final),
        }

    return node
