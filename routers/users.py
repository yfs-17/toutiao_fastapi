from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from config.db_config import get_db
from models.users import User
from schemas.users import (
    LoginByCodeRequest,
    LoginRequest,
    RegisterByEmailRequest,
    ResetPasswordRequest,
    SendCodeRequest,
    UserAuthResponse,
    UserInfoResponse,
    UserUpdatePassword,
    UserUpdateRequest,
)
from crud import users
from utils import security
from utils.auth import get_current_user, parse_token
from utils.email import get_email_sender
from utils.response import success_response
from utils.verification import (
    check_send_allowed,
    issue_code,
    normalize_email,
    verify_code,
)

router = APIRouter(prefix="/api/user", tags=["users"])


def _auth_response(user: User, token: str) -> UserAuthResponse:
    return UserAuthResponse(
        token=token,
        userInfo=UserInfoResponse.model_validate(user),
    )


@router.post("/send-code")
async def send_code(
    data: SendCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """发送邮箱验证码，purpose 支持 register / login / reset。"""
    email = normalize_email(str(data.email))

    if data.purpose == "register":
        if await users.get_user_by_email(db, email):
            raise HTTPException(status_code=400, detail="该邮箱已注册")

    # 对登录/重置密码不暴露邮箱是否存在；不存在时也返回成功，但不发码。
    user = None
    if data.purpose in ("login", "reset"):
        user = await users.get_user_by_email(db, email)

    allowed, status_code, message = await check_send_allowed(
        email,
        data.purpose,
        request.client.host if request.client else "unknown",
    )
    if not allowed:
        raise HTTPException(status_code=status_code, detail=message)

    if data.purpose in ("login", "reset") and user is None:
        return success_response("如果邮箱已注册，验证码已发送")

    try:
        verification_code = await issue_code(email, data.purpose)
        await get_email_sender().send_code(email, verification_code, data.purpose)
    except Exception:
        raise HTTPException(status_code=503, detail="验证码发送失败，请稍后重试")

    return success_response("验证码已发送")


@router.post("/register")
async def register(
    user_data: RegisterByEmailRequest,
    db: AsyncSession = Depends(get_db),
):
    """邮箱验证码注册；注册成功直接返回登录 token。"""
    email = normalize_email(str(user_data.email))

    if await users.get_user_by_email(db, email):
        raise HTTPException(status_code=400, detail="该邮箱已注册")

    ok, message = await verify_code(email, "register", user_data.code)
    if not ok:
        raise HTTPException(status_code=400, detail=message)

    user = await users.create_user_by_email(db, email, user_data.password)
    token = await users.create_token(db, user.id)
    return success_response(
        message="注册成功",
        data=_auth_response(user, token),
    )


@router.post("/login")
async def login(
    user_data: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    """QQ 邮箱 + 密码登录。"""
    email = normalize_email(str(user_data.email))

    user = await users.get_user_by_email(db, email)
    if not user or not security.verify_password(user_data.password, user.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="邮箱或密码错误")

    token = await users.create_token(db, user.id)
    return success_response(
        message="登录成功",
        data=_auth_response(user, token),
    )


@router.post("/login-by-code")
async def login_by_code(
    user_data: LoginByCodeRequest,
    db: AsyncSession = Depends(get_db),
):
    """忘记密码场景：邮箱验证码直接登录。"""
    email = normalize_email(str(user_data.email))
    user = await users.get_user_by_email(db, email)
    ok, _ = await verify_code(email, "login", user_data.code)
    if not user or not ok:
        raise HTTPException(status_code=400, detail="验证码错误或已过期")

    token = await users.create_token(db, user.id)
    return success_response(
        message="登录成功",
        data=_auth_response(user, token),
    )


@router.post("/reset-password")
async def reset_password(
    user_data: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    """邮箱验证码重置密码；成功后旧 token 全部失效。"""
    email = normalize_email(str(user_data.email))
    user = await users.get_user_by_email(db, email)
    ok, _ = await verify_code(email, "reset", user_data.code)
    if not user or not ok:
        raise HTTPException(status_code=400, detail="验证码错误或已过期")

    await users.set_password(db, user, user_data.new_password)
    return success_response("密码重置成功，请重新登录")


@router.get("/info")
async def get_user_info(user: User = Depends(get_current_user)):
    return success_response("获取用户信息成功", UserInfoResponse.model_validate(user))


@router.put("/update")
async def update_user_info(
    user_data: UserUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    updated_user = await users.update_user(db, user.username, user_data)
    return success_response("修改用户信息成功", updated_user)


@router.put("/password")
async def update_user_password(
    user_data: UserUpdatePassword,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    success = await users.update_password(
        db,
        user,
        user_data.new_password,
        user_data.old_password,
    )
    if not success:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="原密码不正确")
    return success_response("密码修改成功")


@router.post("/logout")
async def logout(
    authorization: str = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
):
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    await users.delete_token(db, parse_token(authorization))
    return success_response("已退出登录")
