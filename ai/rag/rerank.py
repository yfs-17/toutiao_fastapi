"""DashScope gte-rerank 精排。

用已安装的 httpx 直接调 DashScope 原生 text-rerank 接口，不额外引入 SDK。
精排失败不能让整轮对话失败：降级为 RRF 顺序返回，只是相关性分数为空。
"""
import logging
import os

import httpx

logger = logging.getLogger(__name__)

RERANK_URL = "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
DEFAULT_MODEL = "gte-rerank-v2"


def _fallback(docs: list[dict], top_n: int) -> list[dict]:
    return [{**doc, "rerank_score": None} for doc in docs[:top_n]]


async def rerank_async(query: str, docs: list[dict], top_n: int = 5) -> list[dict]:
    """对候选片段做精排，返回按相关性降序的 TopN。"""
    if not docs:
        return []

    top_n = max(1, min(top_n, len(docs)))
    api_key = os.getenv("DASHSCOPE_API_KEY")
    if not api_key:
        logger.warning("未配置 DASHSCOPE_API_KEY，跳过 rerank，按 RRF 顺序返回")
        return _fallback(docs, top_n)

    texts = [f"{doc.get('title', '')}\n{doc.get('text', '')}" for doc in docs]
    payload = {
        "model": os.getenv("RERANK_MODEL", DEFAULT_MODEL),
        "input": {"query": query, "documents": texts},
        "parameters": {"top_n": top_n, "return_documents": False},
    }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0)) as client:
            response = await client.post(
                os.getenv("RERANK_URL", RERANK_URL),
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            )
            response.raise_for_status()
            results = response.json().get("output", {}).get("results", [])
        if not results:
            raise ValueError("rerank 返回结果为空")
    except Exception as exc:  # noqa: BLE001 - 精排失败必须降级，不能中断对话
        logger.warning("rerank 调用失败，降级为 RRF 顺序：%s", exc)
        return _fallback(docs, top_n)

    reranked: list[dict] = []
    for item in results:
        index = item.get("index")
        if index is None or not (0 <= int(index) < len(docs)):
            continue
        doc = dict(docs[int(index)])
        doc["rerank_score"] = item.get("relevance_score")
        reranked.append(doc)

    reranked.sort(key=lambda doc: float(doc.get("rerank_score") or 0.0), reverse=True)
    return reranked[:top_n]
