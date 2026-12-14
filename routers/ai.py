import asyncio
import contextlib
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ai.agent import build_agent, get_saver
from ai.context import AgentContext
from config.db_config import get_db
from crud import ai_conversation as conversation_crud
from models.users import User
from utils.auth import get_current_user
from utils.response import success_response

router = APIRouter(prefix="/api/ai", tags=["ai"])

DEFAULT_TITLE = "新对话"
TITLE_MAX_LEN = 20
TOKEN_FLUSH_LEN = 12

# 子图在 stream 里的 namespace 首段是节点名，用它区分是哪个域在产出 token。
AGENT_NODES = {"news_agent", "account_agent", "chitchat_agent"}


class ChatRequest(BaseModel):
    conversation_id: int = Field(..., alias="conversationId")
    message: str | None = None
    resume: bool | None = Field(None, description="对上一次 interrupt 的确认结果，传值时 message 可省略")

    model_config = ConfigDict(populate_by_name=True)


def sse(event: str, data: dict) -> str:
    """把一次事件按 SSE 协议格式化成前端可直接解析的字符串。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _text_of(message) -> str:
    """从 LangChain 消息对象里取出纯文本（content 可能是字符串或内容块列表）。"""
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""


def _agent_of_ns(namespace) -> str | None:
    """namespace 形如 ('news_agent:<task>', ...)，首段就是子图节点名。"""
    if not namespace:
        return None
    head = str(namespace[0]).split(":", 1)[0]
    return head if head in AGENT_NODES else None


def _serialize(conversation) -> dict:
    """把会话 ORM 对象转成前端需要的 JSON 字段。"""
    return {
        "id": conversation.id,
        "title": conversation.title,
        "createdAt": conversation.created_at.isoformat() if conversation.created_at else None,
        "updatedAt": conversation.updated_at.isoformat() if conversation.updated_at else None,
    }


@router.get("/conversations")
async def list_conversations(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """获取当前用户的全部会话列表。"""
    conversations = await conversation_crud.get_conversations(db, user.id)
    return success_response("获取会话列表成功", data=[_serialize(c) for c in conversations])


@router.post("/conversations")
async def create_conversation(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """新建一个空会话，返回它的 id 等信息供前端切换。"""
    conversation = await conversation_crud.create_conversation(db, user.id)
    return success_response("创建会话成功", data=_serialize(conversation))


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除会话，并同步清掉 Redis 里的对话状态。"""
    removed = await conversation_crud.delete_conversation(db, user.id, conversation_id)
    if not removed:
        raise HTTPException(status_code=404, detail="会话不存在")
    # adelete_thread 会删掉该 thread 下所有 namespace 的 checkpoint，包括子图。
    saver = await get_saver()
    await saver.adelete_thread(f"conv:{conversation_id}")
    return success_response("会话已删除")


@router.get("/conversations/{conversation_id}/messages")
async def get_conversation_messages(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """从 Redis checkpoint 反读该会话的用户可见问答历史。"""
    conversation = await conversation_crud.get_conversation(db, user.id, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="会话不存在")

    saver = await get_saver()
    checkpoint = await saver.aget_tuple(
        {"configurable": {"thread_id": f"conv:{conversation_id}"}}
    )
    if not checkpoint:
        return success_response("获取对话记录成功", data=[])

    # 主图只保存 Human 和每个子 Agent 的最终回复；跨域任务可能连续产生多条
    # assistant 消息，这里合并成一个气泡，避免刷新后出现多条重复回复。
    history: list[dict] = []
    values = (checkpoint.checkpoint or {}).get("channel_values", {}) or {}
    for message in values.get("messages", []):
        kind = type(message).__name__
        if kind == "HumanMessage":
            history.append({"role": "user", "content": _text_of(message)})
        elif kind == "AIMessage" and not getattr(message, "tool_calls", None):
            text = _text_of(message)
            if not text:
                continue
            if history and history[-1]["role"] == "assistant":
                history[-1]["content"] = f"{history[-1]['content']}\n\n{text}".strip()
            else:
                history.append({"role": "assistant", "content": text})
    return success_response("获取对话记录成功", data=history)


@router.post("/chat")
async def chat(
    body: ChatRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """核心对话接口：以 SSE 流式返回 token、工具过程、检索进度和确认请求。

    同一接口兼容两种请求：发新消息，或（带 resume）恢复上次被 interrupt 暂停的操作。
    """
    conversation = await conversation_crud.get_conversation(db, user.id, body.conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="会话不存在")
    if body.message is None and body.resume is None:
        raise HTTPException(status_code=400, detail="message 不能为空")

    thread_id = f"conv:{conversation.id}"

    async def event_stream():
        """边跑主图边把各类事件 yield 成 SSE。

        客户端断开时 Starlette 会取消这个生成器，CancelledError 会从 astream
        冒出来；这里不把它转成 error 事件，而是向上抛出让 Starlette 结束响应，
        同时在 finally 里关闭 agent 的事件迭代器。
        """
        agen = None
        interrupted = False
        try:
            # 首条消息落地后，用它的前 20 个字当会话标题
            if body.message and conversation.title == DEFAULT_TITLE:
                await conversation_crud.rename_conversation(
                    db, user.id, conversation.id, body.message[:TITLE_MAX_LEN]
                )

            agent = await build_agent()
            context = AgentContext(db=db, user=user)
            config = {"configurable": {"thread_id": thread_id}}
            payload = (
                Command(resume=body.resume)
                if body.resume is not None
                else {"messages": [("user", body.message)]}
            )

            buffer = ""
            # subgraphs=True 时事件形态是 (namespace, mode, payload)；
            # durability="exit" 保证客户端中断时不会留下半截 pending 节点。
            agen = agent.astream(
                payload,
                config=config,
                context=context,
                stream_mode=["messages", "updates", "custom"],
                subgraphs=True,
                durability="exit",
            )

            async for namespace, mode, chunk in agen:
                if mode == "messages":
                    message, meta = chunk
                    # 只转发子 Agent 内部 model 节点的 token；
                    # Guardrails / Supervisor / RAG 改写这些内部调用不冒泡给用户。
                    if meta.get("langgraph_node") != "model":
                        continue
                    if _agent_of_ns(namespace) is None:
                        continue
                    text = _text_of(message)
                    if text:
                        buffer += text
                        if len(buffer) >= TOKEN_FLUSH_LEN:
                            yield sse("token", {"text": buffer})
                            buffer = ""

                elif mode == "custom":
                    # 工具通过 stream_writer 旁路推来的结构化数据。
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("type") == "news_card":
                        yield sse("news", chunk["item"])
                    elif chunk.get("type") == "rag_progress":
                        yield sse(
                            "progress",
                            {
                                "stage": chunk.get("stage"),
                                "message": chunk.get("message"),
                                "agent": _agent_of_ns(namespace),
                            },
                        )

                elif mode == "updates":
                    # interrupt 会在子图 namespace 和根 namespace 各出现一次，只取根。
                    if "__interrupt__" in chunk:
                        if namespace:
                            continue
                        if buffer:
                            yield sse("token", {"text": buffer})
                            buffer = ""
                        interrupted = True
                        for item in chunk["__interrupt__"]:
                            value = item.value if hasattr(item, "value") else item
                            yield sse(
                                "interrupt",
                                {
                                    "question": value.get("question"),
                                    "action": value.get("action"),
                                },
                            )
                        continue

                    if not namespace:
                        # Guardrails 的拒绝话术不是 model 节点产生的，单独转发。
                        for node, update in chunk.items():
                            if node == "guardrail" and isinstance(update, dict):
                                for message in update.get("messages", []):
                                    text = _text_of(message)
                                    if text:
                                        yield sse("token", {"text": text})
                        continue

                    agent_name = _agent_of_ns(namespace)
                    if agent_name is None:
                        continue

                    for node, update in chunk.items():
                        messages = update.get("messages", []) if isinstance(update, dict) else []
                        if node == "model":
                            for message in messages:
                                for call in getattr(message, "tool_calls", None) or []:
                                    if buffer:
                                        yield sse("token", {"text": buffer})
                                        buffer = ""
                                    yield sse(
                                        "tool_start",
                                        {
                                            "name": call["name"],
                                            "args": call["args"],
                                            "agent": agent_name,
                                        },
                                    )
                        elif node == "tools":
                            for message in messages:
                                yield sse(
                                    "tool_end",
                                    {
                                        "name": getattr(message, "name", ""),
                                        "agent": agent_name,
                                    },
                                )

            if buffer:
                yield sse("token", {"text": buffer})
            if not interrupted:
                await conversation_crud.touch_conversation(db, user.id, conversation.id)
            yield sse("done", {"interrupted": interrupted})
        except asyncio.CancelledError:
            # 客户端点“停止”或直接断开：不要发 error，向上传播让 Starlette 收尾。
            raise
        except Exception as exc:  # noqa: BLE001 - 必须把异常转成 SSE 事件推给前端
            yield sse("error", {"message": str(exc)})
        finally:
            if agen is not None:
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    await agen.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
