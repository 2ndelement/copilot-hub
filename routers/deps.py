"""FastAPI 依赖注入：数据库连接 + API Key 校验 + Session Token 校验。"""
import hashlib
import time
from typing import AsyncGenerator, NamedTuple, Optional

import aiosqlite
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from config import DB_PATH

# ── API Key 内存缓存（TTL=60s，避免每请求 3 次 DB 查询）────────────────────────
_API_KEY_CACHE: dict[str, tuple[float, "AuthContext | None"]] = {}
_API_KEY_CACHE_TTL = 60.0  # seconds

def _cache_get(key_hash: str) -> "AuthContext | None | str":
    """返回 AuthContext（命中）、None（未命中/过期）或 'invalid'（已知无效 key）。"""
    entry = _API_KEY_CACHE.get(key_hash)
    if entry is None:
        return None
    ts, ctx = entry
    if time.time() - ts > _API_KEY_CACHE_TTL:
        del _API_KEY_CACHE[key_hash]
        return None
    return ctx  # may be 'invalid' string or AuthContext

def _cache_set(key_hash: str, ctx: "AuthContext | str"):
    _API_KEY_CACHE[key_hash] = (time.time(), ctx)

def invalidate_api_key_cache(key_hash: str):
    """当 key 被禁用/删除时主动失效缓存。"""
    _API_KEY_CACHE.pop(key_hash, None)
from database import get_db

# ── DB 依赖 ───────────────────────────────────────────────────────────────────

async def db_dep() -> AsyncGenerator[aiosqlite.Connection, None]:
    async with get_db() as db:
        await db.execute("PRAGMA foreign_keys=ON")
        db.row_factory = aiosqlite.Row
        yield db


# ── API Key 校验 ──────────────────────────────────────────────────────────────

_api_key_header = APIKeyHeader(name="Authorization", auto_error=False)
_api_key_header_xapikey = APIKeyHeader(name="x-api-key", auto_error=False)


class AuthContext(NamedTuple):
    api_key_id: int
    user_id: int
    username: str
    has_github_account: bool = False  # True if user has at least one active Copilot account


async def require_api_key(
    authorization: str | None = Security(_api_key_header),
    x_api_key: str | None = Security(_api_key_header_xapikey),
    db: aiosqlite.Connection = Depends(db_dep),
) -> AuthContext:
    """验证 API Key。支持两种格式：
    - Authorization: Bearer lab-sk-xxx  (OpenAI 风格)
    - x-api-key: lab-sk-xxx             (Anthropic 风格)
    """
    raw_key = x_api_key or authorization
    if not raw_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing API key")

    if raw_key.startswith("Bearer "):
        raw_key = raw_key[7:]

    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    now = int(time.time())

    # ── 缓存命中快路径 ─────────────────────────────────────────────────────────
    cached = _cache_get(key_hash)
    if cached == "invalid":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    if isinstance(cached, AuthContext):
        # 后台异步刷新 last_used_at（fire-and-forget，不阻塞响应）
        import asyncio as _asyncio
        async def _update_last_used():
            async with aiosqlite.connect(DB_PATH) as _db:
                await _db.execute("UPDATE api_keys SET last_used_at=? WHERE id=?", (now, cached.api_key_id))
                await _db.commit()
        _asyncio.create_task(_update_last_used())
        return cached

    # ── 缓存未命中，查 DB ─────────────────────────────────────────────────────
    async with db.execute(
        """SELECT ak.id, ak.user_id, ak.is_active, ak.expires_at, ak.model_scope, u.username
             FROM api_keys ak
             JOIN users u ON u.id = ak.user_id
            WHERE ak.key_hash = ?""",
        (key_hash,),
    ) as cur:
        row = await cur.fetchone()

    if not row:
        _cache_set(key_hash, "invalid")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    if not row["is_active"]:
        _cache_set(key_hash, "invalid")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key is disabled")
    if row["expires_at"] and row["expires_at"] < now:
        _cache_set(key_hash, "invalid")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key expired")

    model_scope = row["model_scope"] if row["model_scope"] else "default"
    # model_scope='all' grants full access regardless of contributed accounts
    if model_scope == "all":
        has_github = True
    else:
        async with db.execute(
            "SELECT COUNT(*) FROM github_accounts WHERE owner_user_id = ? AND status != 'inactive'",
            (row["user_id"],),
        ) as cnt_cur:
            cnt_row = await cnt_cur.fetchone()
        has_github = bool(cnt_row and cnt_row[0] > 0)

    await db.execute(
        "UPDATE api_keys SET last_used_at = ? WHERE id = ?",
        (now, row["id"]),
    )
    await db.commit()

    ctx = AuthContext(api_key_id=row["id"], user_id=row["user_id"], username=row["username"],
                      has_github_account=has_github)
    _cache_set(key_hash, ctx)
    return ctx


# ── Session Token 校验（前端用户登录态）────────────────────────────────────────

class SessionContext(NamedTuple):
    user_id: int
    username: str
    display_name: Optional[str]
    is_admin: bool
    created_at: int


async def require_session(
    request: Request,
    db: aiosqlite.Connection = Depends(db_dep),
) -> SessionContext:
    """从 X-Session-Token header 校验用户登录态。"""
    raw_token = request.headers.get("X-Session-Token")
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")

    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    now = int(time.time())

    async with db.execute(
        """SELECT u.id, u.username, u.display_name, u.is_admin, u.created_at
             FROM user_sessions s
             JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ?""",
        (token_hash, now),
    ) as cur:
        row = await cur.fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session 已过期，请重新登录")

    # created_at may be stored as ISO string in legacy rows — normalise to int
    raw_ts = row["created_at"]
    if isinstance(raw_ts, str):
        import datetime as _dt
        try:
            raw_ts = int(_dt.datetime.fromisoformat(raw_ts).timestamp())
        except Exception:
            raw_ts = 0

    return SessionContext(
        user_id=row["id"],
        username=row["username"],
        display_name=row["display_name"],
        is_admin=bool(row["is_admin"]),
        created_at=raw_ts,
    )


async def require_admin(sess: SessionContext = Depends(require_session)) -> SessionContext:
    """要求管理员权限。"""
    if not sess.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return sess


class HubAuthContext(NamedTuple):
    """统一的 Hub 鉴权上下文，接受 session token 或 API key。"""
    user_id: int
    has_github_account: bool


async def require_hub_auth(
    request: Request,
    db: aiosqlite.Connection = Depends(db_dep),
) -> HubAuthContext:
    """接受 session token 或 API key，用于 /hub/* 公共接口。"""
    # 1. 优先尝试 session token（前端登录用户）
    raw_token = request.headers.get("X-Session-Token")
    if raw_token:
        token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
        now = int(time.time())
        async with db.execute(
            "SELECT u.id FROM user_sessions s JOIN users u ON u.id = s.user_id "
            "WHERE s.token_hash = ? AND s.expires_at > ?",
            (token_hash, now),
        ) as cur:
            row = await cur.fetchone()
        if row:
            uid = row["id"] if hasattr(row, "__getitem__") else row[0]
            async with db.execute(
                "SELECT COUNT(*) FROM github_accounts WHERE owner_user_id=? AND status!='inactive'",
                (uid,),
            ) as cnt:
                cnt_row = await cnt.fetchone()
            has_gh = bool(cnt_row and cnt_row[0] > 0)
            return HubAuthContext(user_id=uid, has_github_account=has_gh)

    # 2. 降级到 API key（利用缓存）
    authorization = request.headers.get("Authorization")
    x_api_key = request.headers.get("x-api-key")
    raw_key = x_api_key or authorization
    if raw_key:
        if raw_key.startswith("Bearer "):
            raw_key = raw_key[7:]
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        now = int(time.time())
        cached = _cache_get(key_hash)
        if isinstance(cached, AuthContext):
            return HubAuthContext(user_id=cached.user_id, has_github_account=cached.has_github_account)
        if cached != "invalid":
            async with db.execute(
                "SELECT ak.id, ak.user_id, ak.is_active, ak.expires_at "
                "FROM api_keys ak WHERE ak.key_hash = ?",
                (key_hash,),
            ) as cur:
                row = await cur.fetchone()
            if row and row["is_active"] and not (row["expires_at"] and row["expires_at"] < now):
                uid = row["user_id"]
                async with db.execute(
                    "SELECT COUNT(*) FROM github_accounts WHERE owner_user_id=? AND status!='inactive'",
                    (uid,),
                ) as cnt:
                    cnt_row = await cnt.fetchone()
                has_gh = bool(cnt_row and cnt_row[0] > 0)
                return HubAuthContext(user_id=uid, has_github_account=has_gh)

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或 API Key 无效")
