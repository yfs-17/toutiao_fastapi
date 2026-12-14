"""邮箱验证码的生成、存储与校验。

验证码只存 SHA-256 哈希，5 分钟过期；同时做邮箱发送冷却和 IP 每日上限。
Redis 使用业务缓存所在的 DB 1，和 LangGraph checkpoint 的 DB 0 隔离。
"""
import hashlib
import json
import secrets
from datetime import date

from config.cache_config import redis_client

CODE_TTL_SECONDS = 300
MAX_ATTEMPTS = 5
SEND_COOLDOWN_SECONDS = 60
IP_DAILY_LIMIT = 30


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _code_key(purpose: str, email: str) -> str:
    return f"auth:code:{purpose}:{email}"


def _cooldown_key(purpose: str, email: str) -> str:
    return f"auth:cooldown:{purpose}:{email}"


def _ip_key(ip: str) -> str:
    return f"auth:ip:{ip}:{date.today().isoformat()}"


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


async def check_send_allowed(email: str, purpose: str, ip: str) -> tuple[bool, int, str]:
    """返回 (是否允许, HTTP 状态码, 提示)。状态码 200 表示允许。"""
    try:
        if await redis_client.exists(_cooldown_key(purpose, email)):
            return False, 429, "发送过于频繁，请稍后再试"

        ip_key = _ip_key(ip or "unknown")
        count = await redis_client.incr(ip_key)
        if count == 1:
            await redis_client.expire(ip_key, 86400)
        if count > IP_DAILY_LIMIT:
            return False, 429, "今日验证码发送次数过多，请明天再试"

        return True, 200, ""
    except Exception:
        return False, 503, "验证码服务暂不可用，请稍后重试"


async def issue_code(email: str, purpose: str) -> str:
    """生成 6 位验证码并写入 Redis，返回明文验证码用于发送邮件。"""
    email = normalize_email(email)
    code = f"{secrets.randbelow(1_000_000):06d}"
    payload = json.dumps({"hash": _hash_code(code), "attempts": 0})

    await redis_client.set(_code_key(purpose, email), payload, ex=CODE_TTL_SECONDS)
    await redis_client.set(
        _cooldown_key(purpose, email),
        "1",
        ex=SEND_COOLDOWN_SECONDS,
    )
    return code


async def verify_code(email: str, purpose: str, code: str) -> tuple[bool, str]:
    """校验验证码；成功即删除，失败累计次数，超过上限作废。"""
    email = normalize_email(email)
    key = _code_key(purpose, email)

    try:
        raw = await redis_client.get(key)
    except Exception:
        return False, "验证码服务暂不可用，请稍后重试"

    if not raw:
        return False, "验证码已过期，请重新获取"

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        await redis_client.delete(key)
        return False, "验证码无效，请重新获取"

    if int(data.get("attempts", 0)) >= MAX_ATTEMPTS:
        await redis_client.delete(key)
        return False, "验证码错误次数过多，请重新获取"

    if not secrets.compare_digest(data.get("hash", ""), _hash_code(code)):
        data["attempts"] = int(data.get("attempts", 0)) + 1
        ttl = await redis_client.ttl(key)
        if ttl and ttl > 0:
            await redis_client.set(key, json.dumps(data), ex=ttl)
        return False, "验证码错误"

    await redis_client.delete(key)
    return True, ""
