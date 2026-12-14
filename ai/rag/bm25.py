"""本地 BM25 关键词检索。

为什么不用 Elasticsearch：当前语料是新闻正文切片，规模不大，rank_bm25
在进程内建一个内存索引就够，零额外基础设施。索引来源是 Milvus 里已经切好、
且和向量检索完全一致的 chunk，保证两路召回的结果可以按 pk 对齐。

注意：BM25 是进程内快照。重新运行 build_index.py 后需要重启服务，
或调用 refresh() 重新加载。
"""
import asyncio
import logging

import jieba
from rank_bm25 import BM25Okapi

from ai.vector_store import iter_all_chunks_async

jieba.setLogLevel(logging.WARNING)

logger = logging.getLogger(__name__)


def tokenize(text: str) -> list[str]:
    """中文用 jieba 搜索模式分词，英文/数字统一转小写。"""
    return [token.strip().lower() for token in jieba.lcut_for_search(text or "") if token.strip()]


class BM25Index:
    def __init__(self) -> None:
        self._docs: list[dict] = []
        self._bm25: BM25Okapi | None = None
        self._lock = asyncio.Lock()

    @staticmethod
    def _build(rows: list[dict]) -> tuple[list[dict], BM25Okapi | None]:
        docs: list[dict] = []
        corpus: list[list[str]] = []
        for row in rows:
            text = str(row.get("text") or "").strip()
            if not text:
                continue
            tokens = tokenize(f"{row.get('title', '')} {text}")
            if not tokens:
                continue
            docs.append(dict(row))
            corpus.append(tokens)
        if not corpus:
            return [], None
        return docs, BM25Okapi(corpus)

    async def ensure_loaded(self) -> None:
        if self._bm25 is not None:
            return
        async with self._lock:
            if self._bm25 is not None:
                return
            rows = await iter_all_chunks_async()
            self._docs, self._bm25 = await asyncio.to_thread(self._build, rows)
            logger.info("BM25 索引就绪：%s 个 chunk", len(self._docs))

    async def refresh(self) -> None:
        async with self._lock:
            self._docs = []
            self._bm25 = None
        await self.ensure_loaded()

    async def search(
        self,
        query: str,
        top_k: int = 20,
        category_id: int | None = None,
    ) -> list[dict]:
        await self.ensure_loaded()
        if self._bm25 is None:
            return []

        tokens = tokenize(query)
        if not tokens:
            return []

        def _search_sync() -> list[dict]:
            scores = self._bm25.get_scores(tokens)
            # 小语料下 BM25 的 IDF 可能为负；全为 0 说明查询词一个都没命中，
            # 此时返回空列表，不要把整库都当成候选。
            if not any(float(score) != 0.0 for score in scores):
                return []
            order = sorted(range(len(scores)), key=lambda i: float(scores[i]), reverse=True)
            hits: list[dict] = []
            for index in order:
                doc = self._docs[index]
                if category_id is not None and int(doc.get("category_id", -1)) != int(category_id):
                    continue
                hits.append({**doc, "score": float(scores[index])})
                if len(hits) >= top_k:
                    break
            return hits

        return await asyncio.to_thread(_search_sync)


_index: BM25Index | None = None


def get_bm25_index() -> BM25Index:
    global _index
    if _index is None:
        _index = BM25Index()
    return _index
