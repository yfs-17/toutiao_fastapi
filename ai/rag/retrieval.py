"""混合检索：向量 + BM25 双路召回，RRF 融合，再精排。"""
import asyncio
import logging
import os

from ai.embedding import embed_query
from ai.rag.bm25 import get_bm25_index
from ai.rag.rerank import rerank_async
from ai.vector_store import search_async

logger = logging.getLogger(__name__)

RRF_K = int(os.getenv("RAG_RRF_K", "60"))
MAX_CHUNKS_PER_NEWS = 2


def _key(hit: dict) -> str:
    return f"{hit.get('news_id')}_{hit.get('chunk_index')}"


def rrf_fuse(result_lists: list[list[dict]], k: int = RRF_K) -> list[dict]:
    """Reciprocal Rank Fusion。

    每一路只贡献名次信息，不依赖向量分数和 BM25 分数的量纲，
    所以两个完全不同的检索器可以直接融合。
    """
    scores: dict[str, float] = {}
    docs: dict[str, dict] = {}

    for hits in result_lists:
        for rank, hit in enumerate(hits, 1):
            key = _key(hit)
            docs.setdefault(key, hit)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + rank)

    fused = []
    for key, score in sorted(scores.items(), key=lambda item: item[1], reverse=True):
        fused.append({**docs[key], "rrf_score": score})
    return fused


def _diversify(hits: list[dict], final_k: int) -> list[dict]:
    """同一篇新闻最多保留 2 个片段，把位置让给别的新闻。"""
    picked: list[dict] = []
    per_news: dict[int, int] = {}
    for hit in hits:
        news_id = hit.get("news_id")
        used = per_news.get(news_id, 0)
        if used >= MAX_CHUNKS_PER_NEWS:
            continue
        per_news[news_id] = used + 1
        picked.append(hit)
        if len(picked) >= final_k:
            break
    return picked


async def _safe_vector_search(
    query: str,
    top_k: int,
    category_id: int | None,
) -> list[dict]:
    try:
        vector = await embed_query(query)
        return await search_async(vector, top_k=top_k, category_id=category_id)
    except Exception as exc:  # noqa: BLE001 - 向量路失败时仍可用 BM25
        logger.warning("向量检索失败，降级为 BM25：%s", exc)
        return []


async def _safe_bm25_search(
    query: str,
    top_k: int,
    category_id: int | None,
) -> list[dict]:
    try:
        return await get_bm25_index().search(query, top_k=top_k, category_id=category_id)
    except Exception as exc:  # noqa: BLE001 - BM25 失败时仍可用向量
        logger.warning("BM25 检索失败，降级为向量：%s", exc)
        return []


async def hybrid_search(
    query: str,
    category_id: int | None = None,
    vector_top: int = 20,
    bm25_top: int = 20,
    fused_top: int = 20,
    final_k: int = 5,
) -> list[dict]:
    """三级漏斗：双路召回 → RRF 融合 → 精排。"""
    vector_hits, bm25_hits = await asyncio.gather(
        _safe_vector_search(query, vector_top, category_id),
        _safe_bm25_search(query, bm25_top, category_id),
    )

    fused = rrf_fuse([vector_hits, bm25_hits])[:fused_top]
    if not fused:
        return []

    # 多取一些候选给精排，后面再做每篇新闻的数量限制
    rerank_top = min(len(fused), max(final_k * 2, final_k))
    reranked = await rerank_async(query, fused, top_n=rerank_top)
    return _diversify(reranked, final_k)
