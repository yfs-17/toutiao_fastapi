"""Milvus 向量库封装。

同一份代码支持两种部署形态，只靠环境变量 NEWS_MILVUS_URI 切换，代码零改动：
  - 本地文件路径（默认 data/milvus_news.db）-> Milvus Lite，嵌入在 Python 进程内，
    不需要 Docker、etcd、MinIO，适合开发和学习
  - http://localhost:19530                  -> Milvus Standalone（见 docker/milvus/）
    数据量大或要多人共享时切过去

环境变量为什么叫 NEWS_MILVUS_URI 而不是 MILVUS_URI：
pymilvus 自己会读 MILVUS_URI 作为全局默认连接地址，并且在 import 阶段就用 urlparse
解析它、要求 netloc 非空。一旦把它设成文件路径（Milvus Lite 的用法），
import pymilvus 就会直接抛 ConnectionConfigException。这个变量名必须让给它。

注意：pymilvus 的客户端是同步的，而项目跑在 FastAPI 的异步事件循环里。
所有 Milvus 调用都必须用 asyncio.to_thread 丢进线程池，直接在协程里调用
会阻塞整个事件循环——这一个请求会拖慢所有并发请求。下面 *_async 包装函数就是干这个的。
"""
import asyncio
import os
from pathlib import Path

from pymilvus import DataType, MilvusClient

from ai.chunking import Chunk
from ai.embedding import get_embedding_dim

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_MILVUS_URI = "data/milvus_news.db"
DEFAULT_COLLECTION = "news_chunks"

# 检索时回传的字段（不含向量本身，向量对模型没有意义还占带宽）
OUTPUT_FIELDS = ["news_id", "chunk_index", "title", "text", "category_id", "publish_time"]


def get_collection_name() -> str:
    return os.getenv("MILVUS_COLLECTION", DEFAULT_COLLECTION)


def get_milvus_uri() -> str:
    """解析 NEWS_MILVUS_URI：http(s) 开头当作 Standalone 地址，否则当作本地 Lite 文件路径。"""
    uri = os.getenv("NEWS_MILVUS_URI", DEFAULT_MILVUS_URI)
    if uri.startswith(("http://", "https://")):
        return uri
    path = Path(uri)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


_client: MilvusClient | None = None


def get_client() -> MilvusClient:
    global _client
    if _client is None:
        _client = MilvusClient(uri=get_milvus_uri())
    return _client


def build_schema():
    schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("pk", DataType.VARCHAR, is_primary=True, max_length=64)
    schema.add_field("news_id", DataType.INT64)
    schema.add_field("chunk_index", DataType.INT32)
    schema.add_field("category_id", DataType.INT64)
    schema.add_field("publish_time", DataType.INT64, description="unix 时间戳")
    schema.add_field("title", DataType.VARCHAR, max_length=512)
    # 注意 Milvus 的 max_length 按「字符数」算而非字节数，中文一个字算一个。
    # 500 字的 chunk 留到 4096 是宽松兜底，防止分隔符全都匹配不上时切出超长块。
    schema.add_field("text", DataType.VARCHAR, max_length=4096)
    schema.add_field("vector", DataType.FLOAT_VECTOR, dim=get_embedding_dim())
    return schema


def ensure_collection() -> None:
    """集合不存在就建。已存在则原样返回，不会覆盖数据。"""
    client = get_client()
    name = get_collection_name()
    if client.has_collection(name):
        return
    index_params = client.prepare_index_params()
    # HNSW + COSINE：COSINE 适合文本向量（只关心方向不关心长度），
    # HNSW 是图索引，召回率和延迟的平衡最好，几万到几百万条都够用。
    index_params.add_index(
        field_name="vector",
        index_type="HNSW",
        metric_type="COSINE",
        params={"M": 16, "efConstruction": 200},
    )
    client.create_collection(
        collection_name=name,
        schema=build_schema(),
        index_params=index_params,
    )


def upsert_chunks(chunks: list[Chunk], vectors: list[list[float]]) -> int:
    """写入或覆盖一批片段。按 pk 幂等，重复跑同一篇新闻不会产生重复数据。"""
    if not chunks:
        return 0
    rows = [
        {
            "pk": c.pk,
            "news_id": c.news_id,
            "chunk_index": c.chunk_index,
            "category_id": c.category_id,
            "publish_time": c.publish_time,
            "title": c.title,
            "text": c.text,
            "vector": v,
        }
        for c, v in zip(chunks, vectors)
    ]
    client = get_client()
    client.upsert(collection_name=get_collection_name(), data=rows)
    return len(rows)


def delete_many_by_news(news_ids: list[int]) -> None:
    """批量删除若干新闻的全部片段，一次 delete 调用搞定，避免逐条往返。

    重新索引前必须先删：正文变短时（5 块变 3 块），按 pk 覆盖只会更新 0~2，
    残留的 3、4 块仍留在库里，会被检索出来，用户看到的是已经删掉的旧内容。
    """
    if not news_ids:
        return
    ids = ", ".join(str(int(i)) for i in news_ids)
    client = get_client()
    client.delete(collection_name=get_collection_name(), filter=f"news_id in [{ids}]")


def delete_by_news(news_id: int) -> None:
    """删除单篇新闻的全部片段。"""
    delete_many_by_news([news_id])


def search(
    vector: list[float],
    top_k: int = 4,
    category_id: int | None = None,
) -> list[dict]:
    """向量检索。

    category_id 非空时先按标量字段过滤再检索，这样「体育分类里关于转会的新闻」
    不会从全库捞出一堆财经新闻的相关片段。这是纯向量方案做不到的。
    """
    client = get_client()
    kwargs = {
        "collection_name": get_collection_name(),
        "data": [vector],
        "limit": top_k,
        "output_fields": OUTPUT_FIELDS,
        # ef 是搜索时的候选池大小，越大越准越慢。取 top_k 的若干倍是个常见起点。
        "search_params": {"metric_type": "COSINE", "params": {"ef": max(64, top_k * 16)}},
    }
    if category_id is not None:
        kwargs["filter"] = f"category_id == {int(category_id)}"

    hits = client.search(**kwargs)
    return [{"score": h["distance"], **h["entity"]} for h in hits[0]]


# ---------------------------------------------------------------- 异步包装
# 给 FastAPI 侧调用，把同步的 Milvus 调用挪到线程池，避免阻塞事件循环。


async def has_collection_async() -> bool:
    return await asyncio.to_thread(get_client().has_collection, get_collection_name())


async def upsert_chunks_async(chunks: list[Chunk], vectors: list[list[float]]) -> int:
    return await asyncio.to_thread(upsert_chunks, chunks, vectors)


async def delete_by_news_async(news_id: int) -> None:
    await asyncio.to_thread(delete_by_news, news_id)


async def search_async(
    vector: list[float],
    top_k: int = 4,
    category_id: int | None = None,
) -> list[dict]:
    return await asyncio.to_thread(search, vector, top_k, category_id)


async def count_async() -> int:
    def _count() -> int:
        res = get_client().query(
            collection_name=get_collection_name(),
            filter="",
            output_fields=["count(*)"],
        )
        return int(res[0]["count(*)"])

    return await asyncio.to_thread(_count)


def iter_all_chunks(batch_size: int = 1000) -> list[dict]:
    """全量读取索引里的 chunk，用于在进程内构建 BM25 索引。

    Milvus Lite 对 query_iterator 的支持因版本而异，所以先尝试迭代器，
    不可用时退回分页 query。数据量小（新闻正文切片）时两种方式都够用。
    """
    client = get_client()
    name = get_collection_name()
    rows: list[dict] = []

    iterator = None
    try:
        iterator = client.query_iterator(
            collection_name=name,
            batch_size=batch_size,
            filter="",
            output_fields=OUTPUT_FIELDS,
            limit=-1,
        )
    except Exception:
        iterator = None

    if iterator is not None:
        try:
            while True:
                batch = iterator.next()
                if not batch:
                    break
                rows.extend(batch)
        finally:
            iterator.close()
        return rows

    offset = 0
    while True:
        batch = client.query(
            collection_name=name,
            filter="",
            output_fields=OUTPUT_FIELDS,
            limit=batch_size,
            offset=offset,
        )
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < batch_size:
            break
        offset += len(batch)
    return rows


async def iter_all_chunks_async(batch_size: int = 1000) -> list[dict]:
    return await asyncio.to_thread(iter_all_chunks, batch_size)
