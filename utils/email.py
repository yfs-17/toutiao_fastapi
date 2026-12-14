"""邮件发送抽象。

默认使用 ConsoleSender：验证码打印到后端日志，方便本地开发。
生产环境设置 MAIL_ENABLED=true 后使用 SMTP，可接 QQ 邮箱 SMTP、
阿里云 DirectMail 或其他标准 SMTP 服务。
"""
import logging
import os
from email.message import EmailMessage
from email.utils import formataddr

logger = logging.getLogger(__name__)

PURPOSE_LABELS = {
    "register": "注册",
    "login": "登录",
    "reset": "重置密码",
}


class EmailSender:
    async def send_code(self, to_email: str, code: str, purpose: str) -> None:
        raise NotImplementedError


class ConsoleEmailSender(EmailSender):
    """开发环境：不真的发邮件，把验证码打到日志。"""

    async def send_code(self, to_email: str, code: str, purpose: str) -> None:
        label = PURPOSE_LABELS.get(purpose, "验证")
        message = f"[DEV EMAIL] {label}验证码 -> {to_email}: {code}（5 分钟内有效）"
        logger.warning(message)
        print(message, flush=True)


class SmtpEmailSender(EmailSender):
    def __init__(self) -> None:
        self.host = os.getenv("SMTP_HOST", "")
        self.port = int(os.getenv("SMTP_PORT", "465"))
        self.username = os.getenv("SMTP_USER", "")
        self.password = os.getenv("SMTP_PASSWORD", "")
        self.from_addr = os.getenv("SMTP_FROM", self.username)
        self.from_name = os.getenv("SMTP_FROM_NAME", "头条新闻")
        self.use_ssl = os.getenv("SMTP_USE_SSL", "true").lower() in ("1", "true", "yes")
        self.start_tls = os.getenv("SMTP_START_TLS", "false").lower() in ("1", "true", "yes")

    async def send_code(self, to_email: str, code: str, purpose: str) -> None:
        import aiosmtplib

        label = PURPOSE_LABELS.get(purpose, "验证")
        message = EmailMessage()
        message["From"] = formataddr((self.from_name, self.from_addr))
        message["To"] = to_email
        message["Subject"] = f"【{self.from_name}】{label}验证码"
        message.set_content(
            f"你的{label}验证码是：{code}\n"
            f"验证码 5 分钟内有效，请勿泄露给他人。\n"
            f"如果不是你本人操作，请忽略这封邮件。"
        )

        await aiosmtplib.send(
            message,
            hostname=self.host,
            port=self.port,
            username=self.username or None,
            password=self.password or None,
            use_tls=self.use_ssl,
            start_tls=self.start_tls,
            timeout=10,
        )


_sender: EmailSender | None = None


def get_email_sender() -> EmailSender:
    global _sender
    if _sender is None:
        enabled = os.getenv("MAIL_ENABLED", "false").lower() in ("1", "true", "yes")
        _sender = SmtpEmailSender() if enabled else ConsoleEmailSender()
    return _sender
