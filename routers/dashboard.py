"""用量看板路由：账号 Copilot 官方余量 + 系统内各用户/账号用量统计。"""
import asyncio
import logging
import time as _time

import aiosqlite
import httpx
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from crypto import decrypt
from database import get_db
from routers.deps import db_dep
from services.github_auth import get_copilot_usage
from services.token_manager import get_pool

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])

# ── 用量缓存（TTL 60s，避免每次刷页都打 GitHub API）─────────────────────────
_usage_cache: dict = {"ts": 0.0, "data": None}
_USAGE_TTL = 60  # seconds

# ── 共享 httpx client（复用 TCP/TLS 连接）────────────────────────────────────
# ── 1. Copilot 账号官方余量（带缓存，并行请求）────────────────────────────────

@router.get("/accounts/usage")
async def accounts_usage(db: aiosqlite.Connection = Depends(db_dep)):
    """返回所有账号的官方 Copilot quota（premium/chat/completions 剩余量）。
    使用 stale-while-revalidate：有旧缓存时立即返回，同时后台刷新。
    """
    now = _time.monotonic()
    is_stale = _usage_cache["data"] is None or (now - _usage_cache["ts"]) >= _USAGE_TTL

    if _usage_cache["data"] is not None:
        if is_stale:
            # Return stale immediately, refresh in background
            asyncio.create_task(_refresh_accounts_usage())
        return _usage_cache["data"]

    # No cache at all — must wait for fresh data
    return await _refresh_accounts_usage()


async def _refresh_accounts_usage() -> list:
    """Fetch fresh quota data for all accounts; updates _usage_cache in-place."""
    async with aiosqlite.connect(__import__('config').DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """SELECT ga.id, ga.github_login, ga.github_token_enc, ga.account_type, ga.status,
                      ga.owner_user_id, u.username AS owner_username,
                      COALESCE(u.display_name, u.username) AS owner_display_name
                 FROM github_accounts ga
                 LEFT JOIN users u ON u.id = ga.owner_user_id"""
        ) as cur:
            rows = await cur.fetchall()

    import config as _cfg
    _proxy_url = _cfg.HTTPS_PROXY or None
    async with httpx.AsyncClient(timeout=15.0, proxy=_proxy_url) as client:

        async def _fetch(row) -> dict:
            base = {
                "account_id": row["id"],
                "github_login": row["github_login"],
                "account_type": row["account_type"],
                "status": row["status"],
                "owner_user_id": row["owner_user_id"],
                "owner_username": row["owner_username"],
                "owner_display_name": row["owner_display_name"],
            }
            # Skip API call for inactive / error accounts
            if row["status"] in ("inactive", "error"):
                return {**base, "in_pool": row["id"] in get_pool(), "quota": {}}
            try:
                github_token = decrypt(row["github_token_enc"])
                usage = await get_copilot_usage(client, github_token)
                snapshots = usage.get("quota_snapshots", {})

                # ── Free plan ("free_limited_copilot") uses a different format ─
                # monthly_quotas = {"chat": N, "completions": N} (entitlement only)
                # Normalize to the same structure as Pro's quota_snapshots
                if not snapshots and usage.get("monthly_quotas"):
                    for key, entitlement in usage["monthly_quotas"].items():
                        snapshots[key] = {
                            "entitlement": entitlement,
                            "remaining": None,   # free plan doesn't expose remaining
                            "percent_remaining": None,
                            "unlimited": False,
                        }

                # ── 将 premium quota 写回内存池，供负载均衡使用 ────────────────
                pool = get_pool()
                pool_entry = pool.get(row["id"])
                if pool_entry:
                    premium = snapshots.get("premium_interactions") or snapshots.get("premium")
                    if premium:
                        if premium.get("unlimited"):
                            pool_entry.quota_unlimited = True
                            pool_entry.quota_remaining = None
                        else:
                            pool_entry.quota_unlimited = False
                            pool_entry.quota_remaining = premium.get("remaining")
                    elif usage.get("monthly_quotas"):
                        # Free plan has limited chat quota, not unlimited premium
                        pool_entry.quota_unlimited = False
                        pool_entry.quota_remaining = 0  # no premium interactions available

                # quota_reset_date: Pro uses "quota_reset_date", free uses "limited_user_reset_date"
                reset_date = usage.get("quota_reset_date") or usage.get("limited_user_reset_date")

                return {
                    **base,
                    "copilot_plan": usage.get("copilot_plan"),
                    "access_type_sku": usage.get("access_type_sku"),
                    "quota_reset_date": reset_date,
                    "in_pool": row["id"] in get_pool(),
                    "quota": {
                        name: {
                            "entitlement": snap.get("entitlement"),
                            "remaining": snap.get("remaining"),
                            "percent_remaining": snap.get("percent_remaining"),
                            "unlimited": snap.get("unlimited"),
                        }
                        for name, snap in snapshots.items()
                    },
                }
            except Exception as exc:
                logger.warning("Failed to fetch usage for account %d: %s | type=%s | repr=%r",
                               row["id"], exc, type(exc).__name__, exc, exc_info=True)
                return {**base, "error": f"{type(exc).__name__}: {exc}"}

        results = list(await asyncio.gather(*[_fetch(r) for r in rows]))

    _usage_cache["data"] = results
    _usage_cache["ts"] = _time.monotonic()
    return results


# ── 2. 各用户在本系统的用量统计 ────────────────────────────────────────────────

@router.get("/users/usage")
async def users_usage(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回最近 N 天内每个用户的总请求数和 token 用量。"""
    import time
    cutoff = int(time.time()) - days * 86400

    async with db.execute(
        """SELECT u.username,
                  COALESCE(u.display_name, u.username) AS display_name,
                  COUNT(ur.id)          AS total_requests,
                  SUM(ur.total_tokens)  AS total_tokens,
                  SUM(ur.prompt_tokens) AS prompt_tokens,
                  SUM(ur.completion_tokens) AS completion_tokens,
                  MAX(ur.created_at)    AS last_request_at
             FROM usage_records ur
             JOIN api_keys ak ON ak.id = ur.api_key_id
             JOIN users u     ON u.id  = ak.user_id
            WHERE ur.created_at > ?
            GROUP BY u.username
            ORDER BY total_tokens DESC""",
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


# ── 3. 每个账号被系统消耗多少（本地统计）─────────────────────────────────────

@router.get("/accounts/local-usage")
async def accounts_local_usage(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    import time
    cutoff = int(time.time()) - days * 86400

    async with db.execute(
        """SELECT COALESCE(ga.github_login, ur.github_login, '已删除账号') AS github_login,
                  COUNT(ur.id)         AS total_requests,
                  SUM(ur.total_tokens) AS total_tokens,
                  MAX(ur.created_at)   AS last_request_at
             FROM usage_records ur
             LEFT JOIN github_accounts ga ON ga.id = ur.github_account_id
            WHERE ur.created_at > ?
            GROUP BY COALESCE(ga.github_login, ur.github_login, '已删除账号')
            ORDER BY total_tokens DESC""",
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


@router.get("/accounts/model-breakdown")
async def accounts_model_breakdown(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回每个 Copilot 账号的按模型分层用量。"""
    import time
    cutoff = int(time.time()) - days * 86400

    async with db.execute(
        """SELECT COALESCE(ga.github_login, ur.github_login, '已删除账号') AS github_login,
                  ur.model,
                  COUNT(ur.id)                          AS requests,
                  COALESCE(SUM(ur.total_tokens),0)      AS tokens,
                  COALESCE(SUM(ur.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(ur.completion_tokens),0) AS completion_tokens
             FROM usage_records ur
             LEFT JOIN github_accounts ga ON ga.id = ur.github_account_id
            WHERE ur.created_at > ?
            GROUP BY COALESCE(ga.github_login, ur.github_login, '已删除账号'), ur.model
            ORDER BY tokens DESC""",
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()

    result: dict[str, list] = {}
    for r in rows:
        result.setdefault(r["github_login"], []).append({
            "model": r["model"],
            "requests": r["requests"],
            "tokens": r["tokens"],
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
        })
    return result


# ── 4b. 第三方供应商消耗统计 ─────────────────────────────────────────────────

@router.get("/providers/usage")
async def providers_usage(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回最近 N 天内每个第三方供应商的用量（按供应商+模型分组）。"""
    import time
    cutoff = int(time.time()) - days * 86400

    # Per-provider totals
    async with db.execute(
        """SELECT ep.id as provider_id,
                  ep.name as provider_name,
                  ep.provider_type,
                  COUNT(r.id)               AS total_requests,
                  COALESCE(SUM(r.total_tokens),0)      AS total_tokens,
                  COALESCE(SUM(r.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(r.completion_tokens),0) AS completion_tokens,
                  MAX(r.created_at)         AS last_request_at
             FROM ext_providers ep
             LEFT JOIN ext_usage_records r ON r.provider_id = ep.id AND r.created_at > ?
            GROUP BY ep.id
            ORDER BY total_tokens DESC""",
        (cutoff,),
    ) as cur:
        providers = [dict(r) for r in await cur.fetchall()]

    # Per-provider per-model breakdown
    async with db.execute(
        """SELECT r.provider_id,
                  r.model_alias,
                  COUNT(r.id)                          AS requests,
                  COALESCE(SUM(r.total_tokens),0)      AS tokens,
                  COALESCE(SUM(r.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(r.completion_tokens),0) AS completion_tokens
             FROM ext_usage_records r
            WHERE r.created_at > ?
            GROUP BY r.provider_id, r.model_alias
            ORDER BY tokens DESC""",
        (cutoff,),
    ) as cur:
        model_rows = await cur.fetchall()

    # Attach models to each provider
    model_map: dict = {}
    for row in model_rows:
        pid = row["provider_id"]
        model_map.setdefault(pid, []).append({
            "model_alias": row["model_alias"],
            "requests": row["requests"],
            "tokens": row["tokens"],
            "prompt_tokens": row["prompt_tokens"],
            "completion_tokens": row["completion_tokens"],
        })

    for p in providers:
        p["models"] = model_map.get(p["provider_id"], [])

    return providers


# ── 4c. 用户用量（Copilot + 第三方合并）────────────────────────────────────────

@router.get("/users/ext-usage")
async def users_ext_usage(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回最近 N 天内每个用户的第三方接口用量。"""
    import time
    cutoff = int(time.time()) - days * 86400

    async with db.execute(
        """SELECT u.username,
                  COALESCE(u.display_name, u.username) AS display_name,
                  COUNT(r.id)               AS total_requests,
                  COALESCE(SUM(r.total_tokens),0)      AS total_tokens,
                  COALESCE(SUM(r.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(r.completion_tokens),0) AS completion_tokens,
                  MAX(r.created_at)         AS last_request_at
             FROM ext_usage_records r
             JOIN api_keys ak ON ak.id = r.api_key_id
             JOIN users u     ON u.id  = ak.user_id
            WHERE r.created_at > ?
            GROUP BY u.username
            ORDER BY total_tokens DESC""",
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


# ── 4c-2. 用户模型分层用量（可展开详情）───────────────────────────────────────

@router.get("/users/model-breakdown")
async def users_model_breakdown(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回每个用户的 Copilot 和第三方模型细分用量，用于看板展开行。"""
    import time
    cutoff = int(time.time()) - days * 86400

    # Copilot pool: per-user per-model
    async with db.execute(
        """SELECT u.username,
                  ur.model,
                  COUNT(ur.id)              AS requests,
                  COALESCE(SUM(ur.total_tokens),0)      AS tokens,
                  COALESCE(SUM(ur.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(ur.completion_tokens),0) AS completion_tokens
             FROM usage_records ur
             JOIN api_keys ak ON ak.id = ur.api_key_id
             JOIN users u     ON u.id  = ak.user_id
            WHERE ur.created_at > ?
            GROUP BY u.username, ur.model
            ORDER BY tokens DESC""",
        (cutoff,),
    ) as cur:
        copilot_rows = await cur.fetchall()

    # Third-party: per-user per-model per-provider
    async with db.execute(
        """SELECT u.username,
                  r.model_alias AS model,
                  ep.name AS provider_name,
                  ep.provider_type,
                  COUNT(r.id)              AS requests,
                  COALESCE(SUM(r.total_tokens),0)      AS tokens,
                  COALESCE(SUM(r.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(r.completion_tokens),0) AS completion_tokens
             FROM ext_usage_records r
             JOIN api_keys ak ON ak.id = r.api_key_id
             JOIN users u     ON u.id  = ak.user_id
             JOIN ext_providers ep ON ep.id = r.provider_id
            WHERE r.created_at > ?
            GROUP BY u.username, r.model_alias, r.provider_id
            ORDER BY tokens DESC""",
        (cutoff,),
    ) as cur:
        ext_rows = await cur.fetchall()

    # Daily trend per user (copilot)
    async with db.execute(
        """SELECT u.username,
                  strftime('%Y-%m-%d', ur.created_at, 'unixepoch') AS date,
                  COUNT(ur.id)              AS requests,
                  COALESCE(SUM(ur.total_tokens),0) AS tokens
             FROM usage_records ur
             JOIN api_keys ak ON ak.id = ur.api_key_id
             JOIN users u     ON u.id  = ak.user_id
            WHERE ur.created_at > ?
            GROUP BY u.username, date
            ORDER BY date""",
        (cutoff,),
    ) as cur:
        copilot_daily = await cur.fetchall()

    # Daily trend per user (ext)
    async with db.execute(
        """SELECT u.username,
                  strftime('%Y-%m-%d', r.created_at, 'unixepoch') AS date,
                  COUNT(r.id)              AS requests,
                  COALESCE(SUM(r.total_tokens),0) AS tokens
             FROM ext_usage_records r
             JOIN api_keys ak ON ak.id = r.api_key_id
             JOIN users u     ON u.id  = ak.user_id
            WHERE r.created_at > ?
            GROUP BY u.username, date
            ORDER BY date""",
        (cutoff,),
    ) as cur:
        ext_daily = await cur.fetchall()

    # Build per-user map
    user_map: dict[str, dict] = {}

    def _user(uname: str) -> dict:
        if uname not in user_map:
            user_map[uname] = {"copilot_models": [], "ext_models": [], "daily": {}}
        return user_map[uname]

    for r in copilot_rows:
        _user(r["username"])["copilot_models"].append({
            "model": r["model"],
            "requests": r["requests"],
            "tokens": r["tokens"],
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "source": "copilot",
        })

    for r in ext_rows:
        _user(r["username"])["ext_models"].append({
            "model": r["model"],
            "provider_name": r["provider_name"],
            "provider_type": r["provider_type"],
            "requests": r["requests"],
            "tokens": r["tokens"],
            "prompt_tokens": r["prompt_tokens"],
            "completion_tokens": r["completion_tokens"],
            "source": "ext",
        })

    # Merge daily trends
    for r in copilot_daily:
        d = _user(r["username"])["daily"]
        entry = d.setdefault(r["date"], {"date": r["date"], "requests": 0, "tokens": 0})
        entry["requests"] += r["requests"]
        entry["tokens"] += r["tokens"]

    for r in ext_daily:
        d = _user(r["username"])["daily"]
        entry = d.setdefault(r["date"], {"date": r["date"], "requests": 0, "tokens": 0})
        entry["requests"] += r["requests"]
        entry["tokens"] += r["tokens"]

    # Convert daily dicts to sorted lists
    for u in user_map.values():
        u["daily"] = sorted(u["daily"].values(), key=lambda x: x["date"])

    return user_map


# ── Copilot 池：按模型汇总用量 ───────────────────────────────────────────────

@router.get("/copilot/model-usage")
async def copilot_model_usage(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回 Copilot 池按模型分组的用量统计。"""
    import time
    cutoff = int(time.time()) - days * 86400

    async with db.execute(
        """SELECT model,
                  COUNT(id)              AS requests,
                  COALESCE(SUM(total_tokens),0)      AS tokens,
                  COALESCE(SUM(prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(completion_tokens),0) AS completion_tokens,
                  MAX(created_at)        AS last_request_at
             FROM usage_records
            WHERE created_at > ?
            GROUP BY model
            ORDER BY tokens DESC""",
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


# ── 第三方供应商：按模型汇总用量 ─────────────────────────────────────────────

@router.get("/providers/model-usage")
async def providers_model_usage(
    days: int = 30,
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回第三方供应商按模型分组的用量统计（含供应商名称）。"""
    import time
    cutoff = int(time.time()) - days * 86400

    async with db.execute(
        """SELECT r.model_alias AS model,
                  ep.name       AS provider_name,
                  COUNT(r.id)              AS requests,
                  COALESCE(SUM(r.total_tokens),0)      AS tokens,
                  COALESCE(SUM(r.prompt_tokens),0)     AS prompt_tokens,
                  COALESCE(SUM(r.completion_tokens),0) AS completion_tokens,
                  MAX(r.created_at)        AS last_request_at
             FROM ext_usage_records r
             JOIN ext_providers ep ON ep.id = r.provider_id
            WHERE r.created_at > ?
            GROUP BY r.model_alias, r.provider_id
            ORDER BY tokens DESC""",
        (cutoff,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


# ── 4a. 今日每小时分布 ────────────────────────────────────────────────────────

@router.get("/hourly-today")
async def hourly_today(db: aiosqlite.Connection = Depends(db_dep)):
    """Token and request counts by hour for today (local time)."""
    import time as _time
    today_str = _time.strftime("%Y-%m-%d")
    today_start = int(_time.mktime(_time.strptime(today_str, "%Y-%m-%d")))
    tomorrow_start = today_start + 86400

    hours: dict[int, dict] = {h: {"hour": h, "tokens": 0, "requests": 0} for h in range(24)}

    for table in ("usage_records", "ext_usage_records"):
        async with db.execute(
            f"""SELECT CAST((created_at - {today_start}) / 3600 AS INTEGER) AS hr,
                       COALESCE(SUM(total_tokens), 0) AS tokens,
                       COUNT(*) AS requests
                  FROM {table}
                 WHERE created_at >= ? AND created_at < ?
                 GROUP BY hr""",
            (today_start, tomorrow_start),
        ) as cur:
            async for row in cur:
                h = row[0]
                if 0 <= h < 24:
                    hours[h]["tokens"] += row[1]
                    hours[h]["requests"] += row[2]

    return {"data": list(hours.values())}


# ── 4b. 近 48h 每小时趋势（用于趋势图）────────────────────────────────────────

@router.get("/hourly-48h")
async def hourly_48h(db: aiosqlite.Connection = Depends(db_dep)):
    """Token, request counts and avg latency by hour for the last 48h (local time)."""
    import time as _time
    now_ts = int(_time.time())
    since  = now_ts - 48 * 3600

    # Build full 48-slot list aligned to whole hours
    base_hour = (since // 3600) * 3600
    slot_map: dict[int, dict] = {}
    for i in range(48):
        ts = base_hour + i * 3600
        label = _time.strftime("%m-%d %H:00", _time.localtime(ts))
        slot_map[ts] = {"ts": ts, "label": label, "tokens": 0, "requests": 0, "avg_latency": 0, "_lat_sum": 0}

    for table, has_latency in (("usage_records", True), ("ext_usage_records", True)):
        lat_col = "AVG(latency_ms)" if has_latency else "0"
        async with db.execute(
            f"""SELECT (created_at / 3600) * 3600 AS hr,
                       COALESCE(SUM(total_tokens), 0) AS tokens,
                       COUNT(*) AS requests,
                       CAST(COALESCE({lat_col}, 0) AS INTEGER) AS avg_lat
                  FROM {table}
                 WHERE created_at >= ?
                 GROUP BY hr""",
            (since,),
        ) as cur:
            async for row in cur:
                hr_ts = row[0]
                if hr_ts in slot_map:
                    slot_map[hr_ts]["tokens"]   += row[1]
                    slot_map[hr_ts]["requests"]  += row[2]
                    # weighted average latency (copilot only, but good enough)
                    if row[3] and row[2]:
                        slot_map[hr_ts]["_lat_sum"] += row[3] * row[2]

    result = []
    for s in sorted(slot_map.values(), key=lambda x: x["ts"]):
        lat = int(s["_lat_sum"] / s["requests"]) if s["requests"] else 0
        result.append({
            "ts": s["ts"], "label": s["label"],
            "tokens": s["tokens"], "requests": s["requests"],
            "avg_latency": lat,
        })
    return {"data": result}


# ── 4. 每日聚合趋势 ───────────────────────────────────────────────────────────

@router.get("/trends/daily")
async def daily_trends(
    days: int = 14,
    db: aiosqlite.Connection = Depends(db_dep),
):
    import time
    dates = [
        time.strftime("%Y-%m-%d", time.gmtime(time.time() - i * 86400))
        for i in range(days - 1, -1, -1)
    ]
    placeholders = ",".join("?" * len(dates))

    async with db.execute(
        f"""SELECT date,
                   SUM(total_requests) AS requests,
                   SUM(total_tokens)   AS tokens
              FROM usage_daily
             WHERE date IN ({placeholders})
             GROUP BY date
             ORDER BY date""",
        dates,
    ) as cur:
        rows = await cur.fetchall()

    # 填充没有数据的日期
    row_map = {r["date"]: dict(r) for r in rows}
    return [
        row_map.get(d, {"date": d, "requests": 0, "tokens": 0})
        for d in dates
    ]


# ── 5. 系统总览 ───────────────────────────────────────────────────────────────

_summary_cache: dict = {"ts": 0.0, "data": None}
_SUMMARY_TTL = 10  # seconds — 总览数据轻量，缓存短一些保持新鲜

@router.get("/summary")
async def summary(db: aiosqlite.Connection = Depends(db_dep)):
    import time
    now = _time.monotonic()
    if _summary_cache["data"] is not None and (now - _summary_cache["ts"]) < _SUMMARY_TTL:
        return _summary_cache["data"]

    # 使用本地时间的今日起始 Unix 时间戳，确保与数据写入时使用相同的时区
    today = time.strftime("%Y-%m-%d", time.localtime())
    today_start = int(time.mktime(time.strptime(today, "%Y-%m-%d")))

    # Run all queries concurrently, both using local-midnight timestamp
    async def _q(sql, *params):
        async with aiosqlite.connect(__import__('config').DB_PATH) as _db:
            _db.row_factory = aiosqlite.Row
            async with _db.execute(sql, params) as cur:
                return await cur.fetchone()

    r1, r2, r3, r4, r5 = await asyncio.gather(
        _q("SELECT COUNT(*) as n FROM github_accounts WHERE status='active'"),
        _q("SELECT COUNT(*) as n FROM users"),
        _q("SELECT COUNT(*) as n FROM api_keys WHERE is_active=1"),
        # Copilot：直接查 usage_records 原始表，用本地零时刻时间戳，不依赖 usage_daily 日期字符串
        _q("SELECT COUNT(*) as n, COALESCE(SUM(total_tokens),0) as t FROM usage_records WHERE created_at >= ?", today_start),
        _q("SELECT COUNT(*) as n, COALESCE(SUM(total_tokens),0) as t FROM ext_usage_records WHERE created_at >= ?", today_start),
    )

    pool = get_pool()
    result = {
        "active_accounts": r1["n"] or 0,
        "total_users": r2["n"] or 0,
        "active_api_keys": r3["n"] or 0,
        "today_requests": (r4["n"] or 0) + (r5["n"] or 0),
        "today_tokens": (r4["t"] or 0) + (r5["t"] or 0),
        "pool": {
            "total": len(pool),
            "active": sum(1 for e in pool.values() if e.status == "active"),
            "rate_limited": sum(1 for e in pool.values() if e.status == "rate_limited"),
            "error": sum(1 for e in pool.values() if e.status == "error"),
        },
    }
    _summary_cache["data"] = result
    _summary_cache["ts"] = now
    return result


# ── 5. 调用日志 ───────────────────────────────────────────────────────────────

from fastapi import Query as _Query
from routers.deps import require_session, SessionContext

@router.get("/logs")
async def get_logs(
    page:      int                = _Query(1, ge=1),
    page_size: int                = _Query(50, ge=1, le=200),
    username:  str | None         = _Query(None),
    model:     str | None         = _Query(None),
    source:    str | None         = _Query(None),   # "copilot" | "ext" | None=all
    days:      int                = _Query(7, ge=1, le=90),
    sess:      SessionContext     = Depends(require_session),
    db:        aiosqlite.Connection = Depends(db_dep),
):
    """Paginated usage logs. Non-admins can only see their own logs."""
    import time as _t
    since = int(_t.time()) - days * 86400
    offset = (page - 1) * page_size

    # Resolve target user_id
    target_username: str | None = None
    if sess.is_admin and username:
        target_username = username
    elif not sess.is_admin:
        target_username = sess.username  # force own logs

    rows: list[dict] = []
    total: int = 0

    def _where_copilot(uid_filter: str | None):
        clauses = ["ur.created_at >= ?"]
        params: list = [since]
        if uid_filter:
            clauses.append("u.username = ?"); params.append(uid_filter)
        if model:
            clauses.append("ur.model LIKE ?"); params.append(f"%{model}%")
        return " AND ".join(clauses), params

    def _where_ext(uid_filter: str | None):
        clauses = ["r.created_at >= ?"]
        params: list = [since]
        if uid_filter:
            clauses.append("u.username = ?"); params.append(uid_filter)
        if model:
            clauses.append("r.model_alias LIKE ?"); params.append(f"%{model}%")
        return " AND ".join(clauses), params

    if source != "ext":
        w, p = _where_copilot(target_username)
        async with db.execute(
            f"""SELECT COUNT(*) as n FROM usage_records ur
                 JOIN api_keys ak ON ak.id = ur.api_key_id
                 JOIN users u ON u.id = ak.user_id
                WHERE {w}""", p) as cur:
            row = await cur.fetchone(); total += (row["n"] if row else 0)

    if source != "copilot":
        w, p = _where_ext(target_username)
        async with db.execute(
            f"""SELECT COUNT(*) as n FROM ext_usage_records r
                 JOIN api_keys ak ON ak.id = r.api_key_id
                 JOIN users u ON u.id = ak.user_id
                WHERE {w}""", p) as cur:
            row = await cur.fetchone(); total += (row["n"] if row else 0)

    # Fetch merged and sorted
    queries = []
    if source != "ext":
        w, p = _where_copilot(target_username)
        queries.append((
            f"""SELECT ur.id, u.username,
                       COALESCE(u.display_name, u.username) AS display_name,
                       ur.model, ur.github_login AS provider_name, 'copilot' AS source,
                       ur.prompt_tokens, ur.completion_tokens, ur.total_tokens,
                       ur.endpoint, ur.status_code, ur.latency_ms,
                       ur.created_at AS ts
                  FROM usage_records ur
                  JOIN api_keys ak ON ak.id = ur.api_key_id
                  JOIN users u ON u.id = ak.user_id
                 WHERE {w}""",
            p
        ))
    if source != "copilot":
        w, p = _where_ext(target_username)
        queries.append((
            f"""SELECT r.id, u.username,
                       COALESCE(u.display_name, u.username) AS display_name,
                       r.model_alias AS model, ep.name AS provider_name, 'ext' AS source,
                       r.prompt_tokens, r.completion_tokens, r.total_tokens,
                       r.endpoint, r.status_code, r.latency_ms,
                       r.created_at AS ts
                  FROM ext_usage_records r
                  JOIN api_keys ak ON ak.id = r.api_key_id
                  JOIN users u ON u.id = ak.user_id
                  JOIN ext_providers ep ON ep.id = r.provider_id
                 WHERE {w}""",
            p
        ))

    if len(queries) == 1:
        sql_q, sql_p = queries[0]
        full_sql = f"{sql_q} ORDER BY ts DESC LIMIT ? OFFSET ?"
        params_full = sql_p + [page_size, offset]
    else:
        q1, p1 = queries[0]; q2, p2 = queries[1]
        full_sql = f"""SELECT * FROM (
            {q1}
            UNION ALL
            {q2}
        ) ORDER BY ts DESC LIMIT ? OFFSET ?"""
        params_full = p1 + p2 + [page_size, offset]

    async with db.execute(full_sql, params_full) as cur:
        async for r in cur:
            rows.append({
                "id": r["id"],
                "username": r["username"],
                "display_name": r["display_name"],
                "model": r["model"],
                "provider_name": r["provider_name"],
                "source": r["source"],
                "prompt_tokens": r["prompt_tokens"],
                "completion_tokens": r["completion_tokens"],
                "total_tokens": r["total_tokens"],
                "endpoint": r["endpoint"],
                "status_code": r["status_code"],
                "latency_ms": r["latency_ms"],
                "created_at": r["ts"],
            })

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "logs": rows,
    }


# ── 6. WebSocket 实时推送 ──────────────────────────────────────────────────────

async def _fast_summary() -> dict:
    """Lightweight DB-only summary query (no GitHub API), used for real-time WS pushes."""
    import time
    today = time.strftime("%Y-%m-%d", time.localtime())

    async def _q(sql, *params):
        async with aiosqlite.connect(__import__('config').DB_PATH) as _db:
            _db.row_factory = aiosqlite.Row
            async with _db.execute(sql, params) as cur:
                return await cur.fetchone()

    r1, r2, r3, r4, r5 = await asyncio.gather(
        _q("SELECT COUNT(*) as n FROM github_accounts WHERE status='active'"),
        _q("SELECT COUNT(*) as n FROM users"),
        _q("SELECT COUNT(*) as n FROM api_keys WHERE is_active=1"),
        _q("SELECT SUM(total_requests) as n, SUM(total_tokens) as t FROM usage_daily WHERE date=?", today),
        _q("SELECT COUNT(*) as n, COALESCE(SUM(total_tokens),0) as t FROM ext_usage_records WHERE created_at >= unixepoch('now','start of day')"),
    )

    pool = get_pool()
    return {
        "active_accounts": r1["n"] or 0,
        "total_users": r2["n"] or 0,
        "active_api_keys": r3["n"] or 0,
        "today_requests": (r4["n"] or 0) + (r5["n"] or 0),
        "today_tokens": (r4["t"] or 0) + (r5["t"] or 0),
        "pool": {
            "total": len(pool),
            "active": sum(1 for e in pool.values() if e.status == "active"),
            "rate_limited": sum(1 for e in pool.values() if e.status == "rate_limited"),
            "error": sum(1 for e in pool.values() if e.status == "error"),
        },
    }


@router.websocket("/live")
async def dashboard_live(ws: WebSocket):
    """实时推送看板数据（summary + 今日用量），每 4 秒更新一次。"""
    await ws.accept()
    try:
        # Send initial data immediately
        data = await _fast_summary()
        await ws.send_json({"type": "summary", "data": data})

        while True:
            await asyncio.sleep(4)
            data = await _fast_summary()
            await ws.send_json({"type": "summary", "data": data})
    except WebSocketDisconnect:
        pass
    except Exception:
        # Client closed the connection — stop silently
        pass


