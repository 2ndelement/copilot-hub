"""管理员：第三方 API 供应商 CRUD + 模型管理。"""
import json
import logging
import time
from typing import Optional

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from crypto import decrypt, encrypt
from routers.deps import SessionContext, db_dep, require_admin, HubAuthContext, require_hub_auth
from services import provider_manager, provider_proxy

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin/providers", tags=["providers"])

_http_client = None


def set_http_client(client):
    global _http_client
    _http_client = client


def get_http_client():
    return _http_client


# ── Pydantic models ───────────────────────────────────────────────────────────

class ProviderCreate(BaseModel):
    name: str
    base_url: str
    api_key: str
    provider_type: str = "openai_compat"
    quota_type: str = "none"
    quota_config: Optional[str] = None
    quota_refresh_interval: int = 300
    notes: Optional[str] = None
    priority: int = 5


class ProviderUpdate(BaseModel):
    name: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    provider_type: Optional[str] = None
    quota_type: Optional[str] = None
    quota_config: Optional[str] = None
    quota_refresh_interval: Optional[int] = None
    status: Optional[str] = None
    notes: Optional[str] = None
    priority: Optional[int] = None


class ModelAdd(BaseModel):
    model_id: str
    model_alias: str
    is_public: bool = False
    context_length: Optional[int] = None
    capabilities: list[str] = ["chat"]
    notes: Optional[str] = None


class ModelUpdate(BaseModel):
    model_alias: Optional[str] = None
    model_name: Optional[str] = None
    is_public: Optional[bool] = None
    enabled: Optional[bool] = None
    context_length: Optional[int] = None
    max_output_tokens: Optional[int] = None
    max_prompt_tokens: Optional[int] = None
    supports_vision: Optional[bool] = None
    supports_tools: Optional[bool] = None
    supports_reasoning: Optional[bool] = None
    notes: Optional[str] = None


# ── 辅助 ──────────────────────────────────────────────────────────────────────

async def _get_provider_or_404(provider_id: int, db: aiosqlite.Connection):
    db.row_factory = aiosqlite.Row
    async with db.execute("SELECT * FROM ext_providers WHERE id=?", (provider_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "供应商不存在")
    return row


async def _enrich_provider(row, db: aiosqlite.Connection) -> dict:
    """Attach models + quota info to a provider row."""
    pid = row["id"]
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT * FROM ext_provider_models WHERE provider_id=? ORDER BY model_alias", (pid,)
    ) as cur:
        model_rows = await cur.fetchall()

    async with db.execute(
        "SELECT * FROM ext_provider_quota WHERE provider_id=?", (pid,)
    ) as cur:
        quota_rows = await cur.fetchall()
    quota_map = {r["model_id"]: dict(r) for r in quota_rows}

    # Merge in-memory quota (more up-to-date)
    entry = provider_manager.get_entry(pid)
    if entry:
        for k, v in entry.quota.items():
            if k not in quota_map:
                quota_map[k] = {}
            quota_map[k].update(v)

    models = [dict(m) for m in model_rows]
    for m in models:
        m["capabilities"] = json.loads(m.get("capabilities") or '["chat"]')

    result = dict(row)
    result.pop("api_key_enc", None)
    result["models"] = models
    result["quota"] = quota_map
    result["in_pool"] = pid in provider_manager.get_pool()
    return result


# ── 列表 & 详情 ───────────────────────────────────────────────────────────────

@router.get("")
async def list_providers(
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    db.row_factory = aiosqlite.Row
    async with db.execute("SELECT * FROM ext_providers ORDER BY created_at") as cur:
        rows = await cur.fetchall()
    result = []
    for row in rows:
        result.append(await _enrich_provider(row, db))
    return result


@router.get("/{provider_id}")
async def get_provider(
    provider_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    row = await _get_provider_or_404(provider_id, db)
    return await _enrich_provider(row, db)


# ── 创建 ──────────────────────────────────────────────────────────────────────

@router.post("", status_code=201)
async def create_provider(
    body: ProviderCreate,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    api_key_enc = encrypt(body.api_key)
    async with db.execute(
        """INSERT INTO ext_providers
           (name, base_url, api_key_enc, provider_type, quota_type, quota_config,
            quota_refresh_interval, notes, priority)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (body.name, body.base_url.rstrip("/"), api_key_enc, body.provider_type,
         body.quota_type, body.quota_config, body.quota_refresh_interval, body.notes,
         body.priority),
    ) as cur:
        provider_id = cur.lastrowid
    await db.commit()

    # Register in memory pool
    provider_manager.register_provider(
        provider_id=provider_id,
        name=body.name,
        base_url=body.base_url,
        api_key=body.api_key,
        provider_type=body.provider_type,
        quota_type=body.quota_type,
        quota_config=body.quota_config,
        quota_refresh_interval=body.quota_refresh_interval,
        priority=body.priority,
    )
    logger.info("Provider %s created (id=%d)", body.name, provider_id)
    return {"id": provider_id, "name": body.name}


# ── 更新 ──────────────────────────────────────────────────────────────────────

@router.patch("/{provider_id}")
async def update_provider(
    provider_id: int,
    body: ProviderUpdate,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    row = await _get_provider_or_404(provider_id, db)
    fields, vals = [], []

    if body.name is not None:
        fields.append("name=?"); vals.append(body.name)
    if body.base_url is not None:
        fields.append("base_url=?"); vals.append(body.base_url.rstrip("/"))
    if body.api_key is not None:
        fields.append("api_key_enc=?"); vals.append(encrypt(body.api_key))
    if body.provider_type is not None:
        fields.append("provider_type=?"); vals.append(body.provider_type)
    if body.quota_type is not None:
        fields.append("quota_type=?"); vals.append(body.quota_type)
    if body.quota_config is not None:
        fields.append("quota_config=?"); vals.append(body.quota_config)
    if body.quota_refresh_interval is not None:
        fields.append("quota_refresh_interval=?"); vals.append(body.quota_refresh_interval)
    if body.status is not None:
        fields.append("status=?"); vals.append(body.status)
    if body.notes is not None:
        fields.append("notes=?"); vals.append(body.notes)
    if body.priority is not None:
        fields.append("priority=?"); vals.append(max(1, min(10, body.priority)))

    if fields:
        vals.append(provider_id)
        await db.execute(f"UPDATE ext_providers SET {','.join(fields)} WHERE id=?", vals)
        await db.commit()

    # Reload in pool
    db.row_factory = aiosqlite.Row
    async with db.execute("SELECT * FROM ext_providers WHERE id=?", (provider_id,)) as cur:
        updated = await cur.fetchone()

    try:
        api_key = decrypt(updated["api_key_enc"])
    except Exception:
        api_key = provider_manager.get_entry(provider_id).api_key if provider_manager.get_entry(provider_id) else ""

    if updated["status"] == "inactive":
        provider_manager.remove_provider(provider_id)
    else:
        provider_manager.register_provider(
            provider_id=provider_id,
            name=updated["name"],
            base_url=updated["base_url"],
            api_key=api_key,
            provider_type=updated["provider_type"],
            quota_type=updated["quota_type"],
            quota_config=updated["quota_config"],
            quota_refresh_interval=updated["quota_refresh_interval"],
            status=updated["status"],
            priority=updated["priority"] or 5,
        )

    return {"ok": True}


# ── 删除 ──────────────────────────────────────────────────────────────────────

@router.delete("/{provider_id}")
async def delete_provider(
    provider_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    await _get_provider_or_404(provider_id, db)
    await db.execute("DELETE FROM ext_providers WHERE id=?", (provider_id,))
    await db.commit()
    provider_manager.remove_provider(provider_id)
    return {"ok": True}


# ── 操作 ──────────────────────────────────────────────────────────────────────

@router.post("/{provider_id}/fetch-models")
async def fetch_models(
    provider_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    """自动从供应商 GET /models 拉取模型列表。"""
    await _get_provider_or_404(provider_id, db)
    entry = provider_manager.get_entry(provider_id)
    if not entry:
        raise HTTPException(503, "供应商未加载到内存池")
    client = get_http_client()
    if not client:
        raise HTTPException(503, "HTTP client not available")
    models = await provider_proxy.fetch_models(client, entry)
    return {"models": models, "count": len(models)}


@router.post("/{provider_id}/test")
async def test_provider(
    provider_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    """测试供应商连通性（用第一个已启用的模型）。"""
    await _get_provider_or_404(provider_id, db)
    entry = provider_manager.get_entry(provider_id)
    if not entry:
        raise HTTPException(503, "供应商未加载到内存池")

    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT model_id FROM ext_provider_models WHERE provider_id=? AND enabled=1 LIMIT 1", (provider_id,)
    ) as cur:
        model_row = await cur.fetchone()

    if not model_row:
        raise HTTPException(400, "该供应商下没有启用的模型，请先添加模型再测试")

    client = get_http_client()
    if not client:
        raise HTTPException(503, "HTTP client not available")
    ok, msg, latency_ms = await provider_proxy.test_model(client, entry, model_row["model_id"])
    return {"ok": ok, "message": msg, "latency_ms": latency_ms}


@router.post("/{provider_id}/refresh-quota")
async def refresh_quota(
    provider_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    entry = provider_manager.get_entry(provider_id)
    if not entry:
        raise HTTPException(503, "供应商未加载到内存池")
    from services.quota_fetchers import fetch_quota
    client = get_http_client()
    quota_data = await fetch_quota(entry, client)
    if quota_data:
        entry.quota.update(quota_data)
        now = int(time.time())
        for model_id, data in quota_data.items():
            await db.execute(
                """INSERT INTO ext_provider_quota (provider_id, model_id, quota_remaining, quota_limit, quota_reset_at, refreshed_at)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(provider_id, model_id) DO UPDATE
                   SET quota_remaining=excluded.quota_remaining, quota_limit=excluded.quota_limit,
                       quota_reset_at=excluded.quota_reset_at, refreshed_at=excluded.refreshed_at""",
                (provider_id, model_id, data.get("remaining"), data.get("limit"), data.get("reset_at"), now),
            )
        await db.commit()
    return {"ok": True, "quota": entry.quota}


# ── 模型管理 ──────────────────────────────────────────────────────────────────

@router.post("/{provider_id}/models", status_code=201)
async def add_model(
    provider_id: int,
    body: ModelAdd,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    await _get_provider_or_404(provider_id, db)
    caps_json = json.dumps(body.capabilities)
    try:
        async with db.execute(
            """INSERT INTO ext_provider_models
               (provider_id, model_id, model_alias, is_public, context_length, capabilities, notes)
               VALUES (?,?,?,?,?,?,?)""",
            (provider_id, body.model_id, body.model_alias, int(body.is_public),
             body.context_length, caps_json, body.notes),
        ) as cur:
            model_db_id = cur.lastrowid
        await db.commit()
    except aiosqlite.IntegrityError:
        raise HTTPException(409, f"模型 {body.model_id} 已存在于该供应商下")
    return {"id": model_db_id, "model_id": body.model_id, "model_alias": body.model_alias}


@router.patch("/{provider_id}/models/{model_db_id}")
async def update_model(
    provider_id: int,
    model_db_id: int,
    body: ModelUpdate,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT * FROM ext_provider_models WHERE id=? AND provider_id=?", (model_db_id, provider_id)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "模型不存在")

    fields, vals = [], []
    if body.model_alias is not None:
        fields.append("model_alias=?"); vals.append(body.model_alias)
    if body.model_name is not None:
        fields.append("model_name=?"); vals.append(body.model_name)
    if body.is_public is not None:
        fields.append("is_public=?"); vals.append(int(body.is_public))
    if body.enabled is not None:
        fields.append("enabled=?"); vals.append(int(body.enabled))
    if body.context_length is not None:
        fields.append("context_length=?"); vals.append(body.context_length)
    if body.max_output_tokens is not None:
        fields.append("max_output_tokens=?"); vals.append(body.max_output_tokens)
    if body.max_prompt_tokens is not None:
        fields.append("max_prompt_tokens=?"); vals.append(body.max_prompt_tokens)
    if body.supports_vision is not None:
        fields.append("supports_vision=?"); vals.append(int(body.supports_vision))
    if body.supports_tools is not None:
        fields.append("supports_tools=?"); vals.append(int(body.supports_tools))
    if body.supports_reasoning is not None:
        fields.append("supports_reasoning=?"); vals.append(int(body.supports_reasoning))
    if body.notes is not None:
        fields.append("notes=?"); vals.append(body.notes)

    if fields:
        vals.append(model_db_id)
        await db.execute(f"UPDATE ext_provider_models SET {','.join(fields)} WHERE id=?", vals)
        await db.commit()
    return {"ok": True}


@router.delete("/{provider_id}/models/{model_db_id}")
async def delete_model(
    provider_id: int,
    model_db_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    await db.execute(
        "DELETE FROM ext_provider_models WHERE id=? AND provider_id=?", (model_db_id, provider_id)
    )
    await db.commit()
    return {"ok": True}


@router.post("/{provider_id}/models/{model_db_id}/test")
async def test_model_endpoint(
    provider_id: int,
    model_db_id: int,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    entry = provider_manager.get_entry(provider_id)
    if not entry:
        raise HTTPException(503, "供应商未加载到内存池")

    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT model_id FROM ext_provider_models WHERE id=? AND provider_id=?", (model_db_id, provider_id)
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "模型不存在")

    client = get_http_client()
    if not client:
        raise HTTPException(503, "HTTP client not available")
    ok, msg, latency_ms = await provider_proxy.test_model(client, entry, row["model_id"])

    now = int(time.time())
    await db.execute(
        "UPDATE ext_provider_models SET last_tested_at=?, test_status=?, test_error=? WHERE id=?",
        (now, "ok" if ok else "error", None if ok else msg, model_db_id),
    )
    await db.commit()
    return {"ok": ok, "message": msg, "latency_ms": latency_ms}


# ── 批量导入（fetch-models 后确认添加）──────────────────────────────────────────

class BulkImportBody(BaseModel):
    models: list[dict]  # [{model_id, model_alias, is_public, context_length}]


@router.post("/{provider_id}/models/bulk-import", status_code=201)
async def bulk_import_models(
    provider_id: int,
    body: BulkImportBody,
    db: aiosqlite.Connection = Depends(db_dep),
    _: SessionContext = Depends(require_admin),
):
    await _get_provider_or_404(provider_id, db)
    added, skipped = 0, 0
    for m in body.models:
        model_id = m.get("model_id", "").strip()
        if not model_id:
            continue
        model_alias = m.get("model_alias", model_id).strip()
        is_public = int(bool(m.get("is_public", False)))
        ctx = m.get("context_length")
        try:
            await db.execute(
                """INSERT OR IGNORE INTO ext_provider_models
                   (provider_id, model_id, model_alias, is_public, context_length)
                   VALUES (?,?,?,?,?)""",
                (provider_id, model_id, model_alias, is_public, ctx),
            )
            added += 1
        except Exception:
            skipped += 1
    await db.commit()
    return {"added": added, "skipped": skipped}


# ── 用户公开接口：查看可用第三方供应商 ───────────────────────────────────────

from routers.deps import require_api_key, AuthContext

hub_router = APIRouter(prefix="/hub", tags=["hub"])


@hub_router.get("/providers")
async def list_public_providers(
    db: aiosqlite.Connection = Depends(db_dep),
    auth: HubAuthContext = Depends(require_hub_auth),
):
    """返回所有启用的第三方供应商及其可用模型（公共模型所有人可见，私有模型需有 GitHub 账号）。"""
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT id, name, provider_type, notes, priority FROM ext_providers WHERE status='active' ORDER BY priority DESC, name"
    ) as cur:
        prov_rows = await cur.fetchall()

    result = []
    for prov in prov_rows:
        pid = prov["id"]
        # Filter models by access
        if auth.has_github_account:
            condition = "enabled=1"
            params = (pid,)
        else:
            condition = "enabled=1 AND is_public=1"
            params = (pid,)

        async with db.execute(
            f"SELECT model_alias, model_id, is_public, context_length, capabilities FROM ext_provider_models "
            f"WHERE provider_id=? AND {condition} ORDER BY model_alias",
            params,
        ) as cur:
            model_rows = await cur.fetchall()

        models = []
        for m in model_rows:
            models.append({
                "model_alias": m["model_alias"],
                "model_id": m["model_id"],
                "is_public": bool(m["is_public"]),
                "context_length": m["context_length"],
            })

        # 附带 quota 信息（从 DB + 内存池合并）
        async with db.execute(
            "SELECT model_id, quota_remaining, quota_limit, quota_reset_at, refreshed_at "
            "FROM ext_provider_quota WHERE provider_id=?",
            (pid,),
        ) as qcur:
            quota_rows = await qcur.fetchall()
        quota_map = {r["model_id"]: dict(r) for r in quota_rows}
        # 内存池中的更实时
        from services import provider_manager as _pm
        entry = _pm.get_entry(pid)
        if entry:
            for k, v in entry.quota.items():
                if k not in quota_map:
                    quota_map[k] = {}
                quota_map[k].update(v)

        result.append({
            "id": prov["id"],
            "name": prov["name"],
            "provider_type": prov["provider_type"],
            "notes": prov["notes"],
            "priority": prov["priority"] or 5,
            "models": models,
            "quota": quota_map,
        })

    return result

