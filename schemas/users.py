from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

# 只允许 QQ 邮箱注册/登录
QQ_EMAIL_DOMAINS = {"qq.com", "foxmail.com"}


class QQEmailModel(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _validate_qq_email(cls, value: str) -> str:
        email = value.strip().lower()
        domain = email.rsplit("@", 1)[-1]
        if domain not in QQ_EMAIL_DOMAINS:
            raise ValueError("只支持 QQ 邮箱（@qq.com 或 @foxmail.com）")
        return email


class LoginRequest(QQEmailModel):
    """QQ 邮箱 + 密码登录。"""

    password: str = Field(..., min_length=1, max_length=64, description="密码")


class RegisterRequest(BaseModel):
    """兼容旧接口的注册模型；新注册请使用 RegisterByEmailRequest。"""

    username: str = Field(..., min_length=3, max_length=50, description="用户名")
    password: str = Field(..., min_length=6, max_length=64, description="密码")


class SendCodeRequest(QQEmailModel):
    purpose: Literal["register", "login", "reset"]


class RegisterByEmailRequest(QQEmailModel):
    password: str = Field(..., min_length=8, max_length=64, description="密码")
    code: str = Field(..., min_length=6, max_length=6, description="邮箱验证码")


class LoginByCodeRequest(QQEmailModel):
    code: str = Field(..., min_length=6, max_length=6, description="邮箱验证码")


class ResetPasswordRequest(QQEmailModel):
    code: str = Field(..., min_length=6, max_length=6, description="邮箱验证码")
    new_password: str = Field(
        ...,
        alias="newPassword",
        min_length=8,
        max_length=64,
        description="新密码",
    )


class UserInfoBase(BaseModel):
    """
    用户信息基础数据模型
    """

    nickname: Optional[str] = Field(None, max_length=50, description="昵称")
    avatar: Optional[str] = Field(None, max_length=255, description="头像URL")
    gender: Optional[str] = Field(None, max_length=10, description="性别")
    bio: Optional[str] = Field(None, max_length=500, description="个人简介")


class UserInfoResponse(UserInfoBase):
    id: int
    username: str
    email: Optional[str] = None
    email_verified: bool = False

    model_config = ConfigDict(from_attributes=True)


class UserAuthResponse(BaseModel):
    token: str
    user_info: UserInfoResponse = Field(..., alias="userInfo")

    model_config = ConfigDict(
        populate_by_name=True,
        from_attributes=True,
    )


class UserUpdateRequest(BaseModel):
    nickname: Optional[str] = None
    avatar: Optional[str] = None
    gender: Optional[str] = None
    bio: Optional[str] = None
    phone: Optional[str] = None


class UserUpdatePassword(BaseModel):
    old_password: str = Field(..., alias="oldPassword", description="旧密码")
    new_password: str = Field(..., alias="newPassword", min_length=8, max_length=64)
