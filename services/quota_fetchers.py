"""可插拔配额查询：支持 none / openai_usage / custom。"""
import json
import logging
from typing import Optional

import httpx

logger = logging.getLogger(__name__)


def _jsonpath_get(data, path: str):
    """简单 dot-notation JSONPath：a.b.c"""
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


async def fetch_quota(entry, client: Optional[httpx.AsyncClient]) -> Optional[dict]:
    """返回 {model_id_or_empty_str: {remaining, limit, reset_at}} 或 None。"""
    if entry.quota_type == "none":
        return None
    if entry.quota_type == "openai_usage":
        return await _fetch_openai_usage(entry, client)
    if entry.quota_type == "custom":
        return await _fetch_custom(entry, client)
    if entry.quota_type == "minimax_coding_plan":
        return await _fetch_minimax_coding_plan(entry, client)
    return None


async def _fetch_openai_usage(entry, client: Optional[httpx.AsyncClient]) -> Optional[dict]:
    if not client:
        return None
    try:
        url = f"{entry.base_url}/usage"
        resp = await client.get(
            url,
            headers={"Authorization": f"Bearer {entry.api_key}"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        remaining = data.get("quota_remaining") or data.get("remaining")
        limit = data.get("quota_limit") or data.get("limit")
        reset_at = data.get("quota_reset_at") or data.get("reset_at")
        if remaining is not None:
            return {"": {"remaining": int(remaining), "limit": limit, "reset_at": reset_at}}
    except Exception as exc:
        logger.warning("openai_usage quota fetch failed for %s: %s", entry.name, exc)
    return None


async def _fetch_custom(entry, client: Optional[httpx.AsyncClient]) -> Optional[dict]:
    if not client or not entry.quota_config:
        return None
    try:
        cfg = json.loads(entry.quota_config)
        url = cfg["url"].replace("{api_key}", entry.api_key)
        method = cfg.get("method", "GET").upper()
        headers = {
            k: v.replace("{api_key}", entry.api_key)
            for k, v in cfg.get("headers", {}).items()
        }
        resp = await client.request(method, url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        remaining = _jsonpath_get(data, cfg["remaining_path"]) if "remaining_path" in cfg else None
        limit = _jsonpath_get(data, cfg["limit_path"]) if "limit_path" in cfg else None
        reset_at = _jsonpath_get(data, cfg["reset_path"]) if "reset_path" in cfg else None
        if remaining is not None:
            rem_int = int(remaining)
            lim_int = int(limit) if limit is not None else None
            used = max(0, lim_int - rem_int) if lim_int is not None else 0
            percent_used = round(used / lim_int * 100, 2) if lim_int else 0.0
            percent_remaining = round(rem_int / lim_int * 100, 2) if lim_int else 0.0
            return {"": {
                "remaining": rem_int,
                "limit": lim_int,
                "used": used,
                "percent_used": percent_used,
                "percent_remaining": percent_remaining,
                "reset_at": reset_at,
            }}
    except Exception as exc:
        logger.warning("custom quota fetch failed for %s: %s", entry.name, exc)
    return None


async def _fetch_minimax_coding_plan(entry, client: Optional[httpx.AsyncClient]) -> Optional[dict]:
    """MiniMax Coding Plan 用量查询。所有模型共享同一时间窗口配额，取第一个模型数据作为整体。
    额外返回：start_time_ms / end_time_ms / remains_ms 供前端计算时间窗口展示与倒计时。
    """
    if not client:
        return None
    try:
        import datetime as _dt
        api_key = entry.api_key
        resp = await client.get(
            "https://www.minimaxi.com/v1/api/openplatform/coding_plan/remains",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()

        base = data.get("base_resp", {})
        if base.get("status_code", 0) != 0:
            logger.warning("minimax_coding_plan error: %s", base.get("status_msg"))
            return None

        models = data.get("model_remains", [])
        if not models:
            return None

        # All models share the same time window — use first entry as global quota
        # NOTE: current_interval_usage_count = remaining available count (despite the name)
        m = models[0]
        total = m.get("current_interval_total_count") or 0
        remaining = m.get("current_interval_usage_count") or 0
        used = max(0, total - remaining)
        start_ms = m.get("start_time")
        end_ms = m.get("end_time")
        remains_ms = m.get("remains_time")
        reset_at = None
        if end_ms:
            reset_at = _dt.datetime.utcfromtimestamp(end_ms / 1000).strftime("%Y-%m-%dT%H:%M:%SZ")
        percent_remaining = round(remaining / total * 100, 2) if total else 0.0
        percent_used = round(used / total * 100, 2) if total else 0.0

        return {"": {
            "remaining": remaining,
            "limit": total,
            "used": used,
            "reset_at": reset_at,
            "percent_remaining": percent_remaining,
            "percent_used": percent_used,
            # Extra fields for rich display
            "start_time_ms": start_ms,
            "end_time_ms": end_ms,
            "remains_ms": remains_ms,
        }}
    except Exception as exc:
        logger.warning("minimax_coding_plan quota fetch failed for %s: %s", entry.name, exc)
    return None
