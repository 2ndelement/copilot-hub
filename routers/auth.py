"""账号注册路由：GitHub Device Flow 授权，注册 Copilot 账号至池中。"""
import asyncio
import logging
import time
from typing import Optional

import aiosqlite
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from crypto import encrypt, decrypt
from database import get_db
from routers.deps import SessionContext, db_dep, require_session
from services import github_auth, token_manager
import config as _config

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

_pending: dict[str, dict] = {}  # device_code → session dict

# httpx timeout for GitHub device-flow requests
_GH_TIMEOUT = httpx.Timeout(connect=15.0, read=30.0, write=10.0, pool=5.0)


def _gh_client() -> httpx.AsyncClient:
    """Create an httpx client that uses the current proxy config (same as shared client)."""
    proxy = _config.HTTPS_PROXY or None
    return httpx.AsyncClient(timeout=_GH_TIMEOUT, proxy=proxy)


def _cleanup_pending() -> None:
    """Remove expired / completed entries to avoid memory leak."""
    now = int(time.time())
    stale = [
        k for k, v in _pending.items()
        if v["status"] != "pending" or now > v["expires_at"] + 300
    ]
    for k in stale:
        _pending.pop(k, None)


class DeviceFlowStart(BaseModel):
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


class PollResult(BaseModel):
    status: str
    github_login: Optional[str] = None
    account_id: Optional[int] = None
    message: Optional[str] = None


@router.post("/device/start", response_model=DeviceFlowStart)
async def device_start(sess: SessionContext = Depends(require_session)):
    _cleanup_pending()
    try:
        async with _gh_client() as client:
            data = await github_auth.get_device_code(client)
    except (httpx.TimeoutException, httpx.ConnectError) as exc:
        logger.warning("GitHub device/code endpoint unreachable: %s", exc)
        raise HTTPException(
            status_code=503,
            detail="无法连接 GitHub 授权服务，请检查网络或代理配置后重试。"
        )
    except httpx.HTTPStatusError as exc:
        logger.warning("GitHub device/code returned error %s", exc.response.status_code)
        raise HTTPException(
            status_code=502,
            detail=f"GitHub 授权服务返回错误 ({exc.response.status_code})，请稍后重试。"
        )

    _pending[data["device_code"]] = {
        "interval": data["interval"],
        "expires_at": int(time.time()) + data["expires_in"],
        "status": "pending",
        "github_login": None,
        "account_id": None,
        "error": None,
        "owner_user_id": sess.user_id,
    }
    asyncio.create_task(
        _poll_and_register(data["device_code"], data["interval"]),
        name=f"device-poll-{data['device_code'][:8]}",
    )
    return data


async def _poll_and_register(device_code: str, interval: int) -> None:
    session = _pending.get(device_code)
    if not session:
        return

    try:
        async with _gh_client() as client:
            github_token = await github_auth.poll_access_token(client, device_code, interval)
            user_info = await github_auth.get_github_user(client, github_token)
            github_login = user_info["login"]

            # ── 验证 Copilot Pro 资格（必须有高级交互权限）────────────────
            try:
                await github_auth.get_copilot_token(client, github_token)
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 403:
                    logger.warning("Account %s has no Copilot subscription (403)", github_login)
                    if session:
                        session["status"] = "error"
                        session["error"] = (
                            f"账号 {github_login} 未开通 GitHub Copilot，"
                            "请先订阅 Copilot Pro 后再添加。"
                        )
                    return
                raise

            usage = await github_auth.get_copilot_usage(client, github_token)
            snapshots = usage.get("quota_snapshots") or {}
            has_premium = bool(snapshots.get("premium_interactions") or snapshots.get("premium"))
            # Business/Enterprise accounts may not have quota_snapshots but still have premium
            copilot_plan = usage.get("copilot_plan", "")
            FREE_PLANS = {"free", "free_limited_copilot", ""}
            if not has_premium and copilot_plan in FREE_PLANS:
                logger.warning("Account %s is on free Copilot plan (%s), rejecting", github_login, copilot_plan)
                if session:
                    session["status"] = "error"
                    session["error"] = (
                        f"账号 {github_login} 仅有免费版 Copilot，不支持高级交互（Premium Interactions）。"
                        "请升级到 Copilot Pro 后再添加。"
                    )
                return

        async with aiosqlite.connect(__import__("config").DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("PRAGMA foreign_keys=ON")
            owner_id = session.get("owner_user_id")

            # Atomic upsert — safe for concurrent device flows for the same account
            await db.execute(
                """
                INSERT INTO github_accounts (github_login, github_token_enc, account_type, owner_user_id)
                VALUES (?, ?, 'individual', ?)
                ON CONFLICT(github_login) DO UPDATE SET
                    github_token_enc = excluded.github_token_enc,
                    owner_user_id    = excluded.owner_user_id,
                    status           = 'active'
                """,
                (github_login, encrypt(github_token), owner_id),
            )
            await db.commit()

            async with db.execute(
                "SELECT id FROM github_accounts WHERE github_login = ?", (github_login,)
            ) as cur:
                row = await cur.fetchone()
            account_id = row["id"]

        await token_manager.register_account(
            account_id=account_id,
            github_login=github_login,
            github_token=github_token,
        )

        session["status"] = "success"
        session["github_login"] = github_login
        session["account_id"] = account_id
        logger.info("Account %s registered (id=%d, owner=%s)", github_login, account_id, owner_id)

        # Invalidate dashboard cache so accounts list reflects new account immediately
        from routers.dashboard import _usage_cache
        _usage_cache["ts"] = 0.0

        # Pre-warm avatar cache in background
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True,
                                         proxy=_config.HTTPS_PROXY or None) as client:
                avatar_resp = await client.get(f"https://avatars.githubusercontent.com/{github_login}?s=64")
            if avatar_resp.status_code == 200:
                from routers.avatar import _cache_path
                _cache_path(github_login).write_bytes(avatar_resp.content)
        except Exception:
            pass  # avatar warm is best-effort

    except Exception as exc:
        logger.error("Device flow failed: %s", exc)
        if session:
            session["status"] = "error"
            session["error"] = str(exc)


@router.get("/device/poll/{device_code}", response_model=PollResult)
async def device_poll(device_code: str):
    session = _pending.get(device_code)
    if not session:
        raise HTTPException(status_code=404, detail="Device code not found or expired")

    if int(time.time()) > session["expires_at"] and session["status"] == "pending":
        session["status"] = "error"
        session["error"] = "Authorization timed out"

    return PollResult(
        status=session["status"],
        github_login=session.get("github_login"),
        account_id=session.get("account_id"),
        message=session.get("error"),
    )


@router.get("/accounts")
async def list_accounts(
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """列出当前用户的 Copilot 账号；管理员可看全部。"""
    if sess.is_admin:
        query = """SELECT id, github_login, account_type, status, created_at, owner_user_id
                     FROM github_accounts ORDER BY created_at DESC"""
        params = ()
    else:
        query = """SELECT id, github_login, account_type, status, created_at, owner_user_id
                     FROM github_accounts WHERE owner_user_id=? ORDER BY created_at DESC"""
        params = (sess.user_id,)

    async with db.execute(query, params) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.delete("/accounts/{account_id}")
async def delete_account(
    account_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    # 非管理员只能删自己的账号
    async with db.execute(
        "SELECT owner_user_id FROM github_accounts WHERE id=?", (account_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "账号不存在")
    if not sess.is_admin and row["owner_user_id"] != sess.user_id:
        raise HTTPException(403, "无权操作")

    await db.execute("UPDATE github_accounts SET status='inactive' WHERE id=?", (account_id,))
    await db.commit()
    await token_manager.remove_account(account_id)
    # Invalidate dashboard cache so next fetch reflects new status immediately
    from routers.dashboard import _usage_cache
    _usage_cache["ts"] = 0.0
    return {"ok": True}


@router.delete("/accounts/{account_id}/permanent")
async def permanent_delete_account(
    account_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """Hard-delete an inactive account (owner or admin only)."""
    async with db.execute(
        "SELECT owner_user_id, status FROM github_accounts WHERE id=?", (account_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "账号不存在")
    if not sess.is_admin and row["owner_user_id"] != sess.user_id:
        raise HTTPException(403, "无权操作")
    if row["status"] == "active":
        raise HTTPException(400, "请先停用账号再删除")

    await db.execute("DELETE FROM github_accounts WHERE id=?", (account_id,))
    await db.commit()
    from routers.dashboard import _usage_cache
    _usage_cache["ts"] = 0.0
    return {"ok": True}


@router.post("/accounts/{account_id}/enable")
async def enable_account(
    account_id: int,
    sess: SessionContext = Depends(require_session),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """Re-enable a previously disabled account (owner or admin only)."""
    async with db.execute(
        "SELECT owner_user_id, status FROM github_accounts WHERE id=?", (account_id,)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "账号不存在")
    if not sess.is_admin and row["owner_user_id"] != sess.user_id:
        raise HTTPException(403, "无权操作")
    if row["status"] == "active":
        raise HTTPException(400, "账号已是启用状态")

    await db.execute("UPDATE github_accounts SET status='active' WHERE id=?", (account_id,))
    await db.commit()
    # Re-add to the token pool
    async with db.execute(
        "SELECT github_login, github_token_enc, account_type FROM github_accounts WHERE id=?",
        (account_id,)
    ) as cur:
        acct = await cur.fetchone()
    if acct:
        await token_manager.register_account(
            account_id, acct["github_login"], decrypt(acct["github_token_enc"]), acct["account_type"]
        )
    # Invalidate dashboard cache
    from routers.dashboard import _usage_cache
    _usage_cache["ts"] = 0.0
    return {"ok": True}
