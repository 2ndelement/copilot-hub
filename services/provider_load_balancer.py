"""第三方供应商负载均衡：为 model_alias 选最优 provider。"""
import logging
import random
import time
from typing import Optional, Tuple

import aiosqlite

from config import SESSION_AFFINITY_TTL
from services.provider_manager import ProviderEntry, get_pool

logger = logging.getLogger(__name__)


async def pick_provider_for_model(
    model_alias: str,
    api_key_id: int,
    db: aiosqlite.Connection,
    force_provider_name: str | None = None,
) -> Optional[Tuple[ProviderEntry, str, bool]]:
    """
    为 model_alias 选最优 provider。
    返回 (ProviderEntry, model_id, is_public) 或 None（该 model 无 provider 配置）。

    force_provider_name: 若指定（来自 model@ProviderName 语法），直接选该供应商，跳过负载均衡。
    """
    pool = get_pool()
    now = int(time.time())

    db.row_factory = aiosqlite.Row
    async with db.execute(
        """SELECT epm.provider_id, epm.model_id, epm.is_public
             FROM ext_provider_models epm
             JOIN ext_providers ep ON ep.id = epm.provider_id
            WHERE epm.model_alias = ? AND epm.enabled = 1 AND ep.status = 'active'""",
        (model_alias,),
    ) as cur:
        model_rows = await cur.fetchall()

    if not model_rows:
        return None

    # 只保留内存池中 active 的 provider
    candidates = []
    for row in model_rows:
        entry = pool.get(row["provider_id"])
        if entry and entry.status == "active":
            candidates.append((entry, row["model_id"], bool(row["is_public"])))

    if not candidates:
        return None

    # ── Forced provider (model@ProviderName) ─────────────────────────────────
    if force_provider_name:
        name_lower = force_provider_name.lower()
        pinned = next(
            (c for c in candidates if c[0].name.lower() == name_lower),
            None,
        )
        if pinned:
            await _upsert_affinity(db, api_key_id, model_alias, pinned[0].provider_id, now)
            return pinned
        # Name not found — fall through to normal selection
        logger.warning("Forced provider %r not found for model %s, falling back to load balancer", force_provider_name, model_alias)

    if len(candidates) == 1:
        return candidates[0]

    # ── Session Affinity ──────────────────────────────────────────────────────
    async with db.execute(
        "SELECT provider_id, last_used_at FROM ext_session_affinity WHERE api_key_id=? AND model_alias=?",
        (api_key_id, model_alias),
    ) as cur:
        affinity_row = await cur.fetchone()

    if affinity_row and (now - affinity_row["last_used_at"]) <= SESSION_AFFINITY_TTL:
        aff_pid = affinity_row["provider_id"]
        preferred = next((c for c in candidates if c[0].provider_id == aff_pid), None)
        if preferred:
            # Skip affinity if quota exhausted
            q = preferred[0].quota.get("", {})
            remaining = q.get("remaining") if q else None
            if remaining is None or remaining > 0:
                await _update_affinity(db, api_key_id, model_alias, aff_pid, now)
                return preferred

    # ── Weighted choice ───────────────────────────────────────────────────────
    candidate_ids = [c[0].provider_id for c in candidates]
    placeholders = ",".join("?" * len(candidate_ids))
    cutoff = now - 3600
    recent_counts: dict[int, int] = {pid: 0 for pid in candidate_ids}

    async with db.execute(
        f"""SELECT provider_id, COUNT(*) as cnt
              FROM ext_usage_records
             WHERE provider_id IN ({placeholders}) AND model_alias=? AND created_at>?
             GROUP BY provider_id""",
        (*candidate_ids, model_alias, cutoff),
    ) as cur:
        async for row in cur:
            recent_counts[row[0]] = row[1]

    weights: list[float] = []
    for entry, model_id, is_public in candidates:
        recent = recent_counts.get(entry.provider_id, 0)
        q = entry.quota.get("", {})
        remaining = q.get("remaining") if q else None
        priority_factor = (entry.priority or 5) / 5.0   # 1→0.2, 5→1.0, 10→2.0
        if remaining is None:
            w = priority_factor * 1000.0 / (recent + 1)
        elif remaining <= 0:
            w = 0.0
        else:
            w = priority_factor * (float(remaining) ** 2) / (recent + 1)
        weights.append(w)

    if all(w == 0.0 for w in weights):
        weights = [1.0] * len(candidates)

    chosen = random.choices(candidates, weights=weights, k=1)[0]
    await _upsert_affinity(db, api_key_id, model_alias, chosen[0].provider_id, now)
    return chosen


async def get_available_models_for_user(db: aiosqlite.Connection, has_github: bool) -> list[dict]:
    """
    返回当前用户可用的第三方模型列表。
    - has_github=True: 所有启用模型（公共 + 非公共）
    - has_github=False: 仅 is_public=1 的模型
    """
    db.row_factory = aiosqlite.Row
    cond = "" if has_github else "AND epm.is_public = 1"
    async with db.execute(
        f"""SELECT epm.model_alias, epm.model_id, epm.context_length, epm.capabilities,
                   epm.max_output_tokens, epm.max_prompt_tokens,
                   epm.supports_vision, epm.supports_tools, epm.supports_reasoning,
                   epm.is_public, ep.name as provider_name, ep.provider_type
              FROM ext_provider_models epm
              JOIN ext_providers ep ON ep.id = epm.provider_id
             WHERE epm.enabled = 1 AND ep.status = 'active' {cond}
             ORDER BY epm.model_alias""",
    ) as cur:
        rows = await cur.fetchall()
    # Deduplicate by model_alias (pick first occurrence if multiple providers)
    seen: set[str] = set()
    result = []
    for row in rows:
        alias = row["model_alias"]
        if alias not in seen:
            seen.add(alias)
            result.append(dict(row))
    return result


async def _update_affinity(db, api_key_id, model_alias, provider_id, now):
    await db.execute(
        "UPDATE ext_session_affinity SET last_used_at=?, hit_count=hit_count+1 WHERE api_key_id=? AND model_alias=?",
        (now, api_key_id, model_alias),
    )
    await db.commit()


async def _upsert_affinity(db, api_key_id, model_alias, provider_id, now):
    await db.execute(
        """INSERT INTO ext_session_affinity (api_key_id, model_alias, provider_id, last_used_at, hit_count)
           VALUES (?,?,?,?,1)
           ON CONFLICT(api_key_id, model_alias) DO UPDATE
           SET provider_id=excluded.provider_id,
               last_used_at=excluded.last_used_at,
               hit_count=hit_count+1""",
        (api_key_id, model_alias, provider_id, now),
    )
    await db.commit()
