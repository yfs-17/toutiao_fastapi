"""新闻正文切片。

为什么要切：整篇正文压成一个向量，语义会被平均掉——标题讲 A、中段讲 B、
结尾是推广位 C，得到的向量"什么都像一点，什么都不像"。检索粒度就是检索精度。

为什么留重叠：答案正好落在切点上时，两半各丢一半信息。80 字的 overlap 保证
边界内容至少在一个 chunk 里是完整的。
"""
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

CHUNK_SIZE = 500
CHUNK_OVERLAP = 80

# 中文段落里没有空格，RecursiveCharacterTextSplitter 默认那套英文分隔符
# （"\n\n" -> "\n" -> " "）会一路退化到按字符硬切。必须补上中文标点层级。
SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]

_splitter = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
    separators=SEPARATORS,
    keep_separator=True,
)


@dataclass(frozen=True)
class Chunk:
    """一个待入库的正文片段。

    text 和 embed_text 故意分开：
      - text 是纯粹的正文片段，检索命中后原样返回给模型
      - embed_text 额外前置了标题，只用于算向量，不入库、不给模型看
    """

    news_id: int
    chunk_index: int
    title: str
    text: str
    embed_text: str
    category_id: int
    publish_time: int

    @property
    def pk(self) -> str:
        """Milvus 主键。用 news_id + chunk_index 保证同一篇新闻重复索引时覆盖而非重复。"""
        return f"{self.news_id}_{self.chunk_index}"


def split_news(news) -> list[Chunk]:
    """把一条 News 记录切成若干 Chunk。

    Args:
        news: models.news.News 实例。
    """
    content = (news.content or "").strip()
    if not content:
        return []

    publish_ts = int(news.publish_time.timestamp()) if news.publish_time else 0
    pieces = _splitter.split_text(content)

    return [
        Chunk(
            news_id=news.id,
            chunk_index=i,
            title=news.title,
            text=piece,
            # 标题前置：脱离标题的片段自我描述性极弱（"他表示，公司将……"不知道"他"是谁），
            # 补上标题能让这类片段的召回质量显著提升，且不花一分钱。
            embed_text=f"【{news.title}】\n{piece}",
            category_id=news.category_id,
            publish_time=publish_ts,
        )
        for i, piece in enumerate(pieces)
    ]
