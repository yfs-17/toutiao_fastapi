import asyncio
import os

import redis.asyncio as aioredis
from langgraph.checkpoint.redis.aio import AsyncRedisSaver

DEFAULT_REDIS_URL = "redis://127.0.0.1:6379/0"
CHECKPOINT_TTL_MINUTES = 30 * 24 * 60

_client: aioredis.Redis | None = None
_saver: AsyncRedisSaver | None = None
_setup_done = False
_setup_lock = asyncio.Lock()

_graph = None
_graph_lock = asyncio.Lock()


def get_redis_client() -> aioredis.Redis:
    """checkpoint 专用连接。

    必须用 db 0：RediSearch 索引只能建在 db 0 上。业务缓存仍在 db 1，
    两者靠 db 和 key 前缀（checkpoint:*）区分。
    """
    global _client
    if _client is None:
        _client = aioredis.from_url(
            os.getenv("AI_REDIS_URL", DEFAULT_REDIS_URL),
            decode_responses=True,
        )
    return _client


async def get_saver() -> AsyncRedisSaver:
    """惰性创建 checkpointer，并保证 RediSearch 索引只建一次。

    TTL 30 天、读取时刷新，活跃会话不会被回收。
    """
    global _saver, _setup_done
    if _saver is None:
        _saver = AsyncRedisSaver(
            redis_client=get_redis_client(),
            ttl={"default_ttl": CHECKPOINT_TTL_MINUTES, "refresh_on_read": True},
        )
    if not _setup_done:
        async with _setup_lock:
            if not _setup_done:
                await _saver.asetup()
                _setup_done = True
    return _saver


async def build_agent():
    """按当前配置组装主图，进程内复用同一个编译结果。

    子图不需要单独传 checkpointer：把编译好的子图挂在父图节点上时，
    父图的 checkpointer 会自动注入，interrupt/resume 也能正常工作。
    """
    global _graph
    if _graph is None:
        async with _graph_lock:
            if _graph is None:
                from ai.graph import build_chat_graph

                _graph = build_chat_graph(await get_saver())
    return _graph
