"""用户登录/注册路由（Session Token 体系，独立于 Copilot API Key）。"""
import hashlib
import secrets
import time
from typing import Optional

import aiosqlite
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from database import get_db
from routers.deps import db_dep, require_session, SessionContext

router = APIRouter(prefix="/auth/user", tags=["user-auth"])

SESSION_TTL = 7 * 86400  # 7天


# ── 注册开关（公开接口，无需登录）───────────────────────────────────────────────

@router.get("/registration-status")
async def registration_status(db: aiosqlite.Connection = Depends(db_dep)):
    """返回当前是否开放注册（公开，无需鉴权）。"""
    async with db.execute("SELECT value FROM settings WHERE key='allow_registration'") as cur:
        row = await cur.fetchone()
    allowed = (row[0] != "0") if row else True
    return {"allow_registration": allowed}


# ── 模型 ───────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: Optional[str] = None

class LoginRequest(BaseModel):
    username: str
    password: str

class AuthResponse(BaseModel):
    session_token: str
    user_id: int
    username: str
    display_name: Optional[str]
    is_admin: bool
    expires_at: int

class UserInfo(BaseModel):
    user_id: int
    username: str
    display_name: Optional[str]
    is_admin: bool
    created_at: int

class UpdateProfileRequest(BaseModel):
    display_name: Optional[str] = None
    new_password: Optional[str] = None
    current_password: Optional[str] = None


# ── 工具 ───────────────────────────────────────────────────────────────────────

def _hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()

def _verify_password(pw: str, hashed: str) -> bool:
    return bcrypt.checkpw(pw.encode(), hashed.encode())

def _new_session_token() -> str:
    return "hub-sess-" + secrets.token_urlsafe(32)

def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# ── 注册 ───────────────────────────────────────────────────────────────────────

@router.post("/register", response_model=AuthResponse)
async def register(req: RegisterRequest, db: aiosqlite.Connection = Depends(db_dep)):
    # 检查注册开关（第一个用户始终允许注册，以避免锁死）
    async with db.execute("SELECT COUNT(*) FROM users") as cur:
        user_count = (await cur.fetchone())[0]
    if user_count > 0:
        async with db.execute("SELECT value FROM settings WHERE key='allow_registration'") as cur:
            row = await cur.fetchone()
        if row and row[0] == "0":
            raise HTTPException(403, "注册已关闭，请联系管理员")

    username = req.username.strip()
    if not username or len(username) < 2:
        raise HTTPException(400, "用户名至少2位")
    if not req.password or len(req.password) < 6:
        raise HTTPException(400, "密码至少6位")

    async with db.execute("SELECT id FROM users WHERE username=?", (username,)) as cur:
        if await cur.fetchone():
            raise HTTPException(409, "用户名已存在")

    pw_hash = _hash_password(req.password)
    # 第一个注册的用户自动成为管理员
    is_admin = 1 if user_count == 0 else 0

    cursor = await db.execute(
        "INSERT INTO users (username, password_hash, display_name, is_admin) VALUES (?,?,?,?)",
        (username, pw_hash, req.display_name or username, is_admin),
    )
    user_id = cursor.lastrowid

    raw_token = _new_session_token()
    token_hash = _hash_token(raw_token)
    expires_at = int(time.time()) + SESSION_TTL
    await db.execute(
        "INSERT INTO user_sessions (user_id, token_hash, expires_at) VALUES (?,?,?)",
        (user_id, token_hash, expires_at),
    )
    await db.commit()

    return AuthResponse(
        session_token=raw_token,
        user_id=user_id,
        username=username,
        display_name=req.display_name or username,
        is_admin=bool(is_admin),
        expires_at=expires_at,
    )


# ── 登录 ───────────────────────────────────────────────────────────────────────

@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, db: aiosqlite.Connection = Depends(db_dep)):
    async with db.execute(
        "SELECT id, password_hash, display_name, is_admin FROM users WHERE username=?",
        (req.username.strip(),),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(401, "用户名或密码错误")
    if not row["password_hash"] or not _verify_password(req.password, row["password_hash"]):
        raise HTTPException(401, "用户名或密码错误")

    user_id = row["id"]
    raw_token = _new_session_token()
    token_hash = _hash_token(raw_token)
    expires_at = int(time.time()) + SESSION_TTL
    await db.execute(
        "INSERT INTO user_sessions (user_id, token_hash, expires_at) VALUES (?,?,?)",
        (user_id, token_hash, expires_at),
    )
    await db.commit()

    return AuthResponse(
        session_token=raw_token,
        user_id=user_id,
        username=req.username.strip(),
        display_name=row["display_name"],
        is_admin=bool(row["is_admin"]),
        expires_at=expires_at,
    )


# ── 获取当前用户信息 ────────────────────────────────────────────────────────────

@router.get("/me", response_model=UserInfo)
async def get_me(sess: SessionContext = Depends(require_session)):
    return UserInfo(
        user_id=sess.user_id,
        username=sess.username,
        display_name=sess.display_name,
        is_admin=sess.is_admin,
        created_at=sess.created_at,
    )


@router.get("/account-status")
async def account_status(
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回当前用户是否已向池中贡献 GitHub 账号。"""
    async with db.execute(
        "SELECT COUNT(*) as cnt FROM github_accounts WHERE owner_user_id = ? AND status != 'inactive'",
        (sess.user_id,),
    ) as cur:
        row = await cur.fetchone()
    has_account = bool(row and row["cnt"] > 0)
    return {"has_github_account": has_account, "count": row["cnt"] if row else 0}


# ── 登出 ───────────────────────────────────────────────────────────────────────

@router.post("/logout")
async def logout(
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    await db.execute("DELETE FROM user_sessions WHERE user_id=?", (sess.user_id,))
    await db.commit()
    return {"ok": True}


# ── 修改个人信息 ──────────────────────────────────────────────────────────────

@router.patch("/profile")
async def update_profile(
    req: UpdateProfileRequest,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """修改昵称或密码。修改密码时需提供当前密码。"""
    async with db.execute("SELECT password_hash FROM users WHERE id=?", (sess.user_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "用户不存在")

    if req.new_password:
        if not req.current_password:
            raise HTTPException(400, "修改密码需提供当前密码")
        if not _verify_password(req.current_password, row["password_hash"]):
            raise HTTPException(400, "当前密码错误")
        new_hash = _hash_password(req.new_password)
        await db.execute("UPDATE users SET password_hash=? WHERE id=?", (new_hash, sess.user_id))

    if req.display_name is not None:
        await db.execute("UPDATE users SET display_name=? WHERE id=?", (req.display_name.strip(), sess.user_id))

    await db.commit()
    return {"ok": True}
