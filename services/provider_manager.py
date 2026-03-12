"""第三方 API 供应商内存池管理器。类比 token_manager.py。"""
import logging
import time
from dataclasses import dataclass, field
from typing import Optional

import aiosqlite
import httpx

from config import DB_PATH
from crypto import decrypt

logger = logging.getLogger(__name__)


@dataclass
class ProviderEntry:
    provider_id: int
    name: str
    base_url: str          # 已 rstrip('/')
    api_key: str           # 解密后明文
    provider_type: str     # openai_compat | anthropic
    quota_type: str        # none | openai_usage | custom
    quota_config: Optional[str] = None   # JSON string（custom 时使用）
    quota_refresh_interval: int = 300
    status: str = "active"
    priority: int = 5      # 1-10，越高越优先，影响负载均衡权重
    # model_id/'' → {remaining, limit, reset_at}，由后台刷新写入
    quota: dict = field(default_factory=dict)
    # 连续 quota 失败计数，用于指数退避
    _quota_fail_count: int = field(default=0, repr=False)
    _quota_next_retry: float = field(default=0.0, repr=False)



# ── 全局池 ────────────────────────────────────────────────────────────────────

_pool: dict[int, ProviderEntry] = {}
_shared_client: Optional[httpx.AsyncClient] = None


def get_pool() -> dict[int, ProviderEntry]:
    return _pool


def get_entry(provider_id: int) -> Optional[ProviderEntry]:
    return _pool.get(provider_id)


# ── 池管理 ────────────────────────────────────────────────────────────────────

def register_provider(
    provider_id: int,
    name: str,
    base_url: str,
    api_key: str,
    provider_type: str = "openai_compat",
    quota_type: str = "none",
    quota_config: Optional[str] = None,
    quota_refresh_interval: int = 300,
    status: str = "active",
    priority: int = 5,
) -> ProviderEntry:
    entry = ProviderEntry(
        provider_id=provider_id,
        name=name,
        base_url=base_url.rstrip("/"),
        api_key=api_key,
        provider_type=provider_type,
        quota_type=quota_type,
        quota_config=quota_config,
        quota_refresh_interval=quota_refresh_interval,
        status=status,
        priority=priority,
    )
    _pool[provider_id] = entry
    return entry


def remove_provider(provider_id: int) -> None:
    _pool.pop(provider_id, None)


# ── 配额刷新 ──────────────────────────────────────────────────────────────────

_MAX_BACKOFF = 3600  # 最长退避 1 小时


def _set_backoff(entry: ProviderEntry) -> None:
    """连续失败后指数退避：30s → 60s → 120s → … → 3600s。超过 5 次只在日志 debug 级输出。"""
    n = entry._quota_fail_count
    delay = min(30 * (2 ** (n - 1)), _MAX_BACKOFF)
    entry._quota_next_retry = time.time() + delay
    if n <= 3:
        logger.warning(
            "Quota fetch failed for %s (%d times), next retry in %ds",
            entry.name, n, int(delay),
        )
    elif n == 4:
        logger.warning(
            "Quota fetch for %s failing repeatedly, suppressing further warnings (backoff %ds)",
            entry.name, int(delay),
        )


async def refresh_quota_for_all() -> None:
    """并行刷新所有 active 供应商的配额，写入内存池 + DB。"""
    from services.quota_fetchers import fetch_quota
    entries = [e for e in _pool.values() if e.status == "active" and e.quota_type != "none"]
    if not entries:
        return

    import asyncio

    async def _one(entry: ProviderEntry):
        now = time.time()
        # 指数退避：连续失败时跳过，直到 _quota_next_retry
        if entry._quota_next_retry > now:
            return
        try:
            quota_data = await fetch_quota(entry, _shared_client)
            if quota_data:
                entry.quota.update(quota_data)
                entry._quota_fail_count = 0  # 成功重置
                entry._quota_next_retry = 0.0
                db_now = int(now)
                async with aiosqlite.connect(DB_PATH) as db:
                    for model_id, data in quota_data.items():
                        await db.execute(
                            """INSERT INTO ext_provider_quota
                               (provider_id, model_id, quota_remaining, quota_limit, quota_reset_at, refreshed_at)
                               VALUES (?,?,?,?,?,?)
                               ON CONFLICT(provider_id, model_id) DO UPDATE
                               SET quota_remaining=excluded.quota_remaining,
                                   quota_limit=excluded.quota_limit,
                                   quota_reset_at=excluded.quota_reset_at,
                                   refreshed_at=excluded.refreshed_at""",
                            (entry.provider_id, model_id,
                             data.get("remaining"), data.get("limit"), data.get("reset_at"), db_now),
                        )
                    await db.commit()
            else:
                # fetch 返回 None（非异常，如 quota_type=none 或解析失败）
                entry._quota_fail_count += 1
                _set_backoff(entry)
        except Exception as exc:
            entry._quota_fail_count += 1
            _set_backoff(entry)
            logger.warning("Quota refresh failed for provider %s: %s", entry.name, exc)

    await asyncio.gather(*[_one(e) for e in entries])


# ── 启动 ──────────────────────────────────────────────────────────────────────

async def startup(client: httpx.AsyncClient) -> None:
    """应用启动时从 DB 加载所有 active 供应商。"""
    global _shared_client
    _shared_client = client

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT id, name, base_url, api_key_enc, provider_type,
                      quota_type, quota_config, quota_refresh_interval, status, priority
                 FROM ext_providers WHERE status != 'inactive'"""
        ) as cur:
            rows = await cur.fetchall()

    for row in rows:
        try:
            api_key = decrypt(row["api_key_enc"])
        except Exception:
            logger.warning("Cannot decrypt API key for provider %d, skipping", row["id"])
            continue
        register_provider(
            provider_id=row["id"],
            name=row["name"],
            base_url=row["base_url"],
            api_key=api_key,
            provider_type=row["provider_type"],
            quota_type=row["quota_type"],
            quota_config=row["quota_config"],
            quota_refresh_interval=row["quota_refresh_interval"],
            status=row["status"],
            priority=row["priority"] or 5,
        )
    logger.info("Provider pool initialized with %d providers", len(_pool))


async def reload_client(new_client: httpx.AsyncClient) -> None:
    global _shared_client
    _shared_client = new_client
