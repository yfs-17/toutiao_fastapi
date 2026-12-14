"""消息提取的小工具，避免 router / subagent / RAG 各写一份。"""
from langchain_core.messages import AIMessage, HumanMessage


def message_text(message) -> str:
    """取出消息的纯文本。content 可能是字符串，也可能是内容块列表。"""
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict):
                text = part.get("text")
                if text:
                    parts.append(str(text))
        return "".join(parts)
    return ""


def is_human(message) -> bool:
    return isinstance(message, HumanMessage)


def is_ai(message) -> bool:
    return isinstance(message, AIMessage)


def visible_messages(messages) -> list:
    """只保留能展示给模型 / 用户的对话消息。

    - HumanMessage：用户输入；
    - 不带 tool_calls 且有文本的 AIMessage：某个子 Agent 的最终结论。
    工具调用中间态和 ToolMessage 全部丢弃，防止主历史越滚越大。
    """
    result = []
    for message in messages or []:
        if is_human(message):
            result.append(message)
        elif is_ai(message) and not getattr(message, "tool_calls", None):
            if message_text(message).strip():
                result.append(message)
    return result


def last_final_ai(messages):
    """从子图输出里找最后一条真正给用户看的 AI 消息。"""
    for message in reversed(list(messages or [])):
        if is_ai(message) and not getattr(message, "tool_calls", None):
            if message_text(message).strip():
                return message
    return None


def last_human_text(messages) -> str:
    for message in reversed(list(messages or [])):
        if is_human(message):
            return message_text(message).strip()
    return ""


def history_texts(messages, limit: int = 6) -> list[str]:
    """给 Query Rewrite 用的最近对话文本。

    当前用户问题会单独传给改写节点，这里先把它排除，避免重复。
    """
    visible = visible_messages(messages)
    if visible and is_human(visible[-1]):
        visible = visible[:-1]
    lines = []
    for message in visible[-limit:]:
        role = "用户" if is_human(message) else "助手"
        text = message_text(message).strip()
        if text:
            lines.append(f"{role}：{text}")
    return lines
