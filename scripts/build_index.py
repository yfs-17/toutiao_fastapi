"""离线索引构建：把 news 表的正文切块、向量化、写进 Milvus。

用法（在项目根目录、用项目 venv 执行）：
    .venv/Scripts/python.exe scripts/build_index.py --dry-run     # 只切块看统计，不调 API
    .venv/Scripts/python.exe scripts/build_index.py               # 增量入库（按 pk 覆盖）
    .venv/Scripts/python.exe scripts/build_index.py --rebuild     # 清空集合重建
    .venv/Scripts/python.exe scripts/build_index.py --news-id 12  # 只重建某一条

--dry-run 很有用：先看切出来的块数和平均长度合不合理，再决定要不要花 embedding 的钱。
"""
import argparse
import asyncio
import sys
from pathlib import Path

# 脚本在 scripts/ 子目录里，先把项目根塞进 sys.path，否则 import ai.xxx 会失败
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import select  # noqa: E402

from ai.chunking import Chunk, split_news  # noqa: E402
from ai.embedding import embed_documents  # noqa: E402
from ai.vector_store import (  # noqa: E402
    delete_many_by_news,
    ensure_collection,
    get_client,
    get_collection_name,
    upsert_chunks,
)
from config.db_config import AsyncSessionLocal  # noqa: E402
from models.news import News  # noqa: E402

# 跨新闻攒够这么多块再一次性算向量，减少 API 往返次数
EMBED_BATCH = 50


async def load_news(news_id: int | None) -> list[News]:
    async with AsyncSessionLocal() as session:
        stmt = select(News).order_by(News.id)
        if news_id is not None:
            stmt = stmt.where(News.id == news_id)
        return list((await session.execute(stmt)).scalars().all())


async def run(args) -> None:
    if args.rebuild:
        client = get_client()
        name = get_collection_name()
        if client.has_collection(name):
            client.drop_collection(name)
            print(f"已删除集合 {name}")

    ensure_collection()
    print(f"集合 {get_collection_name()} 就绪")

    news_list = await load_news(args.news_id)
    print(f"待处理新闻 {len(news_list)} 条")

    if args.dry_run:
        total_chunks = 0
        lengths: list[int] = []
        for news in news_list:
            chunks = split_news(news)
            total_chunks += len(chunks)
            lengths.extend(len(c.text) for c in chunks)
        avg = sum(lengths) / len(lengths) if lengths else 0
        print(f"[dry-run] 共切出 {total_chunks} 块，平均 {avg:.0f} 字，"
              f"最长 {max(lengths) if lengths else 0} 字，最短 {min(lengths) if lengths else 0} 字")
        print("[dry-run] 未调用 embedding，未写入 Milvus")
        return

    pending: list[Chunk] = []
    pending_news: set[int] = set()
    written = 0

    async def flush() -> None:
        nonlocal pending, pending_news, written
        if not pending:
            return
        # 先删后写。只靠 pk 覆盖是不够的：正文被改短时（5 块变 3 块），
        # 残留的第 3、4 块会留在库里，和新内容一起被检索出来。
        await asyncio.to_thread(delete_many_by_news, sorted(pending_news))
        vectors = await embed_documents([c.embed_text for c in pending])
        written += await asyncio.to_thread(upsert_chunks, pending, vectors)
        print(f"  已写入 {written} 块")
        pending = []
        pending_news = set()

    for news in news_list:
        chunks = split_news(news)
        pending.extend(chunks)
        if chunks:
            pending_news.add(news.id)
        if len(pending) >= EMBED_BATCH:
            await flush()

    await flush()
    print(f"完成：{len(news_list)} 条新闻，写入 {written} 个片段")
    print("提示：服务端 BM25 索引是进程内快照，重建索引后请重启 FastAPI 服务。")


def main() -> None:
    # 显式指定项目根目录的 .env，保证从任意工作目录执行都能读到配置
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    parser = argparse.ArgumentParser(description="构建新闻正文向量索引")
    parser.add_argument("--rebuild", action="store_true", help="删除集合并全量重建")
    parser.add_argument("--dry-run", action="store_true", help="只切块看统计，不调 embedding、不写库")
    parser.add_argument("--news-id", type=int, default=None, help="只处理指定 id 的新闻")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
