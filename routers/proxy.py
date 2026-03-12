"""统一代理端点：/v1/* 转发到 GitHub Copilot API 或第三方供应商。
支持：
  - OpenAI Chat Completions  (/v1/chat/completions)
  - OpenAI Responses API     (/v1/responses)
  - Anthropic Messages       (/v1/messages)
  - OpenAI Models            (/v1/models)
  - OpenAI Embeddings        (/v1/embeddings)
"""
import asyncio
import json
import logging
import re
import time
import uuid
from typing import Any, AsyncIterator

try:
    import orjson as _orjson
    def _fast_loads(s): return _orjson.loads(s)
    def _fast_dumps(obj): return _orjson.dumps(obj, option=_orjson.OPT_NON_STR_KEYS).decode()
except ImportError:
    def _fast_loads(s): return json.loads(s)
    def _fast_dumps(obj): return json.dumps(obj, ensure_ascii=False)

import aiosqlite
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from routers.deps import AuthContext, db_dep, require_api_key
from services import copilot_proxy, load_balancer, token_manager
from services.load_balancer import mark_model_unsupported
from services import provider_load_balancer, provider_proxy
from services.anthropic_compat import (
    anthropic_to_openai,
    openai_to_anthropic,
    openai_request_to_anthropic,
    anthropic_response_to_openai,
    AnthropicStreamConverter,
)
from services.openai_compat import (
    normalize_request,
    normalize_response,
    normalize_stream_chunk,
    normalize_extract_chunk,
    make_usage_chunk,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["proxy"])

# ── Background task tracking ──────────────────────────────────────────────────
# asyncio.create_task() tasks can be silently GC'd before completion unless
# a strong reference is held. This set keeps them alive until done.
_bg_tasks: set = set()

def _fire(coro) -> None:
    """Schedule a background coroutine; holds a reference so it isn't GC'd."""
    task = asyncio.create_task(coro)
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)



_http_client: httpx.AsyncClient | None = None


def set_http_client(client: httpx.AsyncClient) -> None:
    global _http_client
    _http_client = client


def get_http_client() -> httpx.AsyncClient:
    if _http_client is None:
        raise RuntimeError("HTTP client not initialized")
    return _http_client


# ── 本地 Token 估算（流式兜底用）────────────────────────────────────────────

def _estimate_tokens(text: str) -> int:
    """UTF-8 字节数 ÷ 3 粗估 token 数，适配中英文混合内容。"""
    return max(1, len(text.encode("utf-8")) // 3)


def _extract_prompt_text(payload: dict) -> str:
    """从 messages payload 中提取所有文本用于估算 prompt tokens。"""
    parts = []
    for msg in payload.get("messages", []):
        content = msg.get("content", "")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for c in content:
                if isinstance(c, dict) and c.get("type") == "text":
                    parts.append(c.get("text", ""))
    return "\n".join(parts)


def _merge_usage(provider_usage: dict, prompt_text: str, completion_text: str) -> dict:
    """以供应商数据为优先，逐字段补全 usage；缺失字段用本地估算填充。

    修复：原逻辑只有 total_tokens>0 才使用供应商数据，导致：
      - 有 prompt/completion 但无 total_tokens → 全部回退到估算（丢失真实数据）
      - Anthropic type 只有 output_tokens 没有 input_tokens → prompt=0 不估算
    新逻辑：逐字段独立判断，>0 的字段使用供应商值，否则本地估算兜底。
    """
    pu = provider_usage or {}
    pt = pu.get("prompt_tokens", 0) or 0
    ct = pu.get("completion_tokens", 0) or 0
    tt = pu.get("total_tokens", 0) or 0

    estimated = False
    if pt == 0:
        pt = _estimate_tokens(prompt_text)
        estimated = True
    if ct == 0:
        ct = _estimate_tokens(completion_text) if completion_text else 0
        estimated = True
    if tt == 0:
        tt = pt + ct

    result: dict = {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": tt}
    if estimated:
        result["_estimated"] = True
    return result


# ── 模型名归一化 ──────────────────────────────────────────────────────────────

_DATE_SUFFIX_RE = re.compile(r'(-\d{8}|-\d{4}-\d{2}-\d{2})$')
_CLAUDE_VERSION_RE = re.compile(r'^(claude-[a-z]+-?)(\d{1,2})-(\d{1,2})(-.+)?$')


def _normalize_model_name(model: str) -> str:
    """
    将带日期后缀或非标准格式的模型名归一化为系统内部模型名。

    规则（按顺序应用）：
    1. 去掉 8 位日期后缀  -YYYYMMDD  或  -YYYY-MM-DD
       例：claude-sonnet-4-5-20250922  →  claude-sonnet-4-5
           gpt-4o-2024-11-20           →  gpt-4o
    2. Claude 模型版本号：把末尾 major-minor 还原为 major.minor（点分）
       例：claude-sonnet-4-5  →  claude-sonnet-4.5
           claude-opus-4-6    →  claude-opus-4.6
           claude-opus-4-6-fast → claude-opus-4.6-fast
    3. 如果经过前两步仍找不到精确匹配，对 cached models 做前缀模糊匹配兜底。
    """
    if not model:
        return model

    # Step 1: strip trailing date suffix
    normalized = _DATE_SUFFIX_RE.sub('', model)

    # Step 2: fix claude version dot notation (e.g. "4-5" → "4.5")
    m = _CLAUDE_VERSION_RE.match(normalized)
    if m:
        prefix, major, minor, suffix = m.group(1), m.group(2), m.group(3), m.group(4) or ''
        normalized = f"{prefix}{major}.{minor}{suffix}"

    # Step 3: fuzzy prefix fallback against cached known models
    if normalized != model:  # only do lookup if we actually changed something
        known_ids: list[str] = []
        try:
            cached = get_cached_models()
            known_ids = [m["id"] for m in cached.get("data", [])]
        except Exception:
            pass

        if known_ids and normalized not in known_ids:
            # exact prefix: find models that start with `normalized`
            candidates = [mid for mid in known_ids if mid.startswith(normalized)]
            if len(candidates) == 1:
                normalized = candidates[0]
            elif not candidates:
                # reverse prefix: normalized starts with a known model id (e.g. unknown suffix)
                candidates = [mid for mid in known_ids if normalized.startswith(mid)]
                if candidates:
                    normalized = max(candidates, key=len)  # most specific

    return normalized


# ── 后端解析：Copilot 或第三方 ────────────────────────────────────────────────

async def _resolve_backend(model: str, auth: AuthContext, db: aiosqlite.Connection):
    """
    返回:
      ('provider', entry, model_id) — 路由到第三方供应商
      ('copilot', account)           — 路由到 Copilot 池
    对无 GitHub 账号且非 public 模型的请求返回 403。

    支持 model@ProviderName 格式强制指定供应商，忽略优先级负载均衡。
    例如: gpt-5.3@CodexManager
    """
    # Parse optional @provider suffix
    forced_provider: str | None = None
    resolved_model = model
    if "@" in model:
        parts = model.rsplit("@", 1)
        resolved_model = parts[0].strip()
        forced_provider = parts[1].strip()

    # @Copilot forces routing to the Copilot pool, bypassing third-party providers
    if forced_provider and forced_provider.lower() == "copilot":
        if not auth.has_github_account:
            raise HTTPException(
                403,
                "no_github_account: 您需要先向账号池添加至少一个 GitHub Copilot 账号才能使用此模型。"
                "请访问控制台 → 我的账号 → 添加账号。",
            )
        try:
            account = await load_balancer.pick_account(auth.api_key_id, db, model=resolved_model)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))
        return ("copilot", account)

    result = await provider_load_balancer.pick_provider_for_model(
        resolved_model, auth.api_key_id, db, force_provider_name=forced_provider
    )
    if result:
        entry, model_id, is_public = result
        # Non-public provider model still requires GitHub account
        if not is_public and not auth.has_github_account:
            raise HTTPException(
                403,
                "no_github_account: 您需要先向账号池添加至少一个 GitHub Copilot 账号才能使用此模型。"
                "请访问控制台 → 我的账号 → 添加账号。",
            )
        return ("provider", entry, model_id)

    # Fallback: Copilot pool
    if not auth.has_github_account:
        raise HTTPException(
            403,
            "no_github_account: 您需要先向账号池添加至少一个 GitHub Copilot 账号才能使用 API Key 服务。"
            "请访问控制台 → 我的账号 → 添加账号。",
        )
    try:
        account = await load_balancer.pick_account(auth.api_key_id, db, model=resolved_model)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    return ("copilot", account)


# ── 第三方用量记录 ────────────────────────────────────────────────────────────

async def _record_ext_usage(api_key_id, provider_id, model_alias, model_id, usage, endpoint, status_code, latency_ms):
    """将第三方用量写入内存缓冲区，由后台统一落库。"""
    pt = usage.get("prompt_tokens", 0) if usage else 0
    ct = usage.get("completion_tokens", 0) if usage else 0
    tt = usage.get("total_tokens", pt + ct) if usage else 0
    async with _ext_usage_buffer_lock:
        _ext_usage_buffer.append((api_key_id, provider_id, model_alias, model_id, pt, ct, tt, endpoint, status_code, latency_ms))


# ── 用量记录（内存缓冲批量写入）──────────────────────────────────────────────────

_usage_buffer: list[tuple] = []   # (api_key_id, account_id, github_login, model, pt, ct, tt, endpoint, status_code, latency_ms, today)
_usage_buffer_lock = asyncio.Lock()

_ext_usage_buffer: list[tuple] = []  # (api_key_id, provider_id, model_alias, model_id, pt, ct, tt, endpoint, status_code, latency_ms)
_ext_usage_buffer_lock = asyncio.Lock()

async def _flush_usage_buffer():
    """批量将缓冲区记录写入 DB，每 5s 由后台任务触发。"""
    from database import get_db

    # ── Copilot usage ──────────────────────────────────────────────────────────
    async with _usage_buffer_lock:
        if _usage_buffer:
            batch = _usage_buffer.copy()
            _usage_buffer.clear()
        else:
            batch = []

    if batch:
        try:
            async with get_db() as db:
                await db.executemany(
                    """INSERT INTO usage_records
                       (api_key_id, github_account_id, github_login, model, prompt_tokens, completion_tokens,
                         total_tokens, endpoint, status_code, latency_ms)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    [(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]) for r in batch],
                )
                for r in batch:
                    await db.execute(
                        """INSERT INTO usage_daily (api_key_id, github_account_id, github_login, date, total_requests, total_tokens)
                                VALUES (?,?,?,?,1,?)
                           ON CONFLICT(api_key_id, github_account_id, date) DO UPDATE
                              SET total_requests=total_requests+1, total_tokens=total_tokens+excluded.total_tokens""",
                        (r[0], r[1], r[2], r[10], r[6]),
                    )
                await db.commit()
        except Exception as exc:
            logger.warning("Failed to flush usage buffer: %s", exc)
            async with _usage_buffer_lock:
                _usage_buffer.extend(batch)

    # ── Ext (third-party) usage ────────────────────────────────────────────────
    async with _ext_usage_buffer_lock:
        if _ext_usage_buffer:
            ext_batch = _ext_usage_buffer.copy()
            _ext_usage_buffer.clear()
        else:
            ext_batch = []

    if ext_batch:
        try:
            async with get_db() as db:
                await db.executemany(
                    """INSERT INTO ext_usage_records
                       (api_key_id, provider_id, model_alias, model_id, prompt_tokens,
                        completion_tokens, total_tokens, endpoint, status_code, latency_ms)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    ext_batch,
                )
                await db.commit()
        except Exception as exc:
            logger.warning("Failed to flush ext usage buffer: %s", exc)
            async with _ext_usage_buffer_lock:
                _ext_usage_buffer.extend(ext_batch)


async def _usage_flush_loop():
    while True:
        await asyncio.sleep(5)
        await _flush_usage_buffer()


async def _record_usage(db_or_none, api_key_id, account_id, github_login, model, usage, endpoint, status_code, latency_ms):
    """将用量写入内存缓冲区（非阻塞），由后台任务批量落库。"""
    pt = usage.get("prompt_tokens", 0) if usage else 0
    ct = usage.get("completion_tokens", 0) if usage else 0
    tt = usage.get("total_tokens", pt + ct) if usage else 0
    today = time.strftime("%Y-%m-%d", time.localtime())
    async with _usage_buffer_lock:
        _usage_buffer.append((api_key_id, account_id, github_login, model, pt, ct, tt, endpoint, status_code, latency_ms, today))


# ── /v1/models ────────────────────────────────────────────────────────────────

# Cached model list for frontend (no auth needed)
_models_cache: dict = {"all": [], "chat": [], "embedding": []}
_models_cache_ts: float = 0.0
_models_info_cache: dict[str, dict] = {}   # model_id -> rich capabilities dict
_MODELS_TTL = 300.0  # 5 minutes


def _classify_models(ids: list[str]) -> dict:
    """Split model IDs into chat and embedding categories."""
    embedding = [m for m in ids if "embed" in m.lower()]
    chat = [m for m in ids if "embed" not in m.lower()]
    return {"all": ids, "chat": chat, "embedding": embedding}


async def _get_ext_model_ids_all() -> list[str]:
    """从 DB 读取所有启用的第三方模型 alias（供 /hub/models 使用）。"""
    from database import get_db
    try:
        async with get_db() as db:
            async with db.execute(
                """SELECT DISTINCT model_alias FROM ext_provider_models epm
                   JOIN ext_providers ep ON ep.id = epm.provider_id
                   WHERE epm.enabled=1 AND ep.status='active'"""
            ) as cur:
                rows = await cur.fetchall()
        return [r[0] for r in rows]
    except Exception:
        return []


async def _refresh_models_cache() -> None:
    """Fetch and cache the model list from a real account + third-party providers."""
    global _models_cache, _models_cache_ts, _models_info_cache
    try:
        copilot_ids: list[str] = []
        pool = token_manager.get_pool()
        active = [e for e in pool.values() if e.status == "active" and e.copilot_token]
        if active:
            entry = active[0]
            client = get_http_client()
            result = await copilot_proxy.get_models(client, entry)
            if hasattr(result, 'body'):
                data = _fast_loads(result.body)
            elif isinstance(result, dict):
                data = result
            else:
                data = {}
            raw_models = data.get("data", [])
            copilot_ids = [m["id"] for m in raw_models]
            # Build rich info map from capabilities
            for m in raw_models:
                caps = m.get("capabilities", {})
                limits = caps.get("limits", {})
                _models_info_cache[m["id"]] = {
                    "id": m["id"],
                    "name": m.get("name", m["id"]),
                    "vendor": m.get("vendor", ""),
                    "type": caps.get("type", "chat"),
                    "preview": m.get("preview", False),
                    "model_picker_enabled": m.get("model_picker_enabled", True),
                    "context_window": limits.get("max_context_window_tokens"),
                    "max_output_tokens": limits.get("max_output_tokens") or limits.get("max_non_streaming_output_tokens"),
                    "max_prompt_tokens": limits.get("max_prompt_tokens"),
                    "supports_vision": bool(caps.get("limits", {}).get("vision")),
                    "supports_tools": caps.get("supports", {}).get("tool_calls", False),
                    "supports_reasoning": bool(caps.get("supports", {}).get("adaptive_thinking")),
                    "source": "copilot",
                }

        ext_ids = await _get_ext_model_ids_all()
        # Deduplicate, ext models listed after copilot
        all_ids = list(dict.fromkeys(copilot_ids + ext_ids))
        if all_ids:
            _models_cache = _classify_models(all_ids)
            _models_cache_ts = time.time()
            logger.info("Models cache refreshed: %d models (%d chat, %d embedding)",
                        len(all_ids), len(_models_cache["chat"]), len(_models_cache["embedding"]))
    except Exception as e:
        logger.warning("Failed to refresh models cache: %s", e)


def get_cached_models() -> dict:
    return _models_cache


def get_cached_models_info() -> dict:
    return _models_info_cache


@router.get("/models")
async def list_models(
    auth: AuthContext = Depends(require_api_key),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """返回当前 API Key 可用的模型列表：
    - 有 GitHub 账号：Copilot 模型 + 所有启用的第三方模型
    - 无 GitHub 账号：仅公共第三方模型
    """
    import time as _time
    now_ts = _time.time()
    models_data: list[dict] = []

    # Copilot models (only if user has github account)
    if auth.has_github_account:
        client = get_http_client()
        try:
            account = await load_balancer.pick_account(auth.api_key_id, db)
            result = await copilot_proxy.get_models(client, account)
            if isinstance(result, dict):
                data = result
            elif hasattr(result, 'body'):
                data = _fast_loads(result.body)
            else:
                data = {}
            models_data.extend(data.get("data", []))
        except Exception as e:
            logger.warning("Failed to get Copilot models: %s", e)

    # Third-party models
    ext_models = await provider_load_balancer.get_available_models_for_user(db, auth.has_github_account)

    # Deduplicate by id (Copilot sometimes returns duplicates)
    seen_ids: set[str] = set()
    deduped: list[dict] = []
    for m in models_data:
        mid = m.get("id", "")
        if mid and mid not in seen_ids:
            seen_ids.add(mid)
            deduped.append(m)
    models_data = deduped

    for em in ext_models:
        alias = em["model_alias"]
        # Don't duplicate if same name as a copilot model
        if not any(m.get("id") == alias for m in models_data):
            caps = em.get("capabilities") or ["chat"]
            if isinstance(caps, str):
                import json as _json
                try: caps = _json.loads(caps)
                except Exception: caps = ["chat"]
            models_data.append({
                "id": alias,
                "object": "model",
                "created": int(now_ts),
                "owned_by": em.get("provider_name", "third-party"),
                "context_length": em.get("context_length"),
                "max_output_tokens": em.get("max_output_tokens"),
                "max_prompt_tokens": em.get("max_prompt_tokens"),
                "supports_vision": bool(em.get("supports_vision")),
                "supports_tools": bool(em.get("supports_tools", 1)),
                "supports_reasoning": bool(em.get("supports_reasoning")),
                "is_public": bool(em.get("is_public")),
            })

    return JSONResponse(content={"object": "list", "data": models_data})


# ── /v1/chat/completions ──────────────────────────────────────────────────────

@router.post("/chat/completions")
async def chat_completions(
    request: Request,
    auth: AuthContext = Depends(require_api_key),
    db: aiosqlite.Connection = Depends(db_dep),
):
    raw_payload = await request.json()
    payload = normalize_request(raw_payload)
    stream = payload.get("stream", False)
    include_usage = (raw_payload.get("stream_options") or {}).get("include_usage", False)
    model = raw_payload.get("model", "unknown")
    # 归一化模型名（去日期后缀，版本点号还原，前缀模糊匹配）
    model = _normalize_model_name(model)
    client = get_http_client()
    start_ms = int(time.time() * 1000)

    backend = await _resolve_backend(model, auth, db)
    # Strip @provider suffix from model name for recording purposes
    model = model.rsplit("@", 1)[0] if "@" in model else model
    if payload.get("model", "") != model:
        payload["model"] = model

    # ── Third-party provider path ──────────────────────────────────────────────
    if backend[0] == "provider":
        _, prov_entry, model_id = backend
        try:
            # Anthropic-type provider: convert OAI→Anthropic, call messages API, convert back
            if prov_entry.provider_type == "anthropic":
                anthropic_payload = openai_request_to_anthropic(payload)
                if stream:
                    return StreamingResponse(
                        _stream_anthropic_provider_to_oai(client, prov_entry, model_id, anthropic_payload, model,
                                                          auth.api_key_id, start_ms, request.url.path, include_usage),
                        media_type="text/event-stream",
                        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                    )
                else:
                    data = await provider_proxy.forward_messages(client, prov_entry, model_id, anthropic_payload)
                    latency_ms = int(time.time() * 1000) - start_ms
                    provider_usage = data.get("usage") or {}
                    if "input_tokens" in provider_usage or "output_tokens" in provider_usage:
                        provider_usage = {
                            "prompt_tokens": provider_usage.get("input_tokens", 0),
                            "completion_tokens": provider_usage.get("output_tokens", 0),
                            "total_tokens": provider_usage.get("input_tokens", 0) + provider_usage.get("output_tokens", 0),
                        }
                    completion_text = "".join(
                        c.get("text", "") for c in data.get("content") or []
                        if isinstance(c, dict) and c.get("type") == "text"
                    )
                    final_usage = _merge_usage(provider_usage, _extract_prompt_text(payload), completion_text)
                    _fire(_record_ext_usage(
                        auth.api_key_id, prov_entry.provider_id, model, model_id,
                        final_usage, request.url.path, 200, latency_ms))
                    # Convert Anthropic response → OpenAI format
                    oai_resp = anthropic_response_to_openai(data, model)
                    return JSONResponse(content=oai_resp)
            # openai_compat provider: forward as-is
            if stream:
                return StreamingResponse(
                    _stream_provider_and_record(client, prov_entry, model_id, payload, model,
                                                auth.api_key_id, start_ms, request.url.path, include_usage),
                    media_type="text/event-stream",
                    headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                )
            else:
                data = await provider_proxy.forward_chat(client, prov_entry, model_id, payload)
                latency_ms = int(time.time() * 1000) - start_ms
                # Estimate tokens locally if provider didn't return usage
                provider_usage = data.get("usage") or {}
                # Extract completion text from non-streaming response
                completion_text = ""
                for choice in data.get("choices") or []:
                    msg = choice.get("message") or {}
                    if msg.get("content"):
                        completion_text += msg["content"]
                final_usage = _merge_usage(provider_usage, _extract_prompt_text(payload), completion_text)
                _fire(_record_ext_usage(
                    auth.api_key_id, prov_entry.provider_id, model, model_id,
                    final_usage, request.url.path, 200, latency_ms))
                return JSONResponse(content=data)
        except httpx.HTTPStatusError as exc:
            raise HTTPException(exc.response.status_code, exc.response.text[:500])

    # ── Copilot path ───────────────────────────────────────────────────────────
    account = backend[1]
    use_responses = copilot_proxy.needs_responses_api(model)

    for attempt in range(2):
        try:
            if stream:
                return StreamingResponse(
                    _stream_and_record(client, account, payload, auth.api_key_id, model,
                                       start_ms, db, request.url.path, include_usage,
                                       use_responses=use_responses),
                    media_type="text/event-stream",
                    headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                )
            else:
                if use_responses:
                    data = await copilot_proxy.chat_via_responses(client, account, payload)
                    data = normalize_response(data)
                else:
                    # 内部走流式收集，规避 Copilot 非流式 tool_calls=null 的 bug
                    data = await _copilot_chat_non_stream(client, account, payload, model)
                    data = normalize_response(data)
                # 确保响应体中的 model 字段为归一化模型名
                data["model"] = model
                latency_ms = int(time.time() * 1000) - start_ms
                _fire(_record_usage(None, auth.api_key_id, account.account_id, account.github_login, model,
                                                  data.get("usage") or {}, request.url.path, 200, latency_ms))
                return JSONResponse(content=data)
        except httpx.HTTPStatusError as exc:
            body_text = ""
            try: body_text = exc.response.text
            except Exception: pass
            logger.error("Copilot %d /chat/completions model=%s body=%s", exc.response.status_code, model, body_text[:300])
            if exc.response.status_code == 429 and attempt == 0:
                await token_manager.mark_rate_limited(account.account_id)
                # 重新选一个不同的账号重试
                try:
                    account = await load_balancer.pick_account(auth.api_key_id, db, model=model)
                except RuntimeError:
                    raise HTTPException(503, "No available Copilot accounts after rate limit")
                continue
            if exc.response.status_code == 400 and attempt == 0:
                # 检查是否是模型不支持错误，若是则标记该账号并重试
                if any(kw in body_text for kw in ("model_not_supported", "no_available_model_endpoints", "no endpoints available")):
                    mark_model_unsupported(account.account_id, model)
                    try:
                        account = await load_balancer.pick_account(auth.api_key_id, db, model=model)
                    except RuntimeError:
                        raise HTTPException(400, body_text or "Model not supported by any available account")
                    continue
            raise HTTPException(exc.response.status_code, body_text or "Copilot API error")

    raise HTTPException(503, "No available Copilot accounts")


async def _make_error_chunk(resp_id: str, model: str, msg: str) -> bytes:
    """生成一个带错误信息的 completion chunk，确保 OpenAI SDK snapshot 不为空。"""
    chunk = {
        "id": resp_id, "object": "chat.completion.chunk",
        "created": int(time.time()), "model": model,
        "choices": [{"index": 0, "delta": {"content": f"\n[Error: {msg}]"},
                     "finish_reason": "stop", "logprobs": None}],
    }
    return f"data: {_fast_dumps(chunk)}\n\n".encode()


async def _copilot_chat_non_stream(client, account, payload: dict, model: str) -> dict:
    """Copilot 非流式请求——内部走流式收集 chunk，规避 Copilot 非流式 tool_calls=null 的 bug。

    Copilot 非流式模式下，即使 finish_reason="tool_calls"，message.tool_calls 也是 null。
    通过内部流式 + 收集，可以正确得到完整的 tool_calls 数据。
    """
    stream_fn = copilot_proxy.stream_chat_completions

    resp_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    model_out = model
    content_parts: list[str] = []
    tool_calls_by_idx: dict[int, dict] = {}  # idx → tool_call obj
    finish_reason: str = "stop"
    usage: dict = {}
    created: int = int(time.time())

    # Stream internally with stream=True
    stream_payload = {**payload, "stream": True}
    async for event in stream_fn(client, account, stream_payload):
        line = event.decode(errors="ignore").rstrip()
        if line == "data: [DONE]":
            break
        if not line.startswith("data: "):
            continue
        try:
            obj = _fast_loads(line[6:])
        except Exception:
            continue

        if obj.get("id"):
            resp_id = obj["id"]
        # 不使用 Copilot 返回的 model 字段，始终保持用户请求的归一化模型名
        if obj.get("created"):
            created = obj["created"]
        if obj.get("usage"):
            usage = obj["usage"]

        for choice in obj.get("choices") or []:
            delta = choice.get("delta") or {}
            fr = choice.get("finish_reason")
            if fr:
                finish_reason = fr

            # Accumulate content
            if delta.get("content"):
                content_parts.append(delta["content"])

            # Accumulate tool_calls (normalize index: 1→0 same as normalize_extract_chunk)
            for tc in delta.get("tool_calls") or []:
                orig_idx = tc.get("index", 0)
                if orig_idx not in tool_calls_by_idx:
                    # Remap to 0-based sequential
                    new_idx = len(tool_calls_by_idx)
                    tool_calls_by_idx[orig_idx] = {
                        "index": new_idx,
                        "id": tc.get("id", ""),
                        "type": "function",
                        "function": {"name": tc.get("function", {}).get("name", ""), "arguments": ""},
                    }
                fn = tc.get("function") or {}
                if fn.get("arguments"):
                    tool_calls_by_idx[orig_idx]["function"]["arguments"] += fn["arguments"]
                if tc.get("id") and not tool_calls_by_idx[orig_idx]["id"]:
                    tool_calls_by_idx[orig_idx]["id"] = tc["id"]

    content = "".join(content_parts) or None
    tool_calls = [tool_calls_by_idx[k] for k in sorted(tool_calls_by_idx)] or None

    return {
        "id": resp_id,
        "object": "chat.completion",
        "created": created,
        "model": model_out,
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": content,
                "tool_calls": tool_calls,
                "refusal": None,
                "annotations": [],
            },
            "finish_reason": finish_reason,
            "logprobs": None,
        }],
        "usage": usage,
    }


async def _stream_and_record(client, account, payload, api_key_id, model,
                              start_ms, db, path, include_usage: bool = False,
                              use_responses: bool = False):
    """流式代理并记录用量。

    - responses 路径：每次 yield 已是完整 SSE event，直接提取 id/usage
    - chat/completions 路径：用 normalize_extract_chunk 一次 JSON 操作同时
      完成字段规范化 + id/usage 提取，消除原来的双重解析。
    """
    usage: dict = {}
    resp_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    yielded_chunks = 0  # 追踪是否已发出有效 chunk，避免 OpenAI SDK snapshot=None
    stream_fn = (copilot_proxy.stream_via_responses if use_responses
                 else copilot_proxy.stream_chat_completions)
    try:
        async for event in stream_fn(client, account, payload):
            # event = b"data: {...}\n\n" 或 b"data: [DONE]\n\n"
            line = event.decode(errors="ignore").rstrip()   # strip 尾部 \n\n
            if line == "data: [DONE]":
                break   # 拦截 [DONE]，收尾后统一发送
            if use_responses:
                # responses API 已是标准格式，仅提取 id/usage（一次解析）
                if line.startswith("data: "):
                    try:
                        obj = _fast_loads(line[6:])
                        if obj.get("id"):
                            resp_id = obj["id"]
                        if obj.get("usage"):
                            usage = obj["usage"]
                    except Exception:
                        pass
                yield (line + "\n\n").encode()
            else:
                # chat/completions：一次 JSON 操作：规范化 + 提取 id/usage + 覆盖模型名
                normalized, meta = normalize_extract_chunk(line, override_model=model)
                if meta.get("id"):
                    resp_id = meta["id"]
                if meta.get("usage"):
                    usage = meta["usage"]
                yield (normalized + "\n\n").encode()
            yielded_chunks += 1
    except httpx.HTTPStatusError as exc:
        # Copilot 返回 4xx/5xx：已承诺 200 OK，补发一个 error chunk 避免 SDK AssertionError
        body = ""
        try: body = exc.response.text[:200]
        except Exception: pass
        if exc.response.status_code == 400 and any(kw in body for kw in ("model_not_supported", "no_available_model_endpoints", "no endpoints available")):
            mark_model_unsupported(account.account_id, model)
            logger.warning("Stream: marked account %d as not supporting model %s", account.account_id, model)
        if yielded_chunks == 0:
            yield await _make_error_chunk(resp_id, model, f"Copilot {exc.response.status_code}: {body}")
    except Exception as exc:
        # 其他异常（连接超时等）
        if yielded_chunks == 0:
            yield await _make_error_chunk(resp_id, model, str(exc)[:200])
    finally:
        # 如需 include_usage，在 [DONE] 前注入 usage chunk（其内含 [DONE]）
        if include_usage and usage:
            yield make_usage_chunk(resp_id, model, usage)
        else:
            yield b"data: [DONE]\n\n"

        latency_ms = int(time.time() * 1000) - start_ms
        _fire(_record_usage(None, api_key_id, account.account_id, account.github_login, model,
                                          usage, path, 200, latency_ms))


async def _stream_provider_and_record(client, prov_entry, model_id, payload, model_alias,
                                       api_key_id, start_ms, path, include_usage: bool = False):
    """流式转发第三方供应商响应（OpenAI-compat）并记录用量。

    使用 stream_chat_lines() 逐行读取 SSE，与 CLIProxyAPI bufio.Scanner 模式一致，
    无需手动 \\n\\n 缓冲，彻底避免跨块切割导致的断流。
    每行单独作为完整 SSE 事件发出（标准 OAI 格式：每 event 单行 data: {...}）。
    """
    usage: dict = {}
    completion_text: list[str] = []
    resp_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    prompt_text = _extract_prompt_text(payload)
    try:
        async for line in provider_proxy.stream_chat_lines(client, prov_entry, model_id, payload):
            if line == "data: [DONE]":
                break
            if line.startswith("data: ") and len(line) > 6:
                try:
                    obj = _fast_loads(line[6:])
                    if obj.get("id"):
                        resp_id = obj["id"]
                    if obj.get("usage"):
                        usage = obj["usage"]
                    for choice in obj.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            completion_text.append(delta["content"])
                except Exception:
                    pass
            yield (line + "\n\n").encode()
    finally:
        final_usage = _merge_usage(usage, prompt_text, "".join(completion_text))
        if include_usage and final_usage:
            yield make_usage_chunk(resp_id, model_alias, final_usage)
        else:
            yield b"data: [DONE]\n\n"
        latency_ms = int(time.time() * 1000) - start_ms
        _fire(_record_ext_usage(
            api_key_id, prov_entry.provider_id, model_alias, model_id,
            final_usage, path, 200, latency_ms))


async def _stream_anthropic_provider_to_oai(client, prov_entry, model_id, anthropic_payload, model_alias,
                                             api_key_id, start_ms, path, include_usage: bool = False):
    """流式转发 Anthropic 类型供应商并将事件转换为 OpenAI SSE 格式输出。

    使用 stream_messages_lines() 逐行读取，与 CLIProxyAPI bufio.Scanner 模式一致。
    Anthropic SSE 每个事件含 `event: type` 行和 `data: {...}` 行，
    我们只需处理 `data:` 行（type 字段在 JSON 中），`event:` 和空行直接忽略。
    """
    usage: dict = {}
    completion_text: list[str] = []
    resp_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    prompt_text = _extract_prompt_text(anthropic_payload)
    # track content_block_start types for tool_use detection: block_index → type
    block_types: dict[int, str] = {}
    # track tool_call mapping: block_index → oai_tool_call_index (0-based)
    tool_call_map: dict[int, int] = {}
    try:
        async for line in provider_proxy.stream_messages_lines(client, prov_entry, model_id, anthropic_payload):
            if not line.startswith("data: "):
                continue  # skip event: lines, ping lines, etc.
            try:
                obj = _fast_loads(line[6:])
            except Exception:
                continue
            evt_type = obj.get("type", "")

            if evt_type == "content_block_start":
                blk = obj.get("content_block") or {}
                idx = obj.get("index", 0)
                blk_type = blk.get("type", "text")
                block_types[idx] = blk_type
                if blk_type == "tool_use":
                    tc_idx = len(tool_call_map)
                    tool_call_map[idx] = tc_idx
                    # emit tool_call start delta with id and name
                    oai_chunk = {
                        "id": resp_id, "object": "chat.completion.chunk",
                        "created": int(time.time()), "model": model_alias,
                        "choices": [{"index": 0, "delta": {
                            "tool_calls": [{"index": tc_idx, "id": blk.get("id", ""),
                                            "type": "function",
                                            "function": {"name": blk.get("name", ""), "arguments": ""}}]
                        }, "finish_reason": None}],
                    }
                    yield f"data: {_fast_dumps(oai_chunk)}\n\n".encode()

            elif evt_type == "content_block_delta":
                idx = obj.get("index", 0)
                delta = obj.get("delta") or {}
                if delta.get("type") == "text_delta":
                    text = delta.get("text", "")
                    if text:
                        completion_text.append(text)
                        oai_chunk = {
                            "id": resp_id, "object": "chat.completion.chunk",
                            "created": int(time.time()), "model": model_alias,
                            "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}],
                        }
                        yield f"data: {_fast_dumps(oai_chunk)}\n\n".encode()
                elif delta.get("type") == "input_json_delta":
                    partial = delta.get("partial_json", "")
                    if partial and idx in tool_call_map:
                        tc_idx = tool_call_map[idx]
                        oai_chunk = {
                            "id": resp_id, "object": "chat.completion.chunk",
                            "created": int(time.time()), "model": model_alias,
                            "choices": [{"index": 0, "delta": {
                                "tool_calls": [{"index": tc_idx,
                                                "function": {"arguments": partial}}]
                            }, "finish_reason": None}],
                        }
                        yield f"data: {_fast_dumps(oai_chunk)}\n\n".encode()

            elif evt_type == "message_start":
                u = (obj.get("message") or {}).get("usage") or {}
                # 无论是否为 0 都记录，_merge_usage 会在 0 时用估算填充
                if u.get("input_tokens") is not None:
                    usage["prompt_tokens"] = u["input_tokens"]
                # 有些供应商在 message_start 里同时给 output_tokens（如缓存命中场景）
                if u.get("output_tokens") is not None:
                    usage["completion_tokens"] = u["output_tokens"]

            elif evt_type == "message_delta":
                stop_reason = (obj.get("delta") or {}).get("stop_reason", "end_turn")
                stop_map = {"end_turn": "stop", "max_tokens": "length", "tool_use": "tool_calls"}
                finish = stop_map.get(stop_reason, "stop")
                u = obj.get("usage") or {}
                if u.get("output_tokens") is not None:
                    usage["completion_tokens"] = u["output_tokens"]
                # total 由 _merge_usage 计算，不在此强行设 0
                oai_chunk = {
                    "id": resp_id, "object": "chat.completion.chunk",
                    "created": int(time.time()), "model": model_alias,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                }
                yield f"data: {_fast_dumps(oai_chunk)}\n\n".encode()

            elif evt_type == "message_stop":
                break  # stream fully done

    finally:
        final_usage = _merge_usage(usage, prompt_text, "".join(completion_text))
        if include_usage and final_usage:
            yield make_usage_chunk(resp_id, model_alias, final_usage)
        else:
            yield b"data: [DONE]\n\n"
        latency_ms = int(time.time() * 1000) - start_ms
        _fire(_record_ext_usage(
            api_key_id, prov_entry.provider_id, model_alias, model_id,
            final_usage, path, 200, latency_ms))



@router.post("/embeddings")
async def embeddings(
    request: Request,
    auth: AuthContext = Depends(require_api_key),
    db: aiosqlite.Connection = Depends(db_dep),
):
    payload = await request.json()
    client = get_http_client()
    # Embeddings always go to Copilot (third-party providers rarely support embeddings via this path)
    if not auth.has_github_account:
        raise HTTPException(
            403,
            "no_github_account: 您需要先向账号池添加至少一个 GitHub Copilot 账号才能使用此服务。",
        )
    try:
        account = await load_balancer.pick_account(auth.api_key_id, db)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    try:
        data = await copilot_proxy.create_embeddings(client, account, payload)
        return JSONResponse(content=data)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(exc.response.status_code, exc.response.text)


# ── /v1/messages  (Anthropic Messages API) ───────────────────────────────────

@router.post("/messages")
async def anthropic_messages(
    request: Request,
    auth: AuthContext = Depends(require_api_key),
    db: aiosqlite.Connection = Depends(db_dep),
):
    anthropic_payload = await request.json()
    original_model = anthropic_payload.get("model", "claude-3-5-sonnet-20241022")
    # 归一化模型名（去日期后缀，版本点号还原，前缀模糊匹配）
    original_model = _normalize_model_name(original_model)
    stream = anthropic_payload.get("stream", False)
    client = get_http_client()
    start_ms = int(time.time() * 1000)

    backend = await _resolve_backend(original_model, auth, db)
    # Strip @provider suffix for recording purposes
    original_model = original_model.rsplit("@", 1)[0] if "@" in original_model else original_model

    # ── Third-party provider (native Anthropic) ────────────────────────────────
    if backend[0] == "provider":
        _, prov_entry, model_id = backend
        if prov_entry.provider_type == "anthropic":
            try:
                if stream:
                    return StreamingResponse(
                        _stream_provider_raw(provider_proxy.stream_messages, client, prov_entry, model_id, anthropic_payload,
                                             original_model, auth.api_key_id, start_ms, request.url.path),
                        media_type="text/event-stream",
                        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                    )
                data = await provider_proxy.forward_messages(client, prov_entry, model_id, anthropic_payload)
                latency_ms = int(time.time() * 1000) - start_ms
                # Estimate tokens locally if Anthropic provider didn't return usage
                provider_usage = data.get("usage") or {}
                if "input_tokens" in provider_usage or "output_tokens" in provider_usage:
                    # Normalize Anthropic usage keys
                    provider_usage = {
                        "prompt_tokens": provider_usage.get("input_tokens", 0),
                        "completion_tokens": provider_usage.get("output_tokens", 0),
                        "total_tokens": provider_usage.get("input_tokens", 0) + provider_usage.get("output_tokens", 0),
                    }
                completion_text = "".join(
                    c.get("text", "") for c in data.get("content") or []
                    if isinstance(c, dict) and c.get("type") == "text"
                )
                final_usage = _merge_usage(provider_usage, _extract_prompt_text(anthropic_payload), completion_text)
                _fire(_record_ext_usage(
                    auth.api_key_id, prov_entry.provider_id, original_model, model_id,
                    final_usage, request.url.path, 200, latency_ms))
                return JSONResponse(content=data)
            except httpx.HTTPStatusError as exc:
                raise HTTPException(exc.response.status_code, exc.response.text[:500])

        # openai_compat provider: convert anthropic → openai
        oai_payload = normalize_request(anthropic_to_openai(anthropic_payload))
        try:
            if stream:
                msg_id = "msg_" + uuid.uuid4().hex[:24]
                return StreamingResponse(
                    _anthropic_stream_provider(client, prov_entry, model_id, oai_payload, original_model,
                                               msg_id, auth.api_key_id, start_ms, request.url.path),
                    media_type="text/event-stream",
                    headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                )
            data = await provider_proxy.forward_chat(client, prov_entry, model_id, oai_payload)
            latency_ms = int(time.time() * 1000) - start_ms
            # Estimate tokens if openai_compat provider omitted usage
            completion_text = ""
            for choice in data.get("choices") or []:
                msg = choice.get("message") or {}
                if msg.get("content"):
                    completion_text += msg["content"]
            final_usage = _merge_usage(data.get("usage") or {}, _extract_prompt_text(oai_payload), completion_text)
            _fire(_record_ext_usage(
                auth.api_key_id, prov_entry.provider_id, original_model, model_id,
                final_usage, request.url.path, 200, latency_ms))
            return JSONResponse(content=openai_to_anthropic(data, original_model))
        except httpx.HTTPStatusError as exc:
            raise HTTPException(exc.response.status_code, exc.response.text[:500])

    # ── Copilot path ───────────────────────────────────────────────────────────
    account = backend[1]
    oai_payload = normalize_request(anthropic_to_openai(anthropic_payload))
    oai_payload["model"] = original_model  # use stripped model name
    use_responses = copilot_proxy.needs_responses_api(original_model)
    logger.debug("Anthropic→OAI payload model=%s keys=%s", oai_payload.get("model"), list(oai_payload.keys()))

    for attempt in range(2):
        try:
            if stream:
                msg_id = "msg_" + uuid.uuid4().hex[:24]
                return StreamingResponse(
                    _anthropic_stream(client, account, oai_payload, original_model, msg_id,
                                      auth.api_key_id, start_ms, db, request.url.path,
                                      use_responses=use_responses),
                    media_type="text/event-stream",
                    headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                )
            else:
                if use_responses:
                    oai_resp = await copilot_proxy.chat_via_responses(client, account, oai_payload)
                else:
                    # 使用内部流式采集规避 Copilot 非流式下 tool_calls=null 的 bug
                    oai_resp = await _copilot_chat_non_stream(client, account, oai_payload, original_model)
                latency_ms = int(time.time() * 1000) - start_ms
                _fire(_record_usage(None, auth.api_key_id, account.account_id, account.github_login,
                                                  original_model, oai_resp.get("usage") or {},
                                                  request.url.path, 200, latency_ms))
                return JSONResponse(content=openai_to_anthropic(oai_resp, original_model))
        except httpx.HTTPStatusError as exc:
            body_text = ""
            try: body_text = exc.response.text
            except Exception: pass
            logger.error("Copilot %d /messages model=%s body=%s", exc.response.status_code, oai_payload.get("model"), body_text[:300])
            if exc.response.status_code == 429 and attempt == 0:
                await token_manager.mark_rate_limited(account.account_id)
                # 重新选一个不同的账号重试
                try:
                    account = await load_balancer.pick_account(auth.api_key_id, db, model=original_model)
                except RuntimeError:
                    raise HTTPException(503, "No available Copilot accounts after rate limit")
                continue
            if exc.response.status_code == 400 and attempt == 0:
                if any(kw in body_text for kw in ("model_not_supported", "no_available_model_endpoints", "no endpoints available")):
                    mark_model_unsupported(account.account_id, original_model)
                    try:
                        account = await load_balancer.pick_account(auth.api_key_id, db, model=original_model)
                    except RuntimeError:
                        raise HTTPException(400, body_text or "Model not supported by any available account")
                    continue
            raise HTTPException(exc.response.status_code, body_text or "Copilot API error")

    raise HTTPException(503, "No available Copilot accounts")


async def _stream_provider_raw(stream_fn, client, prov_entry, model_id, payload,
                                model_alias, api_key_id, start_ms, path):
    """Pass-through streaming for native Anthropic provider（含本地 token 估算兜底）。

    直接透传字节流，同时用 \\n\\n 缓冲侧路解析 usage 和 completion text，
    解析失败不影响透传。
    """
    usage: dict = {}
    completion_text: list[str] = []
    prompt_text = _extract_prompt_text(payload)
    parse_buf = b""
    try:
        async for chunk in stream_fn(client, prov_entry, model_id, payload):
            if chunk:
                yield chunk
                # 侧路解析（不影响透传）
                parse_buf += chunk
                while b"\n\n" in parse_buf:
                    event_b, parse_buf = parse_buf.split(b"\n\n", 1)
                    try:
                        for raw_line in event_b.split(b"\n"):
                            line = raw_line.decode(errors="ignore").rstrip()
                            if not line.startswith("data: ") or len(line) <= 6:
                                continue
                            obj = _fast_loads(line[6:])
                            obj_type = obj.get("type", "")
                            if obj_type == "message_start":
                                u = (obj.get("message") or {}).get("usage") or {}
                                if u.get("input_tokens") is not None:
                                    usage["prompt_tokens"] = u["input_tokens"]
                                if u.get("output_tokens") is not None:
                                    usage["completion_tokens"] = u["output_tokens"]
                            elif obj_type == "message_delta":
                                u = obj.get("usage") or {}
                                if u.get("output_tokens") is not None:
                                    usage["completion_tokens"] = u["output_tokens"]
                            elif obj_type == "content_block_delta":
                                delta = obj.get("delta") or {}
                                if delta.get("text"):
                                    completion_text.append(delta["text"])
                    except Exception:
                        pass
    finally:
        final_usage = _merge_usage(usage, prompt_text, "".join(completion_text))
        latency_ms = int(time.time() * 1000) - start_ms
        _fire(_record_ext_usage(
            api_key_id, prov_entry.provider_id, model_alias, model_id,
            final_usage, path, 200, latency_ms))


async def _anthropic_stream_provider(client, prov_entry, model_id, oai_payload, original_model,
                                      msg_id, api_key_id, start_ms, path):
    """Provider (openai_compat) → Anthropic stream conversion（含本地 token 估算兜底）。"""
    conv = AnthropicStreamConverter(original_model, msg_id)
    for evt_bytes in conv.start_events():
        yield evt_bytes

    usage = {}
    completion_text: list[str] = []
    prompt_text = _extract_prompt_text(oai_payload)
    try:
        async for line in provider_proxy.stream_chat_lines(client, prov_entry, model_id, oai_payload):
            done = (line == "data: [DONE]")
            if not done and line.startswith("data: "):
                try:
                    obj = _fast_loads(line[6:])
                    if obj.get("usage"):
                        usage = obj["usage"]
                    for choice in obj.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if delta.get("content"):
                            completion_text.append(delta["content"])
                except Exception:
                    pass
            for evt_bytes in conv.convert_line(line):  # [DONE] → message_stop
                yield evt_bytes
            if done:
                break
    finally:
        final_usage = _merge_usage(usage, prompt_text, "".join(completion_text))
        latency_ms = int(time.time() * 1000) - start_ms
        _fire(_record_ext_usage(
            api_key_id, prov_entry.provider_id, original_model, model_id,
            final_usage, path, 200, latency_ms))


async def _anthropic_stream(client, account, oai_payload, original_model, msg_id,
                             api_key_id, start_ms, db, path, use_responses: bool = False):
    conv = AnthropicStreamConverter(original_model, msg_id)
    for evt_bytes in conv.start_events():
        yield evt_bytes

    usage = {}
    stream_fn = (copilot_proxy.stream_via_responses if use_responses
                 else copilot_proxy.stream_chat_completions)
    try:
        async for event in stream_fn(client, account, oai_payload):
            # event = b"data: {...}\n\n" — 完整的 SSE 行
            line = event.decode(errors="ignore").rstrip()  # "data: {...}"
            done = (line == "data: [DONE]")
            # 尝试提取 usage（非 [DONE] 行）
            if not done and line.startswith("data: "):
                try:
                    obj = _fast_loads(line[6:])
                    if obj.get("usage"):
                        usage = obj["usage"]
                except Exception:
                    pass
            for evt_bytes in conv.convert_line(line):  # [DONE] → message_stop
                yield evt_bytes
            if done:
                break
    except httpx.HTTPStatusError as exc:
        body_text = ""
        try: body_text = exc.response.text
        except Exception: pass
        logger.error("Copilot stream %d model=%s body=%s", exc.response.status_code, oai_payload.get("model"), body_text[:500])
        if exc.response.status_code == 400 and any(kw in body_text for kw in ("model_not_supported", "no_available_model_endpoints", "no endpoints available")):
            mark_model_unsupported(account.account_id, original_model)
            logger.warning("Anthropic stream: marked account %d as not supporting model %s", account.account_id, original_model)
        err_msg = f"Copilot API {exc.response.status_code}: {body_text[:200]}"
        # 使用 event: error 前缀，Anthropic SDK 按 event 名分发，不加前缀可能被误解析
        yield f"event: error\ndata: {_fast_dumps({'type': 'error', 'error': {'type': 'api_error', 'message': err_msg}})}\n\n".encode()
        # 必须在 message_stop 之前发 message_delta，否则 Anthropic SDK 会认为流格式非法
        yield b"event: message_delta\ndata: {\"type\":\"message_delta\",\"delta\":{\"stop_reason\":\"end_turn\",\"stop_sequence\":null},\"usage\":{\"output_tokens\":0}}\n\n"
        yield b"event: message_stop\ndata: {\"type\":\"message_stop\"}\n\n"
        return
    except Exception as exc:
        # 网络超时、连接断开等瞬时错误：同样需要正常终止流，阻止客户端 SDK 重试
        logger.error("Copilot stream error model=%s: %s", oai_payload.get("model"), exc)
        yield f"event: error\ndata: {_fast_dumps({'type': 'error', 'error': {'type': 'api_error', 'message': f'Upstream error: {type(exc).__name__}'}})}\n\n".encode()
        yield b"event: message_delta\ndata: {\"type\":\"message_delta\",\"delta\":{\"stop_reason\":\"end_turn\",\"stop_sequence\":null},\"usage\":{\"output_tokens\":0}}\n\n"
        yield b"event: message_stop\ndata: {\"type\":\"message_stop\"}\n\n"
        return

    latency_ms = int(time.time() * 1000) - start_ms
    _fire(_record_usage(None, api_key_id, account.account_id, account.github_login,
                                      original_model, usage, path, 200, latency_ms))


# ── /v1/responses  (OpenAI Responses API) ────────────────────────────────────

@router.post("/responses")
async def openai_responses(
    request: Request,
    auth: AuthContext = Depends(require_api_key),
    db: aiosqlite.Connection = Depends(db_dep),
):
    """OpenAI Responses API → Copilot 代理。
    
    codex 模型直接转发到 Copilot /responses 端点；其他模型先转换为 Chat Completions 再转回 Responses 格式。
    """
    payload = await request.json()
    model = payload.get("model", "gpt-4o")
    # 归一化模型名（去日期后缀，版本点号还原，前缀模糊匹配）
    model = _normalize_model_name(model)
    if payload.get("model") != model:
        payload = {**payload, "model": model}
    stream = payload.get("stream", False)
    use_responses = copilot_proxy.needs_responses_api(model)

    client = get_http_client()
    start_ms = int(time.time() * 1000)

    for attempt in range(2):
        if not auth.has_github_account:
            raise HTTPException(
                403,
                "no_github_account: 您需要先向账号池添加至少一个 GitHub Copilot 账号才能使用此服务。",
            )
        try:
            account = await load_balancer.pick_account(auth.api_key_id, db)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))
        try:
            # ── codex 等模型直接走 Copilot /responses ────────────────────────
            if use_responses:
                # payload 已是 Responses 格式，但需加 messages key 以复用转换函数
                # 将 input → messages（Chat Completions 格式）再传给 stream_via_responses/chat_via_responses
                # 实际上 copilot_proxy 函数内部会再转回 Responses input，所以先转为 Chat Completions
                raw_input = payload.get("input", [])
                if isinstance(raw_input, str):
                    messages = [{"role": "user", "content": raw_input}]
                else:
                    messages = []
                    for item in raw_input:
                        role = item.get("role", "user")
                        content = item.get("content", "")
                        if isinstance(content, list):
                            parts = []
                            for c in content:
                                if c.get("type") == "input_text":
                                    parts.append({"type": "text", "text": c.get("text", "")})
                                elif c.get("type") == "input_image":
                                    parts.append({"type": "image_url", "image_url": {"url": c.get("image_url", "")}})
                            messages.append({"role": role, "content": parts})
                        else:
                            messages.append({"role": role, "content": content})
                oai_payload = {"model": model, "messages": messages, "stream": stream}
                if "max_output_tokens" in payload:
                    oai_payload["max_tokens"] = payload["max_output_tokens"]
                if "temperature" in payload:
                    oai_payload["temperature"] = payload["temperature"]

                if stream:
                    return StreamingResponse(
                        _responses_stream(client, account, oai_payload, model,
                                          auth.api_key_id, start_ms, db, request.url.path,
                                          use_responses=True),
                        media_type="text/event-stream",
                        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                    )
                else:
                    oai_resp = await copilot_proxy.chat_via_responses(client, account, oai_payload)
                    latency_ms = int(time.time() * 1000) - start_ms
                    _fire(_record_usage(None, auth.api_key_id, account.account_id, account.github_login, model,
                                                      oai_resp.get("usage") or {}, request.url.path, 200, latency_ms))
                    return JSONResponse(content=_oai_to_responses(oai_resp, model))

            # ── 其他模型：Responses → Chat Completions → Copilot /chat/completions
            raw_input = payload.get("input", [])
            if isinstance(raw_input, str):
                messages = [{"role": "user", "content": raw_input}]
            else:
                messages = []
                for item in raw_input:
                    role = item.get("role", "user")
                    content = item.get("content", "")
                    if isinstance(content, list):
                        parts = []
                        for c in content:
                            if c.get("type") == "input_text":
                                parts.append({"type": "text", "text": c.get("text", "")})
                            elif c.get("type") == "input_image":
                                parts.append({"type": "image_url", "image_url": {"url": c.get("image_url", "")}})
                        messages.append({"role": role, "content": parts})
                    else:
                        messages.append({"role": role, "content": content})

            oai_payload = {
                "model": model,
                "messages": messages,
                "stream": stream,
            }
            if "max_output_tokens" in payload:
                oai_payload["max_tokens"] = payload["max_output_tokens"]
            if "temperature" in payload:
                oai_payload["temperature"] = payload["temperature"]

            if stream:
                return StreamingResponse(
                    _responses_stream(client, account, oai_payload, model,
                                      auth.api_key_id, start_ms, db, request.url.path),
                    media_type="text/event-stream",
                    headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
                )
            else:
                oai_resp = await copilot_proxy.chat_completions(client, account, oai_payload)
                latency_ms = int(time.time() * 1000) - start_ms
                _fire(_record_usage(None, auth.api_key_id, account.account_id, account.github_login, model,
                                                  oai_resp.get("usage") or {}, request.url.path, 200, latency_ms))
                return JSONResponse(content=_oai_to_responses(oai_resp, model))
        except httpx.HTTPStatusError as exc:
            body_text = ""
            try: body_text = exc.response.text
            except Exception: pass
            if exc.response.status_code == 429 and attempt == 0:
                await token_manager.mark_rate_limited(account.account_id)
                try:
                    account = await load_balancer.pick_account(auth.api_key_id, db, model=model)
                except RuntimeError:
                    raise HTTPException(503, "No available Copilot accounts after rate limit")
                continue
            if exc.response.status_code == 400 and attempt == 0:
                if any(kw in body_text for kw in ("model_not_supported", "no_available_model_endpoints", "no endpoints available")):
                    mark_model_unsupported(account.account_id, model)
                    try:
                        account = await load_balancer.pick_account(auth.api_key_id, db, model=model)
                    except RuntimeError:
                        raise HTTPException(400, body_text or "Model not supported by any available account")
                    continue
            raise HTTPException(exc.response.status_code, body_text or exc.response.text)

    raise HTTPException(503, "No available Copilot accounts")


def _oai_to_responses(oai_resp: dict, model: str) -> dict:
    import uuid as _uuid
    choice = (oai_resp.get("choices") or [{}])[0]
    text = (choice.get("message") or {}).get("content") or ""
    usage = oai_resp.get("usage") or {}
    return {
        "id": "resp_" + _uuid.uuid4().hex[:24],
        "object": "response",
        "model": model,
        "status": "completed",
        "output": [{"type": "message", "role": "assistant",
                    "content": [{"type": "output_text", "text": text}]}],
        "usage": {
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
        },
    }


async def _responses_stream(client, account, oai_payload, model, api_key_id, start_ms, db, path,
                            use_responses: bool = False):
    import json as _json, uuid as _uuid
    resp_id = "resp_" + _uuid.uuid4().hex[:24]
    item_id = "item_" + _uuid.uuid4().hex[:24]

    yield f"event: response.created\ndata: {{\"type\":\"response.created\",\"response\":{{\"id\":\"{resp_id}\",\"object\":\"response\",\"status\":\"in_progress\",\"model\":\"{model}\"}}}}\n\n".encode()
    yield f"event: response.output_item.added\ndata: {{\"type\":\"response.output_item.added\",\"item\":{{\"id\":\"{item_id}\",\"type\":\"message\",\"role\":\"assistant\",\"content\":[]}}}}\n\n".encode()
    yield f"event: response.content_part.added\ndata: {{\"type\":\"response.content_part.added\",\"part\":{{\"type\":\"output_text\",\"text\":\"\"}}}}\n\n".encode()

    usage = {}
    stream_fn = (copilot_proxy.stream_via_responses if use_responses
                 else copilot_proxy.stream_chat_completions)
    async for chunk in stream_fn(client, account, oai_payload):
        for line in chunk.decode(errors="ignore").splitlines():
            if not line.startswith("data: ") or line[6:] == "[DONE]":
                continue
            try:
                obj = __fast_loads(line[6:])
                delta = (obj.get("choices") or [{}])[0].get("delta") or {}
                text = delta.get("content")
                if text:
                    escaped = _json.dumps(text)
                    yield f"event: response.output_text.delta\ndata: {{\"type\":\"response.output_text.delta\",\"delta\":{escaped}}}\n\n".encode()
                if obj.get("usage"):
                    usage = obj["usage"]
            except Exception:
                pass

    yield f"event: response.completed\ndata: {{\"type\":\"response.completed\",\"response\":{{\"id\":\"{resp_id}\",\"status\":\"completed\",\"model\":\"{model}\"}}}}\n\n".encode()

    latency_ms = int(time.time() * 1000) - start_ms
    _fire(_record_usage(None, api_key_id, account.account_id, account.github_login, model, usage, path, 200, latency_ms))
