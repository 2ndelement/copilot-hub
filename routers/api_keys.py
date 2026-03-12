"""API Key 管理路由（用户隔离 + Session 认证）。"""
import hashlib
import secrets
import time
from typing import Optional

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from config import API_KEY_DEFAULT_EXPIRE_DAYS, API_KEY_PREFIX
from routers.deps import AuthContext, SessionContext, db_dep, require_api_key, require_session

router = APIRouter(prefix="/keys", tags=["api-keys"])


def _generate_raw_key() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(24)

def _hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


class CreateKeyRequest(BaseModel):
    name: Optional[str] = None
    expire_days: Optional[int] = None

class CreateKeyResponse(BaseModel):
    api_key: str
    key_id: int
    key_prefix: str
    username: str
    expires_at: Optional[int]

class KeyInfo(BaseModel):
    id: int
    key_prefix: str
    name: Optional[str]
    is_active: bool
    expires_at: Optional[int]
    last_used_at: Optional[int]
    created_at: int
    username: str

class ResetKeyResponse(BaseModel):
    api_key: str
    key_id: int
    key_prefix: str


@router.post("/create", response_model=CreateKeyResponse)
async def create_key(
    req: CreateKeyRequest,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """为当前登录用户创建 API Key。"""
    raw_key = _generate_raw_key()
    key_hash = _hash_key(raw_key)
    key_prefix = raw_key[:12]

    expire_days = req.expire_days if req.expire_days is not None else API_KEY_DEFAULT_EXPIRE_DAYS
    expires_at = int(time.time()) + expire_days * 86400 if expire_days and expire_days > 0 else None

    # If user has an active Copilot account, grant 'all' scope by default
    async with db.execute(
        "SELECT COUNT(*) FROM github_accounts WHERE owner_user_id=? AND status!='inactive'",
        (sess.user_id,),
    ) as cnt_cur:
        cnt_row = await cnt_cur.fetchone()
    model_scope = "all" if (cnt_row and cnt_row[0] > 0) else "default"

    cursor = await db.execute(
        "INSERT INTO api_keys (user_id, key_hash, key_prefix, name, expires_at, model_scope) VALUES (?,?,?,?,?,?)",
        (sess.user_id, key_hash, key_prefix, req.name, expires_at, model_scope),
    )
    key_id = cursor.lastrowid
    await db.commit()

    return CreateKeyResponse(
        api_key=raw_key,
        key_id=key_id,
        key_prefix=key_prefix,
        username=sess.username,
        expires_at=expires_at,
    )


@router.get("/me", response_model=list[KeyInfo])
async def list_my_keys(
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute(
        """SELECT ak.id, ak.key_prefix, ak.name, ak.is_active,
                  ak.expires_at, ak.last_used_at, ak.created_at, u.username
             FROM api_keys ak JOIN users u ON u.id = ak.user_id
            WHERE ak.user_id = ?
            ORDER BY ak.created_at DESC""",
        (sess.user_id,),
    ) as cur:
        rows = await cur.fetchall()
    return [KeyInfo(**dict(r)) for r in rows]


@router.post("/{key_id}/reset", response_model=ResetKeyResponse)
async def reset_key(
    key_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute(
        "SELECT user_id, expires_at FROM api_keys WHERE id = ? AND is_active = 1", (key_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Key not found")
    if row["user_id"] != sess.user_id and not sess.is_admin:
        raise HTTPException(403, "Not your key")

    raw_key = _generate_raw_key()
    key_hash = _hash_key(raw_key)
    key_prefix = raw_key[:12]

    await db.execute(
        "UPDATE api_keys SET key_hash=?, key_prefix=?, last_used_at=NULL WHERE id=?",
        (key_hash, key_prefix, key_id),
    )
    await db.commit()
    return ResetKeyResponse(api_key=raw_key, key_id=key_id, key_prefix=key_prefix)


@router.post("/{key_id}/disable")
async def disable_key(
    key_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute("SELECT user_id FROM api_keys WHERE id=?", (key_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Key not found")
    if row["user_id"] != sess.user_id and not sess.is_admin:
        raise HTTPException(403, "Not your key")

    await db.execute("UPDATE api_keys SET is_active=0 WHERE id=?", (key_id,))
    await db.commit()
    return {"ok": True}


@router.post("/{key_id}/enable")
async def enable_key(
    key_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute("SELECT user_id FROM api_keys WHERE id=?", (key_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Key not found")
    if row["user_id"] != sess.user_id and not sess.is_admin:
        raise HTTPException(403, "Not your key")

    await db.execute("UPDATE api_keys SET is_active=1 WHERE id=?", (key_id,))
    await db.commit()
    return {"ok": True}


@router.get("/{key_id}/stats")
async def get_key_stats(
    key_id: int,
    days: int = 14,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """Return per-day usage for the last N days for a specific key."""
    async with db.execute("SELECT user_id FROM api_keys WHERE id=?", (key_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Key not found")
    if row["user_id"] != sess.user_id and not sess.is_admin:
        raise HTTPException(403, "Not your key")

    # Get daily totals for last N days
    async with db.execute(
        """SELECT date, SUM(total_requests) as requests, SUM(total_tokens) as tokens
           FROM usage_daily WHERE api_key_id=? AND date IS NOT NULL
           GROUP BY date ORDER BY date DESC LIMIT ?""",
        (key_id, days)
    ) as cur:
        rows = await cur.fetchall()

    # Also get overall totals
    async with db.execute(
        """SELECT COUNT(*) as total_calls, SUM(total_tokens) as total_tokens
           FROM usage_records WHERE api_key_id=?""",
        (key_id,)
    ) as cur:
        totals = await cur.fetchone()

    return {
        "total_calls": totals["total_calls"] or 0,
        "total_tokens": totals["total_tokens"] or 0,
        "daily": [{"date": r["date"], "requests": r["requests"], "tokens": r["tokens"]} for r in rows],
    }


@router.delete("/{key_id}")
async def delete_key(
    key_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    async with db.execute("SELECT user_id FROM api_keys WHERE id=?", (key_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Key not found")
    if row["user_id"] != sess.user_id and not sess.is_admin:
        raise HTTPException(403, "Not your key")

    await db.execute("DELETE FROM api_keys WHERE id=?", (key_id,))
    await db.commit()
    return {"ok": True}
