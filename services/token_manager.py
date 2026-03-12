"""Copilot Token 内存池管理器 + 后台自动刷新。

每个 github_account 拥有一个独立的 copilot_token 缓存条目。
启动时从 DB 恢复账号列表，后台逐一刷新 token。
"""
import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import httpx

import aiosqlite
from config import DB_PATH
from crypto import decrypt
from services.github_auth import get_copilot_token, get_copilot_usage

logger = logging.getLogger(__name__)

# ── 数据结构 ──────────────────────────────────────────────────────────────────

@dataclass
class AccountEntry:
    account_id: int
    github_login: str
    github_token: str           # 解密后的明文 github token
    account_type: str           # individual / business / enterprise
    copilot_token: Optional[str] = None
    expires_at: int = 0         # unix timestamp
    refresh_in: int = 1800      # 刷新间隔秒数
    status: str = "active"      # active / rate_limited / error / inactive
    last_429_at: int = 0
    quota_remaining: Optional[int] = None   # premium 请求剩余量（None = 未知/无限制）
    quota_unlimited: bool = False            # True = 无限额度，不参与配额感知
    _refresh_task: Optional[asyncio.Task] = field(default=None, repr=False)
    _consecutive_errors: int = field(default=0, repr=False)  # 连续刷新失败次数


# ── 全局 token 池 ─────────────────────────────────────────────────────────────

_pool: dict[int, AccountEntry] = {}           # account_id → AccountEntry
_shared_client: Optional[httpx.AsyncClient] = None
_own_client: Optional[httpx.AsyncClient] = None   # 独立于代理流量的 token 刷新专用客户端


def get_pool() -> dict[int, AccountEntry]:
    return _pool


def get_entry(account_id: int) -> Optional[AccountEntry]:
    return _pool.get(account_id)


# ── 内部刷新逻辑 ──────────────────────────────────────────────────────────────

async def _refresh_token_for(entry: AccountEntry) -> None:
    """刷新单个账号的 copilot_token，并更新 DB 缓存。"""
    global _own_client
    # 使用独立客户端，避免与代理流量共享连接池导致 PoolTimeout
    client = _own_client or _shared_client
    try:
        data = await get_copilot_token(client, entry.github_token)
        entry.copilot_token = data["token"]
        entry.expires_at = data["expires_at"]
        entry.refresh_in = data.get("refresh_in", 1800)
        entry.status = "active"
        entry._consecutive_errors = 0
        logger.info("Copilot token refreshed for %s", entry.github_login)

        # 将 token + 过期时间写回 DB（可选缓存，重启恢复用）
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                """UPDATE github_accounts
                      SET copilot_token = ?,
                          copilot_token_expires_at = ?,
                          status = 'active'
                    WHERE id = ?""",
                (entry.copilot_token, entry.expires_at, entry.account_id),
            )
            await db.commit()
    except httpx.HTTPStatusError as exc:
        entry._consecutive_errors += 1
        status_code = exc.response.status_code
        if status_code == 403:
            # 账号无 Copilot 订阅，永久停止
            entry.status = "error"
            logger.error("Account %s has no Copilot subscription (403), marking error", entry.github_login)
            try:
                async with aiosqlite.connect(DB_PATH) as db:
                    await db.execute("UPDATE github_accounts SET status='error' WHERE id=?", (entry.account_id,))
                    await db.commit()
            except Exception:
                pass
            raise  # Re-raise so _refresh_loop can stop
        else:
            # 其他 HTTP 错误（4xx/5xx）：暂时标记内存状态，连续失败 5 次才写 DB
            entry.status = "error"
            logger.error("Failed to refresh token for %s (HTTP %d): %s | consecutive=%d",
                         entry.github_login, status_code, exc, entry._consecutive_errors)
            if entry._consecutive_errors >= 5:
                try:
                    async with aiosqlite.connect(DB_PATH) as db:
                        await db.execute("UPDATE github_accounts SET status='error' WHERE id=?", (entry.account_id,))
                        await db.commit()
                except Exception:
                    pass
    except (httpx.TimeoutException, httpx.PoolTimeout, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
        entry._consecutive_errors += 1
        # 瞬时网络错误（超时/连接失败）：只在内存中标记，不写 DB，不永久停止
        # 下次 refresh_loop 会重试，网络恢复后自动恢复
        entry.status = "error"
        logger.warning("Transient network error for %s: %s | type=%s | consecutive=%d (will retry)",
                       entry.github_login, exc, type(exc).__name__, entry._consecutive_errors)
    except Exception as exc:
        entry._consecutive_errors += 1
        # 其他未知错误：只标记内存，连续失败 5 次才写 DB
        entry.status = "error"
        logger.error("Failed to refresh token for %s: %s | type=%s | consecutive=%d",
                     entry.github_login, exc, type(exc).__name__, entry._consecutive_errors, exc_info=True)
        if entry._consecutive_errors >= 5:
            try:
                async with aiosqlite.connect(DB_PATH) as db:
                    await db.execute("UPDATE github_accounts SET status='error' WHERE id=?", (entry.account_id,))
                    await db.commit()
            except Exception:
                pass


async def _refresh_loop(entry: AccountEntry) -> None:
    """每隔 (refresh_in - 60) 秒刷新一次，持续运行直到任务取消。
    403 Forbidden 表示账号没有 Copilot 订阅，永久停止刷新。
    """
    try:
        # 先立即刷新一次
        await _refresh_token_for(entry)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            logger.warning("Stopping refresh loop for %s: no Copilot subscription (403)", entry.github_login)
            return
        # Other HTTP errors — continue looping, might be transient
    except Exception:
        pass  # Other errors handled inside _refresh_token_for
    while True:
        # 连续失败时快速重试（30s），否则按正常 token 有效期刷新
        if entry._consecutive_errors > 0:
            sleep_sec = 30
        else:
            sleep_sec = max(entry.refresh_in - 60, 60)
        await asyncio.sleep(sleep_sec)
        try:
            await _refresh_token_for(entry)
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 403:
                logger.warning("Stopping refresh loop for %s: no Copilot subscription (403)", entry.github_login)
                return
        except Exception:
            pass


# ── 池管理 API ────────────────────────────────────────────────────────────────

async def register_account(
    account_id: int,
    github_login: str,
    github_token: str,
    account_type: str = "individual",
) -> AccountEntry:
    """向池中添加并启动一个新账号的 token 刷新循环。"""
    if account_id in _pool:
        return _pool[account_id]

    entry = AccountEntry(
        account_id=account_id,
        github_login=github_login,
        github_token=github_token,
        account_type=account_type,
    )
    _pool[account_id] = entry
    task = asyncio.create_task(_refresh_loop(entry), name=f"refresh-{github_login}")
    entry._refresh_task = task
    return entry


async def remove_account(account_id: int) -> None:
    """从池中移除账号，取消刷新任务。"""
    entry = _pool.pop(account_id, None)
    if entry and entry._refresh_task:
        entry._refresh_task.cancel()


async def mark_rate_limited(account_id: int, cooldown: int = 60) -> None:
    """标记账号触发 429，冷却 cooldown 秒后恢复。"""
    entry = _pool.get(account_id)
    if not entry:
        return
    entry.status = "rate_limited"
    entry.last_429_at = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE github_accounts SET status='rate_limited', last_429_at=? WHERE id=?",
            (entry.last_429_at, account_id),
        )
        await db.commit()

    async def _restore():
        await asyncio.sleep(cooldown)
        if _pool.get(account_id) is entry:
            entry.status = "active"
            async with aiosqlite.connect(DB_PATH) as db2:
                await db2.execute(
                    "UPDATE github_accounts SET status='active' WHERE id=?",
                    (account_id,),
                )
                await db2.commit()

    asyncio.create_task(_restore())


async def mark_no_license(account_id: int) -> None:
    """标记账号无 Copilot License（API 返回 403 not licensed），永久停用。"""
    entry = _pool.get(account_id)
    if not entry:
        return
    entry.status = "error"
    logger.warning(
        "Account %s (id=%d) marked error: no Copilot license (403 from API)",
        entry.github_login, account_id,
    )
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE github_accounts SET status='error' WHERE id=?", (account_id,))
        await db.commit()


# ── 启动时从 DB 恢复账号池 ────────────────────────────────────────────────────

# quota 刷新间隔（秒），可通过环境变量覆盖
QUOTA_REFRESH_INTERVAL: int = int(__import__("os").environ.get("QUOTA_REFRESH_INTERVAL", "300"))


async def refresh_quota_for_all() -> None:
    """并行刷新所有 active 账号的官方 premium quota，写入内存池。"""
    entries = [e for e in _pool.values() if e.status == "active" and e.github_token]
    if not entries:
        return

    async def _fetch_one(entry: AccountEntry) -> None:
        try:
            usage = await get_copilot_usage(_own_client or _shared_client, entry.github_token)
            snapshots = usage.get("quota_snapshots", {})
            premium = snapshots.get("premium_interactions") or snapshots.get("premium")
            if premium:
                if premium.get("unlimited"):
                    entry.quota_unlimited = True
                    entry.quota_remaining = None
                else:
                    entry.quota_unlimited = False
                    entry.quota_remaining = premium.get("remaining")
            elif usage.get("monthly_quotas"):
                # Free limited plan — no premium interactions available
                entry.quota_unlimited = False
                entry.quota_remaining = 0
            logger.debug(
                "Quota refreshed for %s: remaining=%s unlimited=%s",
                entry.github_login, entry.quota_remaining, entry.quota_unlimited,
            )
        except Exception as exc:
            logger.warning("Failed to refresh quota for %s: %s", entry.github_login, exc)

    await asyncio.gather(*[_fetch_one(e) for e in entries])
    logger.info("Quota refreshed for %d accounts", len(entries))


async def startup(client: httpx.AsyncClient) -> None:
    """应用启动时调用：初始化共享 HTTP client，从 DB 加载所有 active 账号。"""
    global _shared_client, _own_client
    _shared_client = client

    # 创建独立的 token 刷新专用客户端，避免与代理流量共享连接池
    proxy_url = None
    try:
        from config import _config
        proxy_url = _config.HTTPS_PROXY or None
    except Exception:
        import os
        proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    _own_client = httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=10.0),
        follow_redirects=True,
        http2=False,   # HTTP/1.1：token 刷新请求小且短，不需要多路复用
        proxy=proxy_url,
        limits=httpx.Limits(max_connections=40, max_keepalive_connections=10, keepalive_expiry=20),
    )
    logger.info("Token manager using dedicated HTTP client (proxy=%s)", proxy_url)

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        # 启动时将因网络瞬时错误（非许可问题）标记的 error 账号重置为 active
        await db.execute(
            "UPDATE github_accounts SET status='active' WHERE status='error'"
        )
        await db.commit()
        async with db.execute(
            "SELECT id, github_login, github_token_enc, account_type FROM github_accounts WHERE status != 'inactive'"
        ) as cur:
            rows = await cur.fetchall()

    for row in rows:
        try:
            github_token = decrypt(row["github_token_enc"])
        except Exception:
            logger.warning("Cannot decrypt token for account %d, skipping", row["id"])
            continue
        await register_account(
            account_id=row["id"],
            github_login=row["github_login"],
            github_token=github_token,
            account_type=row["account_type"],
        )
    logger.info("Token pool initialized with %d accounts", len(_pool))


async def reload_client(new_client: httpx.AsyncClient) -> None:
    """热替换共享 HTTP 客户端（代理配置更新后调用）。"""
    global _shared_client, _own_client
    old = _shared_client
    _shared_client = new_client
    if old and old is not new_client:
        try:
            await old.aclose()
        except Exception:
            pass
    # 同步重建 token 刷新专用客户端
    old_own = _own_client
    proxy_url = None
    try:
        from config import _config
        proxy_url = _config.HTTPS_PROXY or None
    except Exception:
        import os
        proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    _own_client = httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=10.0),
        follow_redirects=True,
        http2=False,
        proxy=proxy_url,
        limits=httpx.Limits(max_connections=40, max_keepalive_connections=10, keepalive_expiry=20),
    )
    if old_own:
        try:
            await old_own.aclose()
        except Exception:
            pass
    logger.info("HTTP client reloaded (proxy updated)")


async def shutdown() -> None:
    """应用停止时取消所有刷新任务。"""
    global _shared_client, _own_client
    for entry in list(_pool.values()):
        if entry._refresh_task:
            entry._refresh_task.cancel()
    _pool.clear()
    if _own_client:
        try:
            await _own_client.aclose()
        except Exception:
            pass
    if _shared_client:
        await _shared_client.aclose()
