"""三级 RAG 图：Query Rewrite → 混合检索 + 精排 → 证据充分性判断 → 必要时重写重检。

这个图由 news Agent 的 retrieve_news_content 工具内部调用。工具里会传入独立的
thread_id 和 TAG_NOSTREAM，避免子图内部 token 冒泡到聊天 SSE。
"""
import logging
import os

from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph

from ai.graph_state import RagState
from ai.llm import get_llm
from ai.messages import message_text
from ai.prompts import REWRITE_PROMPT
from ai.rag.retrieval import hybrid_search

logger = logging.getLogger(__name__)

_rewrite_llm = None


def _get_rewrite_llm():
    global _rewrite_llm
    if _rewrite_llm is None:
        _rewrite_llm = get_llm(temperature=0, max_tokens=120)
    return _rewrite_llm


def _low_score() -> float:
    return float(os.getenv("RAG_LOW_SCORE", "0.15"))


def _high_score() -> float:
    return float(os.getenv("RAG_HIGH_SCORE", "0.45"))


def _max_attempts() -> int:
    return max(2, int(os.getenv("RAG_MAX_ATTEMPTS", "2")))


async def rewrite(state: RagState) -> dict:
    """结合对话历史把指代型问题改写成独立查询。"""
    history = "\n".join(state.get("history") or []) or "（无）"
    feedback = (state.get("feedback") or "").strip() or "（无）"
    prompt = REWRITE_PROMPT.format(
        history=history,
        query=state.get("query", ""),
        feedback=feedback,
    )
    attempt = int(state.get("attempt", 0)) + 1
    try:
        message = await _get_rewrite_llm().ainvoke([HumanMessage(content=prompt)])
        rewritten = message_text(message).strip().strip('"“”')
    except Exception as exc:  # noqa: BLE001 - 改写失败时退回原问题
        logger.warning("查询改写失败，使用原问题：%s", exc)
        rewritten = state.get("query", "")
    return {
        "rewritten": rewritten or state.get("query", ""),
        "attempt": attempt,
    }


async def retrieve(state: RagState) -> dict:
    """向量 + BM25 双路召回，RRF 融合后精排。"""
    query = state.get("rewritten") or state.get("query", "")
    hits = await hybrid_search(
        query,
        category_id=state.get("category_id"),
        final_k=int(state.get("top_k") or 5),
    )
    return {"hits": hits}


def grade(state: RagState) -> dict:
    """证据充分性判断。

    有 rerank 分数时用阈值判断；rerank 不可用时只要有召回就放行，
    避免在降级链路里反复重试、白白多花一次改写费用。
    """
    hits = state.get("hits") or []
    if not hits:
        return {
            "sufficient": False,
            "feedback": "没有召回任何正文片段，请换更具体的实体名、事件名或同义表达。",
        }

    scores = [
        float(hit["rerank_score"])
        for hit in hits
        if hit.get("rerank_score") is not None
    ]
    if not scores:
        return {"sufficient": True, "feedback": ""}

    best = max(scores)
    if best >= _high_score():
        return {"sufficient": True, "feedback": ""}
    if best < _low_score():
        return {
            "sufficient": False,
            "feedback": "召回片段与问题的相关性很低，请换用更具体、更常见的表述重新检索。",
        }
    # 灰色区间先按充分处理，避免额外的 LLM 判定成本。
    return {"sufficient": True, "feedback": ""}


def route_after_grade(state: RagState) -> str:
    if state.get("sufficient"):
        return "finalize"
    if int(state.get("attempt", 0)) >= _max_attempts():
        return "finalize"
    return "rewrite"


def finalize(state: RagState) -> dict:
    """把召回片段整理成给新闻 Agent 阅读的上下文。"""
    hits = state.get("hits") or []
    if not hits:
        return {"context": "没有检索到相关新闻正文。"}

    lines = []
    if not state.get("sufficient", True):
        lines.append("注意：检索证据的相关性可能不足，回答时需要如实说明，不要编造。")
    for index, hit in enumerate(hits, 1):
        score = hit.get("rerank_score")
        score_text = f"{float(score):.3f}" if score is not None else "n/a"
        text = str(hit.get("text") or "")[:600]
        lines.append(
            f"[{index}] news_id: {hit.get('news_id')} | 《{hit.get('title', '')}》 | 相关度 {score_text}\n"
            f"正文: {text}"
        )
    return {"context": "\n".join(lines)}


_graph = None


def get_rag_graph():
    global _graph
    if _graph is None:
        graph = StateGraph(RagState)
        graph.add_node("rewrite", rewrite)
        graph.add_node("retrieve", retrieve)
        graph.add_node("grade", grade)
        graph.add_node("finalize", finalize)

        graph.add_edge(START, "rewrite")
        graph.add_edge("rewrite", "retrieve")
        graph.add_edge("retrieve", "grade")
        graph.add_conditional_edges(
            "grade",
            route_after_grade,
            {"rewrite": "rewrite", "finalize": "finalize"},
        )
        graph.add_edge("finalize", END)
        _graph = graph.compile()
    return _graph
