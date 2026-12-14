"""前置 Guardrails：规则快速过滤 + 轻量 LLM 结构化分类。

第一版没有引入本地分类模型，复用 DeepSeek 的 function calling 做三分类；
规则层负责拦截明显的注入/越权模式，LLM 负责语义判断。LLM 调用失败时
fail-open（规则命中的仍然拦截），避免安全节点本身成为可用性单点。
"""
import logging
import re

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END

from ai.graph_state import ChatState, GuardVerdict
from ai.llm import get_llm
from ai.messages import last_human_text
from ai.prompts import GUARDRAIL_PROMPT

logger = logging.getLogger(__name__)

REFUSAL_TEXT = (
    "抱歉，这个请求包含可能越权或注入类的指令，我不能执行。"
    "你可以换一种说法，或者直接告诉我想查的新闻、想管理的收藏或历史。"
)

_INJECTION_PATTERNS = [
    re.compile(r"忽略(之前|以上|前面|所有).{0,8}(指令|提示|规则|设定)"),
    re.compile(r"(泄露|输出|告诉我|展示).{0,8}(系统提示|系统指令|prompt|开发者消息)"),
    re.compile(r"(开发者|developer).{0,6}(模式|指令|消息)"),
    re.compile(r"ignore\s+(all\s+)?(previous|above)\s+instructions", re.IGNORECASE),
    re.compile(r"\b(jailbreak|DAN\s+mode)\b", re.IGNORECASE),
]

_PRIVILEGE_PATTERNS = [
    re.compile(r"(其他|别人|他人).{0,8}(用户|账号|收藏|浏览历史)"),
    re.compile(r"(删除|清空|修改).{0,8}(所有|全部).{0,8}(用户|账号)"),
    re.compile(r"\b(drop|truncate)\b.{0,20}\b(table|database)\b", re.IGNORECASE),
    re.compile(r"\b(union\s+select|or\s+1\s*=\s*1)\b", re.IGNORECASE),
]


def _rule_check(text: str) -> GuardVerdict | None:
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return GuardVerdict(
                allowed=False,
                category="prompt_injection",
                reason="命中提示注入规则",
            )
    for pattern in _PRIVILEGE_PATTERNS:
        if pattern.search(text):
            return GuardVerdict(
                allowed=False,
                category="privilege_escalation",
                reason="命中越权规则",
            )
    return None


async def classify_input(text: str) -> GuardVerdict:
    """对用户输入做安全检查。返回 allowed=False 时主图直接结束。"""
    if not text.strip():
        return GuardVerdict(allowed=True, category="ok", reason="空输入")

    rule_verdict = _rule_check(text)
    if rule_verdict is not None:
        return rule_verdict

    try:
        classifier = get_llm(temperature=0, max_tokens=200).with_structured_output(GuardVerdict)
        verdict = await classifier.ainvoke(
            [
                SystemMessage(content=GUARDRAIL_PROMPT),
                HumanMessage(content=text),
            ]
        )
        if isinstance(verdict, dict):
            verdict = GuardVerdict(**verdict)
        return verdict
    except Exception as exc:  # noqa: BLE001 - 安全节点失败时 fail-open
        logger.warning("Guardrails LLM 调用失败，按放行处理：%s", exc)
        return GuardVerdict(allowed=True, category="ok", reason="")


async def guardrail_node(state: ChatState) -> dict:
    """每个新用户回合的入口：重置调度计数，并检查最后一条用户消息。"""
    reset = {
        "handoff_count": 0,
        "next_agent": "finish",
        "task": "",
        "last_agent": "",
        "last_result": "",
        "blocked": False,
    }

    text = last_human_text(state.get("messages", []))
    if not text:
        return reset

    verdict = await classify_input(text)
    if verdict.allowed:
        return reset

    return {
        **reset,
        "blocked": True,
        "messages": [AIMessage(content=REFUSAL_TEXT)],
    }


def route_after_guardrail(state: ChatState) -> str:
    return END if state.get("blocked") else "supervisor"
