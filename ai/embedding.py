"""DashScope 文本向量模型封装。

DeepSeek 没有 embedding 接口，所以向量化单独走阿里云百炼的 text-embedding-v3，
调用协议是 OpenAI 兼容格式，复用项目已有的 langchain-openai 依赖，不额外引 SDK。

铁律：建索引和查询必须用同一个模型、同一个维度。换模型或改 EMBEDDING_DIM
不会报错，但新旧向量不在同一语义空间，检索准确率会无声地崩掉——只能全量重建索引。
"""
import os

from langchain_openai import OpenAIEmbeddings

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "text-embedding-v3"
DEFAULT_DIM = 1024

# DashScope 的 OpenAI 兼容模式单次请求最多接受 10 条文本，超出直接返回 400。
# langchain 的 chunk_size 默认是 1000，必须压到 10，否则批量入库必失败。
DASHSCOPE_MAX_BATCH = 10

_embeddings: OpenAIEmbeddings | None = None


def get_embedding_dim() -> int:
    """向量维度。可选 1024 / 768 / 512，越高越准、占用越大。"""
    return int(os.getenv("EMBEDDING_DIM", str(DEFAULT_DIM)))


def get_embeddings() -> OpenAIEmbeddings:
    """构造 embedding 客户端（进程内复用单例）。"""
    global _embeddings
    if _embeddings is None:
        _embeddings = OpenAIEmbeddings(
            model=os.getenv("EMBEDDING_MODEL", DEFAULT_MODEL),
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url=os.getenv("DASHSCOPE_BASE_URL", DEFAULT_BASE_URL),
            dimensions=get_embedding_dim(),
            # 关键：langchain 默认会把文本先 tokenize，再以 token 数组的形式发出去，
            # 那是 OpenAI 专有格式。DashScope 不认，会直接报错。关掉它才发原始文本。
            check_embedding_ctx_length=False,
            chunk_size=DASHSCOPE_MAX_BATCH,
        )
    return _embeddings


async def embed_query(text: str) -> list[float]:
    """把检索词转向量。"""
    return await get_embeddings().aembed_query(text)


async def embed_documents(texts: list[str]) -> list[list[float]]:
    """批量转向量，已按 DashScope 的 10 条上限自动分批。"""
    return await get_embeddings().aembed_documents(texts)
