import os

from langchain.chat_models import init_chat_model

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_MODEL_PROVIDER = "deepseek"


def get_llm(temperature: float = 0.3, max_tokens: int | None = None):
    """构造 DeepSeek 的对话模型实例。

    使用 deepseek-chat 而非 deepseek-reasoner，因为只有前者支持 function calling。
    Guardrails / Supervisor 这类分类任务用 temperature=0，减少路由抖动；
    改写查询时限制 max_tokens，避免模型输出一大段解释。
    """
    kwargs = {
        "model": os.getenv("DEEPSEEK_MODEL", DEFAULT_MODEL),
        "model_provider": os.getenv("DEEPSEEK_MODEL_PROVIDER", DEFAULT_MODEL_PROVIDER),
        "api_key": os.getenv("DEEPSEEK_API_KEY"),
        "base_url": os.getenv("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL),
        "temperature": temperature,
        "max_retries": 2,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    return init_chat_model(**kwargs)
