"""负载均衡：为每次请求选择最合适的 Copilot 账号。

选择优先级：
  1. Session Affinity（5分钟内同一 api_key 的近期账号，且该账号健康）
     - 命中亲和时有 70% 概率直接使用（KV cache 友好），30% 走正常加权（分散压力）
     - 亲和账号超过速率限制时强制跳过
  2. 按加权分数选取（排除速率受限账号）：
     - 无限额度 / quota 未知：1000 / (近1h请求数 + 1)
     - 有限额度：quota_remaining^2 / (近1h请求数 + 1)
     quota 由 dashboard 接口刷新时写入内存池（TTL 60s）
  3. 若所有账号均不可用，抛出异常

速率限制：
  每账号滑动窗口 60s 内最多 8 次请求（内存维护，重启归零）。
  超限的账号在本轮选择中跳过。

Session Affinity 粒度：api_key_id（同 key 的请求尽量打到同一账号，提升对话连贯性）。
"""
import collections
import logging
import random
import time
from typing import Optional

import aiosqlite

from config import DB_PATH, SESSION_AFFINITY_TTL
from services.token_manager import AccountEntry, get_pool

logger = logging.getLogger(__name__)

# ── 每账号速率限制（内存，滑动窗口） ─────────────────────────────────────────
RATE_LIMIT_MAX = 8          # 每账号每分钟最大请求数
RATE_LIMIT_WINDOW = 60      # 滑动窗口秒数
AFFINITY_PROB = 0.70        # 命中亲和时使用亲和账号的概率

# account_id → deque of timestamps
_rate_window: dict[int, collections.deque] = collections.defaultdict(
    lambda: collections.deque()
)

# ── 每账号不支持的模型集合（内存，重启清空） ──────────────────────────────────
# account_id → set of model names that returned model_not_supported
_unsupported_models: dict[int, set] = collections.defaultdict(set)


def mark_model_unsupported(account_id: int, model: str) -> None:
    """标记某账号不支持某模型（400 model_not_supported / no_available_model_endpoints）。"""
    _unsupported_models[account_id].add(model)
    logger.warning("Account %d marked as not supporting model %s", account_id, model)


def _supports_model(account_id: int, model: str) -> bool:
    """判断账号是否支持指定模型。"""
    return model not in _unsupported_models.get(account_id, set())


def _is_rate_limited(account_id: int) -> bool:
    """判断账号是否在最近 60s 内已达到 8 次上限。"""
    now = time.time()
    dq = _rate_window[account_id]
    # 清除过期时间戳
    while dq and now - dq[0] > RATE_LIMIT_WINDOW:
        dq.popleft()
    return len(dq) >= RATE_LIMIT_MAX


def _record_request(account_id: int) -> None:
    """记录一次对该账号的请求（时间戳入队）。"""
    _rate_window[account_id].append(time.time())


# ── 内部工具 ──────────────────────────────────────────────────────────────────

def _active_accounts(model: str = "") -> list[AccountEntry]:
    """返回当前状态为 active 且持有有效 copilot_token 且未超速率限制的账号列表。
    若指定 model，额外过滤掉已知不支持该模型的账号。"""
    now = int(time.time())
    return [
        e for e in get_pool().values()
        if e.status == "active" and e.copilot_token and e.expires_at > now + 10
        and not _is_rate_limited(e.account_id)
        and (not model or _supports_model(e.account_id, model))
    ]


def _weighted_choice(candidates: list[AccountEntry], weights: list[float]) -> AccountEntry:
    """加权随机选择（Python 3.6+ random.choices）。"""
    return random.choices(candidates, weights=weights, k=1)[0]


# ── 主入口 ────────────────────────────────────────────────────────────────────

async def pick_account(
    api_key_id: int,
    db: aiosqlite.Connection,
    model: str = "",
) -> AccountEntry:
    """为本次请求选择一个 Copilot 账号，写入/更新 affinity 表。
    model: 若指定，跳过已知不支持该模型的账号。"""
    pool = get_pool()
    candidates = _active_accounts(model)

    if not candidates:
        # fallback：忽略模型过滤重试（防止全部账号都被误标）
        candidates = _active_accounts()
        if not candidates:
            raise RuntimeError("No available Copilot accounts")
        logger.warning("No accounts support model %s, falling back to all accounts", model)

    now = int(time.time())

    # ── 1. Session Affinity（70% 概率使用，且亲和账号未超速率限制）────────────
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT github_account_id, last_used_at FROM session_affinity WHERE api_key_id = ?",
        (api_key_id,),
    ) as cur:
        affinity_row = await cur.fetchone()

    if affinity_row:
        affinty_acc_id = affinity_row["github_account_id"]
        last_used = affinity_row["last_used_at"]
        if (now - last_used) <= SESSION_AFFINITY_TTL and random.random() < AFFINITY_PROB:
            preferred = pool.get(affinty_acc_id)
            quota_ok = preferred and (
                preferred.quota_unlimited
                or preferred.quota_remaining is None
                or preferred.quota_remaining > 0
            )
            rate_ok = preferred and not _is_rate_limited(affinty_acc_id)
            model_ok = preferred and (not model or _supports_model(affinty_acc_id, model))
            if preferred and preferred.status == "active" and preferred.copilot_token and quota_ok and rate_ok and model_ok:
                _record_request(affinty_acc_id)
                await _update_affinity(db, api_key_id, affinty_acc_id, now)
                return preferred

    # ── 2. 加权选择 ──────────────────────────────────────────────────────────
    # 获取每个账号近1小时的请求数
    account_ids = [e.account_id for e in candidates]
    recent_counts: dict[int, int] = {aid: 0 for aid in account_ids}

    placeholders = ",".join("?" * len(account_ids))
    cutoff = now - 3600
    async with db.execute(
        f"""SELECT github_account_id, COUNT(*) as cnt
              FROM usage_records
             WHERE github_account_id IN ({placeholders})
               AND created_at > ?
             GROUP BY github_account_id""",
        (*account_ids, cutoff),
    ) as cur:
        async for row in cur:
            recent_counts[row[0]] = row[1]

    # 权重公式：
    #   - 无限额度 / 未知（quota_remaining=None）：基础分 1000，再除以近期请求数
    #   - 有限额度：使用 quota_remaining^2 使低额度账号概率显著降低
    #     例如 remaining=300 → 90000，remaining=30 → 900（差 100x 而非线性 10x）
    #   - remaining=0：权重为 0，完全不参与加权选择
    #   若所有候选权重均为 0（极端情况），回退到均等选择避免服务中断
    weights: list[float] = []
    for e in candidates:
        recent = recent_counts.get(e.account_id, 0)
        if e.quota_unlimited or e.quota_remaining is None:
            w = 1000.0 / (recent + 1)
        elif e.quota_remaining <= 0:
            w = 0.0
        else:
            w = (float(e.quota_remaining) ** 2) / (recent + 1)
        weights.append(w)

    # 若所有权重为 0（全部耗尽），降级为均等选择
    if all(w == 0.0 for w in weights):
        weights = [1.0] * len(candidates)

    chosen = _weighted_choice(candidates, weights)
    _record_request(chosen.account_id)
    await _upsert_affinity(db, api_key_id, chosen.account_id, now)
    return chosen


async def _update_affinity(
    db: aiosqlite.Connection,
    api_key_id: int,
    account_id: int,
    now: int,
) -> None:
    await db.execute(
        """UPDATE session_affinity
              SET last_used_at = ?, hit_count = hit_count + 1
            WHERE api_key_id = ?""",
        (now, api_key_id),
    )
    await db.commit()


async def _upsert_affinity(
    db: aiosqlite.Connection,
    api_key_id: int,
    account_id: int,
    now: int,
) -> None:
    await db.execute(
        """INSERT INTO session_affinity (api_key_id, github_account_id, last_used_at, hit_count)
                VALUES (?, ?, ?, 1)
           ON CONFLICT(api_key_id) DO UPDATE
              SET github_account_id = excluded.github_account_id,
                  last_used_at      = excluded.last_used_at,
                  hit_count         = hit_count + 1""",
        (api_key_id, account_id, now),
    )
    await db.commit()
